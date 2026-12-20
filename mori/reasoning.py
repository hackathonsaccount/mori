"""Interpretation layer: goal understanding, requirement decomposition, explanations.

This module is deliberately separated from the proof lab. Everything here is
deterministic, local, and rule-based; it never executes plans and never
certifies a result. Its output is an *interpretation* that the user can inspect,
not evidence. All evidence claims come from the search, execution and
adversarial proof pipeline in ``pipeline.py`` / ``adversary.py``.

If a learned model is ever added, it plugs in behind the same boundary: the
model may interpret a goal or suggest hypotheses, but it cannot mark a
candidate verified or issue a certificate. That separation is enforced by the
pipeline shape, not by convention.
"""

from __future__ import annotations

from typing import Any

from .goals import goal_summary, resolve_goal

PROVIDER = "deterministic-local"
REASONING_DISCLAIMER = (
    "Goal interpretation is deterministic and rule-based. It explains the contract and decomposes "
    "requirements; it never certifies or verifies a capability."
)

# Per-goal requirement templates. ``checks`` are the real names emitted by the
# independent goal oracle in ``mori/goals/*.py``; linking to them lets the UI
# show whether each requirement passed on the actual recorded tests.
GOAL_REQUIREMENTS: dict[str, list[dict[str, Any]]] = {
    "energy": [
        {
            "id": "req-feasible",
            "title": "Stay physically feasible every hour",
            "plain": "The battery can only charge or discharge so fast, must stay between empty and full, and the site can never draw more than its grid cap.",
            "technical": "Import ∈ [0, cap]; charge/discharge power and state-of-charge bounds hold for every hour of the schedule.",
            "kind": "behaviour",
            "checks": ["physical_feasibility", "setpoint_count"],
            "node_hints": ["battery_control_model", "simulate_battery"],
        },
        {
            "id": "req-optimal",
            "title": "Keep the bill close to the true optimum",
            "plain": "The schedule should cost nearly as little as the best possible schedule the contract allows.",
            "technical": "Total energy cost within the policy tolerance of the true MILP optimum, with terminal SoC ≥ initial SoC.",
            "kind": "behaviour",
            "checks": ["optimality_vs_milp"],
            "node_hints": ["compile_objective_lattice", "viterbi_decode", "realize_battery_schedule"],
        },
        {
            "id": "req-outputs",
            "title": "Return a schedule and its feasibility certificate",
            "plain": "You get back an hourly charge/discharge plan plus a certificate that checks it.",
            "technical": "Output ports: schedule ∈ Schedule<Battery> and certificate ∈ ScheduleCertificate<Battery>; the certificate must agree with the schedule.",
            "kind": "output",
            "checks": ["schedule_present", "certificate_present", "certificate_consistent", "final_answer_usable"],
            "node_hints": ["realize_battery_schedule", "certify_battery_schedule"],
        },
    ],
    "features": [
        {
            "id": "req-budget",
            "title": "Never exceed the acquisition budget",
            "plain": "The features you pick must fit inside the money available — no overspending.",
            "technical": "Σ cost ≤ budget for the selected feature set; costs are integers on the acquisition contract.",
            "kind": "behaviour",
            "checks": ["within_budget", "known_features_only", "no_duplicates"],
            "node_hints": ["selection_problem_builder", "knapsack_cargo_planner", "realize_feature_selection"],
        },
        {
            "id": "req-gain",
            "title": "Maximise total information gain",
            "plain": "Among all combinations that fit the budget, choose the one that gives the most information.",
            "technical": "Σ gain equals the true maximum over every budget-feasible subset (optimality, not a greedy heuristic).",
            "kind": "behaviour",
            "checks": ["optimal_information_gain"],
            "node_hints": ["selection_problem_builder", "knapsack_cargo_planner", "realize_feature_selection"],
        },
        {
            "id": "req-outputs",
            "title": "Return the panel and a budget certificate",
            "plain": "You get the chosen feature set with a certificate showing its cost and gain balance.",
            "technical": "Output ports: feature_set ∈ FeatureSet<Churn> and certificate ∈ SelectionCertificate<Churn>, with consistent totals.",
            "kind": "output",
            "checks": ["feature_set_present", "certificate_present", "certificate_consistent", "feature_set_totals_consistent"],
            "node_hints": ["realize_feature_selection", "evaluate_feature_selection"],
        },
    ],
    "sensors": [
        {
            "id": "req-align",
            "title": "Align and clean both sensor channels",
            "plain": "The two recordings arrive messy: uneven timestamps, gaps, drift and different noise levels. They need to be put on the same footing first.",
            "technical": "Resample jittered timestamps, fill gaps, linearly detrend, and z-score both channels before measuring association.",
            "kind": "behaviour",
            "checks": ["evidence_consistent_with_raw_data"],
            "node_hints": ["sensor_resampler", "sensor_linear_detrend", "sensor_zscore"],
        },
        {
            "id": "req-significance",
            "title": "Decide honestly whether the coupling is real",
            "plain": "Say coupled or not, using a test that accounts for checking many possible lags so noise does not look like a discovery.",
            "technical": "Coupled/not-coupled decision with a calibrated p-value against a multiple-lag-aware circular-shift null.",
            "kind": "behaviour",
            "checks": ["decision_matches_ground_truth", "calibrated_significance", "decision_well_formed"],
            "node_hints": ["cross_correlate_sensors", "circular_shift_coupling_test"],
        },
        {
            "id": "req-lag",
            "title": "Report the lag when the channels are coupled",
            "plain": "If the channels really move together, say by how many samples one is shifted.",
            "technical": "Lag estimate in samples (and seconds) when coupled; the lag estimate must match the signal's actual shift.",
            "kind": "behaviour",
            "checks": ["lag_estimate"],
            "node_hints": ["cross_correlate_sensors"],
        },
        {
            "id": "req-outputs",
            "title": "Return a usable diagnosis report",
            "plain": "The answer comes back as a readable report, including the decision and its evidence.",
            "technical": "Output port: report ∈ CouplingDiagnosis<Sensor>, well-formed and consistent with the raw data.",
            "kind": "output",
            "checks": ["report_present", "final_answer_usable"],
            "node_hints": ["compose_coupling_report"],
        },
    ],
    "audit": [
        {
            "id": "req-normalise",
            "title": "Put the messy ledger on a common footing",
            "plain": "Vendor names, dates, amounts and currencies are inconsistent. They must be cleaned up before payments can be compared.",
            "technical": "Normalise vendor aliases, dates, amounts and currencies before candidate payment-pair generation.",
            "kind": "behaviour",
            "checks": ["exact_policy_recovery"],
            "node_hints": ["ledger_normalizer", "payment_pair_generator", "payment_pair_scorer"],
        },
        {
            "id": "req-groups",
            "title": "Apply the duplicate policy and find suspect groups",
            "plain": "Group the payments that the policy says are duplicates — catching missed duplicates without flagging unrelated payments.",
            "technical": "Group exactly the payments connected by policy-qualified duplicate links; retain the earliest payment per group; no false or missed groups.",
            "kind": "behaviour",
            "checks": ["exact_policy_recovery", "no_false_groups", "no_missed_groups", "groups_well_formed"],
            "node_hints": ["duplicate_policy_classifier", "union_find_components"],
        },
        {
            "id": "req-totals",
            "title": "Total the recoverable amount",
            "plain": "Add up how much money can be recovered and make sure the summary matches the groups.",
            "technical": "Recoverable total equals the sum of non-earliest payments in reported groups; counts and flagged ids are consistent.",
            "kind": "behaviour",
            "checks": ["amounts_consistent", "summary_fields_consistent"],
            "node_hints": ["compose_audit_report"],
        },
        {
            "id": "req-outputs",
            "title": "Return the audit report",
            "plain": "The answer arrives as a report listing the suspect payment groups and the recoverable total.",
            "technical": "Output port: report ∈ AuditReport<Payments>, present and usable.",
            "kind": "output",
            "checks": ["report_present", "final_answer_usable", "report_present"],
            "node_hints": ["compose_audit_report"],
        },
    ],
}

