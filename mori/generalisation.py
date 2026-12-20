"""Generalisation, split, perturbation and transfer evaluation for verified plans.

Every number produced here comes from real isolated-worker execution followed
by the target goal's independent validator/oracle. Nothing is estimated or
filled in:

* declared split evaluation reports only the suites that actually exist for the
  goal and were actually executed;
* perturbation evaluation generates fresh deterministic scenarios through the
  goal's own seeded generator (extended goals only) and validates them with the
  independent oracle — core goals without a parameterised generator report
  perturbation as unavailable;
* transfer evaluation tries the plan's typed contract against every other
  declared goal, then executes it only on goals whose ports bind.

Hidden-split records never include inputs, expected values, raw outputs or
validator counterexample text; only pass/fail and failed check names cross the
reporting boundary.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import time
from typing import Any, Iterable, Sequence

from .benchmark.methodology import (
    SPLIT_ORDER,
    UNAVAILABLE_MEASUREMENTS,
    domain_for_goal,
    suite_provenance,
)
from .core import REGISTRY, Registry, Type, unify
from .executor import run_plan_cases
from .goals import resolve_goal, resolve_goal_order
from .goals.base import CaseCheck, TestCase, ordered_suite_names

SCHEMA_SPLIT = "mori.generalisation.split_eval.v1"
SCHEMA_PERTURBATION = "mori.generalisation.perturbation.v1"
SCHEMA_TRANSFER = "mori.generalisation.transfer.v1"
SCHEMA = "mori.generalisation.v1"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _plan_digest(plan: dict[str, Any]) -> str:
    canonical = __import__("json").dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _plan_sequence(plan: dict[str, Any]) -> list[str]:
    return [str(n.get("op_key", "")) for n in plan.get("nodes") or [] if isinstance(n, dict)]


def _plan_latent_ops(plan: dict[str, Any]) -> list[str]:
    return [
        str(n.get("op_key"))
        for n in plan.get("nodes") or []
        if isinstance(n, dict) and "#" in str(n.get("op_key", ""))
    ]


def _safe_sandbox(meta: dict[str, Any], wall_ms: float) -> dict[str, Any]:
    """Expose execution metadata without stderr tails or raw payloads."""
    limits = meta.get("limits") if isinstance(meta.get("limits"), dict) else {}
    out: dict[str, Any] = {
        "sandbox_ok": bool(meta.get("sandbox_ok")),
        "wall_ms": round(float(meta.get("wall_ms") or wall_ms or 0.0), 3),
        "limits": copy.deepcopy(limits),
        "guards": list(meta.get("guards") or []),
        "worker_python": meta.get("python"),
        "worker_pid": meta.get("pid"),
        "peak_rss_bytes": meta.get("peak_rss_bytes"),
    }
    for key in ("error", "returncode", "stdout_bytes"):
        if meta.get(key) is not None:
            out[key] = meta[key]
    return out


# ---------------------------------------------------------------------------
# Plan binding check (mirrors the planner's typed contract rules)
# ---------------------------------------------------------------------------


def plan_binding(
    plan: dict[str, Any],
    goal: Any,
    registry: Registry = REGISTRY,
) -> dict[str, Any]:
    """Check whether ``plan`` binds ``goal``'s typed ports under declared contracts.

    This is a static contract check only: it never executes anything. A
    successful binding does not claim correctness; correctness still requires
    sandbox execution plus the goal's independent validator.
    """
    if not isinstance(plan, dict) or not isinstance(plan.get("nodes"), list):
        return {"ok": False, "error": "plan must be an object with a nodes list", "nodes": [], "goal_outputs": {}}

    op_by_key = {op.key: op for op in registry.operators(include_latent=True)}
    artifacts: dict[str, tuple[Type, frozenset[str]]] = {}
    for gp in goal.inputs:
        artifacts[f"input:{gp.key}"] = (gp.type, frozenset(gp.qualities))

    nodes_out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, node in enumerate(plan.get("nodes") or []):
        if not isinstance(node, dict):
            return {"ok": False, "error": f"node #{idx} is not an object", "nodes": nodes_out, "goal_outputs": {}}
        node_id = str(node.get("id") or f"n{idx}")
        if node_id in seen_ids:
            return {"ok": False, "error": f"duplicate node id {node_id}", "nodes": nodes_out, "goal_outputs": {}}
        seen_ids.add(node_id)
        op_key = str(node.get("op_key") or "")
        op = op_by_key.get(op_key)
        if op is None:
            # Manual plans may omit op_key and specify component_id + mode.
            cid = str(node.get("component_id") or "")
            mode = str(node.get("mode") or "surface")
            derived = cid if mode == "surface" else f"{cid}#{mode}"
            op = op_by_key.get(derived)
            if op is None:
                return {
                    "ok": False,
                    "error": f"node {node_id}: unknown operator {op_key or derived}",
                    "nodes": nodes_out,
                    "goal_outputs": {},
                }
            op_key = op.key
        if node.get("component_id") not in (None, op.component_id):
            return {
                "ok": False,
                "error": f"node {node_id}: component_id {node.get('component_id')!r} does not match operator {op_key}",
                "nodes": nodes_out,
                "goal_outputs": {},
            }
        if node.get("mode") not in (None, op.mode):
            return {
                "ok": False,
                "error": f"node {node_id}: mode {node.get('mode')!r} does not match operator {op_key}",
                "nodes": nodes_out,
                "goal_outputs": {},
            }
        node_inputs = node.get("inputs") if isinstance(node.get("inputs"), dict) else {}
        env: dict[str, Type] = {}
        bound_inputs: dict[str, str] = {}
        for port in op.inputs:
            src = node_inputs.get(port.name)
            if src is None:
                return {
                    "ok": False,
                    "error": f"node {node_id}: missing input binding for port {port.name!r}",
                    "nodes": nodes_out,
                    "goal_outputs": {},
                }
            art = artifacts.get(str(src))
            if art is None:
                return {
                    "ok": False,
                    "error": f"node {node_id}: input {port.name!r} references unknown artifact {src!r}",
                    "nodes": nodes_out,
                    "goal_outputs": {},
                }
            art_type, art_qualities = art
            if not set(port.requires).issubset(art_qualities):
                return {
                    "ok": False,
                    "error": (
                        f"node {node_id}: input {port.name!r} requires {sorted(set(port.requires) - art_qualities)} "
                        f"which {src} does not provide"
                    ),
                    "nodes": nodes_out,
                    "goal_outputs": {},
                }
            new_env = unify(port.type, art_type, env)
            if new_env is None:
                return {
                    "ok": False,
                    "error": f"node {node_id}: input {port.name!r} type {port.type} does not unify with {art_type}",
                    "nodes": nodes_out,
                    "goal_outputs": {},
                }
            env = new_env
            bound_inputs[port.name] = str(src)
        produced: list[dict[str, str]] = []
        for outp in op.outputs:
            concrete = outp.type.substitute(env)
            if concrete.variables():
                return {
                    "ok": False,
                    "error": f"node {node_id}: output {outp.name!r} has unbound type variable(s) {sorted(concrete.variables())}",
                    "nodes": nodes_out,
                    "goal_outputs": {},
                }
            ref = f"{node_id}:{outp.name}"
            artifacts[ref] = (concrete, frozenset(outp.provides))
            produced.append({"port": outp.name, "ref": ref, "type": str(concrete), "provides": list(outp.provides)})
        nodes_out.append(
            {
                "id": node_id,
                "op_key": op_key,
                "inputs": bound_inputs,
                "outputs": produced,
                "is_latent": bool(op.is_latent),
            }
        )

    plan_outputs = plan.get("outputs") if isinstance(plan.get("outputs"), dict) else {}
    required_keys = [gp.key for gp in goal.outputs]
    missing_declared = [k for k in required_keys if k not in plan_outputs]
    unexpected_declared = sorted(k for k in plan_outputs if k not in required_keys)
    if missing_declared or unexpected_declared:
        return {
            "ok": False,
            "error": (
                f"plan outputs ({sorted(plan_outputs)}) do not match goal outputs ({required_keys}); "
                f"missing={missing_declared}, unexpected={unexpected_declared}"
            ),
            "nodes": nodes_out,
            "goal_outputs": {},
        }
    goal_outputs: dict[str, dict[str, Any]] = {}
    for gp in goal.outputs:
        ref = str(plan_outputs.get(gp.key))
        art = artifacts.get(ref)
        if art is None:
            return {
                "ok": False,
                "error": f"goal output {gp.key!r} references unknown artifact {ref!r}",
                "nodes": nodes_out,
                "goal_outputs": {},
            }
        art_type, art_qualities = art
        if art_type != gp.type:
            return {
                "ok": False,
                "error": f"goal output {gp.key!r} expects type {gp.type}, plan produces {art_type}",
                "nodes": nodes_out,
                "goal_outputs": {},
            }
        missing_q = sorted(set(gp.qualities) - set(art_qualities))
        if missing_q:
            return {
                "ok": False,
                "error": f"goal output {gp.key!r} requires qualities {missing_q} which {ref} does not provide",
                "nodes": nodes_out,
                "goal_outputs": {},
            }
        goal_outputs[gp.key] = {"ref": ref, "type": str(art_type), "qualities": sorted(art_qualities)}
    return {"ok": True, "error": None, "nodes": nodes_out, "goal_outputs": goal_outputs}


# ---------------------------------------------------------------------------
# Execution + independent validation helper
# ---------------------------------------------------------------------------


def _failed_check(case: TestCase, error_type: str, error: str) -> CaseCheck:
    return CaseCheck(
        case_id=case.id,
        suite=case.suite,
        passed=False,
        checks=[{"name": "execution_ok", "passed": False, "detail": f"{error_type}: {error}"}],
        metrics={},
        counterexamples=[f"Sandbox execution failed ({error_type}): {error}"],
    )


def _run_cases(goal: Any, plan: dict[str, Any], cases: Sequence[TestCase], *, timeout_s: float | None = None) -> dict[str, Any]:
    if not cases:
        return {
            "evaluated": False,
            "records": [],
            "meta": {"sandbox_ok": False, "wall_ms": 0.0},
            "wall_ms": 0.0,
        }
    digest = _plan_digest(plan)
    kwargs: dict[str, Any] = {"job_id": digest[:24], "cpu_seconds": max(20, min(100, 5 + 2 * len(cases)))}
    if timeout_s is not None:
        kwargs["timeout_s"] = timeout_s
    else:
        kwargs["timeout_s"] = max(45.0, 12.0 + 4.0 * len(cases))
    started = time.perf_counter()
    raw_results, meta, wall_ms = run_plan_cases(
        plan,
        [{"case_id": c.id, "inputs": c.inputs} for c in cases],
        **kwargs,
    )
    parent_wall = round((time.perf_counter() - started) * 1000.0, 3)
    by_id = {str(r.get("case_id")): r for r in raw_results if isinstance(r, dict) and r.get("case_id") is not None}

    records: list[dict[str, Any]] = []
    for index, case in enumerate(cases):
        raw = by_id.get(case.id)
        if raw is None:
            raw = raw_results[index] if index < len(raw_results) else None
        if not isinstance(raw, dict):
            raw = {"ok": False, "error_type": "SandboxError", "error": "worker returned no result for case"}
        if raw.get("ok"):
            try:
                chk = goal.validate_case(case, raw.get("outputs") or {})
            except Exception as exc:  # noqa: BLE001 - validator crashes are failed tests
                chk = CaseCheck(
                    case_id=case.id,
                    suite=case.suite,
                    passed=False,
                    checks=[{"name": "validator_completed", "passed": False, "detail": f"validator raised {type(exc).__name__}: {exc}"}],
                    metrics={},
                    counterexamples=[f"Independent validator raised {type(exc).__name__}: {exc}"],
                )
        else:
            chk = _failed_check(
                case,
                str(raw.get("error_type") or "ExecutionError"),
                str(raw.get("error") or "plan execution failed"),
            )
        records.append({"case": case, "raw": raw, "check": chk})
    return {
        "evaluated": True,
        "records": records,
        "meta": {**meta, "wall_ms": meta.get("wall_ms") or wall_ms, "parent_wall_ms": parent_wall},
        "wall_ms": float(wall_ms),
    }


def _public_record(case: TestCase, raw: dict[str, Any], chk: CaseCheck) -> dict[str, Any]:
    prov = suite_provenance(case.suite)
    exposed = bool(prov.get("exposed_context"))
    failed_checks = [ck["name"] for ck in chk.checks if not ck["passed"]]
    rec: dict[str, Any] = {
        "case_id": case.id,
        "suite": case.suite,
        "split": prov.get("split", case.suite),
        "exposed_context": exposed,
        "execution_ok": bool(raw.get("ok")),
        "passed": bool(chk.passed),
        "failed_checks": failed_checks,
    }
    if exposed:
        rec["title"] = case.title
        rec["counterexamples"] = list(chk.counterexamples[:3])
        if not raw.get("ok"):
            rec["error_type"] = raw.get("error_type")
            rec["error"] = str(raw.get("error") or "")[:300]
    else:
        rec["counterexamples_count"] = len(chk.counterexamples)
        if not raw.get("ok"):
            rec["error_type"] = raw.get("error_type")
    return rec


def _summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    passed = sum(1 for r in records if r["passed"])
    exposed = [r for r in records if r["exposed_context"]]
    hidden = [r for r in records if not r["exposed_context"]]
    exposed_passed = sum(1 for r in exposed if r["passed"])
    hidden_passed = sum(1 for r in hidden if r["passed"])
    return {
        "cases_total": total,
        "cases_executed": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "fully_passed": total > 0 and passed == total,
        "exposed_context_cases": len(exposed),
        "exposed_context_passed": exposed_passed,
        "hidden_cases": len(hidden),
        "hidden_passed": hidden_passed,
        "hidden_failed": len(hidden) - hidden_passed,
        "exposed_pass_rate": round(exposed_passed / len(exposed), 4) if exposed else None,
        "hidden_pass_rate": round(hidden_passed / len(hidden), 4) if hidden else None,
        "visible_only_success": bool(
            exposed and exposed_passed == len(exposed) and hidden and hidden_passed < len(hidden)
        ),
    }


# ---------------------------------------------------------------------------
# Declared split evaluation
# ---------------------------------------------------------------------------


def evaluate_plan_splits(
    goal_id: str,
    plan: dict[str, Any],
    *,
    registry: Registry = REGISTRY,
    suites: Iterable[str] | None = None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Execute and independently validate ``plan`` across a goal's declared cases."""
    goal = resolve_goal(goal_id)
    all_cases = goal.cases()
    requested = [str(s) for s in suites] if suites is not None else None
    absent: list[str] = []
    if requested is None:
        selected = list(all_cases)
    else:
        selected = [
            c
            for c in all_cases
            if c.suite in requested or suite_provenance(c.suite).get("split") in requested
        ]
        present = {c.suite for c in selected} | {str(suite_provenance(c.suite).get("split")) for c in selected}
        absent = [s for s in requested if s not in present]

    run = _run_cases(goal, plan, selected, timeout_s=timeout_s)
    records = [_public_record(item["case"], item["raw"], item["check"]) for item in run["records"]]
    summary = _summarize_records(records)
    summary["suites_evaluated"] = ordered_suite_names(selected)
    summary["splits_evaluated"] = [s for s in SPLIT_ORDER if any(r["split"] == s for r in records)]

    suite_map: dict[str, dict[str, Any]] = {}
    for suite in ordered_suite_names(selected):
        prov = suite_provenance(suite)
        s_recs = [r for r in records if r["suite"] == suite]
        s_total = len(s_recs)
        s_passed = sum(1 for r in s_recs if r["passed"])
        suite_map[suite] = {
            "split": prov.get("split", suite),
            "exposed_context": bool(prov.get("exposed_context")),
            "origin": prov.get("origin"),
            "cases_total": s_total,
            "passed": s_passed,
            "failed": s_total - s_passed,
            "pass_rate": round(s_passed / s_total, 4) if s_total else 0.0,
            "fully_passed": s_total > 0 and s_passed == s_total,
            "failure_case_ids": [r["case_id"] for r in s_recs if not r["passed"]],
        }
    split_map: dict[str, dict[str, Any]] = {}
    for split in SPLIT_ORDER:
        s_recs = [r for r in records if r["split"] == split]
        if not s_recs:
            continue
        s_total = len(s_recs)
        s_passed = sum(1 for r in s_recs if r["passed"])
        split_map[split] = {
            "cases_total": s_total,
            "passed": s_passed,
            "failed": s_total - s_passed,
            "pass_rate": round(s_passed / s_total, 4) if s_total else 0.0,
            "fully_passed": s_total > 0 and s_passed == s_total,
            "suites": [s for s in suite_map if suite_map[s]["split"] == split],
        }

    unavailable: list[dict[str, Any]] = []
    if absent:
        unavailable.append(
            {
                "component": "requested_suites",
                "status": "unavailable",
                "reason": f"no declared cases exist for requested suite/split(s): {absent}",
                "requested": absent,
            }
        )
    if not selected:
        unavailable.append(
            {
                "component": "declared_splits",
                "status": "unavailable",
                "reason": "the goal has no cases matching the requested suites",
            }
        )
    sandbox = _safe_sandbox(run["meta"], run["wall_ms"])
    return {
        "schema": SCHEMA_SPLIT,
        "evaluated_at": _now_iso(),
        "goal_id": goal.id,
        "goal_title": goal.title,
        "domain": domain_for_goal(goal),
        "plan_digest": _plan_digest(plan),
        "plan_sequence": _plan_sequence(plan),
        "plan_node_count": len(plan.get("nodes") or []),
        "plan_latent_ops": _plan_latent_ops(plan),
        "evaluated": bool(run["evaluated"]),
        "requested_suites": requested,
        "requested_absent_suites": absent,
        "suites": suite_map,
        "splits": split_map,
        "cases": records,
        "summary": summary,
        "sandbox": sandbox,
        "provenance": {
            "suite_provenance": {s: suite_provenance(s) for s in ordered_suite_names(selected)},
            "split_schema": list(SPLIT_ORDER),
            "hidden_record_policy": "hidden cases report pass/fail and failed check names only; no inputs, expected values, outputs or counterexample text",
        },
        "unavailable": unavailable,
        "limitations": [
            "split membership is fixed by each goal's deterministic generator; these are not independent samples from an external distribution",
            "a plan passing every declared split is verified on that goal contract and declared library, not on arbitrary real-world inputs",
        ],
    }


