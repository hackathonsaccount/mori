"""Parent-side client for the isolated plan-execution worker.

Plans are declarative DAGs of operator keys and bindings produced by the
planner. Execution always happens in a fresh subprocess (see
``mori.sandbox_worker``); this module never imports or executes plan code in
the API process.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_TIMEOUT_S = 45.0
DEFAULT_CPU_SECONDS = 20


@dataclass
class WorkerRun:
    ok: bool
    results: list[dict[str, Any]] = field(default_factory=list)
    worker: dict[str, Any] = field(default_factory=dict)
    wall_ms: float = 0.0
    stderr_tail: str = ""
    error: str | None = None


def _minimal_env() -> dict[str, str]:
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "PYTHONPATH": str(ROOT),
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def run_jobs(
    jobs: Sequence[dict[str, Any]],
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    cpu_seconds: int = DEFAULT_CPU_SECONDS,
    max_output_bytes: int = 64 * 1024 * 1024,
) -> WorkerRun:
    """Run a batch of jobs in one isolated worker subprocess.

    Each job: ``{"job_id": str, "plan": plan_dict, "cases": [{"case_id", "inputs"}]}``.
    If the worker crashes, times out or returns malformed data, every case is
    reported as a structured failure rather than raising into the caller.
    """
    payload = {
        "jobs": list(jobs),
        "limits": {"cpu_seconds": int(cpu_seconds)},
    }
    raw = json.dumps(payload, allow_nan=True).encode("utf-8")
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "mori.sandbox_worker"],
            input=raw,
            capture_output=True,
            timeout=timeout_s,
            env=_minimal_env(),
            cwd=str(ROOT),
            check=False,
        )
    except subprocess.TimeoutExpired:
        wall_ms = round((time.perf_counter() - started) * 1000.0, 3)
        results = []
        for job in jobs:
            results.append(
                {
                    "job_id": job.get("job_id"),
                    "cases": [
                        {
                            "case_id": case.get("case_id"),
                            "ok": False,
                            "error_type": "SandboxTimeout",
                            "error": f"worker exceeded wall-clock timeout of {timeout_s}s",
                        }
                        for case in job.get("cases") or []
                    ],
                }
            )
        return WorkerRun(
            ok=False,
            results=results,
            worker={"error": "timeout", "timeout_s": timeout_s},
            wall_ms=wall_ms,
            error="sandbox_timeout",
        )
    except Exception as exc:  # pragma: no cover - OS-level failure
        wall_ms = round((time.perf_counter() - started) * 1000.0, 3)
        return WorkerRun(ok=False, results=[], worker={"error": str(exc)}, wall_ms=wall_ms, error="sandbox_spawn_failed")

    wall_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stderr_tail = proc.stderr.decode("utf-8", errors="replace")[-2000:]
    if proc.returncode != 0:
        results = []
        for job in jobs:
            results.append(
                {
                    "job_id": job.get("job_id"),
                    "cases": [
                        {
                            "case_id": case.get("case_id"),
                            "ok": False,
                            "error_type": "SandboxCrash",
                            "error": f"worker exited with code {proc.returncode}: {stderr_tail[-300:]}",
                        }
                        for case in job.get("cases") or []
                    ],
                }
            )
        return WorkerRun(
            ok=False,
            results=results,
            worker={"returncode": proc.returncode},
            wall_ms=wall_ms,
            stderr_tail=stderr_tail,
            error="sandbox_crash",
        )
    if len(proc.stdout) > max_output_bytes:
        return WorkerRun(
            ok=False,
            results=[],
            worker={"stdout_bytes": len(proc.stdout)},
            wall_ms=wall_ms,
            stderr_tail=stderr_tail,
            error="sandbox_output_too_large",
        )
    try:
        data = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:
        return WorkerRun(
            ok=False,
            results=[],
            worker={"parse_error": str(exc)},
            wall_ms=wall_ms,
            stderr_tail=stderr_tail,
            error="sandbox_bad_output",
        )
    worker_meta = data.get("worker") or {}
    worker_meta["wall_ms_parent"] = wall_ms
    worker_meta["returncode"] = proc.returncode
    worker_meta["stdout_bytes"] = len(proc.stdout)
    return WorkerRun(ok=True, results=data.get("results") or [], worker=worker_meta, wall_ms=wall_ms, stderr_tail=stderr_tail)


def run_plan_cases(
    plan: dict[str, Any],
    cases: Sequence[dict[str, Any]],
    *,
    job_id: str = "job",
    timeout_s: float = DEFAULT_TIMEOUT_S,
    cpu_seconds: int = DEFAULT_CPU_SECONDS,
) -> tuple[list[dict[str, Any]], dict[str, Any], float]:
    """Execute one plan over several input cases in one worker.

    Returns ``(case_results, worker_meta, wall_ms)``.
    """
    run = run_jobs(
        [{"job_id": job_id, "plan": plan, "cases": list(cases)}],
        timeout_s=timeout_s,
        cpu_seconds=cpu_seconds,
    )
    if run.results:
        case_results = run.results[0].get("cases") or []
    else:
        case_results = []
        for case in cases:
            case_results.append(
                {
                    "case_id": case.get("case_id"),
                    "ok": False,
                    "error_type": "SandboxError",
                    "error": run.error or "worker produced no results",
                }
            )
    meta = dict(run.worker)
    meta["sandbox_ok"] = run.ok
    if run.error:
        meta["error"] = run.error
    if run.stderr_tail:
        meta["stderr_tail"] = run.stderr_tail[-500:]
    return case_results, meta, run.wall_ms


def outputs_digest(outputs: dict[str, Any]) -> str:
    canonical = json.dumps(outputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sandbox_description() -> dict[str, Any]:
    return {
        "isolation": "fresh subprocess per execution batch",
        "input_boundary": "declarative JSON plan (operator keys + bindings); no generated code is executed",
        "guards": ["network sockets disabled", "filesystem writes denied", "minimal environment passed"],
        "limits": {
            "wall_clock_timeout_s": DEFAULT_TIMEOUT_S,
            "cpu_seconds": DEFAULT_CPU_SECONDS,
            "max_plan_nodes": 64,
            "note": "memory cgroup limits are not available on this platform; peak RSS is measured and reported",
        },
        "python": sys.version.split()[0],
        "platform": sys.platform,
    }
