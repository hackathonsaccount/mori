"""Parent-side runner for the isolated coding-agent baseline worker."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from typing import Any, Sequence

from ..executor import _minimal_env, ROOT


def run_code_cases(
    code: str,
    cases: Sequence[dict[str, Any]],
    *,
    timeout_s: float = 30.0,
    cpu_seconds: int = 10,
) -> tuple[list[dict[str, Any]], dict[str, Any], float]:
    payload = {
        "code": code,
        "cases": list(cases),
        "limits": {"cpu_seconds": int(cpu_seconds)},
    }
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "mori.benchmark.code_worker"],
            input=json.dumps(payload).encode("utf-8"),
            capture_output=True,
            timeout=timeout_s,
            env=_minimal_env(),
            cwd=str(ROOT),
            check=False,
        )
    except subprocess.TimeoutExpired:
        wall = round((time.perf_counter() - started) * 1000.0, 3)
        results = [
            {"case_id": c.get("case_id"), "ok": False, "error_type": "SandboxTimeout", "error": f"generated code exceeded wall-clock timeout of {timeout_s}s"}
            for c in cases
        ]
        return results, {"sandbox_ok": False, "error": "timeout", "wall_ms_parent": wall}, wall
    wall = round((time.perf_counter() - started) * 1000.0, 3)
    if proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", errors="replace")[-400:]
        results = [
            {"case_id": c.get("case_id"), "ok": False, "error_type": "SandboxCrash", "error": f"worker exited with code {proc.returncode}: {tail}"}
            for c in cases
        ]
        return results, {"sandbox_ok": False, "error": "crash", "returncode": proc.returncode, "stderr_tail": tail, "wall_ms_parent": wall}, wall
    try:
        data = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        results = [
            {"case_id": c.get("case_id"), "ok": False, "error_type": "SandboxBadOutput", "error": f"worker returned unparseable output: {exc}"}
            for c in cases
        ]
        return results, {"sandbox_ok": False, "error": "bad_output", "wall_ms_parent": wall}, wall
    meta = dict(data.get("worker") or {})
    meta["sandbox_ok"] = True
    meta["wall_ms_parent"] = wall
    meta["returncode"] = proc.returncode
    return data.get("results") or [], meta, wall
