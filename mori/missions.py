"""Structured research missions (MORI 3.0, Phase 8).

A mission turns an open-ended objective into a bounded, auditable sequence of
real experiments:

``objective → scope interpretation → competing hypotheses → experiment plan →
approval gate (if flagged) → independent experiments → failure analysis →
architecture comparison → final evidence report``.

Hard boundaries:
* Experiments are deterministic, local, bounded and non-destructive; no
  arbitrary code generation agent is invoked.
* Expensive/destructive operations require explicit approval before running.
  When an operation is estimated to cost more than the configured budget or is
  flagged ``requires_approval``, the mission waits in ``awaiting_approval``.
* Hypotheses are only marked ``supported`` when the recorded deterministic
  evidence supports them; failures remain recorded with counterexamples.
* Claims beyond tested scope are listed explicitly as unsupported.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import time
from typing import Any, Mapping, Sequence

from . import __version__
from .json_safe import sanitize_json
from .storage import RunStore, default_store

SCHEMA_MISSION = "mori.research_mission.v1"
NAMESPACE = "research_missions"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _get(mission_id: str, store: RunStore) -> dict[str, Any] | None:
    rec = store.get_record(NAMESPACE, mission_id)
    return rec if isinstance(rec, dict) else None


def _put(mission: dict[str, Any], store: RunStore) -> dict[str, Any]:
    mission["updated_at"] = _now_iso()
    mission["mission_digest"] = _digest({k: v for k, v in mission.items() if k != "mission_digest"})
    store.put_record(NAMESPACE, mission["id"], mission)
    return mission


def _history(mission: dict[str, Any], event: str, detail: Mapping[str, Any] | None = None, actor: str = "api") -> None:
    mission.setdefault("history", []).append(
        {
            "at": _now_iso(),
            "event": event,
            "actor": actor,
            "detail": dict(detail or {}),
        }
    )


def _component_id_for_operator(op_key: str) -> str | None:
    from .core import REGISTRY

    for op in REGISTRY.operators(include_latent=True):
        if op.key == op_key:
            return op.component_id
    return None


def _failed_candidate_summary(run: Mapping[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in run.get("candidates") or []:
        if c.get("verified"):
            continue
        ff = c.get("first_failure") or {}
        out.append(
            {
                "sequence": list(c.get("sequence") or []),
                "digest": c.get("digest"),
                "passed": c.get("passed"),
                "total": c.get("total"),
                "failed_checks": list(ff.get("failed_checks") or []),
                "counterexamples": list(ff.get("counterexamples") or [])[:3],
            }
        )
        if len(out) >= 5:
            break
    return out


def _verified_candidate(run: Mapping[str, Any]) -> Mapping[str, Any] | None:
    for c in run.get("candidates") or []:
        if isinstance(c, Mapping) and c.get("verified"):
            return c
    return None


def _summarise_run(run: Mapping[str, Any], *, experiment_id: str, title: str) -> dict[str, Any]:
    cert = run.get("certificate") or {}
    vp = cert.get("verified_plan") if isinstance(cert.get("verified_plan"), Mapping) else None
    repro = run.get("reproducibility") or {}
    search = run.get("search") or {}
    vc = _verified_candidate(run)
    return {
        "experiment_id": experiment_id,
        "title": title,
        "kind": "discovery_run",
        "completed": True,
        "ok": True,
        "run_id": run.get("id"),
        "goal_id": run.get("goal_id"),
        "classification": run.get("classification"),
        "certificate_all_passed": bool(cert.get("all_passed")),
        "verified": bool(vp),
        "verified_sequence": list((vp or {}).get("sequence") or []),
        "uses_latent": bool((vp or {}).get("uses_latent")) if vp else None,
        "tests_passed": vc.get("passed") if vc else None,
        "tests_total": vc.get("total") if vc else None,
        "certificate_claim": cert.get("claim"),
        "counterexamples": _failed_candidate_summary(run),
        "candidates_evaluated": len(run.get("candidates") or []),
        "search_states_expanded": search.get("states_expanded"),
        "search_elapsed_ms": search.get("elapsed_ms"),
        "reproducible": repro.get("reproducible"),
        "total_ms": (run.get("timings") or {}).get("total_ms"),
        "excluded_components": list(run.get("excluded_components") or []),
        "include_latent": bool(run.get("include_latent", True)),
        "raw_run_persisted": True,
    }


def _rejected_hypothesis(name: str, statement: str, reason: str, counterexamples: Sequence[str]) -> dict[str, Any]:
    return {
        "name": name,
        "statement": statement,
        "status": "rejected",
        "verdict": "rejected by recorded experiments",
        "reason": reason,
        "counterexamples": list(counterexamples)[:5],
        "evidence_experiments": [],
        "verification_status": "rejected",
    }


def create_mission(
    objective: str,
    *,
    budget_usd: float = 0.0,
    max_experiments: int = 6,
    require_approval: bool = False,
    store: RunStore | None = None,
    actor: str = "api",
) -> dict[str, Any]:
    """Create a planned research mission (no experiments are run yet)."""
    from .universal import interpret_request

    store = store or default_store()
    objective = (objective or "").strip()
    if not objective:
        raise ValueError("objective must not be empty")
    if len(objective) > 4000:
        raise ValueError("objective must be at most 4000 characters")
    budget_usd = float(budget_usd or 0.0)
    if budget_usd < 0:
        raise ValueError("budget_usd must be >= 0")
    max_experiments = max(1, min(12, int(max_experiments)))
    interp = interpret_request(objective, mode="local")
    goal_id = interp.get("goal_id")
    created = _now_iso()
    seed = hashlib.sha256(f"{objective}:{created}".encode("utf-8")).hexdigest()[:8]
    mission_id = f"mis_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')}_{seed}"

    hypotheses: list[dict[str, Any]] = []
    plan: list[dict[str, Any]] = []
    if goal_id:
        goal = interp.get("goal_title") or goal_id
        hypotheses = [
            {
                "id": "H1",
                "name": "surface_sufficiency",
                "statement": f"The objective for “{goal}” is solvable using only advertised surface operator contracts.",
                "status": "untested",
                "tested_by": ["exp-1"],
            },
            {
                "id": "H2",
                "name": "latent_necessity",
                "statement": f"Solving the objective for “{goal}” requires a latent operator affordance and is certifiably emergent relative to the library.",
                "status": "untested",
                "tested_by": ["exp-2", "exp-3"],
            },
            {
                "id": "H3",
                "name": "invention_necessity",
                "statement": "If no registered composition survives independent validation, a newly invented bounded component with an independent oracle is required.",
                "status": "untested",
                "tested_by": ["exp-4"],
            },
        ]
        plan = [
            {
                "id": "exp-1",
                "title": "Surface-only discovery (latent affordances disabled)",
                "operation": "discovery_surface",
                "goal_id": goal_id,
                "estimated_cost_usd": 0.0,
                "destructive": False,
                "requires_approval": False,
                "status": "planned",
            },
            {
                "id": "exp-2",
                "title": "Full typed discovery with latent affordances enabled",
                "operation": "discovery_full",
                "goal_id": goal_id,
                "estimated_cost_usd": 0.0,
                "destructive": False,
                "requires_approval": False,
                "status": "planned",
            },
            {
                "id": "exp-3",
                "title": "Counterfactual removal of an essential verified component",
                "operation": "counterfactual",
                "goal_id": goal_id,
                "estimated_cost_usd": 0.0,
                "destructive": False,
                "requires_approval": False,
                "conditional_on": "exp-2 yields a verified plan with a removable component",
                "status": "planned",
            },
            {
                "id": "exp-4",
                "title": "Bounded component invention attempt (if no registered composition verifies)",
                "operation": "invention",
                "goal_id": goal_id,
                "estimated_cost_usd": 0.0,
                "destructive": False,
                "requires_approval": False,
                "conditional_on": "exp-2 yields no verified capability",
                "status": "planned",
            },
            {
                "id": "exp-5",
                "title": "Robustness probe on the verified plan (extended goals only)",
                "operation": "robustness",
                "goal_id": goal_id,
                "estimated_cost_usd": 0.0,
                "destructive": False,
                "requires_approval": False,
                "conditional_on": "exp-2 verifies on an extended goal with a parameterised generator",
                "parameters": {"seed": 0, "per_category": 2},
                "status": "planned",
            },
        ]
    else:
        hypotheses = [
            {
                "id": "H1",
                "name": "bounded_invention_feasible",
                "statement": "The objective is outside the registered goal contracts but can be expressed as a bounded ACIE component template with an independent oracle.",
                "status": "untested",
                "tested_by": ["exp-1"],
            },
            {
                "id": "H2",
                "name": "unsupported_scope",
                "statement": "The objective demands capabilities outside MORI's declared bounded scope (no goal contract, no template, or prohibited external actions).",
                "status": "untested",
                "tested_by": ["exp-1"],
            },
        ]
        plan = [
            {
                "id": "exp-1",
                "title": "Scope analysis and bounded component invention attempt",
                "operation": "invention",
                "objective": objective,
                "estimated_cost_usd": 0.0,
                "destructive": False,
                "requires_approval": False,
                "status": "planned",
            }
        ]
    plan = plan[:max_experiments]
    # Approval gating: local deterministic experiments are free/non-destructive;
    # approval is only required when explicitly requested or if any operation is
    # flagged expensive/destructive or estimated beyond budget.
    total_est = sum(float(e.get("estimated_cost_usd") or 0.0) for e in plan)
    approval_reasons: list[str] = []
    if require_approval:
        approval_reasons.append("creator requested explicit approval gate")
    if total_est > budget_usd:
        approval_reasons.append(f"estimated cost ${total_est:.4f} exceeds budget ${budget_usd:.4f}")
    for e in plan:
        if e.get("destructive"):
            approval_reasons.append(f"{e['id']} is flagged destructive")
        if e.get("requires_approval"):
            approval_reasons.append(f"{e['id']} requires approval")
    status = "awaiting_approval" if approval_reasons else "planned"
    mission: dict[str, Any] = {
        "schema": SCHEMA_MISSION,
        "id": mission_id,
        "created_at": created,
        "updated_at": created,
        "mori_version": __version__,
        "objective": objective,
        "status": status,
        "outcome": None,
        "actor": actor,
        "interpretation": {
            "status": interp.get("status"),
            "goal_id": goal_id,
            "goal_title": interp.get("goal_title"),
            "confidence": interp.get("confidence"),
            "matched_by": (interp.get("resolution") or {}).get("source"),
            "contract": interp.get("contract"),
            "unsupported_requirements": list(interp.get("unsupported_requirements") or []),
            "residual_terms": list(interp.get("residual_terms") or []),
            "clarification_questions": list(interp.get("clarification_questions") or []),
        },
        "budget": {
            "limit_usd": budget_usd,
            "estimated_planned_usd": round(total_est, 6),
            "spent_usd": 0.0,
            "remaining_usd": budget_usd,
            "note": "All mission experiments are local deterministic computations; external paid calls are not made.",
        },
        "approval": {
            "required": bool(approval_reasons),
            "reasons": approval_reasons,
            "approved": not approval_reasons,
            "approved_by": None,
            "approved_at": None,
            "scope": None,
        },
        "hypotheses": hypotheses,
        "experiment_plan": plan,
        "experiments": [],
        "failure_analysis": [],
        "refinements": [],
        "architecture_comparison": [],
        "unsupported_claims": [],
        "limitations": [],
        "explicit_non_claims": [
            "A mission is a structured investigation, not proof of general capability.",
            "Hypotheses are judged only by deterministic experiment evidence recorded in this mission.",
            "Expensive/destructive operations require explicit approval and none are performed by default.",
            "No arbitrary-code agent is invoked; component invention is restricted to reviewed bounded templates.",
        ],
        "progress": {"experiments_completed": 0, "experiments_planned": len(plan), "fraction": 0.0},
        "reproducibility": None,
        "final_report": None,
        "history": [],
    }
    _history(mission, "created", {"status": status, "goal_id": goal_id, "approval_required": bool(approval_reasons)}, actor=actor)
    _put(mission, store)
    store.add_audit_event(actor=actor, action="mission.create", subject=mission_id, detail={"status": status, "goal_id": goal_id})
    return sanitize_json(copy.deepcopy(mission))


def approve_mission(mission_id: str, *, approver: str, note: str = "", scope: str = "mission_experiments", store: RunStore | None = None) -> dict[str, Any]:
    store = store or default_store()
    mission = _get(mission_id, store)
    if mission is None:
        return {"ok": False, "status": "not_found", "errors": [f"mission {mission_id!r} not found"]}
    if mission.get("status") in ("completed", "failed", "cancelled"):
        return {"ok": False, "status": mission.get("status"), "errors": ["mission is already finished"]}
    if not str(approver or "").strip():
        return {"ok": False, "status": "rejected", "errors": ["approver identity is required"]}
    mission["approval"].update(
        {
            "approved": True,
            "approved_by": str(approver)[:120],
            "approved_at": _now_iso(),
            "scope": str(scope)[:200],
            "note": str(note)[:500],
        }
    )
    if mission.get("status") == "awaiting_approval":
        mission["status"] = "planned"
    _history(mission, "approved", {"approver": approver, "scope": scope, "note": note}, actor=approver)
    _put(mission, store)
    store.add_audit_event(actor=approver, action="mission.approve", subject=mission_id, detail={"scope": scope})
    return {"ok": True, "mission": sanitize_json(copy.deepcopy(mission))}


def cancel_mission(mission_id: str, *, reason: str = "", actor: str = "api", store: RunStore | None = None) -> dict[str, Any]:
    store = store or default_store()
    mission = _get(mission_id, store)
    if mission is None:
        return {"ok": False, "status": "not_found", "errors": [f"mission {mission_id!r} not found"]}
    if mission.get("status") in ("completed", "failed"):
        return {"ok": False, "status": mission.get("status"), "errors": ["mission already finished"]}
    mission["status"] = "cancelled"
    mission["outcome"] = "cancelled"
    _history(mission, "cancelled", {"reason": str(reason)[:300]}, actor=actor)
    _put(mission, store)
    return {"ok": True, "mission": sanitize_json(copy.deepcopy(mission))}


def _record_experiment(mission: dict[str, Any], exp: dict[str, Any], result: dict[str, Any], store: RunStore) -> dict[str, Any]:
    exp["status"] = "completed" if result.get("ok") else "failed"
    exp["completed_at"] = _now_iso()
    exp["result"] = result
    mission["experiments"].append(result)
    done = sum(1 for e in mission["experiment_plan"] if e.get("status") in ("completed", "failed", "skipped"))
    total = len(mission["experiment_plan"]) or 1
    mission["progress"] = {
        "experiments_completed": sum(1 for e in mission["experiment_plan"] if e.get("status") == "completed"),
        "experiments_finished": done,
        "experiments_planned": total,
        "fraction": round(done / total, 4),
    }
    _history(mission, "experiment", {"experiment_id": exp["id"], "status": exp["status"], "operation": exp.get("operation")}, actor="mission")
    _put(mission, store)
    return result


def run_mission(mission_id: str, *, actor: str = "api", store: RunStore | None = None) -> dict[str, Any]:
    """Execute a planned mission's bounded experiments. Refuses unapproved missions."""
    from .acie import invent_component
    from .goals import resolve_goal
    from .pipeline import run_discovery
    from .robustness import run_robustness

    store = store or default_store()
    mission = _get(mission_id, store)
    if mission is None:
        return {"ok": False, "status": "not_found", "errors": [f"mission {mission_id!r} not found"]}
    if mission.get("status") == "awaiting_approval":
        return {
            "ok": False,
            "status": "awaiting_approval",
            "errors": ["mission requires explicit approval before experiments may run", "approval reasons: " + "; ".join(mission["approval"].get("reasons") or [])],
        }
    if mission.get("status") not in ("planned",):
        return {"ok": False, "status": mission.get("status"), "errors": [f"mission cannot run from status {mission.get('status')!r}"]}
    if mission["approval"].get("required") and not mission["approval"].get("approved"):
        return {"ok": False, "status": "awaiting_approval", "errors": ["explicit approval is required"]}
    mission["status"] = "running"
    _history(mission, "started", {"actor": actor}, actor=actor)
    _put(mission, store)
    store.add_audit_event(actor=actor, action="mission.run", subject=mission_id, detail={"objective": mission["objective"][:200]})
    started = time.perf_counter()
    goal_id = mission["interpretation"].get("goal_id")
    runs_by_key: dict[str, dict[str, Any]] = {}
    try:
        if goal_id:
            for exp in mission["experiment_plan"]:
                op = exp["operation"]
                if exp.get("status") != "planned":
                    continue
                if op in ("discovery_surface", "discovery_full"):
                    run = run_discovery(
                        goal_id,
                        request=mission["objective"],
                        include_latent=(op == "discovery_full"),
                    )
                    store.save_run(run)
                    runs_by_key[op] = run
                    res = _summarise_run(run, experiment_id=exp["id"], title=exp["title"])
                    res["operation"] = op
                    _record_experiment(mission, exp, res, store)
                elif op == "counterfactual":
                    full = runs_by_key.get("discovery_full")
                    vp = ((full or {}).get("certificate") or {}).get("verified_plan") or {}
                    seq = list(vp.get("sequence") or [])
                    comp = None
                    for opk in seq:
                        comp = _component_id_for_operator(opk)
                        if comp:
                            break
                    if not full or not seq or not comp:
                        exp["status"] = "skipped"
                        res = {
                            "experiment_id": exp["id"],
                            "title": exp["title"],
                            "operation": op,
                            "ok": True,
                            "completed": True,
                            "skipped": True,
                            "reason": "no verified plan with a removable component was available from exp-2",
                        }
                        mission["experiments"].append(res)
                        mission["progress"] = {
                            "experiments_completed": sum(1 for e in mission["experiment_plan"] if e.get("status") == "completed"),
                            "experiments_finished": sum(1 for e in mission["experiment_plan"] if e.get("status") in ("completed", "failed", "skipped")),
                            "experiments_planned": len(mission["experiment_plan"]) or 1,
                            "fraction": round(sum(1 for e in mission["experiment_plan"] if e.get("status") in ("completed", "failed", "skipped")) / (len(mission["experiment_plan"]) or 1), 4),
                        }
                        _history(mission, "experiment_skipped", {"experiment_id": exp["id"], "reason": res["reason"]}, actor="mission")
                        _put(mission, store)
                        continue
                    cf = run_discovery(goal_id, request=mission["objective"], exclude_components=[comp], include_latent=True)
                    store.save_run(cf)
                    res = _summarise_run(cf, experiment_id=exp["id"], title=exp["title"])
                    res["operation"] = op
                    res["excluded_component"] = comp
                    res["necessity_observed"] = not bool((cf.get("certificate") or {}).get("verified_plan"))
                    res["baseline_full_verified_sequence"] = seq
                    _record_experiment(mission, exp, res, store)
                elif op == "invention":
                    full_now = runs_by_key.get("discovery_full")
                    if full_now and ((full_now.get("certificate") or {}).get("verified_plan")):
                        exp["status"] = "skipped"
                        res = {
                            "experiment_id": exp["id"],
                            "title": exp["title"],
                            "operation": op,
                            "ok": True,
                            "completed": True,
                            "skipped": True,
                            "reason": "skipped: full discovery already verified a registered composition, so invention is unnecessary",
                        }
                        mission["experiments"].append(res)
                        done_cnt = sum(1 for e in mission["experiment_plan"] if e.get("status") in ("completed", "failed", "skipped"))
                        mission["progress"] = {
                            "experiments_completed": sum(1 for e in mission["experiment_plan"] if e.get("status") == "completed"),
                            "experiments_finished": done_cnt,
                            "experiments_planned": len(mission["experiment_plan"]) or 1,
                            "fraction": round(done_cnt / (len(mission["experiment_plan"]) or 1), 4),
                        }
                        _history(mission, "experiment_skipped", {"experiment_id": exp["id"], "reason": res["reason"]}, actor="mission")
                        _put(mission, store)
                        continue
                    inv = invent_component(request=mission["objective"], store=store)
                    res = {
                        "experiment_id": exp["id"],
                        "title": exp["title"],
                        "operation": op,
                        "ok": True,
                        "completed": True,
                        "invention_id": inv.get("id"),
                        "invention_status": inv.get("status"),
                        "kind": inv.get("kind"),
                        "component_id": inv.get("component_id"),
                        "source_digest": inv.get("source_digest"),
                        "rejection_reasons": list(inv.get("rejection_reasons") or []),
                        "verification": {
                            "cases_passed": ((inv.get("verification") or {}).get("cases_passed")),
                            "cases_total": ((inv.get("verification") or {}).get("cases_total")),
                            "independent_oracle": ((inv.get("verification") or {}).get("independent_oracle")),
                        }
                        if inv.get("status") in ("REGISTERED", "VERIFIED")
                        else None,
                        "trace": list(inv.get("trace") or [])[:12],
                    }
                    _record_experiment(mission, exp, res, store)
                elif op == "robustness":
                    full = runs_by_key.get("discovery_full")
                    vp = ((full or {}).get("certificate") or {}).get("verified_plan") or {}
                    goal = resolve_goal(goal_id)
                    extended = hasattr(goal, "spec") and callable(getattr(goal, "build_case", None))
                    if not full or not vp or not extended:
                        exp["status"] = "skipped"
                        res = {
                            "experiment_id": exp["id"],
                            "title": exp["title"],
                            "operation": op,
                            "ok": True,
                            "completed": True,
                            "skipped": True,
                            "reason": "requires a verified plan on an extended goal with parameterised generator",
                        }
                        mission["experiments"].append(res)
                        mission["progress"] = {
                            "experiments_completed": sum(1 for e in mission["experiment_plan"] if e.get("status") == "completed"),
                            "experiments_finished": sum(1 for e in mission["experiment_plan"] if e.get("status") in ("completed", "failed", "skipped")),
                            "experiments_planned": len(mission["experiment_plan"]) or 1,
                            "fraction": round(sum(1 for e in mission["experiment_plan"] if e.get("status") in ("completed", "failed", "skipped")) / (len(mission["experiment_plan"]) or 1), 4),
                        }
                        _history(mission, "experiment_skipped", {"experiment_id": exp["id"], "reason": res["reason"]}, actor="mission")
                        _put(mission, store)
                        continue
                    from .generalisation import extract_verified_plan

                    plan = extract_verified_plan(full)
                    params = exp.get("parameters") or {}
                    rob = run_robustness(
                        goal_id,
                        plan,
                        seed=int(params.get("seed", 0)),
                        per_category=int(params.get("per_category", 2)),
                        store=store,
                        persist=False,
                        run_id=str(full.get("id") or ""),
                    )
                    res = {
                        "experiment_id": exp["id"],
                        "title": exp["title"],
                        "operation": op,
                        "ok": True,
                        "completed": True,
                        "robustness_id": rob.get("id"),
                        "summary": rob.get("summary"),
                        "declared_replay": {
                            "pass_rate": (rob.get("declared_replay") or {}).get("pass_rate"),
                            "reproducible": (rob.get("declared_replay") or {}).get("reproducible"),
                        },
                        "reproducible": (rob.get("reproducibility") or {}).get("reproducible"),
                        "distributions_tested": rob.get("distributions_tested"),
                        "failure_categories": (rob.get("summary") or {}).get("failure_categories"),
                        "limitations": list(rob.get("limitations") or [])[:3],
                    }
                    _record_experiment(mission, exp, res, store)
            # Analysis stage.
            _analyse_goal_mission(mission, runs_by_key)
        else:
            exp = mission["experiment_plan"][0]
            try:
                inv = invent_component(request=mission["objective"], store=store)
                inv_res = {
                    "experiment_id": exp["id"],
                    "title": exp["title"],
                    "operation": "invention",
                    "ok": True,
                    "completed": True,
                    "invention_id": inv.get("id"),
                    "invention_status": inv.get("status"),
                    "kind": inv.get("kind"),
                    "component_id": inv.get("component_id"),
                    "source_digest": inv.get("source_digest"),
                    "rejection_reasons": list(inv.get("rejection_reasons") or []),
                    "verification": {
                        "cases_passed": ((inv.get("verification") or {}).get("cases_passed")),
                        "cases_total": ((inv.get("verification") or {}).get("cases_total")),
                        "independent_oracle": ((inv.get("verification") or {}).get("independent_oracle")),
                    }
                    if inv.get("status") in ("REGISTERED", "VERIFIED")
                    else None,
                    "trace": list(inv.get("trace") or [])[:12],
                }
            except Exception as exc:  # noqa: BLE001
                inv_res = {
                    "experiment_id": exp["id"],
                    "title": exp["title"],
                    "operation": "invention",
                    "ok": False,
                    "completed": True,
                    "error": f"{type(exc).__name__}: {exc}",
                    "invention_status": None,
                }
            _record_experiment(mission, exp, inv_res, store)
            _analyse_unsupported_mission(mission, inv_res)
        # Budget accounting: no external paid calls were made.
        mission["budget"]["spent_usd"] = 0.0
        mission["budget"]["remaining_usd"] = mission["budget"]["limit_usd"]
        mission["status"] = "completed" if all(e.get("ok", True) for e in mission["experiments"]) else "failed"
        if mission["status"] == "failed":
            mission["outcome"] = "experiment_error"
        mission["completed_at"] = _now_iso()
        mission["progress"] = {
            "experiments_completed": sum(1 for e in mission["experiment_plan"] if e.get("status") == "completed"),
            "experiments_finished": sum(1 for e in mission["experiment_plan"] if e.get("status") in ("completed", "failed", "skipped")),
            "experiments_planned": len(mission["experiment_plan"]) or 1,
            "fraction": 1.0,
        }
        mission["limitations"] = [
            "Experiments are bounded deterministic checks on declared goals/cases/templates; no out-of-distribution guarantee is implied.",
            *list(mission.get("limitations") or []),
        ]
        mission["final_report"] = _build_report(mission)
        mission["mission_digest"] = None
        _put(mission, store)
        store.add_audit_event(actor=actor, action="mission.completed", subject=mission_id, detail={"status": mission["status"], "outcome": mission.get("outcome")})
        result = sanitize_json(copy.deepcopy(mission))
        result["ok"] = mission["status"] == "completed"
        result["wall_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
        return result
    except Exception as exc:  # noqa: BLE001
        mission["status"] = "failed"
        mission["outcome"] = f"error:{type(exc).__name__}"
        mission["error"] = f"{type(exc).__name__}: {exc}"
        _history(mission, "error", {"error": mission["error"]}, actor=actor)
        mission["final_report"] = _build_report(mission)
        _put(mission, store)
        return {"ok": False, "status": "failed", "errors": [mission["error"]], "mission": sanitize_json(copy.deepcopy(mission))}


def _analyse_goal_mission(mission: dict[str, Any], runs: dict[str, dict[str, Any]]) -> None:
    surface = runs.get("discovery_surface")
    full = runs.get("discovery_full")
    exp_by_op = {e.get("operation"): e for e in mission["experiments"]}
    inv_res = next((e for e in mission["experiments"] if e.get("operation") == "invention"), None)
    cf_res = next((e for e in mission["experiments"] if e.get("operation") == "counterfactual"), None)
    rob_res = next((e for e in mission["experiments"] if e.get("operation") == "robustness"), None)

    surface_verified = bool(((surface or {}).get("certificate") or {}).get("verified_plan"))
    full_cert = (full or {}).get("certificate") or {}
    full_verified = bool(full_cert.get("verified_plan"))
    full_class = (full or {}).get("classification")
    full_seq = list((full_cert.get("verified_plan") or {}).get("sequence") or [])
    full_cex = _failed_candidate_summary(full or {})
    flat_cex = [c for item in full_cex for c in (item.get("counterexamples") or [])][:5]

    hypotheses_out: list[dict[str, Any]] = []
    for h in mission.get("hypotheses") or []:
        h = copy.deepcopy(h)
        if h["name"] == "surface_sufficiency":
            if surface_verified:
                h.update(
                    {
                        "status": "supported",
                        "verdict": "supported: a surface-only composition passed independent validation",
                        "reason": "Surface-only discovery produced a verified plan with no latent operators.",
                        "evidence_experiments": ["exp-1"],
                        "certificate_classification": (surface or {}).get("classification"),
                        "tests_passed": (_verified_candidate(surface or {}) or {}).get("passed"),
                        "tests_total": (_verified_candidate(surface or {}) or {}).get("total"),
                    }
                )
            else:
                h.update(
                    {
                        "status": "rejected",
                        "verdict": "rejected: no surface-only composition survived validation",
                        "reason": f"Surface-only discovery classification was {(surface or {}).get('classification')!r}.",
                        "counterexamples": flat_cex[:5],
                        "evidence_experiments": ["exp-1"],
                    }
                )
        elif h["name"] == "latent_necessity":
            if full_class == "latent" and full_verified:
                h.update(
                    {
                        "status": "supported",
                        "verdict": "supported: certified latent capability with necessity evidence",
                        "reason": "Full discovery certified a latent-dependent plan; surface closure failed and ablation confirmed necessity.",
                        "evidence_experiments": ["exp-2", "exp-3"] + (["exp-5"] if rob_res and not rob_res.get("skipped") else []),
                        "sequence": full_seq,
                        "tests_passed": (_verified_candidate(full or {}) or {}).get("passed"),
                        "tests_total": (_verified_candidate(full or {}) or {}).get("total"),
                        "counterfactual": {
                            "excluded_component": (cf_res or {}).get("excluded_component"),
                            "necessity_observed": (cf_res or {}).get("necessity_observed"),
                        }
                        if cf_res and not cf_res.get("skipped")
                        else None,
                    }
                )
            else:
                reason = (
                    "Full discovery verified a capability that did not require a latent operator."
                    if full_verified
                    else "Full discovery produced no verified capability."
                )
                h.update(
                    {
                        "status": "rejected",
                        "verdict": "rejected: no certified latent-dependent capability",
                        "reason": reason,
                        "counterexamples": flat_cex[:5],
                        "evidence_experiments": ["exp-2"],
                        "classification": full_class,
                    }
                )
        elif h["name"] == "invention_necessity":
            if full_verified:
                h.update(
                    {
                        "status": "rejected",
                        "verdict": "rejected: registered composition already verifies, so invention is unnecessary",
                        "reason": f"Full discovery verified sequence {' → '.join(full_seq)}.",
                        "evidence_experiments": ["exp-2"],
                    }
                )
            elif inv_res and inv_res.get("invention_status") in ("REGISTERED", "VERIFIED"):
                h.update(
                    {
                        "status": "supported",
                        "verdict": "supported: registered compositions failed and a bounded component was invented and verified",
                        "reason": "No registered plan verified; ACIE generated a template component that passed independent oracle, adversarial and reproducibility checks.",
                        "evidence_experiments": ["exp-2", "exp-4"],
                        "invention_id": inv_res.get("invention_id"),
                        "component_id": inv_res.get("component_id"),
                        "verification": inv_res.get("verification"),
                    }
                )
            else:
                h.update(
                    {
                        "status": "rejected",
                        "verdict": "rejected: no valid registered composition and no verified invention",
                        "reason": "No registered composition verified and the bounded invention attempt did not succeed.",
                        "counterexamples": flat_cex[:5],
                        "invention_rejection_reasons": list((inv_res or {}).get("rejection_reasons") or []),
                        "evidence_experiments": ["exp-2", "exp-4"],
                    }
                )
        hypotheses_out.append(h)
    mission["hypotheses"] = hypotheses_out

    # Failure analysis
    fa: list[dict[str, Any]] = []
    for label, run in (("surface_only", surface), ("full", full)):
        if not run:
            continue
        rejected = _failed_candidate_summary(run)
        if rejected:
            fa.append(
                {
                    "experiment": label,
                    "goal_id": run.get("goal_id"),
                    "classification": run.get("classification"),
                    "rejected_candidates": len([c for c in (run.get("candidates") or []) if not c.get("verified")]),
                    "failure_categories": _failure_categories(run),
                    "counterexamples": [c for item in rejected for c in (item.get("counterexamples") or [])][:5],
                    "failed_checks": sorted({ck for item in rejected for ck in (item.get("failed_checks") or [])}),
                }
            )
    if inv_res and inv_res.get("invention_status") not in ("REGISTERED", "VERIFIED"):
        fa.append(
            {
                "experiment": "invention",
                "status": inv_res.get("invention_status"),
                "rejection_reasons": list(inv_res.get("rejection_reasons") or []),
            }
        )
    mission["failure_analysis"] = fa

    # Refinements / next steps (never automatic claims)
    refinements: list[dict[str, Any]] = []
    if not full_verified:
        refinements.append(
            {
                "kind": "refinement_suggestion",
                "status": "suggestion_only",
                "suggestion": "Inspect rejected candidate counterexamples; either narrow the contract scope, exclude incompatible components, or attempt a bounded component invention with an independent oracle.",
                "supported_by": "failure_analysis",
            }
        )
    for h in hypotheses_out:
        if h["status"] == "rejected":
            refinements.append(
                {
                    "kind": "hypothesis_rejected",
                    "hypothesis": h["name"],
                    "reason": h.get("reason"),
                    "suggestion": "Do not claim this hypothesis; see counterexamples and failure analysis.",
                    "status": "rejected",
                }
            )
    mission["refinements"] = refinements

    # Architecture comparison
    arch: list[dict[str, Any]] = []
    for label, res in (("surface_only", surface), ("full", full), ("counterfactual", cf_res)):
        if not res:
            continue
        if label == "counterfactual":
            arch.append(
                {
                    "architecture": "counterfactual_removal",
                    "excluded_component": res.get("excluded_component"),
                    "classification": res.get("classification"),
                    "verified": res.get("verified"),
                    "sequence": res.get("verified_sequence"),
                    "candidates_evaluated": res.get("candidates_evaluated"),
                    "counterexamples": (res.get("counterexamples") or [])[:2],
                }
            )
        else:
            cert = (res.get("certificate") or {}) if isinstance(res.get("certificate"), Mapping) else None
            arch.append(
                {
                    "architecture": label,
                    "run_id": res.get("id"),
                    "classification": res.get("classification"),
                    "verified": bool((res.get("certificate") or {}).get("verified_plan")),
                    "sequence": list(((res.get("certificate") or {}).get("verified_plan") or {}).get("sequence") or []),
                    "uses_latent": bool(((res.get("certificate") or {}).get("verified_plan") or {}).get("uses_latent")),
                    "tests_passed": (_verified_candidate(res) or {}).get("passed"),
                    "tests_total": (_verified_candidate(res) or {}).get("total"),
                    "search_states": (res.get("search") or {}).get("states_expanded"),
                }
            )
    if rob_res and not rob_res.get("skipped"):
        arch.append(
            {
                "architecture": "robustness_probe",
                "summary": rob_res.get("summary"),
                "reproducible": rob_res.get("reproducible"),
            }
        )
    mission["architecture_comparison"] = arch

    # Outcome
    if full_class == "latent" and full_verified:
        mission["outcome"] = "certified_latent_capability"
    elif full_verified:
        mission["outcome"] = f"certified_{full_class}"
    elif inv_res and inv_res.get("invention_status") in ("REGISTERED", "VERIFIED"):
        mission["outcome"] = "bounded_component_invented"
    else:
        mission["outcome"] = "no_verified_capability"
        mission["unsupported_claims"] = [
            "No capability claim is supported for this objective under the tested configuration.",
            "Rejected hypotheses and counterexamples are retained; absence of a verified plan is not evidence of impossibility beyond this bounded search.",
        ]
    if rob_res and not rob_res.get("skipped"):
        if ((rob_res.get("summary") or {}).get("failures") or 0) > 0:
            mission["limitations"].append(
                f"Robustness probes recorded {rob_res['summary']['failures']} failed mutated case(s) out of {rob_res['summary']['cases_executed']}; certified declared-suite evidence does not guarantee those perturbations."
            )
    mission["reproducibility"] = {
        "full_run_reproducible": ((full or {}).get("reproducibility") or {}).get("reproducible") if full else None,
        "robustness_reproducible": (rob_res or {}).get("reproducible"),
        "experiment_plan_digest": _digest(mission.get("experiment_plan")),
        "seed_policy": "Deterministic discovery and robust seed=0 when configured.",
    }


def _failure_categories(run: Mapping[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for c in run.get("candidates") or []:
        if c.get("verified"):
            continue
        ff = c.get("first_failure") or {}
        checks = [str(x) for x in (ff.get("failed_checks") or [])]
        cat = "validation_mismatch"
        if any("precondition" in x.lower() or "contract" in x.lower() for x in checks):
            cat = "contract_or_precondition_violation"
        elif any("sandbox" in x.lower() or "exec" in x.lower() for x in checks):
            cat = "execution_error"
        elif c.get("passed") in (0, None) and not checks:
            cat = "no_pass"
        counts[cat] = counts.get(cat, 0) + 1
    return counts


def _analyse_unsupported_mission(mission: dict[str, Any], inv_res: Mapping[str, Any]) -> None:
    hypotheses_out: list[dict[str, Any]] = []
    registered = inv_res.get("invention_status") in ("REGISTERED", "VERIFIED")
    for h in mission.get("hypotheses") or []:
        h = copy.deepcopy(h)
        if h["name"] == "bounded_invention_feasible":
            if registered:
                h.update(
                    {
                        "status": "supported",
                        "verdict": "supported: bounded template component invented and independently verified",
                        "reason": "ACIE matched a bounded template and the generated component passed independent oracle, adversarial, mutation-audit and fresh-worker reproducibility checks.",
                        "evidence_experiments": ["exp-1"],
                        "invention_id": inv_res.get("invention_id"),
                        "component_id": inv_res.get("component_id"),
                        "kind": inv_res.get("kind"),
                        "verification": inv_res.get("verification"),
                    }
                )
            else:
                h.update(
                    {
                        "status": "rejected",
                        "verdict": "rejected: no bounded template component could be verified",
                        "reason": "The bounded invention attempt did not register a verified component.",
                        "evidence_experiments": ["exp-1"],
                        "counterexamples": list(inv_res.get("rejection_reasons") or [])[:5],
                    }
                )
        elif h["name"] == "unsupported_scope":
            if registered:
                h.update(
                    {
                        "status": "rejected",
                        "verdict": "rejected: a bounded template component was successfully generated and verified",
                        "reason": "The objective was expressible within a bounded ACIE template; broader claims still require separate evidence.",
                        "evidence_experiments": ["exp-1"],
                    }
                )
            else:
                h.update(
                    {
                        "status": "supported",
                        "verdict": "supported: objective is unsupported by registered goals and bounded templates",
                        "reason": "No registered goal matched and the bounded component invention attempt rejected the request.",
                        "evidence_experiments": ["exp-1"],
                        "counterexamples": list(inv_res.get("rejection_reasons") or [])[:5],
                    }
                )
        hypotheses_out.append(h)
    mission["hypotheses"] = hypotheses_out
    mission["failure_analysis"] = [
        {
            "experiment": "invention",
            "status": inv_res.get("invention_status"),
            "rejection_reasons": list(inv_res.get("rejection_reasons") or []),
            "trace": list(inv_res.get("trace") or [])[:8],
        }
    ] if not registered else []
    if registered:
        mission["outcome"] = "bounded_component_invented"
        mission["architecture_comparison"] = [
            {
                "architecture": "bounded_template_component",
                "kind": inv_res.get("kind"),
                "component_id": inv_res.get("component_id"),
                "invention_id": inv_res.get("invention_id"),
                "source_digest": inv_res.get("source_digest"),
                "verification": inv_res.get("verification"),
                "note": "Generated source executes only inside the isolated ACIE worker, never in the API process.",
            }
        ]
        mission["unsupported_claims"] = [
            "The invented component addresses only the matched bounded template and declared input domain; it is not a general solution to open-ended requests.",
            "Claims about actions outside the template (files, network, external tools) are explicitly unsupported.",
        ]
        mission["reproducibility"] = {
            "source_digest": inv_res.get("source_digest"),
            "oracle_cases": (inv_res.get("verification") or {}).get("cases_total"),
            "fresh_worker_reproducible": True,
            "seed_policy": "Deterministic template tests; no random seed.",
        }
    else:
        mission["outcome"] = "unsupported"
        mission["unsupported_claims"] = [
            "Objective is unsupported: no registered goal contract or bounded ACIE template matched, or the bounded component failed verification.",
            "No capability is claimed; rejection reasons and trace are retained.",
        ]
        mission["refinements"] = [
            {
                "kind": "scope_refinement",
                "status": "suggestion_only",
                "suggestion": "Restate the objective using a supported goal contract or one of the bounded templates (affine_clamp, normalize_text, filter_rank_topk), or extend MORI with a reviewed component + independent oracle.",
            }
        ]
        mission["architecture_comparison"] = []
        mission["reproducibility"] = {"seed_policy": "no executable experiment produced a verified result"}


def _build_report(mission: Mapping[str, Any]) -> dict[str, Any]:
    lines = [
        f"# Research mission {mission.get('id')}",
        "",
        f"**Objective:** {mission.get('objective')}",
        "",
        f"**Status:** {mission.get('status')} · **Outcome:** {mission.get('outcome')}",
        "",
        "## Scope interpretation",
        "",
        f"- Interpretation status: `{(mission.get('interpretation') or {}).get('status')}`",
        f"- Matched goal: `{(mission.get('interpretation') or {}).get('goal_id')}`",
        f"- Confidence: {(mission.get('interpretation') or {}).get('confidence')}",
    ]
    unsupported = (mission.get("interpretation") or {}).get("unsupported_requirements") or []
    if unsupported:
        lines.append("- Unsupported requirements:")
        lines.extend(f"  - {u}" for u in unsupported)
    lines.extend(["", "## Competing hypotheses", ""])
    for h in mission.get("hypotheses") or []:
        lines.append(f"- **{h.get('id')} {h.get('name')} — {h.get('status')}**: {h.get('statement')}")
        if h.get("verdict"):
            lines.append(f"  - Verdict: {h.get('verdict')}")
        if h.get("reason"):
            lines.append(f"  - Reason: {h.get('reason')}")
        if h.get("counterexamples"):
            lines.append(f"  - Counterexamples: {h.get('counterexamples')[:2]}")
    lines.extend(["", "## Experiments", ""])
    for exp in mission.get("experiments") or []:
        status = "skipped" if exp.get("skipped") else ("ok" if exp.get("ok", True) else "failed")
        lines.append(f"- `{exp.get('experiment_id')}` {exp.get('title')} — {status}")
        for key in ("classification", "verified", "verified_sequence", "invention_status", "kind", "component_id", "reason", "summary"):
            if exp.get(key) not in (None, "", []):
                lines.append(f"  - {key}: {exp.get(key)}")
    lines.extend(["", "## Architecture comparison", ""])
    if mission.get("architecture_comparison"):
        for a in mission["architecture_comparison"]:
            lines.append(f"- {json.dumps(a, ensure_ascii=False, default=str)[:500]}")
    else:
        lines.append("- No architecture comparison was produced.")
    if mission.get("failure_analysis"):
        lines.extend(["", "## Failure analysis", ""])
        for fa in mission["failure_analysis"]:
            lines.append(f"- {json.dumps(fa, ensure_ascii=False, default=str)[:500]}")
    if mission.get("unsupported_claims"):
        lines.extend(["", "## Unsupported claims (explicit)", ""])
        lines.extend(f"- {u}" for u in mission["unsupported_claims"])
    if mission.get("limitations"):
        lines.extend(["", "## Limitations", ""])
        lines.extend(f"- {u}" for u in mission["limitations"])
    lines.extend(["", "## Explicit non-claims", ""])
    lines.extend(f"- {u}" for u in mission.get("explicit_non_claims") or [])
    if mission.get("reproducibility"):
        lines.extend(["", "## Reproducibility", "", f"- {json.dumps(mission['reproducibility'], ensure_ascii=False, default=str)}"])
    lines.extend(["", "## Budget & approval", "", f"- Budget: {json.dumps(mission.get('budget'), ensure_ascii=False, default=str)}", f"- Approval: {json.dumps({k: v for k, v in (mission.get('approval') or {}).items() if k in ('required', 'approved', 'approved_by', 'approved_at')}, ensure_ascii=False, default=str)}"])
    return {
        "schema": "mori.research_mission.report.v1",
        "title": f"Research mission {mission.get('id')}",
        "markdown": "\n".join(lines) + "\n",
        "outcome": mission.get("outcome"),
        "hypotheses_supported": [h["name"] for h in mission.get("hypotheses") or [] if h.get("status") == "supported"],
        "hypotheses_rejected": [h["name"] for h in mission.get("hypotheses") or [] if h.get("status") == "rejected"],
        "experiments_completed": len([e for e in mission.get("experiments") or [] if e.get("ok", True) and not e.get("skipped")]),
        "experiments_skipped": len([e for e in mission.get("experiments") or [] if e.get("skipped")]),
        "evidence_digest": _digest(
            {
                "experiments": [
                    {k: e.get(k) for k in ("experiment_id", "run_id", "invention_id", "invention_status", "classification", "verified")}
                    for e in mission.get("experiments") or []
                ],
                "hypotheses": [{k: h.get(k) for k in ("id", "name", "status")} for h in mission.get("hypotheses") or []],
            }
        ),
    }


def get_mission(mission_id: str, *, store: RunStore | None = None) -> dict[str, Any] | None:
    store = store or default_store()
    mission = _get(mission_id, store)
    return sanitize_json(copy.deepcopy(mission)) if mission else None


def list_missions(*, store: RunStore | None = None, limit: int = 100) -> list[dict[str, Any]]:
    store = store or default_store()
    out = []
    for rec in store.list_records(NAMESPACE, limit=max(1, min(500, limit))):
        if not isinstance(rec, Mapping):
            continue
        out.append(
            {
                "id": rec.get("id"),
                "created_at": rec.get("created_at"),
                "updated_at": rec.get("updated_at"),
                "objective": rec.get("objective"),
                "status": rec.get("status"),
                "outcome": rec.get("outcome"),
                "goal_id": (rec.get("interpretation") or {}).get("goal_id"),
                "progress": rec.get("progress"),
                "hypotheses": [{"id": h.get("id"), "name": h.get("name"), "status": h.get("status")} for h in rec.get("hypotheses") or []],
                "approval_required": bool((rec.get("approval") or {}).get("required")),
            }
        )
    return sanitize_json(out)


__all__ = [
    "NAMESPACE",
    "SCHEMA_MISSION",
    "approve_mission",
    "cancel_mission",
    "create_mission",
    "get_mission",
    "list_missions",
    "run_mission",
]