PLAIN_WHAT_HAPPENS = {
    "energy": (
        "MORI looks for a chain of existing tools that turns your load, tariff, battery and policy files into an hourly "
        "battery schedule that keeps the site under its grid cap and keeps the bill near the true minimum. On the way it "
        "discovers that a route-planning tool already contains the right optimisation shape for choosing a battery schedule."
    ),
    "features": (
        "MORI looks for a chain of existing tools that reads a feature catalogue and a budget, then picks the combination "
        "of features with the most information that fits the budget. Along the way it reuses a cargo-loading planner as a "
        "budgeted selection solver."
    ),
    "sensors": (
        "MORI looks for a chain of existing tools that cleans two messy sensor recordings, measures their lagged "
        "correlation, tests whether that correlation is statistically real, and writes a diagnosis report."
    ),
    "audit": (
        "MORI looks for a chain of existing tools that normalises a messy payments ledger, scores candidate duplicate "
        "pairs, applies the duplicate policy, groups linked payments, and totals what can be recovered."
    ),
}


def _ports(goal: Any, key: str) -> list[dict[str, Any]]:
    return [
        {
            "key": p.key,
            "type": str(p.type),
            "qualities": list(p.qualities),
            "title": p.key.replace("_", " "),
            "plain": f"Provide the {p.key.replace('_', ' ')} input ({p.type}).",
        }
        for p in getattr(goal, key)
    ]


