"""Robustness Laboratory (MORI 3.0, Phase 5).

Generates fresh-seed and perturbed scenarios only for goals whose declared
contract exposes a parameterised generator *and* an independent oracle that
recomputes expected outputs from raw inputs (the extended MORI 2.0 goals).
Core hand-authored goals report semantic perturbation as unavailable rather
than fabricating expectations.

Every executed case is run in the isolated plan worker and judged by the
goal's independent validator/oracle.  Reported rates carry Wilson 95% intervals
and are explicitly scoped to the tested mutation families and seeds.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import math
import platform
import secrets
import sys
import time
from typing import Any, Mapping, Sequence

from . import __version__
from .core import T
from .executor import outputs_digest, run_plan_cases
from .goals import resolve_goal
from .json_safe import sanitize_json
from .storage import RunStore, default_store

SCHEMA = "mori.robustness.experiment.v1"
NAMESPACE = "robustness_experiments"
CATEGORIES = ("fresh_seed", "noise", "outlier", "boundary", "missing_data", "distribution_shift")


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _seed_for(base_seed: int, category: str, index: int) -> int:
    return int.from_bytes(hashlib.sha256(f"mori3-robust:{base_seed}:{category}:{index}".encode()).digest()[:8], "big")


def _wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 1.0]
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _plan_digest(plan: Mapping[str, Any]) -> str:
    return _digest(plan)


def _plan_sequence(plan: Mapping[str, Any]) -> list[str]:
    return [str(n.get("op_key", "")) for n in plan.get("nodes") or [] if isinstance(n, Mapping)]


def _numeric_paths(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[tuple[Any, ...], float | int]]:
    out: list[tuple[tuple[Any, ...], float | int]] = []
    if isinstance(value, bool):
        return out
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        out.append((path, value))
    elif isinstance(value, dict):
        for k in sorted(value.keys()):
            out.extend(_numeric_paths(value[k], path + (k,)))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            out.extend(_numeric_paths(item, path + (i,)))
    return out


def _string_paths(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[tuple[Any, ...], str]]:
    out: list[tuple[tuple[Any, ...], str]] = []
    if isinstance(value, str):
        key = str(path[-1]).lower() if path else ""
        if any(tok in key for tok in ("raw", "text", "filename", "notes", "pair", "a", "b")):
            out.append((path, value))
    elif isinstance(value, dict):
        for k in sorted(value.keys()):
            out.extend(_string_paths(value[k], path + (k,)))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            out.extend(_string_paths(item, path + (i,)))
    return out


def _get_path(obj: Any, path: tuple[Any, ...]) -> Any:
    cur = obj
    for key in path:
        cur = cur[key]
    return cur


def _set_path(obj: Any, path: tuple[Any, ...], value: Any) -> Any:
    if not path:
        return value
    cur = obj
    for key in path[:-1]:
        cur = cur[key]
    cur[path[-1]] = value
    return obj


def _delete_deep_key(obj: Any, paths: list[tuple[Any, ...]], *, index: int = 0) -> tuple[Any, tuple[Any, ...] | None]:
    """Delete a non-identity dict key chosen deterministically from deepest paths."""
    candidates = []
    for path in paths:
        if not path or not isinstance(path[-1], str):
            continue
        key = path[-1].lower()
        if key in ("id", "name", "node", "from", "to", "source", "target", "currency", "vendor", "invoice", "a", "b"):
            continue
        candidates.append(path)
    if not candidates:
        return None, None
    ordered = sorted(set(candidates), key=lambda p: (-len(p), tuple(str(x) for x in p)))
    path = ordered[index % len(ordered)]
    cur = obj
    try:
        for key in path[:-1]:
            cur = cur[key]
        if path[-1] not in cur:
            return None, None
        cur.pop(path[-1])
    except (KeyError, IndexError, TypeError):
        return None, None
    return obj, path


def _dict_paths_for_delete(value: Any, path: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    out: list[tuple[Any, ...]] = []
    if isinstance(value, dict):
        for k in sorted(value.keys()):
            out.extend(_dict_paths_for_delete(value[k], path + (k,)))
        for k in sorted(value.keys()):
            out.append(path + (k,))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            out.extend(_dict_paths_for_delete(item, path + (i,)))
    return out


def _can_oracle(goal: Any, inputs: dict[str, Any]) -> bool:
    spec = getattr(goal, "spec", None)
    if spec is None or not hasattr(goal, "_oracle_for_inputs"):
        return False
    try:
        out = goal._oracle_for_inputs(copy.deepcopy(inputs))
        return isinstance(out, dict)
    except Exception:  # noqa: BLE001
        return False


def _make_case(goal: Any, inputs: dict[str, Any], *, case_id: str, suite: str, category: str, seed: int, mutation: str) -> Any:
    # Build a lightweight TestCase carrying only inputs; ReferenceGoal.validate_case
    # recomputes the independent oracle from inputs, never from stored expectations.
    from .goals.base import TestCase

    return TestCase(
        id=case_id,
        suite=suite,
        title=f"Robustness {category}: {mutation}",
        inputs=inputs,
        expected={},
        tags=(category, "robustness"),
        notes=f"mutation={mutation}; seed={seed}",
    )


def _extended_base_cases(goal: Any, seed: int, count: int) -> list[Any]:
    out = []
    for i in range(count):
        s = _seed_for(seed, "source", i)
        try:
            c = goal.build_case("heldout", i, s, case_id=f"{goal.id}-robust-src-{i+1:02d}")
            out.append(c)
        except Exception:  # noqa: BLE001
            continue
    return out


def generate_robustness_cases(
    goal_id: str,
    *,
    seed: int,
    per_category: int = 4,
) -> dict[str, Any]:
    """Deterministically generate robustness cases for a goal from a replay seed."""
    goal = resolve_goal(goal_id)
    extended = hasattr(goal, "spec") and callable(getattr(goal, "build_case", None))
    source_cases: list[Any] = []
    unavailable: list[dict[str, Any]] = []
    if extended:
        source_cases = _extended_base_cases(goal, seed, max(4, per_category * 2))
    else:
        unavailable.append(
            {
                "component": "perturbation_generation",
                "status": "unavailable",
                "reason": (
                    "This hand-authored goal does not expose a parameterised generator plus independent oracle that recomputes "
                    "expectations from mutated raw inputs. Semantic perturbation is reported unavailable instead of testing against stale expectations."
                ),
            }
        )
    categories: dict[str, list[Any]] = {c: [] for c in CATEGORIES}
    skipped: dict[str, list[dict[str, Any]]] = {c: [] for c in CATEGORIES}
    mutations: dict[str, Any] = {}
    rng_seed = seed
    for cat in CATEGORIES:
        if not extended:
            break
        if cat == "fresh_seed":
            for i in range(per_category):
                s = _seed_for(seed, cat, i)
                try:
                    case = goal.build_case("heldout", i, s, case_id=f"{goal.id}-robust-{cat}-{i+1:02d}")
                    case.suite = "robustness:fresh_seed"
                    case.tags = tuple(case.tags) + ("robustness", "fresh_seed")
                    case.notes = f"fresh generator seed={s}"
                    categories[cat].append(case)
                except Exception as exc:  # noqa: BLE001
                    skipped[cat].append({"index": i, "reason": f"generator_error: {type(exc).__name__}"})
            continue
        if not source_cases:
            skipped[cat].append({"reason": "no source case could be generated"})
            continue
        attempts = 0
        max_attempts = per_category * 8
        idx = 0
        while len(categories[cat]) < per_category and attempts < max_attempts:
            attempts += 1
            i = idx
            idx += 1
            src = source_cases[i % len(source_cases)]
            s = _seed_for(seed, cat, i)
            inputs = copy.deepcopy(src.inputs)
            mutation_desc = ""
            try:
                if cat in ("noise", "outlier", "boundary"):
                    nums = _numeric_paths(inputs)
                    if nums:
                        path, val = nums[i % len(nums)]
                        if cat == "noise":
                            factor = 0.95 + (s % 1000) / 1000.0 * 0.10  # [0.95, 1.05)
                            new_val = float(val) * factor
                            mutation_desc = f"scale_numeric:{'.'.join(map(str, path))}*={factor:.4f}"
                        elif cat == "outlier":
                            new_val = float(val) * 3.0 + (5.0 if val >= 0 else -5.0)
                            mutation_desc = f"outlier_numeric:{'.'.join(map(str, path))}->{new_val:.4f}"
                        else:
                            new_val = 0.0 if float(val) >= 0 else 1.0
                            mutation_desc = f"boundary_numeric:{'.'.join(map(str, path))}->{new_val:.4f}"
                        if isinstance(val, int) and not isinstance(val, bool):
                            new_val = int(round(new_val))
                        inputs = _set_path(inputs, path, new_val)
                    else:
                        strs = _string_paths(inputs)
                        if not strs:
                            skipped[cat].append({"index": i, "reason": "no mutable numeric or text leaf in scenario"})
                            continue
                        path, val = strs[i % len(strs)]
                        if cat == "noise":
                            mutated = val + (" " if not val.endswith(" ") else "")
                            mutation_desc = f"whitespace_noise:{'.'.join(map(str, path))}"
                        elif cat == "outlier":
                            mutated = val + "\n" + val
                            mutation_desc = f"duplicate_text:{'.'.join(map(str, path))}"
                        else:
                            mutated = val[: max(0, len(val) // 2)]
                            mutation_desc = f"truncate_text:{'.'.join(map(str, path))[:120]}"
                        inputs = _set_path(inputs, path, mutated)
                elif cat == "missing_data":
                    candidates = _dict_paths_for_delete(inputs)
                    if candidates:
                        mutated, used_path = _delete_deep_key(copy.deepcopy(inputs), candidates, index=i)
                        if mutated is None or used_path is None:
                            skipped[cat].append({"index": i, "reason": "no deletable non-identity key"})
                            continue
                        inputs = mutated
                        mutation_desc = f"delete_key:{'.'.join(map(str, used_path))}"
                    else:
                        strs = _string_paths(inputs)
                        if not strs:
                            skipped[cat].append({"index": i, "reason": "no object key or mutable string to remove"})
                            continue
                        path, _ = strs[i % len(strs)]
                        inputs = _set_path(inputs, path, "")
                        mutation_desc = f"empty_string:{'.'.join(map(str, path))}"
                elif cat == "distribution_shift":
                    # Combine fresh-seed scenario with a deterministic structural perturbation.
                    s2 = _seed_for(seed, cat, i)
                    fresh = goal.build_case("heldout", i + 7, s2, case_id=f"tmp-{i}")
                    inputs = copy.deepcopy(fresh.inputs)
                    nums = _numeric_paths(inputs)
                    if nums:
                        path, val = nums[i % len(nums)]
                        factor = 1.10 if i % 2 == 0 else 0.90
                        new_val = float(val) * factor
                        if isinstance(val, int) and not isinstance(val, bool):
                            new_val = int(round(new_val))
                        inputs = _set_path(inputs, path, new_val)
                        mutation_desc = f"fresh_seed+shift_numeric:{'.'.join(map(str, path))}*={factor}"
                    else:
                        strs = _string_paths(inputs)
                        if strs:
                            path, val = strs[i % len(strs)]
                            inputs = _set_path(inputs, path, val.replace(",", ";"))
                            mutation_desc = f"fresh_seed+delimiter_shift:{'.'.join(map(str, path))}"
                        else:
                            mutation_desc = "fresh_seed_only"
            except Exception as exc:  # noqa: BLE001
                skipped[cat].append({"index": i, "reason": f"mutation_error:{type(exc).__name__}"})
                continue
            if not _can_oracle(goal, inputs):
                skipped[cat].append({"index": i, "mutation": mutation_desc, "reason": "independent oracle cannot evaluate mutated inputs; not counted as a generated case"})
                continue
            case_id = f"{goal.id}-robust-{cat}-{len(categories[cat])+1:02d}"
            categories[cat].append(
                _make_case(goal, inputs, case_id=case_id, suite=f"robustness:{cat}", category=cat, seed=s, mutation=mutation_desc)
            )
            mutations.setdefault(cat, []).append({"case_id": case_id, "mutation": mutation_desc, "seed": s})
    counts = {c: len(categories[c]) for c in CATEGORIES}
    return {
        "goal_id": goal_id,
        "extended_goal": extended,
        "seed": seed,
        "per_category_requested": per_category,
        "categories": categories,
        "category_counts": counts,
        "mutations": mutations,
        "skipped": skipped,
        "unavailable": unavailable,
    }


def _classify_failure(raw: Mapping[str, Any], check: Any | None, validation_error: str | None) -> str:
    if validation_error:
        return "validator_oracle_error"
    if not raw.get("ok"):
        err_type = str(raw.get("error_type") or "ExecutionError")
        text = str(raw.get("error") or "").lower()
        if "timeout" in err_type.lower() or "timeout" in text:
            return "sandbox_timeout"
        if err_type == "PreconditionError":
            return "precondition_violation"
        if "sandbox" in err_type.lower():
            return "sandbox_error"
        return "execution_error"
    failed_names = [ck["name"] for ck in (check.checks if check else []) if not ck["passed"]]
    if any("optimal" in n or "objective" in n for n in failed_names):
        return "optimality_mismatch"
    if any("constraint" in n or "feasible" in n or "cap" in n or "terminal" in n or "reserve" in n for n in failed_names):
        return "constraint_violation"
    return "validation_mismatch"


def _execute_cases(goal: Any, plan: dict[str, Any], cases: Sequence[Any]) -> dict[str, Any]:
    if not cases:
        return {"evaluated": False, "records": [], "wall_ms": 0.0, "meta": {}}
    started = time.perf_counter()
    raw_results, meta, wall_ms = run_plan_cases(
        plan,
        [{"case_id": c.id, "inputs": c.inputs} for c in cases],
        job_id="robustness-" + _plan_digest(plan)[:12],
        timeout_s=max(60.0, 8.0 + 3.0 * len(cases)),
        cpu_seconds=max(20, min(100, 5 + 2 * len(cases))),
    )
    parent_wall = round((time.perf_counter() - started) * 1000.0, 3)
    by_id = {str(r.get("case_id")): r for r in raw_results if isinstance(r, dict)}
    records: list[dict[str, Any]] = []
    for idx, case in enumerate(cases):
        raw = by_id.get(case.id) or (raw_results[idx] if idx < len(raw_results) else None)
        if not isinstance(raw, dict):
            raw = {"ok": False, "error_type": "SandboxError", "error": "worker returned no result for case"}
        check = None
        validation_error = None
        if raw.get("ok"):
            try:
                check = goal.validate_case(case, raw.get("outputs") or {})
            except Exception as exc:  # noqa: BLE001
                validation_error = f"{type(exc).__name__}: {exc}"
        else:
            validation_error = None
        passed = bool(check.passed) if check is not None else False
        failure_category = None if passed else _classify_failure(raw, check, validation_error)
        rec = {
            "case_id": case.id,
            "suite": case.suite,
            "category": (case.suite.split(":", 1)[1] if ":" in case.suite else (getattr(case, "tags", ("unknown",))[0] if getattr(case, "tags", ()) else "unknown")),
            "title": case.title,
            "notes": case.notes,
            "input_digest": _digest(case.inputs),
            "execution_ok": bool(raw.get("ok")),
            "passed": passed,
            "failure_category": failure_category,
            "error_type": raw.get("error_type"),
            "error": (str(raw.get("error"))[:300] if raw.get("error") else None),
            "failed_checks": [ck["name"] for ck in (check.checks if check else []) if not ck["passed"]],
            "counterexamples": list(check.counterexamples[:2]) if check is not None else [],
            "output_digest": outputs_digest(raw["outputs"]) if raw.get("ok") and isinstance(raw.get("outputs"), dict) else None,
        }
        if validation_error:
            rec["validation_error"] = validation_error[:300]
        records.append(rec)
    return {
        "evaluated": True,
        "records": records,
        "wall_ms": float(wall_ms),
        "parent_wall_ms": parent_wall,
        "meta": {**meta, "wall_ms": meta.get("wall_ms") or wall_ms},
    }


def run_robustness(
    goal_id: str,
    plan: dict[str, Any],
    *,
    seed: int | None = None,
    per_category: int = 4,
    store: RunStore | None = None,
    persist: bool = True,
    run_id: str | None = None,
    actor: str = "api",
) -> dict[str, Any]:
    """Generate and execute fresh robustness probes for ``plan`` on ``goal_id``."""
    store = store or default_store()
    goal = resolve_goal(goal_id)
    if seed is None:
        seed = secrets.randbits(63)
    seed = int(seed)
    started = time.perf_counter()
    generated = generate_robustness_cases(goal_id, seed=seed, per_category=max(1, min(20, int(per_category))))
    all_cases = [c for cat in CATEGORIES for c in generated["categories"][cat]]
    exec1 = _execute_cases(goal, plan, all_cases)
    exec2 = _execute_cases(goal, plan, all_cases) if all_cases else {"records": [], "meta": {}, "wall_ms": 0.0}
    # Fresh-worker reproducibility on the goal's own declared test cases.
    declared_cases = goal.cases()
    declared1 = _execute_cases(goal, plan, declared_cases)
    declared2 = _execute_cases(goal, plan, declared_cases) if declared_cases else {"records": [], "meta": {}, "wall_ms": 0.0}
    # Per-category aggregation.
    records_by_case = {r["case_id"]: r for r in exec1["records"]}
    categories_out: dict[str, Any] = {}
    for cat in CATEGORIES:
        cases = generated["categories"][cat]
        recs = [records_by_case[c.id] for c in cases if c.id in records_by_case]
        total = len(recs)
        passed = sum(1 for r in recs if r["passed"])
        failures: dict[str, int] = {}
        for r in recs:
            if not r["passed"]:
                failures[str(r["failure_category"] or "unknown")] = failures.get(str(r["failure_category"] or "unknown"), 0) + 1
        categories_out[cat] = {
            "generated_cases": len(cases),
            "executed": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": round(passed / total, 4) if total else None,
            "wilson_95_ci": _wilson(passed, total) if total else None,
            "failure_categories": failures,
            "skipped_generation": generated["skipped"].get(cat, []),
            "mutations": generated["mutations"].get(cat, []),
            "available": total > 0,
            "cases": recs if total <= 30 else recs[:30],
        }
    total = sum(v["executed"] for v in categories_out.values())
    passed = sum(v["passed"] for v in categories_out.values())
    failures_total: dict[str, int] = {}
    for v in categories_out.values():
        for k, n in v["failure_categories"].items():
            failures_total[k] = failures_total.get(k, 0) + n
    # Reproducibility between two fresh workers over the same generated cases.
    rec1 = {r["case_id"]: r for r in exec1["records"]}
    rec2 = {r["case_id"]: r for r in exec2["records"]}
    mismatches = []
    compared = 0
    for c in all_cases:
        a = rec1.get(c.id)
        b = rec2.get(c.id)
        if a is None or b is None:
            mismatches.append(f"{c.id}: missing rerun result")
            continue
        compared += 1
        if a["execution_ok"] != b["execution_ok"] or a["output_digest"] != b["output_digest"] or a["passed"] != b["passed"]:
            mismatches.append(f"{c.id}: fresh-worker outputs/status differed")
    pid1 = (exec1.get("meta") or {}).get("pid")
    pid2 = (exec2.get("meta") or {}).get("pid")
    decl_rec1 = {r["case_id"]: r for r in declared1["records"]}
    decl_rec2 = {r["case_id"]: r for r in declared2["records"]}
    decl_mismatches = []
    decl_compared = 0
    for c in declared_cases:
        a = decl_rec1.get(c.id)
        b = decl_rec2.get(c.id)
        if a is None or b is None:
            decl_mismatches.append(f"{c.id}: missing declared rerun result")
            continue
        decl_compared += 1
        if a["execution_ok"] != b["execution_ok"] or a["output_digest"] != b["output_digest"] or a["passed"] != b["passed"]:
            decl_mismatches.append(f"{c.id}: fresh-worker outputs/status differed")
    decl_pid1 = (declared1.get("meta") or {}).get("pid")
    decl_pid2 = (declared2.get("meta") or {}).get("pid")
    declared_passed = sum(1 for r in declared1["records"] if r["passed"])
    declared_reproducible = (not decl_mismatches) and decl_compared == len(declared_cases) and (decl_pid1 != decl_pid2 or not declared_cases)
    perturbed_reproducible = (not mismatches) and compared == len(all_cases) and (pid1 != pid2 or not all_cases)
    reproducible = bool(perturbed_reproducible and declared_reproducible)
    mismatches = list(mismatches) + list(decl_mismatches)
    goal_extended = generated["extended_goal"]
    experiment_id = f"rob_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')}_{hashlib.sha256(f'{goal_id}:{seed}:{_plan_digest(plan)}'.encode()).hexdigest()[:8]}"
    result_digest = _digest(
        {
            "goal_id": goal_id,
            "plan_digest": _plan_digest(plan),
            "seed": seed,
            "per_category": per_category,
            "records": [
                {"case_id": r["case_id"], "passed": r["passed"], "output_digest": r["output_digest"], "failure_category": r["failure_category"]}
                for r in exec1["records"]
            ],
        }
    )
    result = {
        "schema": SCHEMA,
        "id": experiment_id,
        "created_at": _now_iso(),
        "mori_version": __version__,
        "goal_id": goal_id,
        "goal_title": goal.title,
        "run_id": run_id,
        "plan": copy.deepcopy(plan),
        "plan_digest": _plan_digest(plan),
        "plan_sequence": _plan_sequence(plan),
        "seed": seed,
        "replayable": True,
        "per_category": per_category,
        "distributions_tested": [c for c in CATEGORIES if categories_out[c]["generated_cases"] > 0],
        "categories": categories_out,
        "summary": {
            "cases_generated": sum(v["generated_cases"] for v in categories_out.values()),
            "cases_executed": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": round(passed / total, 4) if total else None,
            "wilson_95_ci": _wilson(passed, total) if total else None,
            "failure_categories": failures_total,
            "failure_count": total - passed,
        },
        "declared_replay": {
            "cases_total": len(declared_cases),
            "passed": declared_passed,
            "failed": len(declared_cases) - declared_passed,
            "pass_rate": round(declared_passed / len(declared_cases), 4) if declared_cases else None,
            "reproducible": declared_reproducible,
            "cases_compared": decl_compared,
            "mismatches": decl_mismatches,
            "original_worker_pid": decl_pid1,
            "rerun_worker_pid": decl_pid2,
            "cases": [
                {"case_id": r["case_id"], "passed": r["passed"], "output_digest": r["output_digest"], "failure_category": r["failure_category"]}
                for r in declared1["records"]
            ],
        },
        "reproducibility": {
            "fresh_worker_rerun": True,
            "cases_compared": compared,
            "mismatches": mismatches,
            "reproducible": reproducible,
            "perturbed_cases_reproducible": perturbed_reproducible,
            "declared_cases_reproducible": declared_reproducible,
            "original_worker_pid": pid1,
            "rerun_worker_pid": pid2,
            "declared_worker_pids": [decl_pid1, decl_pid2],
        },
        "cross_platform_reproducibility": {
            "available": False,
            "status": "unavailable",
            "reason": "Only one operating system/architecture was executed in this environment; cross-platform reproducibility requires repeating on another platform and is not inferred.",
        },
        "deterministic_replay": {
            "seed_recorded": seed,
            "how": "Re-run with the recorded seed, goal_id, plan and per_category through POST /api/robustness/experiments/{id}/replay.",
        },
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_count": __import__("os").cpu_count(),
            "worker": "fresh isolated subprocess; declarative plan execution only",
            "mori_version": __version__,
        },
        "sandbox": {
            "sandbox_ok": bool((exec1.get("meta") or {}).get("sandbox_ok")),
            "wall_ms": exec1.get("wall_ms"),
            "limits": (exec1.get("meta") or {}).get("limits"),
            "guards": (exec1.get("meta") or {}).get("guards"),
        },
        "unavailable": generated["unavailable"]
        + (
            []
            if reproducible
            else [{"component": "reproducibility", "status": "failed", "reason": "fresh-worker rerun mismatched"}]
        ),
        "limitations": [
            "Results are scoped to the tested mutation families, seeds and declared generator distributions; no out-of-distribution robustness is claimed.",
            "Core hand-authored goals expose no parameterised generator + independent oracle for semantic mutation; perturbation is reported unavailable for them.",
            "Cross-platform reproducibility is unavailable in a single-platform run.",
            "Passing robustness probes is empirical evidence, not a correctness proof.",
        ],
        "explicit_non_claims": [
            "No robustness guarantee beyond the recorded mutation families, seeds and parameters.",
            "Failed mutated cases do not by themselves invalidate certified declared-suite evidence; they identify distribution limits.",
        ],
        "result_digest": result_digest,
        "wall_ms": round((time.perf_counter() - started) * 1000.0, 2),
    }
    if persist:
        store.put_record(NAMESPACE, experiment_id, result)
    return sanitize_json(result)


def replay_experiment(experiment_id: str, *, store: RunStore | None = None, persist: bool = True) -> dict[str, Any]:
    """Deterministically replay a stored robustness experiment using its recorded seed/params."""
    store = store or default_store()
    original = store.get_record(NAMESPACE, experiment_id)
    if original is None:
        raise KeyError(f"robustness experiment {experiment_id!r} not found")
    # Prefer the plan recorded with the experiment; fall back to the stored run.
    plan = copy.deepcopy(original.get("plan")) if isinstance(original.get("plan"), dict) else None
    run_id = original.get("run_id")
    if plan is None and run_id:
        run = store.get_run(run_id)
        if run:
            from .generalisation import extract_verified_plan

            plan = extract_verified_plan(run)
            if plan is None:
                candidates = run.get("candidates") or []
                for c in candidates:
                    if isinstance(c, Mapping) and c.get("digest") == original.get("plan_digest") and isinstance(c.get("plan"), dict):
                        plan = c.get("plan")
                        break
    if not isinstance(plan, dict):
        return {
            "schema": "mori.robustness.replay.v1",
            "experiment_id": experiment_id,
            "available": False,
            "reproducible": False,
            "reasons": ["Original plan is not available in the stored run; replay requires the plan artifact."],
            "replayed_at": _now_iso(),
        }
    goal_id = str(original.get("goal_id"))
    generated = generate_robustness_cases(goal_id, seed=int(original["seed"]), per_category=int(original.get("per_category", 4)))
    from .goals import resolve_goal

    goal = resolve_goal(goal_id)
    all_cases = [c for cat in CATEGORIES for c in generated["categories"][cat]]
    exec_now = _execute_cases(goal, plan, all_cases)
    records_by_case = {r["case_id"]: r for r in exec_now["records"]}
    original_categories = original.get("categories") or {}
    mismatches: list[str] = []
    compared = 0
    for cat in CATEGORIES:
        orig_recs = {r["case_id"]: r for r in ((original_categories.get(cat) or {}).get("cases") or []) if isinstance(r, Mapping)}
        for c in generated["categories"][cat]:
            now_rec = records_by_case.get(c.id)
            orig_rec = orig_recs.get(c.id)
            if orig_rec is None or now_rec is None:
                mismatches.append(f"{c.id}: missing record on replay comparison")
                continue
            compared += 1
            if bool(orig_rec.get("passed")) != bool(now_rec.get("passed")) or orig_rec.get("output_digest") != now_rec.get("output_digest"):
                mismatches.append(f"{c.id}: outcome/output digest differed")
    # Declared-case replay comparison.
    declared_cases = goal.cases()
    declared_now = _execute_cases(goal, plan, declared_cases)
    original_declared = {c.get("case_id"): c for c in ((original.get("declared_replay") or {}).get("cases") or []) if isinstance(c, Mapping)}
    decl_mismatches: list[str] = []
    decl_compared = 0
    for r in declared_now["records"]:
        o = original_declared.get(r["case_id"])
        if o is None:
            decl_mismatches.append(f"{r['case_id']}: missing original declared record")
            continue
        decl_compared += 1
        if bool(o.get("passed")) != bool(r["passed"]) or o.get("output_digest") != r["output_digest"]:
            decl_mismatches.append(f"{r['case_id']}: declared outcome/output digest differed")
    result = {
        "schema": "mori.robustness.replay.v1",
        "experiment_id": experiment_id,
        "goal_id": goal_id,
        "plan_digest": _plan_digest(plan),
        "seed": int(original["seed"]),
        "replayed_at": _now_iso(),
        "available": True,
        "cases_compared": compared,
        "mismatches": mismatches,
        "declared_cases_compared": decl_compared,
        "declared_mismatches": decl_mismatches,
        "reproducible": not mismatches and not decl_mismatches and (compared > 0 or decl_compared > 0),
        "replay_worker": {
            "pid": (exec_now.get("meta") or {}).get("pid"),
            "sandbox_ok": bool((exec_now.get("meta") or {}).get("sandbox_ok")),
            "wall_ms": exec_now.get("wall_ms"),
        },
        "perturbed_result_digest": _digest(
            {
                "goal_id": goal_id,
                "plan_digest": _plan_digest(plan),
                "seed": int(original["seed"]),
                "per_category": int(original.get("per_category", 4)),
                "records": [
                    {"case_id": r["case_id"], "passed": r["passed"], "output_digest": r["output_digest"], "failure_category": r["failure_category"]}
                    for r in exec_now["records"]
                ],
            }
        ),
        "declared_result_digest": _digest(
            [
                {"case_id": r["case_id"], "passed": r["passed"], "output_digest": r["output_digest"], "failure_category": r["failure_category"]}
                for r in declared_now["records"]
            ]
        ),
        "note": "Replay reuses the recorded seed and generated mutation plan plus declared cases in fresh isolated workers.",
    }
    if persist:
        store.put_record("robustness_replays", f"replay_{experiment_id}_{secrets.token_hex(4)}", result)
    return sanitize_json(result)


def list_experiments(store: RunStore | None = None, limit: int = 50) -> list[dict[str, Any]]:
    store = store or default_store()
    out = []
    for rec in store.list_records(NAMESPACE, limit=limit):
        out.append(
            {
                "id": rec.get("id"),
                "created_at": rec.get("created_at"),
                "goal_id": rec.get("goal_id"),
                "run_id": rec.get("run_id"),
                "seed": rec.get("seed"),
                "plan_digest": rec.get("plan_digest"),
                "summary": rec.get("summary"),
                "reproducible": (rec.get("reproducibility") or {}).get("reproducible"),
                "distributions_tested": rec.get("distributions_tested"),
                "result_digest": rec.get("result_digest"),
            }
        )
    return out


__all__ = [
    "CATEGORIES",
    "NAMESPACE",
    "SCHEMA",
    "generate_robustness_cases",
    "list_experiments",
    "replay_experiment",
    "run_robustness",
]
