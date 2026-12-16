"""Isolated execution worker.

The worker is a short-lived subprocess. It receives a batch of *declarative*
plan-execution jobs as JSON on stdin, runs only trusted, pre-registered
component callables (never generated code), and writes JSON results to stdout.

Isolation measures applied here (in addition to parent-side wall-clock
timeouts and a minimal environment):

* network sockets are disabled inside the worker;
* filesystem writes are denied after the component library has been imported;
* CPU time and file-size resource limits are applied when the platform allows.

The worker is intentionally narrow: it has no database access, no request
context, no environment secrets (the parent passes a minimal env) and never
sees test labels. Validators and oracles run in the parent process, not here.
"""

from __future__ import annotations

import builtins
import hashlib
import json
import os
import resource
import socket
import sys
import time
from typing import Any


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _deny_network(*args: Any, **kwargs: Any) -> Any:
    raise PermissionError("MORI sandbox: network access is disabled")


def _install_guards() -> None:
    # Network is unavailable to component code.
    socket.socket = _deny_network  # type: ignore[assignment]
    socket.create_connection = _deny_network  # type: ignore[assignment]
    socket.socketpair = _deny_network  # type: ignore[assignment]
    try:
        socket.getaddrinfo = _deny_network  # type: ignore[assignment]
    except Exception:
        pass

    # The filesystem is read-only from the point of view of component code.
    real_open = builtins.open

    def guarded_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if any(flag in str(mode) for flag in ("w", "a", "x", "+")):
            raise PermissionError(f"MORI sandbox: opening files for writing is disabled ({mode!r})")
        return real_open(file, mode, *args, **kwargs)

    builtins.open = guarded_open  # type: ignore[assignment]

    real_os_open = os.open

    def guarded_os_open(path: Any, flags: int, *args: Any, **kwargs: Any) -> int:
        write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
        if flags & write_flags:
            raise PermissionError("MORI sandbox: os.open for writing is disabled")
        return real_os_open(path, flags, *args, **kwargs)

    os.open = guarded_os_open  # type: ignore[assignment]


def _apply_limits(limits: dict[str, Any]) -> dict[str, Any]:
    applied: dict[str, Any] = {}
    cpu = int(limits.get("cpu_seconds", 20))
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
        applied["cpu_seconds"] = cpu
    except Exception as exc:  # pragma: no cover - platform dependent
        applied["cpu_seconds_error"] = str(exc)
    try:
        resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
        applied["fsize_bytes"] = 0
    except Exception as exc:  # pragma: no cover
        applied["fsize_error"] = str(exc)
    try:
        # RLIMIT_NOFILE is kept modest to limit descriptor leaks.
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        target = min(hard, 256) if hard != resource.RLIM_INFINITY else 256
        resource.setrlimit(resource.RLIMIT_NOFILE, (target, hard))
        applied["nofile"] = target
    except Exception:  # pragma: no cover
        pass
    return applied


def _peak_rss_bytes() -> int:
    usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports kilobytes.
    if sys.platform == "darwin":
        return int(usage)
    return int(usage) * 1024


def _validate_plan(plan: dict[str, Any], registry: Any) -> list[str]:
    errors: list[str] = []
    nodes = plan.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return ["plan has no nodes"]
    if len(nodes) > 64:
        errors.append("plan exceeds the 64-node safety limit")
    seen_refs: set[str] = set()
    seen_ids: set[str] = set()
    for node in nodes:
        if not isinstance(node, dict):
            errors.append("node is not an object")
            continue
        node_id = node.get("id")
        op_key = node.get("op_key")
        if not isinstance(node_id, str) or not isinstance(op_key, str):
            errors.append("node id and op_key must be strings")
            continue
        if node_id in seen_ids:
            errors.append(f"duplicate node id {node_id}")
        if not node_id.startswith("n") or not node_id[1:].isdigit():
            errors.append(f"invalid node id {node_id!r}")
        seen_ids.add(node_id)
        try:
            op = registry.operator(op_key)
        except KeyError:
            errors.append(f"unknown operator {op_key!r}")
            continue
        ins = node.get("inputs")
        if not isinstance(ins, dict):
            errors.append(f"node {node_id} inputs must be an object")
            continue
        expected = {p.name for p in op.inputs}
        if set(ins) != expected:
            errors.append(f"node {node_id} inputs {sorted(ins)} do not match operator ports {sorted(expected)}")
        for port, src in ins.items():
            if not isinstance(src, str) or (src not in seen_refs and not src.startswith("input:")):
                errors.append(f"node {node_id} input {port} references undefined artifact {src!r}")
        for outp in op.outputs:
            seen_refs.add(f"{node_id}:{outp.name}")
    outputs = plan.get("outputs")
    if not isinstance(outputs, dict) or not outputs:
        errors.append("plan outputs must be a non-empty object")
    else:
        for key, ref in outputs.items():
            if not isinstance(ref, str) or ref not in seen_refs:
                errors.append(f"plan output {key!r} references undefined artifact {ref!r}")
    return errors