def base_interpretation(goal_id: str, request: str = "", match: dict[str, Any] | None = None) -> dict[str, Any]:
    """Produce an inspectable interpretation of a request against a goal contract."""
    goal = resolve_goal(goal_id)
    summary = goal_summary(goal)
    is_core_goal = goal_id in GOAL_REQUIREMENTS
    original = (request or "").strip() or goal.question
    inputs = _ports(goal, "inputs")
    outputs = _ports(goal, "outputs")
    requirements: list[dict[str, Any]] = []

    for port in inputs:
        requirements.append(
            {
                "id": f"input:{port['key']}",
                "title": f"Input · {port['title']}",
                "plain": port["plain"],
                "technical": f"Typed input port `{port['key']}` : `{port['type']}` (qualities: {', '.join(port['qualities']) or 'none declared'}).",
                "kind": "input",
                "checks": [],
                "node_hints": [],
                "port": port["key"],
            }
        )
    if is_core_goal:
        for req in GOAL_REQUIREMENTS.get(goal_id, []):
            requirements.append(
                {
                    **req,
                    "checks": list(dict.fromkeys(req.get("checks", []))),
                    "node_hints": list(req.get("node_hints", [])),
                }
            )
    else:
        requirements.append(
            {
                "id": "req-outputs",
                "title": "Satisfy the declared contract and independent oracle on every case",
                "plain": "Return the required outputs, matching the goal's independent reference oracle across every declared case.",
                "technical": (
                    "Output ports: "
                    + ", ".join(f"`{p.key}` ∈ `{p.type}`" for p in goal.outputs)
                    + "; validated by the goal's independent oracle."
                ),
                "kind": "output",
                "checks": [f"{p.key}_matches_oracle" for p in goal.outputs],
                "node_hints": [],
            }
        )

    edges: list[dict[str, str]] = []
    if not is_core_goal:
        for inp in inputs:
            edges.append({"from": f"input:{inp['key']}", "to": "req-outputs", "label": "typed input"})
    for inp in inputs:
        if is_core_goal:
            edges.append({"from": f"input:{inp['key']}", "to": "req-outputs" if goal_id in ("audit", "sensors") else "req-feasible" if goal_id == "energy" else "req-budget", "label": "feeds"})
    # Make the requirement graph reflect real logical dependencies in each goal.
    if goal_id == "energy":
        edges = [
            {"from": "input:load", "to": "req-feasible", "label": "load profile must respect the cap"},
            {"from": "input:tariff", "to": "req-optimal", "label": "prices shape the optimal schedule"},
            {"from": "input:battery", "to": "req-feasible", "label": "power and capacity limits"},
            {"from": "input:policy", "to": "req-optimal", "label": "cap, reserve and tolerance rules"},
            {"from": "req-feasible", "to": "req-outputs", "label": "schedule must be feasible"},
            {"from": "req-optimal", "to": "req-outputs", "label": "costness is certified"},
        ]
    elif goal_id == "features":
        edges = [
            {"from": "input:features", "to": "req-gain", "label": "candidate gains and costs"},
            {"from": "input:policy", "to": "req-budget", "label": "budget ceiling"},
            {"from": "req-budget", "to": "req-gain", "label": "optimise within budget"},
            {"from": "req-budget", "to": "req-outputs", "label": "panel must fit"},
            {"from": "req-gain", "to": "req-outputs", "label": "panel must be optimal"},
        ]
    elif goal_id == "sensors":
        edges = [
            {"from": "input:raw", "to": "req-align", "label": "two raw channels"},
            {"from": "req-align", "to": "req-significance", "label": "comparable channels first"},
            {"from": "req-significance", "to": "req-lag", "label": "lag only meaningful if coupled"},
            {"from": "req-lag", "to": "req-outputs", "label": "reported in diagnosis"},
            {"from": "req-significance", "to": "req-outputs", "label": "decision and significance"},
        ]
    elif goal_id == "audit":
        edges = [
            {"from": "input:ledger", "to": "req-normalise", "label": "raw payment rows"},
            {"from": "input:policy", "to": "req-groups", "label": "duplicate rules"},
            {"from": "req-normalise", "to": "req-groups", "label": "comparable payments"},
            {"from": "req-groups", "to": "req-totals", "label": "sum non-earliest payments"},
            {"from": "req-groups", "to": "req-outputs", "label": "reported groups"},
            {"from": "req-totals", "to": "req-outputs", "label": "recoverable total"},
        ]

    matched_terms = list((match or {}).get("matched_terms", []))
    return {
        "provider": PROVIDER,
        "disclaimer": REASONING_DISCLAIMER,
        "original_goal": original,
        "goal_id": goal.id,
        "goal_title": goal.title,
        "goal_short_title": goal.short_title,
        "family": goal.family,
        "accent": goal.accent,
        "matched_contract": {
            "id": goal.id,
            "title": goal.title,
            "question": goal.question,
            "summary": goal.summary,
            "formal_statement": goal.formal_statement,
            "expected_class": goal.expected_class,
            "confidence": (match or {}).get("confidence"),
            "matched_terms": matched_terms,
            "status": (match or {}).get("status", "selected"),
        },
        "interpretation": {
            "plain": PLAIN_WHAT_HAPPENS.get(goal.id, goal.summary),
            "technical": goal.formal_statement,
            "success_means": (
                "A candidate counts as verified only after it executes in an isolated worker and passes every visible, "
                "held-out and adversarial case judged by the goal's independent oracle. Emergence and necessity are "
                "separate claims that require the additional certificate checks."
            ),
            "boundaries": [
                (
                    "MORI only runs discovery for the four formal goal contracts with independent oracles."
                    if is_core_goal
                    else "MORI runs discovery for declared formal goal contracts with independent oracles (core goals and the extended MORI 2.0 benchmark suite)."
                ),
                "Test cases are deterministic synthetic scenarios defined by the contract; hidden expectations never reach the planner or worker.",
                f"Claims are relative to the declared {len(summary['inputs'])}-input / {len(summary['outputs'])}-output contract and the 53-component library.",
            ],
        },
        "inputs": inputs,
        "outputs": outputs,
        "requirements": requirements,
        "requirement_edges": edges,
        "assumptions": [
            "The request is matched to this formal contract by the deterministic matcher; wording outside the contract is not assumed.",
            "The component library's declared input/output types and contracts are taken at face value; the proof lab tests actual execution.",
            "Latent roles are declared in the library and must survive validation and non-necessity checks before any emergence claim is made.",
        ],
        "reasoning_steps": [
            {"step": "match", "text": f"Matched the request to the “{goal.short_title}” contract" + (f" using {len(matched_terms)} signal(s): {', '.join(matched_terms)}" if matched_terms else f" (selected contract).")},
            {"step": "decompose", "text": f"Decomposed the contract into {len(inputs)} typed input requirement(s), {len([r for r in requirements if r.get('kind') != 'input'])} behavioural/output requirement(s), and {len(outputs)} required output port(s)."},
            {"step": "handoff", "text": "Handed the typed inputs/outputs to the deterministic planner; the proof lab will decide whether any candidate actually works."},
        ],
    }


