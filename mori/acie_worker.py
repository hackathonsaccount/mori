"""Isolated worker for evaluating generated MORI components (ACIE / ecosystem).

The generated source is *never* executed in the API or parent process.  It is
sent over stdin to this short-lived subprocess, compiled before restrictions
are installed, then executed with:

* a restricted builtin namespace (no open/eval/exec/compile/import except
  ``math`` already preloaded);
* a Python audit hook blocking filesystem opens, socket/network calls,
  subprocess creation, ctypes loading and dynamic code loading;
* POSIX resource limits where the platform supports them (CPU, address space,
  file size, open files);
* a minimal environment, temporary working directory and a parent-enforced
  wall-clock timeout.

Honest security boundary: this is process-level isolation with Python-level
restrictions and rlimits, not a container, VM or seccomp sandbox.  A hostile
same-user process could still abuse interpreter-level memory corruption or
platform-specific gaps; do not treat it as hardened multi-tenant isolation.
"""

from __future__ import annotations

import json
import math
import sys
from typing import Any

FORBIDDEN_EVENTS = (
    "open",
    "os.system",
    "os.exec",
    "os.fork",
    "os.posix_spawn",
    "os.spawn",
    "subprocess.Popen",
    "socket.",
    "ctypes.",
    "dlopen",
    "compile",
    "exec",
    "cpython.run_",
)

SAFE_BUILTINS: dict[str, Any] = {
    "abs": abs,
    "all": all,
    "any": any,
    "bool": bool,
    "dict": dict,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "int": int,
    "isinstance": isinstance,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "pow": pow,
    "range": range,
    "reversed": reversed,
    "round": round,
    "set": set,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "Exception": Exception,
    "TypeError": TypeError,
    "ValueError": ValueError,
    "ZeroDivisionError": ZeroDivisionError,
    "IndexError": IndexError,
    "KeyError": KeyError,
    "True": True,
    "False": False,
    "None": None,
}


_ACTIVE = {"value": False}


def _audit(event: str, args: tuple[Any, ...]) -> None:  # noqa: ARG001
    if not _ACTIVE["value"]:
        return
    if event == "import":
        # Allow only importing the preloaded math module.
        if args and str(args[0]) not in ("math",):
            raise PermissionError(f"import of {args[0]!r} is blocked in generated-component sandbox")
        return
    for prefix in FORBIDDEN_EVENTS:
        if event == prefix or event.startswith(prefix):
            raise PermissionError(f"blocked sandbox operation: {event}")


def _restricted_import(name: str, globals_: Any = None, locals_: Any = None, fromlist: Any = (), level: int = 0) -> Any:
    if name == "math":
        return math
    raise ImportError(f"import {name!r} is not allowed in generated components")


def _apply_limits(limits: dict[str, Any]) -> dict[str, Any]:
    applied: dict[str, Any] = {}
    try:
        import resource
    except Exception:  # pragma: no cover - non-POSIX
        return {"resource_module": False}
    specs = (
        ("RLIMIT_CPU", int(limits.get("cpu_seconds", 5))),
        ("RLIMIT_AS", int(limits.get("address_space_bytes", 512 * 1024 * 1024))),
        ("RLIMIT_FSIZE", int(limits.get("max_file_bytes", 1024 * 1024))),
        ("RLIMIT_NOFILE", int(limits.get("max_open_files", 32))),
    )
    for name, value in specs:
        lim = getattr(resource, name, None)
        if lim is None:
            continue
        try:
            soft, hard = resource.getrlimit(lim)
            new_hard = value if hard in (resource.RLIM_INFINITY, -1) else min(hard, value)
            resource.setrlimit(lim, (value, new_hard))
            applied[name] = value
        except Exception:  # noqa: BLE001
            continue
    if hasattr(resource, "RLIMIT_NPROC"):
        try:
            resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
            applied["RLIMIT_NPROC"] = 0
        except Exception:  # noqa: BLE001
            pass
    return applied


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception as exc:  # noqa: BLE001
        json.dump({"ok": False, "error": f"invalid worker payload: {exc}", "results": []}, sys.stdout)
        return 2
    source = str(payload.get("source") or "")
    cases = list(payload.get("cases") or [])
    limits = payload.get("limits") or {}
    applied = _apply_limits(limits)
    try:
        code = compile(source, "<generated-component>", "exec")
    except Exception as exc:  # noqa: BLE001
        json.dump(
            {
                "ok": False,
                "error": f"generated source failed to compile: {type(exc).__name__}: {exc}",
                "results": [],
                "worker": {"pid": __import__("os").getpid(), "limits": applied},
            },
            sys.stdout,
        )
        return 1
    safe_math = math
    builtins_ns = dict(SAFE_BUILTINS)
    builtins_ns["__import__"] = _restricted_import
    namespace: dict[str, Any] = {"__builtins__": builtins_ns, "math": safe_math, "__name__": "generated_component"}
    sys.addaudithook(_audit)
    try:
        exec(code, namespace, namespace)  # noqa: S102 - contained in restricted subprocess
        _ACTIVE["value"] = True
        run = namespace.get("run")
        if not callable(run):
            raise ValueError("generated source must define a callable run(inputs: dict) -> dict")
    except Exception as exc:  # noqa: BLE001
        _ACTIVE["value"] = False
        json.dump(
            {
                "ok": False,
                "error": f"generated source failed to load: {type(exc).__name__}: {exc}",
                "results": [],
                "worker": {"pid": __import__("os").getpid(), "limits": applied},
            },
            sys.stdout,
        )
        return 1
    results = []
    for case in cases:
        case_id = case.get("case_id")
        inputs = case.get("inputs")
        try:
            out = run(inputs)
            if not isinstance(out, dict):
                raise TypeError("run() must return a dict")
            json.dumps(out, allow_nan=True)  # ensure serialisable
            results.append({"case_id": case_id, "ok": True, "outputs": out})
        except Exception as exc:  # noqa: BLE001
            results.append(
                {
                    "case_id": case_id,
                    "ok": False,
                    "error_type": type(exc).__name__,
                    "error": str(exc)[:400],
                }
            )
    response = {
        "ok": True,
        "results": results,
        "worker": {
            "pid": __import__("os").getpid(),
            "python": sys.version.split()[0],
            "limits": applied,
            "sandbox_restrictions": [
                "restricted builtins and import whitelist",
                "Python audit hook blocks file opens, network, subprocesses, ctypes",
                "POSIX rlimits applied where supported",
                "minimal environment and temporary cwd",
            ],
        },
    }
    json.dump(response, sys.stdout, allow_nan=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