def _execute_plan(plan: dict[str, Any], inputs: dict[str, Any], registry: Any) -> dict[str, Any]:
    errors = _validate_plan(plan, registry)
    if errors:
        return {"ok": False, "error_type": "PlanValidationError", "error": "; ".join(errors[:6])}
    values: dict[str, Any] = {f"input:{k}": v for k, v in inputs.items()}
    timings: dict[str, float] = {}
    hashes: dict[str, str] = {}
    order: list[str] = []
    try:
        for node in plan["nodes"]:
            op = registry.operator(node["op_key"])
            if op.callable is None:
                raise RuntimeError(f"operator {node['op_key']} has no callable")
            kwargs = {port: values[src] for port, src in node["inputs"].items()}
            params = dict(op.params)
            if isinstance(node.get("params"), dict):
                params.update(node["params"])
            started = time.perf_counter_ns()
            result = op.callable(kwargs, params)
            timings[node["id"]] = round((time.perf_counter_ns() - started) / 1e6, 4)
            order.append(node["id"])
            if not isinstance(result, dict):
                raise TypeError(f"operator {node['op_key']} returned {type(result).__name__}, expected dict")
            for outp in op.outputs:
                if outp.name not in result:
                    raise KeyError(f"operator {node['op_key']} did not return declared output {outp.name!r}")
                ref = f"{node['id']}:{outp.name}"
                values[ref] = result[outp.name]
                hashes[ref] = _hash(result[outp.name])
        outputs = {key: values[ref] for key, ref in plan["outputs"].items()}
        return {
            "ok": True,
            "outputs": outputs,
            "output_hashes": {key: hashes.get(ref, _hash(val)) for key, val in outputs.items()},
            "node_timings_ms": timings,
            "node_hashes": hashes,
            "nodes_executed": order,
        }
    except Exception as exc:  # noqa: BLE001 - reported to the parent as structured data
        return {
            "ok": False,
            "error_type": type(exc).__name__,
            "error": str(exc)[:500],
            "nodes_executed": order,
            "node_timings_ms": timings,
        }


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except Exception as exc:  # pragma: no cover
        json.dump({"worker_error": f"invalid payload: {exc}"}, sys.stdout)
        return 2

    # Import the trusted library before installing guards and limits.
    import mori.components  # noqa: F401
    from mori.core import REGISTRY

    limits_applied = _apply_limits(payload.get("limits") or {})
    _install_guards()

    results = []
    for job in payload.get("jobs") or []:
        plan = job.get("plan") or {}
        case_results = []
        for case in job.get("cases") or []:
            started = time.perf_counter_ns()
            res = _execute_plan(plan, case.get("inputs") or {}, REGISTRY)
            res["case_id"] = case.get("case_id")
            res["wall_ms"] = round((time.perf_counter_ns() - started) / 1e6, 4)
            case_results.append(res)
        results.append({"job_id": job.get("job_id"), "cases": case_results})

    payload_out = {
        "results": results,
        "worker": {
            "pid": os.getpid(),
            "python": sys.version.split()[0],
            "peak_rss_bytes": _peak_rss_bytes(),
            "limits": limits_applied,
            "guards": ["socket_disabled", "file_write_disabled"],
        },
    }
    sys.stdout.write(json.dumps(payload_out, allow_nan=True))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
