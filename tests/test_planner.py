from __future__ import annotations

import mori.components  # noqa: F401
from mori.core import REGISTRY
from mori.goals import GOALS, GOAL_ORDER
from mori.planner import discover, prune_plan


def sequences(res):
    return [tuple(c.sequence) for c in res.candidates]


def test_energy_search_finds_greedy_and_latent_viterbi():
    goal = GOALS["energy"]
    res = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=True, max_candidates=10)
    seqs = sequences(res)
    assert len(seqs) == 2
    assert any("viterbi_decode#layered_argmin_path" in s for s in seqs)
    assert any("greedy_threshold_controller" in s for s in seqs)
    assert res.stats.latent_operators_available == 1  # only the relevant latent operator survives the backward filter
    # Surface-only search never produces the latent Viterbi plan.
    surface = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False)
    assert len(surface.candidates) == 1
    assert all(not c.latent_ops for c in surface.candidates)
    assert any("greedy_threshold_controller" in s for s in sequences(surface))
    # Counterfactual removal of viterbi_decode leaves only the greedy candidate.
    cf = discover(REGISTRY, goal.inputs, goal.outputs, excluded_ops=["viterbi_decode"])
    assert len(cf.candidates) == 1
    assert all("viterbi_decode#layered_argmin_path" not in s for s in sequences(cf))
    assert cf.stats.latent_operators_available == 0


def test_features_search_finds_greedy_and_latent_knapsack():
    goal = GOALS["features"]
    res = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=True)
    assert len(res.candidates) == 2
    latent = [c for c in res.candidates if c.latent_ops]
    assert len(latent) == 1
    assert latent[0].latent_ops == ("knapsack_cargo_planner#additive_budget_selection",)
    surface = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False)
    assert len(surface.candidates) == 1
    assert all(not c.latent_ops for c in surface.candidates)


def test_surface_goals_find_two_advertised_compositions():
    for gid in ("sensors", "audit"):
        goal = GOALS[gid]
        res = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=True)
        assert len(res.candidates) == 2
        assert all(not c.latent_ops for c in res.candidates)
        res2 = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False)
        assert {tuple(c.sequence) for c in res.candidates} == {tuple(c.sequence) for c in res2.candidates}


def test_search_is_deterministic_and_offers_no_singletons():
    goal = GOALS["energy"]
    a = discover(REGISTRY, goal.inputs, goal.outputs)
    b = discover(REGISTRY, goal.inputs, goal.outputs)
    assert sequences(a) == sequences(b)
    assert a.stats.states_expanded == b.stats.states_expanded
    single = discover(REGISTRY, goal.inputs, goal.outputs, max_depth=1)
    assert single.candidates == []
    for gid in GOAL_ORDER:
        g = GOALS[gid]
        assert discover(REGISTRY, g.inputs, g.outputs, max_depth=1).candidates == []


def test_plans_are_pruned_and_all_refs_resolve():
    goal = GOALS["energy"]
    res = discover(REGISTRY, goal.inputs, goal.outputs)
    for cand in res.candidates:
        plan = cand.plan
        pruned = prune_plan(plan)
        assert [n.id for n in pruned.nodes] == [n.id for n in plan.nodes]
        assert set(pruned.outputs) == {o.key for o in goal.outputs}
        input_keys = {f"input:{p.key}" for p in goal.inputs}
        produced = set(input_keys)
        for node in plan.nodes:
            for port, src in node.inputs:
                assert src in produced, f"{node.id}:{port} references unknown artifact {src}"
            op = REGISTRY.operator(node.op_key)
            assert {p for p, _ in node.inputs} == {p.name for p in op.inputs}
            for outp in op.outputs:
                produced.add(f"{node.id}:{outp.name}")
        for key, ref in plan.outputs.items():
            assert ref in produced
        assert cand.node_count == len(plan.nodes)
        assert cand.sequence == tuple(plan.op_keys())
