"""End-to-end discovery pipeline with real stage events.

Stages: decompose → search → synthesise → execute & validate → adversarial →
certify. Every stage event is emitted only after the work it describes has
actually happened. The pipeline never raises away a failed candidate: plans
that fail validation are reported as rejected with their counterexamples, and
a run may legitimately end with the classification ``no_viable_capability``.
"""

from __future__ import annotations

import copy
import datetime as dt
import platform
import sys
import threading
import time
import uuid
from typing import Any, Callable

from . import __version__
from . import components as _components  # noqa: F401 - registers the library
from .adversary import (
    PlanEvaluation,
    ProofLab,
    build_certificate,
    plan_digest,
)
from .core import REGISTRY, Operator, Registry
from .executor import sandbox_description
from .observability import build_run_observability, sanitize_sandbox_meta
from .goals import Goal, goal_summary, resolve_goal
from .goals.base import TestCase, suite_counts, ordered_suite_names, CONTEXT_SUITES
from .hypotheses import hypotheses_for_run
from .json_safe import sanitize_json
from .planner import PlannedCandidate, Plan, SearchResult, discover
from .refinement import RefinementLimits, refine_evaluations
from .studio_core import attach_studio_fields

STAGE_ORDER = ("decompose", "search", "synthesise", "execute", "adversarial", "certify")


class DiscoveryCancelled(Exception):
    """Raised when a streaming client disconnects before the run finishes."""


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000.0, 2)


# ---------------------------------------------------------------------------
# Contract introspection for UI / audit payloads
# ---------------------------------------------------------------------------


def operator_public(op: Operator, registry: Registry) -> dict[str, Any]:
    comp = registry.get(op.component_id)
    out: dict[str, Any] = {
        "key": op.key,
        "component_id": op.component_id,
        "component_name": comp.name,
        "mode": op.mode,
        "is_latent": op.is_latent,
        "title": op.title,
        "summary": op.summary,
        "family": op.family,
        "stage": op.stage,
        "inputs": [{"name": p.name, "type": str(p.type), "description": p.description, "requires": list(p.requires), "provides": list(p.provides)} for p in op.inputs],
        "outputs": [{"name": p.name, "type": str(p.type), "description": p.description, "requires": list(p.requires), "provides": list(p.provides)} for p in op.outputs],
        "effects": list(op.effects),
        "contribution": op.contribution,
        "assumptions": list(op.assumptions),
        "params": dict(op.params),
        "cost_units": op.cost_units,
        "latency_ms": op.latency_ms,
        "guarantee": op.guarantee,
        "rationale": op.rationale,
    }
    if op.is_latent:
        role = next((r for r in comp.latent_roles if r.id == op.mode), None)
        out["latent_role"] = _latent_role_public(role) if role else None
    return out


def _port_public(p: Any) -> dict[str, Any]:
    return {
        "name": p.name,
        "type": str(p.type),
        "description": p.description,
        "role": p.role,
        "requires": list(p.requires),
        "provides": list(p.provides),
    }


def _latent_role_public(role: Any) -> dict[str, Any]:
    return {
        "id": role.id,
        "name": role.name,
        "summary": role.summary,
        "inputs": [_port_public(p) for p in role.inputs],
        "outputs": [_port_public(p) for p in role.outputs],
        "effects": list(role.effects),
        "rationale": role.rationale,
        "guarantee": role.guarantee,
        "input_contract": role.input_contract,
        "output_contract": role.output_contract,
        "assumptions": list(role.assumptions),
        "contribution": role.contribution,
    }


