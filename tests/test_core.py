from __future__ import annotations

import pytest

import mori.components  # noqa: F401
from mori.core import REGISTRY, ComponentSpec, LatentRole, Port, T, V, pattern_matches, unify
from mori.planner import ArtifactRef, Plan, PlanNode, prune_plan


def test_unify_pattern_with_ground():
    pattern = T("Schedule", T("Battery"))
    ground = T("Schedule", T("Battery"))
    assert unify(pattern, ground, {}) == {}
    assert pattern_matches(pattern, ground) == {}
    assert unify(T("Schedule", V("S")), ground, {}) == {"S": T("Battery")}
    assert unify(T("Schedule", T("Grid")), ground, {}) is None
    assert unify(V("X"), T("Battery"), {}) == {"X": T("Battery")}
    # Variables are only bound to ground terms: a ground constructor never matches a pattern variable.
    assert unify(T("A"), V("X"), {}) is None
    assert pattern_matches(T("Schedule", V("S")), ground) == {"S@m": T("Battery")}


def test_unify_inconsistent_variable_fails():
    pattern = T("Pair", V("A"), V("A"))
    assert unify(pattern, T("Pair", T("X"), T("X")), {}) == {"A": T("X")}
    assert unify(pattern, T("Pair", T("X"), T("Y")), {}) is None


def test_type_string_and_substitution():
    t = T("Schedule", T("Battery"))
    assert str(t) == "Schedule<Battery>"
    assert str(T("List", V("A"))) == "List<A>"
    assert str(T("List", V("A")).substitute({"A": T("Number")})) == "List<Number>"
    assert T("Schedule", T("Battery")) == T("Schedule", T("Battery"))
    assert T("A") != T("B")


def test_registry_invariants():
    comps = REGISTRY.all()
    assert len(comps) == 53
    ops = REGISTRY.operators(include_latent=True)
    assert len(ops) == 55
    assert sum(1 for o in ops if o.is_latent) == 2
    assert len({c.id for c in comps}) == len(comps)
    ids = [o.key for o in ops]
    assert len(ids) == len(set(ids))
    latent = [o for o in ops if o.is_latent]
    assert {o.component_id for o in latent} == {"viterbi_decode", "knapsack_cargo_planner"}
    for comp in comps:
        assert comp.callable is not None
        assert comp.inputs and comp.outputs
        for role in comp.latent_roles:
            assert role.callable is not None
            assert role.id and role.name and role.rationale and role.guarantee
            assert role.inputs and role.outputs
    assert REGISTRY.operator("viterbi_decode#layered_argmin_path").is_latent
    with pytest.raises(KeyError):
        REGISTRY.operator("does_not_exist")


def test_registry_rejects_duplicate_and_missing_callable():
    with pytest.raises(ValueError):
        REGISTRY.register(ComponentSpec(id="csv_parse", name="Dup", family="x", stage="ingest", summary="", inputs=(Port("raw", T("RawText")),), outputs=(Port("table", T("Table")),), effects=(), contribution="", callable=lambda kw, p: {}))
    with pytest.raises(ValueError):
        REGISTRY.register(ComponentSpec(id="__no_callable__", name="No", family="x", stage="ingest", summary="", inputs=(), outputs=(), effects=(), contribution=""))


def test_prune_plan_drops_unused_nodes():
    nodes = (
        PlanNode(id="n0", component_id="csv_parse", mode="surface", op_key="csv_parse", inputs=(("raw", "input:x"),)),
        PlanNode(id="n1", component_id="table_dedupe", mode="surface", op_key="table_dedupe", inputs=(("table", "n0:table"),)),
        PlanNode(id="n2", component_id="table_sort", mode="surface", op_key="table_sort", inputs=(("table", "n0:table"),)),
    )
    plan = Plan(nodes=nodes, outputs={"table": "n1:table"})
    pruned = prune_plan(plan)
    assert [n.id for n in pruned.nodes] == ["n0", "n1"]
    assert pruned.outputs == {"table": "n1:table"}
