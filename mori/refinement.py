"""Counterexample-guided hypothesis refinement.

The loop is deliberately conservative and bounded:

1. Classify failures from real independent-validation counterexamples.
2. Propose contract narrowing (preconditions/assumptions/obligations) — never
   generated code.
3. Re-run typed search under the narrowed operator exclusion/requirement
   constraints.
4. Execute and validate the refined candidates in the isolated worker against
   old (visible), new (holdout) and adversarial cases via ``ProofLab``.
5. Record a child hypothesis with parent lineage. Only empirical evidence can
   mark the refinement ``VERIFIED``.

No failure is hidden: if every refined candidate fails or no candidate can be
built, the child stays ``NEEDS_MORE_EVIDENCE`` or ``REJECTED`` with its real
counterexamples.
"""

from __future__ import annotations

import copy
import datetime as dt
from dataclasses import dataclass, field, replace
from typing import Any, Sequence

from .core import Registry
from .hypotheses import (
    Hypothesis,
    HypothesisContract,
    sha256_value,
)
from .planner import Plan

# Runtime import kept local-friendly; PlanEvaluation lives in adversary.
from .core import Port

FAILURE_CLASSES = (
    "contract_violation",
    "constraint_violation",
    "optimality_gap",
    "statistical_significance_error",
    "missing_capability",
    "execution_failure",
    "evidence_mismatch",
    "semantic_mismatch",
    "unknown",
)


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class RefinementLimits:
    max_iterations: int = 2
    max_children: int = 2
    max_candidates: int = 10
    max_excluded_ops: int = 6

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_iterations": self.max_iterations,
            "max_children": self.max_children,
            "max_candidates": self.max_candidates,
            "max_excluded_ops": self.max_excluded_ops,
        }


@dataclass(frozen=True)
class FailureClassification:
    failure_class: str
    description: str
    obligations: tuple[str, ...] = ()
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "failure_class": self.failure_class,
            "description": self.description,
            "obligations": list(self.obligations),
            "evidence": copy.deepcopy(self.evidence),
        }


@dataclass(frozen=True)
class ContractAmendment:
    field: str
    action: str
    value: str
    rationale: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "field": self.field,
            "action": self.action,
            "value": self.value,
            "rationale": self.rationale,
        }


def _failure_text(failure: dict[str, Any]) -> str:
    bits = [str(failure.get("error_type") or "")]
    bits.extend(str(x) for x in failure.get("failed_checks") or [])
    bits.extend(str(x) for x in failure.get("counterexamples") or [])
    bits.append(str(failure.get("metrics") or ""))
    return " ".join(bits).lower()