def component_public(comp: Any) -> dict[str, Any]:
    return {
        "id": comp.id,
        "name": comp.name,
        "family": comp.family,
        "stage": comp.stage,
        "summary": comp.summary,
        "inputs": [_port_public(p) for p in comp.inputs],
        "outputs": [_port_public(p) for p in comp.outputs],
        "effects": list(comp.effects),
        "contribution": comp.contribution,
        "preconditions": list(comp.preconditions),
        "postconditions": list(comp.postconditions),
        "constraints": list(comp.constraints),
        "side_effects": list(comp.side_effects),
        "cost_units": comp.cost_units,
        "latency_ms": comp.latency_ms,
        "reliability": comp.reliability,
        "permissions": list(comp.permissions),
        "failure_modes": list(comp.failure_modes),
        "verification": list(comp.verification),
        "determinism": comp.determinism,
        "params": dict(comp.params),
        "tags": list(comp.tags),
        "latent_roles": [_latent_role_public(r) for r in comp.latent_roles],
    }


def _plan_nodes_public(plan: dict[str, Any], registry: Registry) -> list[dict[str, Any]]:
    nodes = []
    for n in plan.get("nodes") or []:
        op = registry.operator(n["op_key"])
        comp = registry.get(op.component_id)
        nodes.append(
            {
                "id": n["id"],
                "component_id": n["component_id"],
                "op_key": n["op_key"],
                "mode": n["mode"],
                "is_latent": "#" in n["op_key"],
                "title": comp.name,
                "summary": op.summary,
                "family": comp.family,
                "stage": comp.stage,
                "inputs": dict(n.get("inputs") or {}),
                "params": {**dict(op.params), **dict(n.get("params") or {})},
                "input_ports": [{"name": p.name, "type": str(p.type)} for p in op.inputs],
                "output_ports": [{"name": p.name, "type": str(p.type)} for p in op.outputs],
                "guarantee": op.guarantee,
                "rationale": op.rationale,
                "contribution": op.contribution,
                "latent_role_id": op.mode if op.is_latent else None,
                "latent_role_name": op.mode if op.is_latent else None,
            }
        )
    return nodes


def _assumptions_public(plan: dict[str, Any], registry: Registry) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str]] = set()

    def add(node_id: str, op_key: str, kind: str, text: str) -> None:
        key = (node_id, kind, text)
        if text and key not in seen:
            seen.add(key)
            out.append({"node_id": node_id, "op_key": op_key, "kind": kind, "text": text})

    for n in plan.get("nodes") or []:
        op = registry.operator(n["op_key"])
        comp = registry.get(op.component_id)
        if op.is_latent:
            add(n["id"], n["op_key"], "latent guarantee", op.guarantee)
            for a in op.assumptions:
                add(n["id"], n["op_key"], "latent assumption", a)
        else:
            for c in comp.constraints[:3]:
                add(n["id"], n["op_key"], "declared constraint", c)
        for p in comp.preconditions[:2]:
            add(n["id"], n["op_key"], "precondition", p)
    return out


# ---------------------------------------------------------------------------
# Stage recorder
# ---------------------------------------------------------------------------


