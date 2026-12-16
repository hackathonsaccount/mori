from __future__ import annotations

import copy

import pytest

import mori.components  # noqa: F401
from mori.core import REGISTRY
from mori.executor import run_plan_cases
from mori.goals import GOALS, GOAL_ORDER, get_goal, match_goal
from mori.goals import audit as audit_mod
from mori.goals import energy as energy_mod
from mori.goals import features as features_mod
from mori.goals import sensors as sensors_mod
from mori.planner import discover


def _run(plan, cases):
    res, meta, wall = run_plan_cases(plan, [{"case_id": c.id, "inputs": c.inputs} for c in cases], timeout_s=120)
    return res, meta, wall


@pytest.fixture(scope="module")
def reference_outputs():
    """Execute each goal's hand-authored reference plan once across all of its cases."""
    out = {}
    for gid in GOAL_ORDER:
        goal = GOALS[gid]
        cases = goal.cases()
        res, meta, _ = _run(goal.manual_plan(), cases)
        out[gid] = (cases, res, meta)
    return out


def test_all_goals_have_three_suites_and_deterministic_cases():
    for gid in GOAL_ORDER:
        g = get_goal(gid)
        cases = g.cases()
        ids = [c.id for c in cases]
        assert len(ids) == len(set(ids))
        assert sum(1 for c in cases if c.suite == "visible") == 3
        assert sum(1 for c in cases if c.suite == "holdout") >= 3
        assert sum(1 for c in cases if c.suite == "adversarial") >= 3
        assert all(c.inputs for c in cases)
        # Deterministic generator: a fresh instance yields byte-identical inputs.
        fresh = type(g)()
        fresh_cases = fresh.generate_cases()
        assert [c.id for c in fresh_cases] == ids
        assert [c.inputs for c in fresh_cases] == [c.inputs for c in cases]
        # Public goal summaries never leak hidden expected values.
        summary = g.__class__.__name__
        assert summary
        assert "milp_optimum_cost" not in str(g.primary_case().suite)


def test_energy_generator_keeps_milp_optimum_and_greedy_fails():
    cases = GOALS["energy"].cases()
    assert len(cases) == 11
    for c in cases:
        assert c.expected["milp_optimum_cost"] is not None
        assert c.expected["policy"]["optimality_tolerance_pct"] <= 1.0
    # Greedy controller candidate from surface-only search must be rejected with counterexamples.
    goal = GOALS["energy"]
    greedy = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False).candidates[0]
    res, meta, _ = _run(greedy.plan.to_dict(), cases)
    assert meta.get("sandbox_ok") is True
    checks = []
    for c, r in zip(cases, res):
        assert r["ok"] or r.get("error_type") == "PreconditionError"
        checks.append(goal.validate_case(c, r["outputs"]) if r["ok"] else None)
    assert not any(ch and ch.passed for ch in checks)
    assert any(r.get("ok") and ch and ch.counterexamples for r, ch in zip(res, checks))


def test_features_generator_makes_greedy_strictly_suboptimal():
    cases = GOALS["features"].cases()
    assert len(cases) == 10
    for c in cases:
        e = c.expected
        assert e["optimum_gain"] > e["greedy_gain"]
        # Independent brute force agrees with the stored optimum.
        opt, ids, cost = features_mod.brute_force_optimum(e["items"], e["budget_usd"])
        assert opt == e["optimum_gain"]
        assert cost <= e["budget_usd"]
    goal = GOALS["features"]
    greedy = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False).candidates[0]
    res, meta, _ = _run(greedy.plan.to_dict(), cases)
    for c, r in zip(cases, res):
        assert r["ok"] is True
        chk = goal.validate_case(c, r["outputs"])
        assert not chk.passed
        assert any("suboptimal" in cex or "gains" in cex for cex in chk.counterexamples)


def test_sensors_generator_threshold_shortcut_has_false_positives():
    cases = GOALS["sensors"].cases()
    assert len(cases) == 11
    null_cases = [c for c in cases if not c.expected["true_coupled"]]
    assert len(null_cases) >= 4
    # Every null case is a threshold trap: max |r| >= 0.25 but the surrogate test is not significant.
    for c in null_cases:
        ts, a, b = sensors_mod.parse_sensor_csv(c.inputs["raw"]["text"])
        za = sensors_mod.detrend_and_zscore(sensors_mod.resample_linear(ts, a))
        zb = sensors_mod.detrend_and_zscore(sensors_mod.resample_linear(ts, b))
        lag, signed, ab = sensors_mod.reference_scan(za, zb)
        p = sensors_mod.reference_surrogate_p(za, zb, ab)
        assert ab >= 0.25, c.id
        assert p > 0.05, c.id
    goal = GOALS["sensors"]
    threshold_plan = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False).candidates[0].plan.to_dict()
    res, meta, _ = _run(threshold_plan, cases)
    fp = 0
    for c, r in zip(cases, res):
        assert r["ok"] is True
        if not c.expected["true_coupled"] and r["outputs"]["report"]["decision"] == "coupled":
            fp += 1
        chk = goal.validate_case(c, r["outputs"])
        assert not chk.passed  # no calibrated p-value and/or wrong decision
    assert fp == len(null_cases)  # the effect-size threshold flags every null trap