def classify_failure(failure: dict[str, Any] | None) -> FailureClassification:
    """Classify a real failure record into a refinement-relevant category."""
    if not failure:
        return FailureClassification("unknown", "No failure record was supplied.")

    text = _failure_text(failure)
    error_type = str(failure.get("error_type") or "")
    obligations: list[str] = []
    evidence = {
        "case_id": failure.get("case_id"),
        "suite": failure.get("suite"),
        "error_type": failure.get("error_type"),
        "failed_checks": list(failure.get("failed_checks") or []),
        "counterexamples": list(failure.get("counterexamples") or [])[:5],
    }

    def has(*needles: str) -> bool:
        return any(n in text for n in needles)

    if (error_type in ("SandboxError", "sandbox_timeout", "sandbox_crash", "sandbox_spawn_failed") or has("worker crashed", "worker exceeded", "timeout while executing")) and error_type != "PreconditionError":
        return FailureClassification(
            "execution_failure",
            "The candidate did not complete safely in the isolated worker.",
            ("execution_observability",),
            evidence,
        )
    failed_check_names = " ".join(str(x).lower() for x in (failure.get("failed_checks") or []))
    if (
        any(k in failed_check_names for k in ("reproduc", "hash", "evidence_consistency", "version_mismatch"))
        or "hash mismatch" in text
        or "not reproducible" in text
        or "reproducibility mismatch" in text
    ):
        return FailureClassification(
            "evidence_mismatch",
            "Evidence/reproducibility checks disagreed with the candidate output.",
            ("evidence_consistency",),
            evidence,
        )
    if has("suboptimal", "not optimal", "optimal", "objective", "gain", "total value", "higher cost", "worse"):
        obligations.append("global_objective_optimality")
        return FailureClassification(
            "optimality_gap",
            "The candidate satisfies basic feasibility but misses the goal's optimality obligation.",
            tuple(obligations),
            evidence,
        )
    if has("p-value", "p_value", "significan", "calibrat", "surrogate", "false positive"):
        obligations.append("calibrated_statistical_test")
        return FailureClassification(
            "statistical_significance_error",
            "The candidate uses an uncalibrated statistic where the goal requires calibrated significance evidence.",
            tuple(obligations),
            evidence,
        )
    if has("terminal", "reserve", "cap", "feasible", "feasibility", "violat", "power limit", "soc", "constraint") or error_type == "PreconditionError":
        obligations.append("all_declared_constraints_across_horizon")
        return FailureClassification(
            "constraint_violation",
            "The candidate violates a declared feasibility constraint or precondition.",
            tuple(obligations),
            evidence,
        )
    if error_type == "PreconditionError" or has("missing required", "precondition"):
        obligations.append("declared_preconditions")
        return FailureClassification(
            "contract_violation",
            "The candidate's contract precondition was not met by the scenario.",
            tuple(obligations),
            evidence,
        )
    if has("no candidate", "no plan", "unsupported", "no viable"):
        return FailureClassification(
            "missing_capability",
            "No plan satisfying the goal could be built from the available contracts.",
            ("capability_path",),
            evidence,
        )
    return FailureClassification(
        "semantic_mismatch",
        "Independent validation rejected the candidate output against the goal's stated obligations.",
        ("goal_semantics",),
        evidence,
    )


def propose_amendments(classification: FailureClassification) -> list[ContractAmendment]:
    """Map a failure classification to explicit contract narrowing proposals."""
    out: list[ContractAmendment] = []
    fc = classification.failure_class
    if fc == "optimality_gap":
        out.append(
            ContractAmendment(
                "preconditions",
                "add",
                "candidate must optimise the declared objective globally, not by a local/greedy rule",
                "Independent validation found a feasible output that missed the optimality obligation.",
            )
        )
        out.append(
            ContractAmendment(
                "assumptions",
                "add",
                "algorithmic guarantee covers the full feasible set and objective stated by the goal",
                "Narrowing the contract rules out heuristic operators that only bound or approximate the objective.",
            )
        )
        out.append(
            ContractAmendment(
                "required_capability_terms",
                "require",
                "optimal|exact|dynamic programming|knapsack|exhaustive",
                "The refined candidate must carry a global/exact capability, not just local feasibility.",
            )
        )
    elif fc == "statistical_significance_error":
        out.append(
            ContractAmendment(
                "preconditions",
                "add",
                "inferential claims must be calibrated against the declared null via an explicit surrogate/permutation test",
                "Independent validation rejected effect-size-only or threshold-only decisions.",
            )
        )
        out.append(
            ContractAmendment(
                "required_capability_terms",
                "require",
                "surrogate|permutation|calibrat|significance|p-value|significan",
                "The refined contract requires a calibrated test operator in the plan.",
            )
        )
    elif fc in ("constraint_violation", "contract_violation"):
        out.append(
            ContractAmendment(
                "preconditions",
                "add",
                "every declared feasibility constraint must hold across the full scenario horizon and all states",
                "Independent validation or sandbox execution found a constraint/precondition violation.",
            )
        )
        out.append(
            ContractAmendment(
                "assumptions",
                "add",
                "the selected operator enforces hard constraints rather than myopic thresholds",
                "Narrowing excludes the failed heuristic behaviour from the refined contract.",
            )
        )
        out.append(
            ContractAmendment(
                "required_capability_terms",
                "require",
                "optimal|exact|feasible|lattice|control problem|dynamic programming|global",
                "The refined plan must provide a global/feasible guarantee rather than a threshold rule.",
            )
        )
    elif fc == "execution_failure":
        out.append(
            ContractAmendment(
                "preconditions",
                "add",
                "candidate must execute inside the isolated worker within resource limits",
                "The previous candidate did not complete under the sandbox limits.",
            )
        )
    elif fc == "evidence_mismatch":
        out.append(
            ContractAmendment(
                "preconditions",
                "add",
                "output evidence must be deterministic and hash-consistent across fresh workers",
                "Replay/evidence mismatch must be resolved before a capability claim.",
            )
        )
    elif fc == "missing_capability":
        out.append(
            ContractAmendment(
                "limitations",
                "add",
                "no typed path to the goal exists with the current contract library",
                "Refinement cannot invent an unregistered capability; the hypothesis needs a registered adapter or more evidence.",
            )
        )
    else:
        out.append(
            ContractAmendment(
                "limitations",
                "add",
                "goal obligations require narrower contract documentation before further tests",
                "The failure did not map to an automated narrowing rule; keep the claim unverified.",
            )
        )
    out.append(
        ContractAmendment(
            "limitations",
            "add",
            "refinement scope is the declared deterministic suites (visible, holdout, adversarial) and the current library",
            "No refinement generalises beyond evidence actually executed and validated.",
        )
    )
    return out