# ---------------------------------------------------------------------------
# Perturbation evaluation (fresh deterministic scenarios)
# ---------------------------------------------------------------------------


def _perturbation_seed(goal_id: str, salt: int, variant: int) -> int:
    raw = f"mori2-generalisation:{goal_id}:perturbation:{salt}:{variant}:v1".encode("utf-8")
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def evaluate_perturbation(
    goal_id: str,
    plan: dict[str, Any],
    *,
    registry: Registry = REGISTRY,
    salts: Sequence[int] = (1, 2),
    per_salt: int = 2,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Validate the plan on fresh scenarios from the goal's parameterised generator.

    Only extended goals built on :class:`~mori.goals.extended_base.ReferenceGoal`
    expose a generator + independent oracle; for core goals this is reported as
    genuinely unavailable rather than skipped silently or approximated.
    """
    goal = resolve_goal(goal_id)
    spec = getattr(goal, "spec", None)
    build_case = getattr(goal, "build_case", None)
    if spec is None or not callable(build_case):
        reason = (
            "This goal uses fixed hand-authored scenarios validated against stored expectations; "
            "it does not expose a parameterised generator + oracle for fresh perturbation probes. "
            "No perturbation coverage is claimed."
        )
        return {
            "schema": SCHEMA_PERTURBATION,
            "evaluated_at": _now_iso(),
            "goal_id": goal.id,
            "plan_digest": _plan_digest(plan),
            "available": False,
            "evaluated": False,
            "method": None,
            "cases_total": 0,
            "passed": 0,
            "failed": 0,
            "pass_rate": None,
            "fully_passed": False,
            "cases": [],
            "sandbox": None,
            "unavailable": [
                {
                    "component": "perturbation",
                    "status": "unavailable",
                    "reason": reason,
                }
            ],
            "limitations": ["unavailable is reported explicitly; no synthetic approximations are generated"],
        }

    cases: list[TestCase] = []
    seeds: list[dict[str, Any]] = []
    for salt in salts:
        for variant in range(per_salt):
            seed = _perturbation_seed(goal.id, int(salt), variant)
            case_id = f"{goal.id}-perturbed-{int(salt)}-{variant + 1:02d}"
            # Generate in the held-out branch of the generator so probe scenarios
            # exercise realistic unseen structure, then label provenance as perturbed.
            case = build_case("heldout", variant, seed, case_id=case_id)
            case.suite = "perturbed"
            case.title = f"Fresh perturbation probe ({variant + 1})"
            case.tags = tuple(t for t in case.tags if t != "heldout") + ("perturbed",)
            cases.append(case)
            seeds.append({"salt": int(salt), "variant": variant, "seed": seed, "case_id": case_id})

    run = _run_cases(goal, plan, cases, timeout_s=timeout_s)
    records: list[dict[str, Any]] = []
    for item in run["records"]:
        case, raw, chk = item["case"], item["raw"], item["check"]
        rec = {
            "case_id": case.id,
            "suite": "perturbed",
            "supplied_in_declared_suites": False,
            "execution_ok": bool(raw.get("ok")),
            "passed": bool(chk.passed),
            "failed_checks": [ck["name"] for ck in chk.checks if not ck["passed"]],
            "counterexamples": list(chk.counterexamples[:3]),
        }
        if not raw.get("ok"):
            rec["error_type"] = raw.get("error_type")
        records.append(rec)
    total = len(records)
    passed = sum(1 for r in records if r["passed"])
    return {
        "schema": SCHEMA_PERTURBATION,
        "evaluated_at": _now_iso(),
        "goal_id": goal.id,
        "plan_digest": _plan_digest(plan),
        "available": True,
        "evaluated": bool(run["evaluated"]),
        "method": "fresh_seed_generator_perturbation",
        "generator_suite": "heldout",
        "salts": [int(s) for s in salts],
        "per_salt": per_salt,
        "seeds": seeds,
        "included_in_declared_splits": False,
        "cases_total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "fully_passed": total > 0 and passed == total,
        "cases": records,
        "sandbox": _safe_sandbox(run["meta"], run["wall_ms"]),
        "unavailable": [],
        "limitations": [
            "probes come from the same declared generator family as the benchmark cases with fresh seeds; passing them does not establish out-of-distribution robustness",
            "perturbed probes are not part of the declared split counts and are never pooled into benchmark totals",
        ],
    }


# ---------------------------------------------------------------------------
# Transfer evaluation across typed goal contracts
# ---------------------------------------------------------------------------


def evaluate_transfer(
    goal_id: str,
    plan: dict[str, Any],
    *,
    registry: Registry = REGISTRY,
    candidate_goals: Sequence[str] | None = None,
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Try the same plan on every other declared goal whose ports bind it."""
    source_goal = resolve_goal(goal_id)
    candidate_ids = (
        [str(g) for g in candidate_goals if str(g) != source_goal.id]
        if candidate_goals is not None
        else [g for g in resolve_goal_order() if g != source_goal.id]
    )
    targets: list[dict[str, Any]] = []
    incompatible_sample: list[dict[str, Any]] = []
    compatible_ids: list[str] = []
    verified_ids: list[str] = []
    for target_id in candidate_ids:
        try:
            target_goal = resolve_goal(target_id)
        except KeyError:
            incompatible_sample.append({"goal_id": target_id, "reason": "unknown goal id"})
            continue
        binding = plan_binding(plan, target_goal, registry)
        if not binding["ok"]:
            if len(incompatible_sample) < 8:
                incompatible_sample.append({"goal_id": target_id, "reason": binding["error"]})
            continue
        compatible_ids.append(target_id)
        evaluation = evaluate_plan_splits(target_id, plan, registry=registry, timeout_s=timeout_s)
        transferred = bool(evaluation["summary"]["fully_passed"])
        if transferred:
            verified_ids.append(target_id)
        targets.append(
            {
                "goal_id": target_id,
                "goal_title": target_goal.title,
                "domain": domain_for_goal(target_goal),
                "binding": {
                    "ok": True,
                    "nodes": binding["nodes"],
                    "goal_outputs": binding["goal_outputs"],
                },
                "transferred": transferred,
                "summary": evaluation["summary"],
                "splits": evaluation["splits"],
                "suites": evaluation["suites"],
                "cases": evaluation["cases"],
                "sandbox": evaluation["sandbox"],
                "unavailable": evaluation["unavailable"],
            }
        )
    return {
        "schema": SCHEMA_TRANSFER,
        "evaluated_at": _now_iso(),
        "source_goal_id": source_goal.id,
        "plan_digest": _plan_digest(plan),
        "plan_sequence": _plan_sequence(plan),
        "candidates_considered": len(candidate_ids),
        "compatible_target_ids": compatible_ids,
        "verified_transfer_target_ids": verified_ids,
        "targets": targets,
        "incompatible_sample": incompatible_sample,
        "available": True,
        "unavailable": [],
        "limitations": [
            "transfer covers only declared goal contracts in this repository whose typed ports bind the plan; it is not evidence on external tasks",
            "a compatible binding is a static type match; transfer is only claimed when sandbox execution and the target's independent validator pass every case",
        ],
    }


# ---------------------------------------------------------------------------
# Combined evaluation and run-payload helpers
# ---------------------------------------------------------------------------


def evaluate_generalisation(
    goal_id: str,
    plan: dict[str, Any],
    *,
    registry: Registry = REGISTRY,
    include_perturbation: bool = True,
    include_transfer: bool = True,
    perturbation_salts: Sequence[int] = (1, 2),
    timeout_s: float | None = None,
) -> dict[str, Any]:
    """Run split, perturbation and transfer evaluation for one plan."""
    source_goal = resolve_goal(goal_id)
    declared = evaluate_plan_splits(goal_id, plan, registry=registry, timeout_s=timeout_s)
    perturbation = (
        evaluate_perturbation(
            goal_id,
            plan,
            registry=registry,
            salts=perturbation_salts,
            timeout_s=timeout_s,
        )
        if include_perturbation
        else {
            "schema": SCHEMA_PERTURBATION,
            "goal_id": source_goal.id,
            "plan_digest": _plan_digest(plan),
            "available": False,
            "evaluated": False,
            "reason": "perturbation evaluation disabled by request",
            "cases_total": 0,
            "unavailable": [
                {"component": "perturbation", "status": "unavailable", "reason": "disabled by request"}
            ],
        }
    )
    transfer = (
        evaluate_transfer(goal_id, plan, registry=registry, timeout_s=timeout_s)
        if include_transfer
        else {
            "schema": SCHEMA_TRANSFER,
            "source_goal_id": source_goal.id,
            "plan_digest": _plan_digest(plan),
            "available": False,
            "candidates_considered": 0,
            "compatible_target_ids": [],
            "verified_transfer_target_ids": [],
            "targets": [],
            "unavailable": [{"component": "transfer", "status": "unavailable", "reason": "disabled by request"}],
        }
    )
    unavailable: list[dict[str, Any]] = []
    for section_name, section in (("declared_splits", declared), ("perturbation", perturbation), ("transfer", transfer)):
        for entry in section.get("unavailable") or []:
            unavailable.append({"section": section_name, **entry})
    return {
        "schema": SCHEMA,
        "evaluated_at": _now_iso(),
        "goal_id": source_goal.id,
        "goal_title": source_goal.title,
        "domain": domain_for_goal(source_goal),
        "plan_digest": _plan_digest(plan),
        "plan_sequence": _plan_sequence(plan),
        "plan_node_count": len(plan.get("nodes") or []),
        "plan_latent_ops": _plan_latent_ops(plan),
        "evaluated": bool(declared.get("evaluated")),
        "declared_splits": declared,
        "perturbation": perturbation,
        "transfer": transfer,
        "unavailable": unavailable,
        "unavailable_measurements": copy.deepcopy(UNAVAILABLE_MEASUREMENTS),
        "limitations": [
            "all reported counts come from real worker execution and independent goal validators",
            "unavailable components (e.g. perturbation for fixed-scenario core goals) are reported as unavailable, never estimated",
            "generalisation here is over deterministic split provenance, fresh generator seeds and declared typed goal contracts only",
        ],
    }


def extract_verified_plan(run: dict[str, Any]) -> dict[str, Any] | None:
    """Return the full verified plan from a persisted run payload, if one exists."""
    if not isinstance(run, dict):
        return None
    verified_digest = run.get("verified_candidate")
    candidates = run.get("candidates") or []
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        plan = cand.get("plan")
        if isinstance(plan, dict) and isinstance(plan.get("nodes"), list):
            if verified_digest is None or cand.get("digest") == verified_digest:
                if verified_digest is not None or cand.get("verified"):
                    return copy.deepcopy(plan)
    # Fallback: certificate verified_plan only has a digest; search candidates.
    cert = run.get("certificate") or {}
    vp = cert.get("verified_plan") if isinstance(cert, dict) else None
    if isinstance(vp, dict) and vp.get("digest"):
        for cand in candidates:
            if isinstance(cand, dict) and cand.get("digest") == vp["digest"] and isinstance(cand.get("plan"), dict):
                return copy.deepcopy(cand["plan"])
    return None


__all__ = [
    "SCHEMA",
    "SCHEMA_PERTURBATION",
    "SCHEMA_SPLIT",
    "SCHEMA_TRANSFER",
    "evaluate_generalisation",
    "evaluate_perturbation",
    "evaluate_plan_splits",
    "evaluate_transfer",
    "extract_verified_plan",
    "plan_binding",
]