def test_audit_generator_policy_matches_ground_truth_and_exact_checker_fails():
    cases = GOALS["audit"].cases()
    assert len(cases) == 11
    for c in cases:
        e = c.expected
        rows = audit_mod.parse_ledger_csv(c.inputs["ledger"]["text"])
        groups = audit_mod.policy_groups(rows, e["policy"])
        assert groups == e["true_groups"]
        assert len(e["true_groups"]) >= 3
        assert e["true_recoverable"] > 0
    goal = GOALS["audit"]
    exact = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False).candidates[0]
    assert "exact_duplicate_checker" in exact.sequence
    res, meta, _ = _run(exact.plan.to_dict(), cases)
    assert all(r["ok"] for r in res)
    for c, r in zip(cases, res):
        chk = goal.validate_case(c, r["outputs"])
        assert not chk.passed
        assert chk.metrics["missed_groups"] > 0


def test_every_reference_plan_passes_all_cases(reference_outputs):
    for gid, (cases, res, meta) in reference_outputs.items():
        goal = GOALS[gid]
        assert meta.get("sandbox_ok") is True, f"{gid}: {meta}"
        assert len(res) == len(cases)
        for c, r in zip(cases, res):
            assert r["ok"] is True, f"{gid}/{c.id}: {r.get('error')}"
            chk = goal.validate_case(c, r["outputs"])
            assert chk.passed, f"{gid}/{c.id}: {chk.counterexamples}"
            assert chk.checks and chk.metrics


def test_latent_plans_verify_and_use_real_latent_roles(reference_outputs):
    for gid in ("energy", "features"):
        goal = GOALS[gid]
        cases, _, _ = reference_outputs[gid]
        res = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=True)
        latent = [c for c in res.candidates if c.latent_ops]
        assert len(latent) == 1
        raw, meta, _ = _run(latent[0].plan.to_dict(), cases)
        assert meta.get("sandbox_ok") is True
        assert all(r["ok"] and goal.validate_case(c, r["outputs"]).passed for c, r in zip(cases, raw))
    assert "viterbi_decode#layered_argmin_path" in discover(REGISTRY, GOALS["energy"].inputs, GOALS["energy"].outputs).candidates[1].latent_ops or any(
        "viterbi_decode#layered_argmin_path" in c.latent_ops for c in discover(REGISTRY, GOALS["energy"].inputs, GOALS["energy"].outputs).candidates
    )


def test_validators_catch_every_corrupted_mutant(reference_outputs):
    for gid, (cases, res, _) in reference_outputs.items():
        goal = GOALS[gid]
        for c, r in list(zip(cases, res))[:4] + list(zip(cases, res))[-2:]:
            assert r["ok"]
            mutants = goal.mutants(c, r["outputs"])
            assert len(mutants) >= 4
            names = [m["name"] for m in mutants]
            assert len(names) == len(set(names))
            for m in mutants:
                chk = goal.validate_case(c, copy.deepcopy(m["outputs"]))
                assert chk.passed == bool(m["expected_pass"]), f"{gid}/{c.id} mutant {m['name']}: passed={chk.passed} cex={chk.counterexamples}"


def test_hidden_suites_are_not_in_public_context():
    for gid in GOAL_ORDER:
        goal = GOALS[gid]
        vis = [c for c in goal.cases() if c.suite == "visible"]
        for c in vis:
            ctx = goal.public_context(c)
            text = str(ctx)
            # No ground-truth labels, optimum values or expected answers in visible context.
            for forbidden in ("milp_optimum_cost", "true_groups", "optimum_gain", "true_lag_samples", "true_coupled", "true_recoverable"):
                assert forbidden not in text, f"{gid}/{c.id} leaks {forbidden}"


@pytest.mark.parametrize(
    "prompt,expected",
    [
        ("Battery peak-shaving: keep a factory under its 46 kW grid cap and cut its power bill using a 40 kWh battery.", "energy"),
        ("Use the battery to shave peak demand and lower the electricity bill.", "energy"),
        ("Choose the most informative features under a $60 budget.", "features"),
        ("Which columns should we buy to maximise information gain without exceeding budget?", "features"),
        ("Are my two sensors coupled? Estimate the lag.", "sensors"),
        ("Tell me if these two sensor channels are correlated or just noisy.", "sensors"),
        ("Find duplicate vendor payments in this ledger and total the recoverable amount.", "audit"),
        ("Recover overpayments from accounts payable ledger", "audit"),
        ("Build me a mobile app for my bakery", None),
        ("Summarize this legal contract", None),
        ("Predict tomorrow's stock price", None),
        ("Translate this document into French", None),
        ("Plan my project budget", None),
        ("I need a battery", None),
    ],
)
def test_goal_matcher_is_deterministic_and_refuses_out_of_scope(prompt, expected):
    m1 = match_goal(prompt)
    m2 = match_goal(prompt)
    assert m1.to_dict() == m2.to_dict()
    assert m1.goal_id == expected
    if expected is None:
        assert m1.status == "unsupported"
        assert len(m1.suggestions) == 4
    else:
        assert m1.status == "matched"
        assert m1.confidence > 0.5