def attribute_failed_operators(plan: dict[str, Any], registry: Registry, classification: FailureClassification, *, limit: int = 6) -> list[str]:
    """Choose operators to exclude based on contract metadata and the failure class."""
    fc = classification.failure_class
    keyword_sets: dict[str, tuple[str, ...]] = {
        "optimality_gap": ("greedy", "heuristic", "density", "approx", "top-k", "rank"),
        "statistical_significance_error": ("threshold", "shortcut", "heuristic"),
        "constraint_violation": ("greedy", "threshold", "myopic", "heuristic"),
        "contract_violation": ("greedy", "threshold", "heuristic"),
        "semantic_mismatch": ("exact_duplicate", "approx", "heuristic"),
        "missing_capability": (),
    }
    keywords = keyword_sets.get(fc, ("greedy", "heuristic", "threshold", "approx"))
    scored: list[tuple[int, int, str]] = []
    nodes = plan.get("nodes") or []
    for idx, node in enumerate(nodes):
        op_key = str(node.get("op_key") or "")
        try:
            op = registry.operator(op_key)
            comp = registry.get(op.component_id)
        except KeyError:
            continue
        text = " ".join(
            [
                op_key,
                op.summary,
                op.contribution,
                " ".join(comp.tags),
                " ".join(comp.failure_modes),
                str(op.guarantee),
            ]
        ).lower()
        score = sum(1 for kw in keywords if kw in text)
        if score > 0:
            scored.append((score, -idx, op.component_id))
    # Prefer matching keywords; break ties by later stage (downstream decision) then id.
    scored.sort(reverse=True)
    chosen: list[str] = []
    for _, _, cid in scored:
        if cid not in chosen:
            chosen.append(cid)
    if not chosen:
        # Single-node plans clearly attribute to that operator; multi-node plans need evidence.
        if len(nodes) == 1:
            try:
                chosen.append(registry.operator(str(nodes[0]["op_key"])).component_id)
            except KeyError:
                pass
    return chosen[:limit]


def _goal_contract(goal: Any) -> HypothesisContract:
    return HypothesisContract(
        inputs=tuple(Port(p.key, p.type, f"goal input {p.key}") for p in goal.inputs),
        outputs=tuple(Port(p.key, p.type, f"goal output {p.key}") for p in goal.outputs),
        effects=("goal_satisfied",),
        guarantee="all declared goal obligations on visible, holdout and adversarial suites",
        input_contract="; ".join(f"{p.key}: {p.type}" for p in goal.inputs),
        output_contract="; ".join(f"{p.key}: {p.type}" for p in goal.outputs),
    )