def bind_requirements(interpretation: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    """Attach recorded test outcomes to requirements. Never invents evidence."""
    out = {**interpretation, "requirements": [dict(r) for r in interpretation.get("requirements", [])]}
    candidates = run.get("candidates") or []
    primary = next((c for c in candidates if c.get("digest") == run.get("verified_candidate")), None)
    if primary is None and candidates:
        primary = candidates[0]
    out["bound_to"] = {
        "candidate_digest": primary.get("digest") if primary else None,
        "candidate_label": primary.get("label") if primary else None,
        "candidate_verified": bool(primary.get("verified")) if primary else False,
        "run_id": run.get("id"),
        "classification": run.get("classification"),
    }
    if not primary:
        for req in out["requirements"]:
            req.update({"status": "not_tested", "status_label": "Not tested", "evidence": "No candidate plan was produced for this run.", "linked_nodes": [], "failed_checks": [], "checks_seen": []})
        return out

    nodes = primary.get("nodes") or []
    plan_outputs = (primary.get("plan") or {}).get("outputs") or {}
    # Aggregate per-check outcomes across every recorded case.
    check_totals: dict[str, dict[str, Any]] = {}
    for case in primary.get("cases") or []:
        for chk in case.get("checks") or []:
            info = check_totals.setdefault(chk["name"], {"passed": 0, "total": 0, "failures": []})
            info["total"] += 1
            if chk.get("passed"):
                info["passed"] += 1
            else:
                info["failures"].append({"case_id": case.get("case_id"), "suite": case.get("suite"), "detail": chk.get("detail")})

    for req in out["requirements"]:
        linked: list[str] = []
        if req["kind"] == "input":
            key = req.get("port")
            for node in nodes:
                if any(ref == f"input:{key}" for ref in (node.get("inputs") or {}).values()):
                    linked.append(node["id"])
        elif req["kind"] == "output" and req.get("id") == "req-outputs":
            for out_key in (run.get("goal") or {}).get("outputs", []):
                k = out_key.get("key") if isinstance(out_key, dict) else out_key
                ref = plan_outputs.get(k)
                if isinstance(ref, str) and ":" in ref:
                    linked.append(ref.split(":", 1)[0])
        else:
            for node in nodes:
                op_key = node.get("op_key") or ""
                comp_id = node.get("component_id") or ""
                if any(h in op_key or h in comp_id for h in req.get("node_hints", [])):
                    linked.append(node["id"])
        linked = list(dict.fromkeys(linked))
        checks_seen = [c for c in req.get("checks", []) if c in check_totals]
        failed = []
        passed_checks = 0
        for c in checks_seen:
            info = check_totals[c]
            if info["passed"] == info["total"] and info["total"] > 0:
                passed_checks += 1
            for f in info["failures"]:
                failed.append({"check": c, **f})
        if checks_seen and not failed:
            status, label = "satisfied", "Satisfied on all recorded cases"
            evidence = f"{len(checks_seen)} linked oracle check(s) passed across all {len(primary.get('cases') or [])} recorded cases."
        elif failed:
            status, label = "violated", "Violated on at least one case"
            evidence = failed[0].get("detail") or f"Check {failed[0]['check']} failed on {failed[0]['case_id']}."
        elif req["kind"] == "input":
            consumed = bool(linked)
            status, label = ("consumed", "Consumed by the plan") if consumed else ("unresolved", "Not consumed by this plan")
            evidence = f"Plan node(s) {', '.join(linked)} read input “{req.get('port')}”." if consumed else "No node in this plan reads this input port."
        elif req["kind"] == "output" and linked:
            status, label = "produced", "Produced by the plan"
            evidence = f"Output bound to node(s) {', '.join(linked)}."
        else:
            status = "verified_by_cases" if primary.get("verified") else "not_fully_satisfied"
            label = "Covered by the validated plan" if primary.get("verified") else "Not validated"
            evidence = "The candidate passed every recorded case; this requirement has no dedicated standalone check name, so it is assessed at plan level."
        req.update(
            {
                "status": status,
                "status_label": label,
                "evidence": evidence,
                "linked_nodes": linked,
                "failed_checks": failed[:5],
                "checks_seen": checks_seen,
                "checks_passed": passed_checks,
            }
        )
    out["evidence_summary"] = {
        "candidate_label": primary.get("label"),
        "verified": primary.get("verified"),
        "passed": primary.get("passed"),
        "total": primary.get("total"),
        "satisfied_requirements": sum(1 for r in out["requirements"] if r["status"] in ("satisfied", "consumed", "produced")),
        "total_requirements": len(out["requirements"]),
    }
    return out
