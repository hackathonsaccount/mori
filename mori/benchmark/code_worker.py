"""Restricted worker for the *coding-agent baseline only*.

MORI's own engine never executes generated code: plans are declarative DAGs of
registered operators. The coding-agent baseline, however, asks a local LLM to
write a standalone ``solve(inputs)`` function. To evaluate that baseline
without handing it the machine, the generated source runs here: in a fresh
subprocess with sockets disabled, file writes denied, CPU/file-size limits and
a parent-side wall-clock timeout. It has no access to hidden test expectations
(the parent only passes raw inputs).
"""

from __future__ import annotations

import contextlib
import copy
import hashlib
import io
import json
import os
import sys
import time
import traceback
from typing import Any


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _hash(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def main() -> int:
    real_stdout = sys.stdout
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except Exception as exc:  # noqa: BLE001
        real_stdout.write(json.dumps({"error": f"invalid payload: {exc}"}))
        return 2

    from mori import sandbox_worker as sw

    limits_applied = sw._apply_limits(payload.get("limits") or {"cpu_seconds": 10})
    sw._install_guards()

    code = str(payload.get("code") or "")
    guard_out = io.StringIO()
    sys.stdout = guard_out  # generated prints must not corrupt the JSON channel
    results: list[dict[str, Any]] = []
    load_error: str | None = None
    load_error_type: str | None = None
    namespace: dict[str, Any] = {"__name__": "__mori_coding_agent__"}
    try:
        compiled = compile(code, "<coding-agent-solution>", "exec")
        with contextlib.redirect_stdout(guard_out), contextlib.redirect_stderr(guard_out):
            exec(compiled, namespace, namespace)
    except BaseException as exc:  # noqa: BLE001 - includes SystemExit from generated code
        load_error = f"{type(exc).__name__}: {exc}"[:600]
        load_error_type = type(exc).__name__
    fn = namespace.get("solve")

    for case in payload.get("cases") or []:
        case_id = case.get("case_id")
        if load_error is not None:
            results.append({"case_id": case_id, "ok": False, "error_type": load_error_type, "error": load_error})
            continue
        if not callable(fn):
            results.append({"case_id": case_id, "ok": False, "error_type": "MissingSolve", "error": "generated code did not define a callable solve(inputs)"})
            continue
        started = time.perf_counter_ns()
        try:
            with contextlib.redirect_stdout(guard_out), contextlib.redirect_stderr(guard_out):
                outputs = fn(copy.deepcopy(case.get("inputs") or {}))
            wall_ms = round((time.perf_counter_ns() - started) / 1e6, 4)
            if not isinstance(outputs, dict):
                results.append({"case_id": case_id, "ok": False, "error_type": "BadReturn", "error": f"solve returned {type(outputs).__name__}, expected dict", "wall_ms": wall_ms})
                continue
            encoded = json.dumps(outputs, allow_nan=True)
            decoded = json.loads(encoded)
            results.append(
                {
                    "case_id": case_id,
                    "ok": True,
                    "outputs": decoded,
                    "output_hashes": {str(k): _hash(v) for k, v in decoded.items()},
                    "wall_ms": wall_ms,
                }
            )
        except BaseException as exc:  # noqa: BLE001
            wall_ms = round((time.perf_counter_ns() - started) / 1e6, 4)
            results.append(
                {
                    "case_id": case_id,
                    "ok": False,
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:400],
                    "trace_tail": traceback.format_exc()[-500:],
                    "wall_ms": wall_ms,
                }
            )

    sys.stdout = real_stdout
    payload_out = {
        "results": results,
        "worker": {
            "pid": os.getpid(),
            "python": sys.version.split()[0],
            "peak_rss_bytes": sw._peak_rss_bytes(),
            "limits": limits_applied,
            "guards": ["socket_disabled", "file_write_disabled", "stdout_captured"],
        },
    }
    real_stdout.write(json.dumps(payload_out, allow_nan=True))
    real_stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
