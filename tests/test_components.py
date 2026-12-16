from __future__ import annotations

import itertools
import random

import pytest

import mori.components  # noqa: F401
from mori.algorithms import knapsack_exact, layered_viterbi, levenshtein, normalized_levenshtein, safe_div
from mori.core import REGISTRY, PreconditionError


def call(op_key: str, **kwargs):
    op = REGISTRY.operator(op_key)
    return op.callable(kwargs, dict(op.params))


def brute_knapsack(items, capacity):
    best = 0
    for r in range(len(items) + 1):
        for combo in itertools.combinations(items, r):
            if sum(i["weight"] for i in combo) <= capacity:
                best = max(best, sum(i["value"] for i in combo))
    return best


def test_knapsack_exact_matches_brute_force():
    rng = random.Random(7)
    for _ in range(30):
        n = rng.randint(1, 9)
        items = [{"id": f"i{k}", "weight": rng.randint(1, 9), "value": rng.randint(0, 20)} for k in range(n)]
        capacity = rng.randint(0, 22)
        res = knapsack_exact(items, capacity)
        assert res["total_value"] == brute_knapsack(items, capacity)
        assert res["total_weight"] <= capacity
        by_id = {it["id"]: it for it in items}
        assert sum(by_id[i]["weight"] for i in res["selected_ids"]) == res["total_weight"]
        assert sum(by_id[i]["value"] for i in res["selected_ids"]) == res["total_value"]
        assert len(res["selected_ids"]) == len(set(res["selected_ids"])) == len(set(res["selected_ids"]))


def test_knapsack_exact_validation_and_determinism():
    with pytest.raises(PreconditionError):
        knapsack_exact([], -1)
    with pytest.raises(PreconditionError):
        knapsack_exact([{"id": "a", "weight": 1.5, "value": 2}], 3)
    big = [{"id": f"i{k}", "weight": 1, "value": 1} for k in range(121)]
    with pytest.raises(PreconditionError):
        knapsack_exact(big, 5)
    items = [{"id": "a", "weight": 5, "value": 10}, {"id": "b", "weight": 3, "value": 6}, {"id": "c", "weight": 2, "value": 4}]
    # a (w5,v10) and b+c (w5,v10) tie on value and weight: b+c is chosen by deterministic lexicographic tie-break.
    r1 = knapsack_exact(items, 5)
    r2 = knapsack_exact(items, 5)
    assert r1 == r2
    assert r1["total_value"] == 10 and r1["total_weight"] == 5


def test_layered_viterbi_tiny_lattice():
    lattice = {
        "layer_count": 2,
        "node_ids": [["s0", "s1"], ["t0", "t1"]],
        "starts": [{"state": 0, "cost": 0.0}, {"state": 1, "cost": 5.0}],
        "finals": [{"state": 0, "cost": 1.0}, {"state": 1, "cost": 0.0}],
        "edges": [
            {"layer": 0, "from": 0, "to": 0, "cost": 2.0},
            {"layer": 0, "from": 0, "to": 1, "cost": 1.0},
            {"layer": 0, "from": 1, "to": 0, "cost": 0.0},
            {"layer": 0, "from": 1, "to": 1, "cost": 0.0},
        ],
    }
    solved = layered_viterbi(lattice)
    assert solved["node_ids"] == ["s0", "t1"]
    assert solved["total_cost"] == 1.0
    assert solved["layer_indices"] == [0, 1]
    infeasible = dict(lattice, finals=[{"state": 0, "cost": 10.0}])
    # t0 reachable from s0 at cost 2 + final 10 = 12, from s1 at 5 + 0 + 10 = 15 -> s0,t0
    assert layered_viterbi(infeasible)["total_cost"] == 12.0
    with pytest.raises(PreconditionError):
        layered_viterbi({"layer_count": 1, "node_ids": [["a"]]})


def test_viterbi_surface_hmm_and_latent_share_implementation():
    # Two states, three observations: a trivial deterministic HMM decodes through the layered solver.
    params = {
        "states": ["A", "B"],
        "start_logprob": [0.0, -10.0],
        "transition_logprob": [[-0.1, -5.0], [-5.0, -0.1]],
        "emission_logprob": [[-0.1, -5.0], [-5.0, -0.1]],
    }
    out = call("viterbi_decode", observations={"symbols": [0, 1, 1]}, parameters=params)
    assert out["path"]["states"] == ["A", "B", "B"]
    assert out["path"]["log_probability"] < 0
    # Same component, different contract: solve a one-layer selection as a layered path.
    lat = call(
        "viterbi_decode#layered_argmin_path",
        lattice={
            "layer_count": 2,
            "node_ids": [["start"], ["x", "y"]],
            "starts": [{"state": 0, "cost": 0.0}],
            "finals": [{"state": 0, "cost": 3.0}, {"state": 1, "cost": 0.0}],
            "edges": [{"layer": 0, "from": 0, "to": 0, "cost": 0.0}, {"layer": 0, "from": 0, "to": 1, "cost": 4.0}],
        },
    )
    assert lat["path"]["node_ids"] == ["start", "x"]
    assert lat["path"]["total_cost"] == 3.0


def test_knapsack_latent_role_reuses_cargo_planner_for_feature_selection():
    problem = {
        "kind": "SelectionProblem",
        "items": [
            {"id": "a", "weight": 2, "value": 3},
            {"id": "b", "weight": 3, "value": 4},
            {"id": "c", "weight": 4, "value": 5},
            {"id": "d", "weight": 5, "value": 8},
        ],
        "capacity": 7,
    }
    out = call("knapsack_cargo_planner#additive_budget_selection", problem=problem)
    sel = out["selection"]
    assert sel["selected_ids"] == ["a", "d"]
    assert sel["total_value"] == 11 and sel["total_weight"] == 7


def test_text_utilities():
    assert levenshtein("kitten", "sitting") == 3
    assert levenshtein("", "abc") == 3
    assert normalized_levenshtein("abc", "abc") == 1.0
    assert 0.8 < normalized_levenshtein("acme supply", "acme suply") < 1.0
    assert safe_div(1, 0) == 0.0
    assert safe_div(6, 3) == 2.0
    parsed = call("csv_parse", raw={"text": "name,value\nb,2\na,1\n", "filename": "t.csv"})
    table = parsed["table"]
    assert table["columns"] == ["name", "value"]
    assert len(table["rows"]) == 2
    norm = call("text_normalize", text="  Hello,   WORLD!! ")
    assert norm["text"]["text"] == "hello world"
