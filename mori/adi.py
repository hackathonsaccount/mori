"""Architecture Discovery Intelligence (MORI 3.0, Phase 3).

ADI learns from *recorded evidence* — prior architectures, failures,
counterexamples, rejected operators, contract incompatibilities and exclusion
contexts — and produces advisory priors for future typed searches.

Hard separation of concerns:
* ADI suggestions are advisory and explicitly labelled ``suggestion_only``.
* Verification remains entirely in the deterministic planner / isolated
  executor / proof lab. ADI never marks a capability verified.
* Every adaptation is recorded with the reason and historical evidence.
* The unmodified planner remains available for ablation comparisons.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import math
import time
from typing import Any, Mapping, Sequence

from .benchmark.methodology import domain_for_goal
from .core import REGISTRY, Registry
from .goals import resolve_goal, resolve_goal_order
from .planner import discover
from .storage import RunStore, default_store

SCHEMA = "mori.adi.advice.v1"
SCHEMA_RECORD = "mori.adi.architecture.v1"
NAMESPACE = "adi_architectures"
SCHEMA_ABLATION = "mori.adi.ablation.v1"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _sig(seq: Sequence[str]) -> str:
    return "→".join(str(s) for s in seq)


def _wilson(n: int, k: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 1.0]
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _goal_profile(goal_id: str) -> dict[str, Any]:
    try:
        goal = resolve_goal(goal_id)
    except Exception:  # noqa: BLE001
        return {"goal_id": goal_id, "family": "unknown", "domain": "unknown", "keywords": []}
    return {
        "goal_id": goal_id,
        "family": getattr(goal, "family", "unknown"),
        "domain": domain_for_goal(goal),
        "keywords": list(getattr(goal, "keywords", ()))[:16],
    }


def _failure_category(failure: Mapping[str, Any] | None) -> str:
    if not isinstance(failure, Mapping):
        return "none"
    text = " ".join(
        [str(failure.get("error_type") or "")]
        + [str(x) for x in failure.get("failed_checks") or []]
        + [str(x) for x in failure.get("counterexamples") or []]
    ).lower()
    if "timeout" in text:
        return "sandbox_timeout"
    if "sandbox" in text or "worker" in text or "execution failed" in text:
        return "execution_failure"
    if "precondition" in text or "contract" in text:
        return "contract_violation"
    if "reproduc" in text:
        return "evidence_mismatch"
    if failure.get("failed_checks"):
        return "validation_mismatch"
    return "unknown"


def ingest_run(run: Mapping[str, Any], *, store: RunStore | None = None, persist: bool = True) -> dict[str, Any]:
    """Extract an architecture/failure memory record from a real discovery run."""
    store = store or default_store()
    run_id = str(run.get("id") or "unknown-run")
    goal_id = str(run.get("goal_id") or "")
    profile = _goal_profile(goal_id)
    cert = run.get("certificate") or {}
    candidates_out: list[dict[str, Any]] = []
    success_ops: dict[str, int] = {}
    failure_ops: dict[str, int] = {}
    failure_categories: dict[str, int] = {}
    for cand in run.get("candidates") or []:
        if not isinstance(cand, Mapping):
            continue
        seq = [str(x) for x in cand.get("sequence") or []]
        verified = bool(cand.get("verified"))
        failure = cand.get("first_failure") if isinstance(cand.get("first_failure"), Mapping) else None
        category = "verified" if verified else _failure_category(failure)
        if not verified:
            failure_categories[category] = failure_categories.get(category, 0) + 1
        for op in seq:
            if verified:
                success_ops[op] = success_ops.get(op, 0) + 1
            else:
                failure_ops[op] = failure_ops.get(op, 0) + 1
        candidates_out.append(
            {
                "digest": cand.get("digest"),
                "sequence": seq,
                "signature": _sig(seq),
                "verified": verified,
                "passed": cand.get("passed"),
                "total": cand.get("total"),
                "failure_category": category,
                "failed_checks": list((failure or {}).get("failed_checks") or []),
                "counterexamples": list((failure or {}).get("counterexamples") or [])[:2],
            }
        )
    verified_plan = cert.get("verified_plan") if isinstance(cert.get("verified_plan"), Mapping) else None
    verified_sequence = [str(x) for x in (verified_plan or {}).get("sequence") or []]
    excluded = list(run.get("excluded_components") or run.get("exclude_components") or [])
    include_latent = bool(run.get("include_latent", True))
    counterfactual = run.get("counterfactual") if isinstance(run.get("counterfactual"), Mapping) else {}
    if not excluded and isinstance(counterfactual, Mapping):
        excluded = list(counterfactual.get("excluded_components") or [])
        include_latent = bool(counterfactual.get("include_latent", include_latent))
    rejection_reasons = []
    if run.get("classification") == "no_viable_capability":
        rejection_reasons.append("no candidate survived independent validation")
    if cert.get("reason"):
        rejection_reasons.append(str(cert.get("reason"))[:300])
    record = {
        "schema": SCHEMA_RECORD,
        "run_id": run_id,
        "goal_id": goal_id,
        "goal_family": profile["family"],
        "domain": profile["domain"],
        "keywords": profile["keywords"],
        "classification": run.get("classification"),
        "excluded_components": excluded,
        "include_latent": include_latent,
        "verified_sequence": verified_sequence,
        "verified_signature": _sig(verified_sequence) if verified_sequence else None,
        "candidates": candidates_out,
        "architectures_found": len(candidates_out),
        "verified_count": sum(1 for c in candidates_out if c["verified"]),
        "rejected_count": sum(1 for c in candidates_out if not c["verified"]),
        "operator_success_counts": success_ops,
        "operator_failure_counts": failure_ops,
        "failure_categories": failure_categories,
        "rejection_reasons": rejection_reasons,
        "ingested_at": _now_iso(),
        "source": "real_recorded_run",
    }
    if persist:
        store.put_record(NAMESPACE, run_id, record)
    return record


def _records(store: RunStore | None = None, limit: int = 500) -> list[dict[str, Any]]:
    store = store or default_store()
    return [r for r in store.list_records(NAMESPACE, limit=limit) if isinstance(r, Mapping)]


def build_advice(
    goal_id: str,
    *,
    request: str | None = None,
    excluded_components: Sequence[str] = (),
    include_latent: bool = True,
    store: RunStore | None = None,
    history_limit: int = 200,
) -> dict[str, Any]:
    """Compute advisory priors for a goal from stored architecture memory."""
    store = store or default_store()
    goal = resolve_goal(goal_id)
    profile = _goal_profile(goal_id)
    rows = _records(store, history_limit)
    request_tokens = set((request or "").lower().split())
    similar: list[dict[str, Any]] = []
    op_success: dict[str, float] = {}
    op_failure: dict[str, float] = {}
    failure_messages: dict[str, int] = {}
    rejected_sequences_same_goal: list[dict[str, Any]] = []
    verified_sequences_similar: list[dict[str, Any]] = []
    incompatibilities: list[dict[str, Any]] = []
    excluded_set = set(excluded_components)
    for rec in rows:
        rec_goal = str(rec.get("goal_id") or "")
        same_goal = rec_goal == goal_id
        same_family = rec.get("goal_family") == profile["family"]
        same_domain = rec.get("domain") == profile["domain"]
        kw = set(rec.get("keywords") or [])
        overlap = len(kw & request_tokens) / max(1, len(kw | request_tokens)) if request_tokens else 0.0
        sim = 1.0 if same_goal else (0.55 if same_family else (0.35 if same_domain else 0.0)) + 0.25 * overlap
        if sim <= 0.05:
            continue
        similar.append(
            {
                "run_id": rec.get("run_id"),
                "goal_id": rec_goal,
                "classification": rec.get("classification"),
                "similarity": round(min(1.0, sim), 3),
                "verified_signature": rec.get("verified_signature"),
                "verified_sequence": rec.get("verified_sequence") or [],
                "same_goal": same_goal,
                "same_configuration": same_goal
                and sorted(rec.get("excluded_components") or []) == sorted(excluded_components)
                and bool(rec.get("include_latent", True)) == bool(include_latent),
            }
        )
        w = min(1.0, sim)
        for op, count in (rec.get("operator_success_counts") or {}).items():
            op_success[op] = op_success.get(op, 0.0) + w * float(count)
        for op, count in (rec.get("operator_failure_counts") or {}).items():
            op_failure[op] = op_failure.get(op, 0.0) + w * float(count)
        for cand in rec.get("candidates") or []:
            if not isinstance(cand, Mapping):
                continue
            if not cand.get("verified"):
                for msg in cand.get("counterexamples") or []:
                    key = str(msg)[:220]
                    failure_messages[key] = failure_messages.get(key, 0) + 1
                if same_goal and sorted(rec.get("excluded_components") or []) == sorted(excluded_components):
                    rejected_sequences_same_goal.append(
                        {
                            "run_id": rec.get("run_id"),
                            "sequence": list(cand.get("sequence") or []),
                            "signature": cand.get("signature"),
                            "failure_category": cand.get("failure_category"),
                            "counterexamples": list(cand.get("counterexamples") or [])[:2],
                        }
                    )
        if rec.get("verified_sequence"):
            verified_sequences_similar.append(
                {
                    "run_id": rec.get("run_id"),
                    "goal_id": rec_goal,
                    "sequence": list(rec.get("verified_sequence") or []),
                    "signature": rec.get("verified_signature"),
                    "similarity": round(min(1.0, sim), 3),
                    "reused_architecture": False,
                    "reason": "Retrieved historical verified architecture for similar goal; must be re-validated before any claim.",
                }
            )
        rec_excluded = set(rec.get("excluded_components") or [])
        if rec_excluded & excluded_set:
            for comp in sorted(rec_excluded & excluded_set):
                incompatibilities.append(
                    {
                        "component_id": comp,
                        "note": f"Previously excluded in run {rec.get('run_id')} (goal {rec_goal}); current plan also excludes it.",
                        "run_id": rec.get("run_id"),
                    }
                )
    # operator priors bounded in [-1, 1]
    op_priors: dict[str, float] = {}
    for op in sorted(set(op_success) | set(op_failure)):
        s = op_success.get(op, 0.0)
        f = op_failure.get(op, 0.0)
        prior = max(-1.0, min(1.0, 0.5 * (s / (s + 1.0)) - 0.35 * (f / (f + 1.0))))
        if abs(prior) >= 0.05:
            op_priors[op] = round(prior, 4)
    # dedupe rejected sequences (historical failures on same goal/config)
    seen_sigs: set[str] = set()
    skip_sequences: list[list[str]] = []
    duplicate_candidates: list[dict[str, Any]] = []
    for item in rejected_sequences_same_goal:
        sig = str(item.get("signature") or _sig(item.get("sequence") or []))
        if sig in seen_sigs:
            continue
        seen_sigs.add(sig)
        skip_sequences.append(list(item.get("sequence") or []))
        duplicate_candidates.append(item)
    # dedupe verified sequences similar
    retrieved: list[dict[str, Any]] = []
    seen_v: set[tuple[str, str]] = set()
    for item in sorted(verified_sequences_similar, key=lambda r: (-float(r["similarity"]), str(r["run_id"]))):
        key = (str(item["goal_id"]), str(item["signature"]))
        if key in seen_v:
            continue
        seen_v.add(key)
        retrieved.append(item)
    top_failures = [
        {"counterexample": k, "occurrences": v}
        for k, v in sorted(failure_messages.items(), key=lambda kv: (-kv[1], kv[0]))[:8]
    ]
    reasons_log: list[str] = []
    if similar:
        reasons_log.append(f"Retrieved {len(similar)} similar historical architecture record(s) from {len(rows)} stored architecture record(s).")
    else:
        reasons_log.append("No similar historical architecture records were available; guidance is a no-op.")
    for op, prior in sorted(op_priors.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:12]:
        direction = "boost" if prior > 0 else "penalise"
        reasons_log.append(
            f"Operator {op}: weighted prior {prior:+.3f} (success weight {op_success.get(op, 0):.2f}, failure weight {op_failure.get(op, 0):.2f}) — {direction} search ordering only."
        )
    if skip_sequences:
        reasons_log.append(
            f"{len(skip_sequences)} previously rejected candidate sequence(s) for this exact goal/config are skipped in guided planning to avoid duplicate evaluation; candidates are not presumed correct."
        )
    recommendations = []
    if retrieved:
        recommendations.append(
            {
                "kind": "architecture_retrieval",
                "message": f"Most similar verified architecture: {' → '.join(retrieved[0]['sequence'])} (similarity {retrieved[0]['similarity']}). Re-validate on the target goal.",
                "evidence": retrieved[0],
                "verification_status": "suggestion_only",
            }
        )
    for op, prior in sorted(op_priors.items(), key=lambda kv: (-abs(kv[1]), kv[0]))[:5]:
        recommendations.append(
            {
                "kind": "operator_prior",
                "message": f"{'Prefer' if prior > 0 else 'Deprioritise'} operator {op} (prior {prior:+.3f}) based on similar historical outcomes.",
                "evidence": {
                    "operator": op,
                    "prior": prior,
                    "success_weight": round(op_success.get(op, 0.0), 3),
                    "failure_weight": round(op_failure.get(op, 0.0), 3),
                },
                "verification_status": "suggestion_only",
            }
        )
    for cex in top_failures[:3]:
        recommendations.append(
            {
                "kind": "failure_memory",
                "message": f"Recurring counterexample from similar history: {cex['counterexample']}",
                "evidence": cex,
                "verification_status": "suggestion_only",
            }
        )
    return {
        "schema": SCHEMA,
        "goal_id": goal_id,
        "goal_title": goal.title,
        "request": request,
        "configuration": {"excluded_components": sorted(excluded_components), "include_latent": include_latent},
        "history_records_considered": len(rows),
        "similar_records": sorted(similar, key=lambda r: (-float(r["similarity"]), str(r["run_id"])))[:12],
        "retrieved_architectures": retrieved[:8],
        "operator_priors": op_priors,
        "operator_evidence": {
            op: {"success_weight": round(op_success.get(op, 0.0), 3), "failure_weight": round(op_failure.get(op, 0.0), 3)}
            for op in sorted(set(op_success) | set(op_failure))
        },
        "rejected_sequences_same_goal_config": duplicate_candidates[:12],
        "skip_sequences": skip_sequences[:12],
        "duplicate_detection": {
            "known_rejected_signatures": [str(x.get("signature")) for x in duplicate_candidates[:12]],
            "rule": "A candidate matching a previously rejected sequence for the exact same goal and exclusion configuration is a duplicate and skipped in guided planning; it remains visible in historical memory.",
        },
        "failure_memory": top_failures,
        "contract_incompatibilities": incompatibilities[:12],
        "recommendations": recommendations,
        "selection_reasons": reasons_log,
        "separation": {
            "role": "advisory planning prior only",
            "verification_authority": "none",
            "deterministic_validation_still_required": True,
            "note": "ADI never verifies a candidate and never changes the independent oracle or validator.",
        },
        "created_at": _now_iso(),
    }


def _registry_without(excluded_components: Sequence[str]) -> Registry:
    excluded = set(excluded_components)
    if not excluded:
        return REGISTRY
    reg = Registry()
    for comp in REGISTRY.all():
        if comp.id not in excluded:
            reg.register(comp)
    return reg


def guided_search(
    goal_id: str,
    *,
    request: str | None = None,
    excluded_components: Sequence[str] = (),
    include_latent: bool = True,
    max_candidates: int = 6,
    max_expansions: int = 2400,
    store: RunStore | None = None,
    advice: Mapping[str, Any] | None = None,
    use_memory: bool = True,
) -> dict[str, Any]:
    """Run typed search with optional ADI priorities/skip-set (no execution)."""
    goal = resolve_goal(goal_id)
    adv = dict(advice) if advice is not None else (
        build_advice(
            goal_id,
            request=request or goal.question,
            excluded_components=excluded_components,
            include_latent=include_latent,
            store=store,
        )
        if use_memory
        else None
    )
    reg = _registry_without(excluded_components)
    t0 = time.perf_counter()
    result = discover(
        reg,
        goal.inputs,
        goal.outputs,
        include_latent=include_latent,
        max_candidates=max_candidates,
        max_expansions=max_expansions,
        operator_priority=(adv or {}).get("operator_priors") if adv else None,
        skip_sequences=(adv or {}).get("skip_sequences") if adv else None,
        diagnostics_extra={"adi_used": bool(adv), "goal_id": goal_id},
    )
    wall_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    candidates = [
        {
            "digest": hashlib.sha256(_canonical(c.plan.to_dict()).encode("utf-8")).hexdigest(),
            "sequence": list(c.sequence),
            "signature": _sig(c.sequence),
            "plan": c.plan.to_dict(),
            "cost_units": c.cost_units,
            "node_count": c.node_count,
            "latent_ops": list(c.latent_ops),
            "pre_score": c.pre_score,
        }
        for c in result.candidates
    ]
    return {
        "goal_id": goal_id,
        "used_adi": bool(adv),
        "advice": adv,
        "candidates": candidates,
        "candidate_count": len(candidates),
        "search_stats": {
            "states_expanded": result.stats.states_expanded,
            "states_generated": result.stats.states_generated,
            "states_pruned": result.stats.states_pruned,
            "prune_reasons": dict(result.stats.prune_reasons),
            "operators_available": result.stats.operators_available,
        },
        "planner_diagnostics": copy.deepcopy(result.diagnostics),
        "wall_ms": wall_ms,
        "verification_status": "candidates_are_unverified_until_proof_lab",
    }


def adi_ablation(
    goal_ids: Sequence[str] | None = None,
    *,
    excluded_components: Sequence[str] = (),
    include_latent: bool = True,
    max_candidates: int = 6,
    store: RunStore | None = None,
    evaluate: bool = True,
) -> dict[str, Any]:
    """Compare original planner vs ADI-guided planner on recorded-candidate validation.

    This ablation runs real typed search and (when ``evaluate`` is true) real
    isolated-worker validation through ``ProofLab``. It does not run the full
    certificate proof lab, so it measures candidate discovery/validation
    efficiency, not certificate issuance.
    """
    from .adversary import ProofLab

    store = store or default_store()
    ids = list(goal_ids) if goal_ids else list(resolve_goal_order())[:8]
    start_all = time.perf_counter()
    rows: list[dict[str, Any]] = []
    for gid in ids:
        goal = resolve_goal(gid)
        advice = build_advice(
            gid,
            request=goal.question,
            excluded_components=excluded_components,
            include_latent=include_latent,
            store=store,
        )
        base = guided_search(
            gid,
            excluded_components=excluded_components,
            include_latent=include_latent,
            max_candidates=max_candidates,
            store=store,
            use_memory=False,
        )
        guided = guided_search(
            gid,
            excluded_components=excluded_components,
            include_latent=include_latent,
            max_candidates=max_candidates,
            store=store,
            advice=advice,
        )
        row: dict[str, Any] = {
            "goal_id": gid,
            "baseline_candidates": base["candidate_count"],
            "guided_candidates": guided["candidate_count"],
            "baseline_signatures": [c["signature"] for c in base["candidates"]],
            "guided_signatures": [c["signature"] for c in guided["candidates"]],
            "duplicates_skipped": int((guided["search_stats"].get("prune_reasons") or {}).get("adi_historical_rejection", 0)),
            "baseline_wall_ms": base["wall_ms"],
            "guided_wall_ms": guided["wall_ms"],
            "advice_reasons": advice["selection_reasons"],
            "evaluated": False,
        }
        if evaluate:
            lab = ProofLab(goal, _registry_without(excluded_components), label_prefix="adi-baseline")
            if base["candidates"]:
                base_evals = lab.evaluate_many([(c["digest"], c["plan"]) for c in base["candidates"]])
                row["baseline_verified"] = sum(1 for e in base_evals if e.verified)
                row["baseline_best_passed"] = max((e.agg.get("passed_count", 0) for e in base_evals), default=0)
                row["baseline_total_cases"] = len(lab.cases)
            else:
                base_evals = []
                row["baseline_verified"] = 0
                row["baseline_best_passed"] = 0
                row["baseline_total_cases"] = len(lab.cases)
            guided_evals = []
            if guided["candidates"]:
                # Use a separate ProofLab so cache does not let guided reuse baseline executions.
                lab_g = ProofLab(goal, _registry_without(excluded_components), label_prefix="adi-guided")
                guided_evals = lab_g.evaluate_many([(c["digest"], c["plan"]) for c in guided["candidates"]])
                row["guided_verified"] = sum(1 for e in guided_evals if e.verified)
                row["guided_best_passed"] = max((e.agg.get("passed_count", 0) for e in guided_evals), default=0)
                row["guided_total_cases"] = len(lab_g.cases)
            else:
                row["guided_verified"] = 0
                row["guided_best_passed"] = 0
                row["guided_total_cases"] = len(lab.cases)
            row["evaluated"] = True
            row["candidate_verification_preserved"] = row["guided_verified"] >= row["baseline_verified"]
            row["evaluations_baseline"] = len(base_evals)
            row["evaluations_guided"] = len(guided_evals)
        rows.append(row)
    n = len(rows)
    summary: dict[str, Any] = {
        "goals": n,
        "baseline_candidates": sum(r["baseline_candidates"] for r in rows),
        "guided_candidates": sum(r["guided_candidates"] for r in rows),
        "duplicates_skipped": sum(r["duplicates_skipped"] for r in rows),
        "baseline_wall_ms": round(sum(r["baseline_wall_ms"] for r in rows), 2),
        "guided_wall_ms": round(sum(r["guided_wall_ms"] for r in rows), 2),
    }
    if evaluate:
        summary.update(
            {
                "goals_with_verified_baseline": sum(1 for r in rows if r.get("baseline_verified", 0) > 0),
                "goals_with_verified_guided": sum(1 for r in rows if r.get("guided_verified", 0) > 0),
                "candidate_verification_preserved": sum(1 for r in rows if r.get("candidate_verification_preserved")),
                "regressions": [r["goal_id"] for r in rows if not r.get("candidate_verification_preserved", True)],
            }
        )
    return {
        "schema": SCHEMA_ABLATION,
        "created_at": _now_iso(),
        "goal_ids": ids,
        "configuration": {"excluded_components": list(excluded_components), "include_latent": include_latent, "max_candidates": max_candidates},
        "evaluate": evaluate,
        "summary": summary,
        "rows": rows,
        "scope_note": (
            "Ablation between the unmodified planner and the ADI-guided planner over identical goal contracts and exclusions. "
            "When evaluate=true, each candidate set is executed in fresh isolated workers and validated by the goal's independent oracle; "
            "full certificate proof-lab checks are outside this ablation. Empty historical memory makes ADI a no-op and is reported honestly."
        ),
        "wall_ms": round((time.perf_counter() - start_all) * 1000.0, 2),
    }


def adi_status(store: RunStore | None = None) -> dict[str, Any]:
    store = store or default_store()
    rows = _records(store, 500)
    by_goal: dict[str, int] = {}
    for r in rows:
        gid = str(r.get("goal_id") or "")
        by_goal[gid] = by_goal.get(gid, 0) + 1
    return {
        "schema": SCHEMA,
        "memory_namespace": NAMESPACE,
        "architecture_records": len(rows),
        "records_by_goal": dict(sorted(by_goal.items())),
        "latest_ingested_at": rows[0].get("ingested_at") if rows else None,
        "separation": "ADI produces advisory suggestions only; deterministic verification remains authoritative.",
    }


__all__ = [
    "NAMESPACE",
    "SCHEMA",
    "adi_ablation",
    "adi_status",
    "build_advice",
    "guided_search",
    "ingest_run",
]