def candidate_parent_hypothesis(goal: Any, ev: Any, classification: FailureClassification) -> Hypothesis:
    """Create the rejected candidate hypothesis that a refinement descends from."""
    hid = "hyp_candidate_" + ev.digest[:12]
    contract = _goal_contract(goal)
    hyp = Hypothesis(
        id=hid,
        kind="candidate_plan_hypothesis",
        title=f"Candidate plan satisfies {goal.short_title}",
        claim=f"Plan {' → '.join(ev.sequence)} satisfies every obligation of goal {goal.id}.",
        component_id=str((ev.plan.get("nodes") or [{}])[-1].get("component_id", "unknown")) if ev.plan.get("nodes") else "unknown",
        component_name=str((ev.plan.get("nodes") or [{}])[-1].get("component_id", "unknown")) if ev.plan.get("nodes") else "unknown",
        role_id="surface_candidate" if not ev.latent_ops else "latent_candidate",
        role_name="planner candidate plan",
        contract=contract,
        rationale="Created from an actual planner-proposed candidate plan for refinement lineage.",
        provenance={
            "generated_by": "mori.refinement/v1",
            "method": "candidate_plan_evidence",
            "plan_digest": ev.digest,
            "sequence": list(ev.sequence),
            "failed_checks": list((ev.first_failure or {}).get("failed_checks", [])),
        },
        assumptions=["candidate plan was proposed by the typed planner and executed in the isolated worker"],
        limitations=["This candidate failed independent validation; it is not a verified capability."],
        tests=[
            {
                "name": "candidate_execution",
                "kind": "empirical_candidate_execution",
                "empirical": True,
                "passed": False,
                "passed_count": int(ev.agg.get("passed_count", 0)),
                "total": int(ev.agg.get("total", 0)),
                "plan_digest": ev.digest,
                "plan_sequence": list(ev.sequence),
                "recorded_at": _now_iso(),
            }
        ],
        counterexamples=[copy.deepcopy(ev.first_failure)] if ev.first_failure else [],
    )
    hyp.transition("TYPE_CHECKED", reason="Goal input/output contract well-typed")
    hyp.transition("TESTING", reason="Candidate plan was executed and validated in the isolated worker", evidence={"empirical": True, "plan_digest": ev.digest})
    hyp.transition(
        "REJECTED",
        reason=f"Independent validation failed ({(ev.first_failure or {}).get('counterexamples', ['unknown'])[:1]})",
        evidence={"empirical": True, "failure_class": classification.failure_class, "plan_digest": ev.digest},
    )
    hyp.evidence_strength = "empirical_failed"
    hyp.evidence_version = 1
    hyp.confidence = 0.0
    hyp.confidence_basis = "Candidate failed independent validation; confidence is 0.0."
    return hyp


def _contract_matches_terms(plan: Any, registry: Registry, required_terms: list[str]) -> bool:
    if not required_terms:
        return True
    # Amend values like "a|b|c" are stored as one string; split on |.
    expanded: list[str] = []
    for t in required_terms:
        expanded.extend(part.strip().lower() for part in t.split("|") if part.strip())
    if not expanded:
        return True
    if isinstance(plan, Plan):
        nodes = list(plan.nodes)
    elif isinstance(plan, dict):
        nodes = list(plan.get("nodes") or [])
    else:
        nodes = []
    for node in nodes:
        op_key = node.op_key if hasattr(node, "op_key") else str(node.get("op_key") or "")
        try:
            op = registry.operator(op_key)
            comp = registry.get(op.component_id)
        except KeyError:
            continue
        text = " ".join([op.guarantee, op.summary, op.rationale, op.contribution, " ".join(comp.tags), comp.summary]).lower()
        if any(term in text for term in expanded):
            return True
    return False