class _Recorder:
    def __init__(self, on_event: Callable[[dict[str, Any]], None] | None) -> None:
        self.on_event = on_event
        self.started_at = time.perf_counter()
        self.stages: list[dict[str, Any]] = []
        self.by_id: dict[str, dict[str, Any]] = {}
        self.logs: list[dict[str, Any]] = []
        self._stage_started: dict[str, float] = {}
        self._cancel = threading.Event()

    def t_ms(self) -> float:
        return _ms(self.started_at)

    def emit(self, event: dict[str, Any]) -> None:
        if self.on_event is not None:
            try:
                self.on_event(event)
            except Exception:  # noqa: BLE001 - a broken listener must not break discovery
                pass

    def stage(self, stage_id: str, status: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
        stage = self.by_id.get(stage_id)
        if stage is None:
            titles = {
                "decompose": "Decompose",
                "search": "Search",
                "synthesise": "Synthesise",
                "execute": "Execute & validate",
                "adversarial": "Adversarial proof",
                "certify": "Certify",
            }
            stage = {
                "id": stage_id,
                "title": titles.get(stage_id, stage_id.title()),
                "status": "pending",
                "message": "",
                "duration_ms": None,
                "details": None,
            }
            self.stages.append(stage)
            self.by_id[stage_id] = stage
        if status == "running":
            self._stage_started[stage_id] = time.perf_counter()
            stage["duration_ms"] = None
        elif stage_id in self._stage_started:
            stage["duration_ms"] = round((time.perf_counter() - self._stage_started[stage_id]) * 1000.0, 2)
        stage["status"] = status
        stage["message"] = message
        if details is not None:
            stage["details"] = details
        snapshot = copy.deepcopy(stage)
        self.emit({"type": "stage", "stage": snapshot, "t_ms": self.t_ms()})
        return snapshot

    def log(self, stage_id: str, text: str, kind: str = "info") -> None:
        entry = {"seq": len(self.logs) + 1, "t_ms": self.t_ms(), "stage": stage_id, "text": text, "kind": kind}
        self.logs.append(entry)
        self.emit({"type": "log", "log": entry, "t_ms": entry["t_ms"]})

    def cancel(self) -> None:
        self._cancel.set()

    def check_cancelled(self) -> None:
        if self._cancel.is_set():
            raise DiscoveryCancelled()


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def _candidate_summary(
    ev: PlanEvaluation,
    goal: Goal,
    lab: ProofLab,
    registry: Registry,
    cand: PlannedCandidate | None,
    rank: int,
) -> dict[str, Any]:
    summary = {
        "digest": ev.digest,
        "label": ev.label,
        "rank": rank,
        "sequence": ev.sequence,
        "node_count": ev.node_count,
        "latent_ops": ev.latent_ops,
        "uses_latent": bool(ev.latent_ops),
        "verified": ev.verified,
        "passed": ev.agg.get("passed_count", 0),
        "total": ev.agg.get("total", 0),
        "pass_rate": ev.agg.get("pass_rate", 0.0),
        "suites": ev.agg.get("suites", {}),
        "failures": ev.agg.get("failures", []),
        "first_failure": ev.first_failure,
        "plan": ev.plan,
        "outputs": dict(ev.plan.get("outputs") or {}),
        "nodes": _plan_nodes_public(ev.plan, registry),
        "assumptions": _assumptions_public(ev.plan, registry),
        "cases": [lab.case_detail(ev, c) for c in lab.cases],
        "wall_ms": round(ev.wall_ms, 3),
        "worker_peak_rss_bytes": ev.worker_meta.get("peak_rss_bytes"),
        "pre_score": round(float(cand.pre_score), 4) if cand is not None else None,
        "cost_units": round(float(cand.cost_units), 3) if cand is not None else None,
        "latency_estimate_ms": round(float(cand.latency_estimate_ms), 3) if cand is not None else None,
        "sandbox": sanitize_sandbox_meta(ev.worker_meta),
    }
    return summary


def run_discovery(
    goal_id: str,
    *,
    request: str = "",
    exclude_components: list[str] | tuple[str, ...] = (),
    on_event: Callable[[dict[str, Any]], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    registry: Registry = REGISTRY,
    max_candidates: int = 10,
    include_latent: bool = True,
    match: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run the full discovery + proof pipeline and return the persisted run shape."""
    goal = resolve_goal(goal_id)
    excluded = [str(c) for c in exclude_components if str(c).strip()]
    rec = _Recorder(on_event)
    if should_cancel is not None:
        rec._cancel = threading.Event()

        def _watch() -> None:
            while not rec._cancel.is_set():
                if should_cancel():
                    rec._cancel.set()
                    return
                time.sleep(0.05)

        threading.Thread(target=_watch, daemon=True).start()

    run_id = "run_" + uuid.uuid4().hex[:16]
    created_at = _now_iso()
    t_run = time.perf_counter()
    run: dict[str, Any] = {
        "id": run_id,
        "created_at": created_at,
        "request": request or goal.question,
        "goal_id": goal.id,
        "goal_title": goal.title,
        "goal_short_title": goal.short_title,
        "family": goal.family,
        "accent": goal.accent,
        "mode": "counterfactual" if (excluded or not include_latent) else "discovery",
        "excluded_components": excluded,
        "include_latent": include_latent,
        "status": "running",
        "classification": None,
        "goal": goal_summary(goal),
        "stages": rec.stages,
        "logs": rec.logs,
        "search": None,
        "candidates": [],
        "verified_candidate": None,
        "proof": None,
        "validator_audit": None,
        "reproducibility": None,
        "ablation": None,
        "singleton": None,
        "surface_closure": None,
        "certificate": None,
        "hypotheses": [],
        "hypothesis_summary": None,
        "refinement": None,
        "counterfactual": None,
        "observability": None,
        "artifact_preview": None,
        "sandbox": sandbox_description(),
        "environment": {
            "mori_version": __version__,
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "planner": "best-first typed search with h_add relaxation and capability dominance",
            "worker": "fresh subprocess per batch, network disabled, read-only filesystem",
        },
        "timings": {},
        "error": None,
    }

    lab = ProofLab(goal, registry)
    t_stage = time.perf_counter()

    # ------------------------------------------------------------------
    # 1. Decompose
    # ------------------------------------------------------------------
    rec.stage("decompose", "running", "Resolving the request against formal goal contracts")
    rec.check_cancelled()
    counts = suite_counts(lab.cases)
    goal_public = goal_summary(goal)
    rec.stage(
        "decompose",
        "done",
        f"Matched “{goal.short_title}” — 4 typed inputs, 2 required outputs" if len(goal.outputs) == 2 else f"Matched “{goal.short_title}” — {len(goal.inputs)} typed inputs, {len(goal.outputs)} required outputs",
        details={
            "goal_id": goal.id,
            "input_ports": [{"key": p.key, "type": str(p.type), "qualities": list(p.qualities)} for p in goal.inputs],
            "output_ports": [{"key": p.key, "type": str(p.type), "qualities": list(p.qualities)} for p in goal.outputs],
            "suite_counts": counts,
            "excluded_components": excluded,
            "include_latent": include_latent,
            "goal": goal_public,
        },
    )
    rec.log("decompose", f"Formal contract: {goal.formal_statement}")
    plan_counts_text = " + ".join(f"{counts[s]} {s}" for s in ordered_suite_names(lab.cases))
    rec.log("decompose", f"Test plan: {plan_counts_text} cases (hidden expected values are never shown to the planner or executor).")
    if excluded:
        rec.log("decompose", f"Counterfactual mode: removing {', '.join(excluded)} from the operator library before search.", kind="warn")
    if not include_latent:
        rec.log("decompose", "Counterfactual mode: latent roles disabled — only advertised component contracts are visible to the planner.", kind="warn")
    run["timings"]["decompose_ms"] = _ms(t_stage)

    # ------------------------------------------------------------------
    # 2. Search
    # ------------------------------------------------------------------
    t_stage = time.perf_counter()
    rec.stage(
        "search",
        "running",
        f"Searching {len(registry)} components · {len(registry.operators(include_latent=include_latent))} operators "
        + ("(advertised only)" if not include_latent else "(surface + latent)"),
    )
    rec.check_cancelled()
    search: SearchResult = discover(
        registry,
        goal.inputs,
        goal.outputs,
        include_latent=include_latent,
        excluded_ops=excluded,
        max_candidates=max_candidates,
    )
    st = search.stats
    search_public = {
        "elapsed_ms": round(st.elapsed_ms, 3),
        "states_generated": st.states_generated,
        "states_expanded": st.states_expanded,
        "states_pruned": st.states_pruned,
        "operators_indexed": st.operators_indexed,
        "operators_available": st.operators_available,
        "latent_operators_available": st.latent_operators_available,
        "surface_operators_available": st.surface_operators_available,
        "candidates_found": st.candidates_found,
        "exhausted": st.exhausted,
        "literal_steps_explored": search.literal_steps_explored,
        "prune_reasons": dict(st.prune_reasons),
        "unique_recipes": st.unique_recipes,
        "unique_sequences": st.unique_sequences,
        "bindings_attempted": st.bindings_attempted,
        "diagnostics": search.diagnostics,
    }
    run["search"] = search_public
    if search.candidates:
        rec.stage(
            "search",
            "done",
            f"{len(search.candidates)} candidate plan(s) found · expanded {st.states_expanded} states in {st.elapsed_ms:.1f} ms",
            details=search_public,
        )
        for cand in search.candidates:
            latent_note = f" · latent: {', '.join(cand.latent_ops)}" if cand.latent_ops else " · advertised contracts only"
            rec.log("search", f"Proposed {cand.node_count}-node plan (cost {cand.cost_units:.1f}u){latent_note}: {' → '.join(cand.sequence)}")
    else:
        rec.stage(
            "search",
            "done",
            f"No type-valid plan found after expanding {st.states_expanded} states in {st.elapsed_ms:.1f} ms",
            details=search_public,
        )
        rec.log("search", "The declared contracts do not connect the raw input types to the required output types with the available operators.", kind="warn")
    run["timings"]["search_ms"] = _ms(t_stage)

    # ------------------------------------------------------------------
    # 3. Synthesise
    # ------------------------------------------------------------------
    t_stage = time.perf_counter()
    rec.stage("synthesise", "running", "Binding operators into executable DAGs and collecting assumptions")
    rec.check_cancelled()
    cand_by_digest = {plan_digest(c.plan.to_dict()): c for c in search.candidates}
    synth_candidates: list[dict[str, Any]] = []
    for i, cand in enumerate(search.candidates):
        d = plan_digest(cand.plan.to_dict())
        synth_candidates.append(
            {
                "digest": d,
                "label": f"candidate-{i + 1}",
                "sequence": list(cand.sequence),
                "node_count": cand.node_count,
                "latent_ops": list(cand.latent_ops),
                "uses_latent": bool(cand.latent_ops),
                "pre_score": round(cand.pre_score, 4),
                "cost_units": round(cand.cost_units, 3),
                "latency_estimate_ms": round(cand.latency_estimate_ms, 3),
                "plan": cand.plan.to_dict(),
                "outputs": dict(cand.plan.outputs),
                "nodes": _plan_nodes_public(cand.plan.to_dict(), registry),
                "assumptions": _assumptions_public(cand.plan.to_dict(), registry),
                "status": "proposed",
            }
        )
    latent_count = sum(1 for c in synth_candidates if c["uses_latent"])
    if synth_candidates:
        rec.stage(
            "synthesise",
            "done",
            f"{len(synth_candidates)} executable DAG(s) bound · {latent_count} uses a latent affordance",
            details={"candidates": synth_candidates},
        )
        for c in synth_candidates:
            if c["uses_latent"]:
                rec.log("synthesise", f"{c['label']} maps the goal onto the latent functional form of {', '.join(c['latent_ops'])} — assumptions are listed on the node inspector.")
    else:
        rec.stage("synthesise", "skipped", "Nothing to synthesise: search produced no candidate", details={"candidates": []})
    run["timings"]["synthesise_ms"] = _ms(t_stage)

    # ------------------------------------------------------------------
    # 4. Execute & validate
    # ------------------------------------------------------------------
    t_stage = time.perf_counter()
    evals: list[PlanEvaluation] = []
    all_candidates_public: list[dict[str, Any]] = []
    if search.candidates:
        n_jobs = len(search.candidates)
        rec.stage(
            "execute",
            "running",
            f"Running {n_jobs} plan(s) × {len(lab.cases)} cases in a fresh isolated worker",
        )
        rec.check_cancelled()
        evals_in_order = lab.evaluate_many(search.candidates)
        # Post-rank: verified plans first, then rejected by number of cases passed; stable on digest.
        ranked = sorted(
            evals_in_order,
            key=lambda e: (0 if e.verified else 1, -int(e.agg.get("passed_count", 0)), e.node_count, e.digest),
        )
        evals = ranked
        all_candidates_public = [
            _candidate_summary(ev, goal, lab, registry, cand_by_digest.get(ev.digest), rank=i + 1)
            for i, ev in enumerate(ranked)
        ]
        run["candidates"] = all_candidates_public
        verified = [e for e in ranked if e.verified]
        peak_rss = max((int(e.worker_meta.get("peak_rss_bytes") or 0) for e in ranked), default=0)
        run["observability"] = build_run_observability(
            search,
            ranked,
            registry,
            goal,
            sandbox_description=run.get("sandbox"),
        )
        rec.stage(
            "execute",
            "done",
            (
                f"{len(verified)} of {len(ranked)} candidate(s) verified across {len(lab.cases)} cases · worker peak RSS {peak_rss / 1e6:.1f} MB"
                if verified
                else f"0 of {len(ranked)} candidate(s) survived validation · every candidate has counterexamples"
            ),
            details={
                "worker_wall_ms": sum(lab.batch_walls_ms),
                "peak_rss_bytes": peak_rss,
                "cases_per_candidate": len(lab.cases),
                "verified": len(verified),
                "rejected": len(ranked) - len(verified),
                "workers_used": len(lab.batch_walls_ms),
            },
        )
        for ev in ranked:
            if ev.verified:
                suite_names_text = ", ".join(ordered_suite_names(lab.cases))
                rec.log("execute", f"{ev.label}: VERIFIED — passed {ev.agg['passed_count']}/{ev.agg['total']} cases ({suite_names_text}).", kind="ok")
            else:
                cex = (ev.first_failure or {}).get("counterexamples", [])
                first = cex[0] if cex else "failed validation"
                rec.log("execute", f"{ev.label}: REJECTED — passed {ev.agg['passed_count']}/{ev.agg['total']}; counterexample: {first}", kind="fail")
    else:
        rec.stage("execute", "skipped", "No candidate plan to execute", details={"verified": 0, "rejected": 0, "cases_per_candidate": len(lab.cases)})
    run["timings"]["execute_ms"] = _ms(t_stage)

    primary: PlanEvaluation | None = next((e for e in evals if e.verified), None)

    # ------------------------------------------------------------------
    # 5. Adversarial proof
    # ------------------------------------------------------------------
    t_stage = time.perf_counter()
    singleton: dict[str, Any] | None = None
    surface: dict[str, Any] | None = None
    audit: dict[str, Any] | None = None
    repro: dict[str, Any] | None = None
    if primary is not None:
        rec.stage("adversarial", "running", "Attacking the verified plan: singletons, advertised-only closure, fresh-worker replay, validator mutants")
        rec.check_cancelled()
        singleton = lab.singleton_check()
        rec.log(
            "adversarial",
            f"Singleton check: {singleton['candidates_found']} single-operator plan(s) bind the raw inputs to the goal; verified {singleton['verified']}.",
        )
        rec.check_cancelled()
        surface = lab.surface_closure_check()
        rec.log(
            "adversarial",
            f"Advertised-only search: planner proposed {surface['candidates_found']} candidate(s) without latent roles; verified {surface['verified']}.",
        )
        rec.check_cancelled()
        audit = lab.validator_audit(primary)
        rec.log(
            "adversarial",
            f"Validator audit: rejected {audit['mutants_rejected']}/{audit['mutants_tested']} deliberately corrupted outputs; accepted {audit['clean_controls_passed']}/{audit['clean_controls']} clean controls.",
            kind="ok" if audit["all_correct"] else "fail",
        )
        rec.check_cancelled()
        repro = lab.reproducibility_check(primary)
        rec.log(
            "adversarial",
            (
                f"Fresh-worker replay: SHA-256 output hashes identical on {repro['cases_compared']}/{repro['cases_compared']} cases in a second fresh worker (pid {repro['original_worker_pid']} → {repro['rerun_worker_pid']})."
                if repro["reproducible"]
                else "Fresh-worker replay did not reproduce identical outputs."
            ),
            kind="ok" if repro["reproducible"] else "fail",
        )
        run["singleton"] = singleton
        run["surface_closure"] = surface
        run["validator_audit"] = audit
        run["reproducibility"] = repro
        rec.stage(
            "adversarial",
            "done",
            (
                f"Passed: no singleton ({singleton['verified']}), advertised-only verified {surface['verified']}, "
                f"mutants {audit['mutants_rejected']}/{audit['mutants_tested']} rejected, replay identical on {repro['cases_compared']} cases"
            ),
            details={
                "singleton": {k: singleton[k] for k in ("candidates_found", "verified", "pass")},
                "surface_closure": {k: surface[k] for k in ("candidates_found", "verified", "pass", "verified_sequences")},
                "validator_audit": {k: audit[k] for k in ("cases_tested", "mutants_tested", "mutants_rejected", "detection_rate", "clean_controls", "clean_controls_passed", "all_correct")},
                "reproducibility": {k: repro[k] for k in ("reproducible", "fresh_worker", "cases_compared", "original_worker_pid", "rerun_worker_pid", "wall_ms")},
            },
        )
    else:
        reason = (
            "No candidate plan was produced, so there is nothing to attack."
            if not search.candidates
            else f"All {len(search.candidates)} candidate plan(s) failed validation; no verified plan exists to certify."
        )
        rec.stage("adversarial", "skipped", reason, details={"verified": 0})
        rec.log("adversarial", reason, kind="warn")
    run["timings"]["adversarial_ms"] = _ms(t_stage)

    # ------------------------------------------------------------------
    # 6. Certify
    # ------------------------------------------------------------------
    t_stage = time.perf_counter()
    rec.stage("certify", "running", "Running leave-one-out ablation and assembling the necessity certificate")
    rec.check_cancelled()
    ablation: dict[str, Any] | None = None
    if primary is not None:
        ablation = lab.ablation_check(primary, include_latent=include_latent)
        essential = len(ablation["essential_components"])
        total_components = ablation["components_tested"]
        for t in ablation["tests"]:
            status = "ESSENTIAL" if t["essential"] else "REDUNDANT"
            rec.log("certify", f"Ablate {t['component_id']}: {status} — {t['outcome']}", kind="ok" if t["essential"] else "fail")
        rec.log(
            "certify",
            f"Leave-one-out ablation: {essential}/{total_components} components used by the verified plan are essential.",
            kind="ok" if ablation["all_essential"] else "fail",
        )
        run["ablation"] = ablation
    counterfactual: dict[str, Any] | None = None
    if excluded or not include_latent:
        conditions = []
        if excluded:
            conditions.append(f"removing {', '.join(excluded)}")
        if not include_latent:
            conditions.append("disabling latent roles (advertised-only search)")
        condition_text = " and ".join(conditions)
        counterfactual = {
            "excluded_components": excluded,
            "include_latent": include_latent,
            "classification": "viable" if primary is not None else "no_viable_capability",
            "reason": (
                f"A verified replacement plan remains after {condition_text}."
                if primary is not None
                else (
                    f"After {condition_text}, "
                    + (
                        "the planner produced no type-valid plan."
                        if not search.candidates
                        else f"{len(search.candidates)} candidate plan(s) were proposed and all were rejected by independent validation."
                    )
                )
            ),
            "candidates_found": len(search.candidates),
            "verified": 1 if primary is not None else 0,
            "candidates": [c for c in all_candidates_public],
            "search": search_public,
        }
        run["counterfactual"] = counterfactual

    cert = build_certificate(
        goal,
        primary=primary,
        all_evaluations=evals,
        singleton=singleton or {"pass": False, "candidates_found": 0, "verified": 0},
        surface=surface or {"pass": False, "candidates_found": 0, "verified": 0, "verified_sequences": []},
        ablation=ablation,
        reproducibility=repro,
        validator_audit=audit,
        registry=registry,
        search_stats=search_public,
        counterfactual=counterfactual,
    )
    run["certificate"] = cert
    run["classification"] = cert["classification"]
    if primary is not None:
        run["verified_candidate"] = primary.digest
        run["proof"] = lab.proof_payload(primary)
        visible_case = None
        for preferred_suite in ("visible", "public", "development"):
            visible_case = next((c for c in lab.cases if c.suite == preferred_suite), None)
            if visible_case is not None:
                break
        visible_case = visible_case or (lab.cases[0] if lab.cases else None)
        if visible_case is not None:
            idx = next(i for i, c in enumerate(lab.cases) if c.id == visible_case.id)
            raw = primary.case_results[idx]
            if raw.get("ok"):
                run["artifact_preview"] = {
                    "case_id": visible_case.id,
                    "title": visible_case.title,
                    "outputs": raw.get("outputs"),
                    "execution_ms": raw.get("wall_ms"),
                }
    cert_message = {
        "latent": "Necessity certificate issued — capability classified as latent (emergent relative to the declared library)",
        "composed": "Certificate issued — capability classified as composed (verified surface-only composition)",
        "verified_uncertified": "Plan verified, but the full necessity claim could not be certified",
        "no_viable_capability": "No viable capability discovered — no candidate survived validation",
    }.get(cert["classification"], cert["classification"])
    rec.stage(
        "certify",
        "done",
        cert_message,
        details={
            "classification": cert["classification"],
            "all_passed": cert["all_passed"],
            "checks": cert["checks"],
            "counts": cert["counts"],
            "latent_ops": cert["verified_plan"]["latent_ops"] if cert.get("verified_plan") else [],
            "counterfactual": counterfactual,
        },
    )
    if cert["classification"] == "no_viable_capability":
        rec.log("certify", cert["reason"], kind="warn")
    elif cert.get("verified_plan"):
        cls = cert["classification"]
        if cls == "latent":
            rec.log(
                "certify",
                f"Claim: emergent relative to this {len(registry)}-component library — latent role(s) {', '.join(cert['verified_plan']['latent_ops'])} are essential; every component is necessary; scope is the declared library, not the world.",
                kind="ok",
            )
        else:
            rec.log("certify", "Claim: validated composition of advertised contracts (classified composed, not latent).", kind="ok")
    run["timings"]["certify_ms"] = _ms(t_stage)
    # ------------------------------------------------------------------
    # 7. Autonomous hypotheses (generated from component information;
    #    statuses receive empirical evidence only from this real run)
    # ------------------------------------------------------------------
    hypotheses, hypothesis_summary = hypotheses_for_run(run, goal, registry)
    run["hypotheses"] = hypotheses
    run["hypothesis_summary"] = hypothesis_summary
    tested_count = len(hypothesis_summary.get("tested_operator_keys") or [])
    rec.log(
        "certify",
        f"Hypotheses: {hypothesis_summary['generated']} generated from component metadata/call-graph analysis; "
        f"{tested_count} operator key(s) tested by this run; verified={len(hypothesis_summary.get('verified_hypotheses') or [])}.",
    )
    # ------------------------------------------------------------------
    # 8. Counterexample-guided refinement for rejected candidates
    # ------------------------------------------------------------------
    refinement = refine_evaluations(
        goal,
        registry,
        lab,
        evals,
        run_id=run_id,
        limits=RefinementLimits(max_iterations=2, max_children=2, max_candidates=10),
    )
    run["refinement"] = refinement
    for child in refinement.get("child_hypotheses") or []:
        run["hypotheses"].append(child)
    if refinement.get("child_hypotheses"):
        counts = dict(hypothesis_summary.get("status_counts") or {})
        for child in refinement["child_hypotheses"]:
            counts[child["status"]] = counts.get(child["status"], 0) + 1
        hypothesis_summary["status_counts"] = counts
        hypothesis_summary["verified_hypotheses"] = [h["id"] for h in run["hypotheses"] if h["status"] == "VERIFIED"]
        hypothesis_summary["refined_children"] = len(refinement["child_hypotheses"])
        rec.log(
            "certify",
            "Counterexample refinement: "
            + ", ".join(f"{p['failure_classification']['failure_class']}→{p['status']}" for p in refinement.get("proposals") or []),
        )
    run["timings"]["total_ms"] = round((time.perf_counter() - t_run) * 1000.0, 2)
    run["status"] = "complete"
    run["completed_at"] = _now_iso()
    rec._cancel.set()  # stop the cancellation watcher thread, if any
    run = attach_studio_fields(run, match=match)
    return sanitize_json(run)