def _apply_amendments(contract: HypothesisContract, amendments: Sequence[ContractAmendment]) -> HypothesisContract:
    pre = list(contract.preconditions)
    assumptions = list(contract.assumptions)
    guarantee = contract.guarantee
    for am in amendments:
        if am.field == "preconditions" and am.value not in pre:
            pre.append(am.value)
        elif am.field == "assumptions" and am.value not in assumptions:
            assumptions.append(am.value)
        elif am.field == "guarantee":
            guarantee = am.value
    return replace(contract, preconditions=tuple(pre), assumptions=tuple(assumptions), guarantee=guarantee)


def _suite_split_counts(ev: Any) -> dict[str, Any]:
    suites = ev.agg.get("suites") or {}
    out: dict[str, Any] = {}
    mapping = {"old_visible": "visible", "new_holdout": "holdout", "adversarial": "adversarial"}
    for label, suite in mapping.items():
        info = suites.get(suite) or {"passed": 0, "total": 0}
        out[label] = {
            "passed": int(info.get("passed", 0)),
            "total": int(info.get("total", 0)),
            "fully_passed": bool(info.get("passed", 0) == info.get("total", 0) and info.get("total", 0) > 0),
        }
    return out


def refine_failed_candidate(
    parent: Hypothesis,
    goal: Any,
    registry: Registry,
    failed_eval: Any,
    lab: Any,
    classification: FailureClassification,
    amendments: Sequence[ContractAmendment],
    *,
    limits: RefinementLimits,
    iteration: int = 1,
) -> tuple[Hypothesis, dict[str, Any]]:
    """Run one bounded refinement iteration for a failed candidate evaluation."""
    from .planner import discover

    attributed = attribute_failed_operators(failed_eval.plan, registry, classification, limit=limits.max_excluded_ops)
    required_terms = [am.value for am in amendments if am.field == "required_capability_terms"]
    child_id = "hyp_refined_" + sha256_value(
        {
            "parent": parent.id,
            "failed_digest": failed_eval.digest,
            "amendments": [a.to_dict() for a in amendments],
            "iteration": iteration,
        }
    )[:12]
    narrowed = _apply_amendments(_goal_contract(goal), amendments)
    child = Hypothesis(
        id=child_id,
        kind="refined_contract_hypothesis",
        title=f"Refined: {goal.short_title} with narrowed contract",
        claim=(
            f"Under narrowed preconditions ({'; '.join(narrowed.preconditions[:2])}), a plan satisfying all "
            f"obligations of goal {goal.id} passes visible, holdout and adversarial validation."
        ),
        component_id=parent.component_id,
        component_name=parent.component_name,
        role_id="refined_candidate",
        role_name="counterexample-refined plan",
        contract=narrowed,
        rationale=(
            f"Derived from counterexample classification {classification.failure_class}. "
            f"Previously failed candidate {failed_eval.digest[:12]} was excluded along with attributed operator(s) "
            f"{', '.join(attributed) or '(none)'}; candidates must satisfy the narrowed contract and all suites."
        ),
        provenance={
            "generated_by": "mori.refinement/v1",
            "method": "bounded_counterexample_guided_refinement",
            "parent_hypothesis_id": parent.id,
            "parent_plan_digest": failed_eval.digest,
            "iteration": iteration,
            "failure_classification": classification.to_dict(),
            "amendments": [a.to_dict() for a in amendments],
            "attributed_operators_excluded": attributed,
            "required_capability_terms": required_terms,
        },
        assumptions=list(narrowed.assumptions),
        limitations=[],
        version=parent.version + 1,
        parent_id=parent.id,
    )
    child.transition("TYPE_CHECKED", reason="Narrowed contract retains typed goal inputs/outputs")
    child.transition("TESTING", reason="Searching and validating refined candidates on old, new and adversarial suites", evidence={"empirical": True, "iteration": iteration})

    record: dict[str, Any] = {
        "child_hypothesis_id": child.id,
        "parent_hypothesis_id": parent.id,
        "iteration": iteration,
        "failure_classification": classification.to_dict(),
        "amendments": [a.to_dict() for a in amendments],
        "attributed_operators_excluded": attributed,
        "required_capability_terms": required_terms,
        "iterations_used": iteration,
        "limits": limits.to_dict(),
        "status": "testing",
        "candidates": [],
    }

    if iteration > limits.max_iterations:
        record["status"] = "limit_reached"
        child.limitations.append("Refinement iteration limit reached; no further candidates were searched.")
        child.transition("NEEDS_MORE_EVIDENCE", reason="Iteration limit reached before refinement completed")
        record["child"] = child.to_dict()
        return child, record

    search = discover(
        registry,
        goal.inputs,
        goal.outputs,
        include_latent=True,
        excluded_ops=attributed,
        max_candidates=limits.max_candidates,
    )
    raw_candidates = [c for c in search.candidates if c.sequence != tuple(failed_eval.sequence)]
    # Also exclude exact failed digest.
    filtered = []
    for c in raw_candidates:
        from .adversary import plan_digest

        if plan_digest(c.plan.to_dict()) != failed_eval.digest:
            filtered.append(c)
    term_matches = [c for c in filtered if _contract_matches_terms(c.plan, registry, required_terms)] if required_terms else filtered
    candidates = term_matches if term_matches else filtered
    record["search"] = {
        "elapsed_ms": search.stats.elapsed_ms,
        "states_expanded": search.stats.states_expanded,
        "candidates_found": search.stats.candidates_found,
        "candidates_considered": len(candidates),
        "term_filter_applied": bool(required_terms and term_matches),
        "term_filter_fallback": bool(required_terms and not term_matches and filtered),
    }

    if not candidates:
        child.limitations.append("No refined candidate plan survived contract narrowing in the declared library.")
        child.transition(
            "NEEDS_MORE_EVIDENCE",
            reason="Contract narrowing produced no candidate plan; a new adapter/capability is needed.",
        )
        child.evidence_strength = "static_analysis+search"
        record["status"] = "no_candidate"
        record["child"] = child.to_dict()
        return child, record

    evals = lab.evaluate_many(candidates)
    record["candidates"] = [
        {
            "digest": e.digest,
            "sequence": list(e.sequence),
            "verified": bool(e.verified),
            "passed": int(e.agg.get("passed_count", 0)),
            "total": int(e.agg.get("total", 0)),
            "splits": _suite_split_counts(e),
            "first_failure": copy.deepcopy(e.first_failure),
        }
        for e in evals
    ]
    verified = [e for e in evals if e.verified]
    if verified:
        ev = next((e for e in verified if _contract_matches_terms(e.plan, registry, required_terms)), verified[0]) if required_terms else verified[0]
        splits = _suite_split_counts(ev)
        test_record = {
            "name": f"refinement:{goal.id}:iteration-{iteration}",
            "kind": "empirical_refinement_execution",
            "empirical": True,
            "goal_id": goal.id,
            "passed": True,
            "passed_count": int(ev.agg.get("passed_count", 0)),
            "total": int(ev.agg.get("total", 0)),
            "pass_rate": float(ev.agg.get("pass_rate", 0.0)),
            "splits": splits,
            "all_splits_passed": all(v["fully_passed"] for v in splits.values()),
            "plan_digest": ev.digest,
            "plan_sequence": list(ev.sequence),
            "sandbox_ok": bool(ev.worker_meta.get("sandbox_ok")),
            "recorded_at": _now_iso(),
        }
        child.tests.append(test_record)
        child.evidence_version += 1
        child.evidence_strength = "empirical_all_suites" if test_record["all_splits_passed"] else "empirical_partial"
        child.confidence = float(ev.agg.get("pass_rate", 0.0))
        child.confidence_calibrated = False
        child.confidence_basis = (
            f"Deterministic pass rate ({ev.agg.get('passed_count')}/{ev.agg.get('total')}) on old visible + new holdout "
            "+ adversarial suites; uncalibrated as a universal probability."
        )
        child.limitations.append("Refinement is validated only on the declared deterministic suites for this goal and library.")
        child.transition(
            "VERIFIED",
            reason=(
                f"Refined candidate {ev.digest[:12]} passed visible {splits['old_visible']['passed']}/{splits['old_visible']['total']}, "
                f"holdout {splits['new_holdout']['passed']}/{splits['new_holdout']['total']}, "
                f"adversarial {splits['adversarial']['passed']}/{splits['adversarial']['total']}"
            ),
            evidence={"empirical": True, "digest": ev.digest, "splits": splits},
        )
        record["status"] = "verified"
        record["verified_plan"] = {
            "digest": ev.digest,
            "sequence": list(ev.sequence),
            "splits": splits,
            "sandbox_ok": bool(ev.worker_meta.get("sandbox_ok")),
        }
    else:
        first = next((e.first_failure for e in evals if e.first_failure), None)
        child.tests.append(
            {
                "name": f"refinement:{goal.id}:iteration-{iteration}",
                "kind": "empirical_refinement_execution",
                "empirical": True,
                "goal_id": goal.id,
                "passed": False,
                "passed_count": max((int(e.agg.get("passed_count", 0)) for e in evals), default=0),
                "total": max((int(e.agg.get("total", 0)) for e in evals), default=0),
                "splits": _suite_split_counts(evals[0]),
                "recorded_at": _now_iso(),
            }
        )
        if first:
            child.counterexamples.append({"iteration": iteration, "first_failure": copy.deepcopy(first)})
        child.evidence_strength = "empirical_failed"
        child.transition(
            "REJECTED",
            reason=f"All {len(evals)} refined candidate(s) failed independent validation; counterexamples retained.",
            evidence={"empirical": True, "first_failure": first},
        )
        record["status"] = "rejected"
    record["child"] = child.to_dict()
    return child, record


def refine_evaluations(
    goal: Any,
    registry: Registry,
    lab: Any,
    evals: Sequence[Any],
    *,
    run_id: str | None = None,
    limits: RefinementLimits | None = None,
) -> dict[str, Any]:
    """Build a refinement report for all rejected evaluations in a discovery run."""
    limits = limits or RefinementLimits()
    rejected = [e for e in evals if not e.verified]
    report: dict[str, Any] = {
        "schema": "mori.refinement.v1",
        "run_id": run_id,
        "goal_id": goal.id,
        "limits": limits.to_dict(),
        "failures_classified": [],
        "proposals": [],
        "child_hypotheses": [],
        "note": "Refinements narrow contracts and rerun search/validation; no generated code and no verification by types.",
    }
    children_created = 0
    for ev in rejected:
        if children_created >= limits.max_children:
            report["failures_classified"].append(
                {
                    "plan_digest": ev.digest,
                    "sequence": list(ev.sequence),
                    "failure_classification": None,
                    "deferred": "max_children limit reached",
                }
            )
            continue
        cls = classify_failure(ev.first_failure)
        report["failures_classified"].append(
            {
                "plan_digest": ev.digest,
                "sequence": list(ev.sequence),
                "passed": int(ev.agg.get("passed_count", 0)),
                "total": int(ev.agg.get("total", 0)),
                "failure_classification": cls.to_dict(),
            }
        )
        amendments = propose_amendments(cls)
        parent = candidate_parent_hypothesis(goal, ev, cls)
        child, record = refine_failed_candidate(
            parent,
            goal,
            registry,
            ev,
            lab,
            cls,
            amendments,
            limits=limits,
            iteration=1,
        )
        report["proposals"].append(record)
        report["child_hypotheses"].append(child.to_dict())
        children_created += 1
    return report


__all__ = [
    "FAILURE_CLASSES",
    "ContractAmendment",
    "FailureClassification",
    "RefinementLimits",
    "attribute_failed_operators",
    "candidate_parent_hypothesis",
    "classify_failure",
    "propose_amendments",
    "refine_evaluations",
    "refine_failed_candidate",
]
