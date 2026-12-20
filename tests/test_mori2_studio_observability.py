"""Tests for MORI 2.0 phase 5: Open Studio registration, diagnostics, observability."""

from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

import mori.components  # noqa: F401
from mori import storage as storage_mod
from mori.api import app
from mori.core import REGISTRY, Registry
from mori.goals import GOALS
from mori.observability import (
    build_execution_observability,
    build_search_diagnostics,
    sanitize_sandbox_meta,
)
from mori.pipeline import run_discovery
from mori.planner import discover
from mori.studio_open import (
    activate_component_registration,
    clear_trusted_callables,
    definition_to_component_spec,
    get_component_registration,
    open_studio_catalog,
    parse_type_expr,
    register_trusted_callable,
    submit_component_definition,
    trusted_callable_names,
    validate_component_definition,
)


VALID_DEF = {
    "id": "demo_table_counter",
    "name": "Demo Table Counter",
    "family": "Data",
    "stage": "shape",
    "summary": "Count rows in a supplied table.",
    "inputs": [{"name": "raw", "type": "Table<Row>", "description": "Input table"}],
    "outputs": [
        {"name": "count", "type": "Count", "provides": ["row_count"]},
    ],
    "effects": ["produces_row_count"],
    "contribution": "counts rows deterministically",
    "permissions": ["read supplied inputs only"],
    "trusted_callable": "demo.table_count",
}


def _fresh_store(tmp_path):
    return storage_mod.RunStore(str(tmp_path / "studio.sqlite3"))


def test_open_studio_type_parser_and_declarative_validation():
    assert str(parse_type_expr("Table<Row>")) == "Table<Row>"
    assert str(parse_type_expr("Map<Text, List<Row>>")) == "Map<Text, List<Row>>"
    for bad in ("", "Table<", "Table<>", "Table<Row", "Table<Row>>", "123", "Table<Row> extra"):
        with pytest.raises(ValueError):
            parse_type_expr(bad)

    ok = validate_component_definition(copy.deepcopy(VALID_DEF), registry=REGISTRY)
    assert ok["ok"] is True and ok["errors"] == []
    assert ok["normalized"]["id"] == "demo_table_counter"
    assert ok["normalized"]["effects"] == ["produces_row_count"]
    assert ok["normalized"]["permissions"] == ["read supplied inputs only"]

    cases = [
        ({**VALID_DEF, "id": "Bad-Id!"}, "id"),
        ({**VALID_DEF, "id": "csv_parse"}, "already exists"),
        ({**VALID_DEF, "stage": "teleport"}, "stage"),
        ({**VALID_DEF, "effects": []}, "effects"),
        ({**VALID_DEF, "inputs": []}, "inputs"),
        ({**VALID_DEF, "inputs": [{"name": "raw", "type": "Table<Row"},]}, "type"),
        ({**VALID_DEF, "outputs": [{"name": "count", "type": "Count"}, {"name": "count", "type": "Count"}]}, "duplicate"),
        ({**VALID_DEF, "permissions": ["network access"]}, "network, filesystem"),
        ({**VALID_DEF, "permissions": ["write files to disk"]}, "network, filesystem"),
        ({**VALID_DEF, "permissions": []}, "permissions"),
        ({**VALID_DEF, "code": "def run(): return 1"}, "forbidden field"),
        ({**VALID_DEF, "module": "os"}, "forbidden field"),
        ({**VALID_DEF, "inputs": [{"name": "raw", "type": "Table<Row>", "source": "x"}]}, "forbidden field"),
        ({**VALID_DEF, "trusted_callable": "bad ref with spaces"}, "trusted_callable"),
        ({**VALID_DEF, "latent_roles": []}, "unknown top-level"),
        ({**VALID_DEF, "cost_units": -1}, "cost_units"),
        ({**VALID_DEF, "reliability": 2}, "reliability"),
    ]
    for payload, needle in cases:
        res = validate_component_definition(payload, registry=REGISTRY)
        assert res["ok"] is False, payload
        assert any(needle in err for err in res["errors"]), (needle, res["errors"])


def test_open_studio_submission_is_persisted_but_not_executable(tmp_path):
    store = _fresh_store(tmp_path)
    before = len(REGISTRY)
    before_ids = {c.id for c in REGISTRY.all()}
    result = submit_component_definition(copy.deepcopy(VALID_DEF), store=store, registry=REGISTRY)
    assert result["ok"] is True
    rec = result["record"]
    assert rec["status"] == "unregistered_not_executable"
    assert rec["executable"] is False and rec["registered_in_live_registry"] is False
    assert rec["registration_state"] == "unregistered"
    assert rec["worker_sandbox_available"] is False
    assert len(REGISTRY) == before and rec["id"] not in {c.id for c in REGISTRY.all()}
    assert get_component_registration("demo_table_counter", store)["status"] == "unregistered_not_executable"
    # Duplicate registration is rejected against existing records.
    dup = submit_component_definition(copy.deepcopy(VALID_DEF), store=store, registry=REGISTRY)
    assert dup["ok"] is False and dup["record"] is None
    # Invalid submissions are never stored.
    bad = submit_component_definition({**VALID_DEF, "id": "bad_demo", "code": "x=1"}, store=store)
    assert bad["ok"] is False and bad["record"] is None
    assert len(store.list_component_registrations()) == 1
    # Catalog is honest about boundaries.
    cat = open_studio_catalog(store, registry=REGISTRY)
    assert cat["registration_count"] == 1
    assert cat["unavailable_measurements"]["worker_side_plugin_loading"]["status"] == "unavailable"
    assert "never" in " ".join(cat["rules"]).lower()


def test_open_studio_activation_requires_trusted_in_process_callable(tmp_path):
    store = _fresh_store(tmp_path)
    assert submit_component_definition(copy.deepcopy(VALID_DEF), store=store, registry=REGISTRY)["ok"] is True

    # Without a trusted callable in the explicit table, activation leaves the record non-executable.
    fresh = Registry()
    clear_trusted_callables()
    try:
        res = activate_component_registration("demo_table_counter", store=store, registry=fresh)
        assert res["ok"] is False and res["activated"] is False
        assert res["record"]["status"] == "unregistered_not_executable"
        assert res["record"]["executable"] is False and len(fresh) == 0
        assert "trusted callable" in res["reason"]

        def demo_fn(inputs, params):
            return {"count": len(inputs["raw"].get("rows", []))}

        register_trusted_callable("demo.table_count", demo_fn)
        assert "demo.table_count" in trusted_callable_names()
        res2 = activate_component_registration("demo_table_counter", store=store, registry=fresh)
        assert res2["ok"] is True and res2["activated"] is True
        rec = res2["record"]
        assert rec["status"] == "registered_executable"
        assert rec["executable"] is True and rec["registered_in_live_registry"] is True
        assert rec["trusted_callable_resolved"] is True and rec["worker_sandbox_available"] is False
        assert len(fresh) == 1
        spec = fresh.get("demo_table_counter")
        assert spec.callable is demo_fn
        assert str(spec.inputs[0].type) == "Table<Row>"
        assert spec.permissions == ("read supplied inputs only",)
        assert spec.effects == ("produces_row_count",)
        # Materialisation with an explicit callable never reads code from JSON.
        spec2 = definition_to_component_spec(rec["definition"], callable=demo_fn)
        assert spec2.id == "demo_table_counter" and spec2.callable is demo_fn
        with pytest.raises(Exception):
            definition_to_component_spec(rec["definition"], callable="not callable")  # type: ignore[arg-type]
        # Default global REGISTRY was never touched by these isolated registrations.
        assert len(REGISTRY) == 53
    finally:
        clear_trusted_callables()


def test_open_studio_api_rejects_code_and_never_activates_without_trusted_path(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB", str(tmp_path / "api-studio.sqlite3"))
    storage_mod.reset_default_store()
    clear_trusted_callables()
    try:
        with TestClient(app) as client:
            r = client.get("/api/open-studio")
            assert r.status_code == 200
            body = r.json()
            assert body["schema"] == "mori.open_studio.v1"
            assert body["declared_library_components"] == 53
            assert "code" in body["forbidden_fields"]

            r = client.post("/api/open-studio/validate", json={"definition": VALID_DEF})
            assert r.status_code == 200 and r.json()["ok"] is True
            assert client.get("/api/open-studio/registrations").json()["count"] == 0

            r = client.post("/api/open-studio/registrations", json={"definition": VALID_DEF})
            assert r.status_code == 200
            rec = r.json()["record"]
            assert rec["status"] == "unregistered_not_executable" and rec["executable"] is False
            assert client.get("/api/open-studio/registrations/demo_table_counter").status_code == 200

            # API activation has no trusted callable table entry; no code/body accepted.
            r = client.post("/api/open-studio/registrations/demo_table_counter/activate")
            assert r.status_code == 200
            activated = r.json()
            assert activated["ok"] is False and activated["activated"] is False
            assert activated["record"]["executable"] is False
            assert client.get("/api/health").json()["components"] == 53
            r = client.post("/api/open-studio/registrations/no_such/activate")
            assert r.status_code == 404

            bad = {**VALID_DEF, "id": "python_plugin", "code": "import os; os.system('id')"}
            r = client.post("/api/open-studio/registrations", json={"definition": bad})
            assert r.status_code == 422
            assert "forbidden field" in r.json()["detail"]["errors"][0]
            bad_perm = {**VALID_DEF, "id": "net_plugin", "permissions": ["network access"]}
            r = client.post("/api/open-studio/registrations", json={"definition": bad_perm})
            assert r.status_code == 422
            assert client.get("/api/open-studio/registrations").json()["count"] == 1
    finally:
        clear_trusted_callables()
        storage_mod.reset_default_store()


def test_search_diagnostics_are_deterministic_diverse_and_order_preserving():
    goal = GOALS["features"]
    a = discover(REGISTRY, goal.inputs, goal.outputs)
    b = discover(REGISTRY, goal.inputs, goal.outputs)
    assert [c.sequence for c in a.candidates] == [c.sequence for c in b.candidates]
    assert a.stats.prune_reasons == b.stats.prune_reasons
    assert a.stats.unique_recipes == b.stats.unique_recipes == 2
    assert a.stats.unique_sequences == b.stats.unique_sequences == 2
    assert a.diagnostics["schema"] == "mori.observability.search.v1"
    assert a.diagnostics["branch"] == b.diagnostics["branch"]
    assert a.diagnostics["diversity"] == b.diagnostics["diversity"]
    assert a.diagnostics["type_graph"] == b.diagnostics["type_graph"]

    diag = build_search_diagnostics(a, REGISTRY, goal_inputs=goal.inputs, goal_outputs=goal.outputs)
    assert diag == a.diagnostics
    branch = diag["branch"]
    assert branch["prune_reasons"]["no_binding"] > 0
    assert branch["prune_reasons"]["duplicate_artifact_signature"] > 0
    assert branch["prune_reasons"]["capability_dominance"] > 0
    assert branch["prune_reasons"]["duplicate_recipe"] >= 2
    assert branch["total_branch_rejections"] == sum(branch["prune_reasons"].values())
    div = diag["diversity"]
    assert div["unique_recipes"] == 2 and div["unique_sequences"] == 2
    assert div["latent_operators_used"] == ["knapsack_cargo_planner#additive_budget_selection"]
    assert div["latent_candidates"] == 1 and div["latent_candidate_fraction"] == 0.5
    assert div["surface_operators_used"]
    assert div["latent_operator_coverage"] == 1.0
    assert div["operator_usage"]["knapsack_cargo_planner#additive_budget_selection"] == 1
    tg = diag["type_graph"]
    assert tg["unique_type_transitions"] > 0
    assert tg["reused_type_transitions"] >= 0
    assert tg["operators_used"] == len(div["operator_usage"])

    # Energy latent + surface diversity; different recipes share type transitions.
    energy_goal = GOALS["energy"]
    eres = discover(REGISTRY, energy_goal.inputs, energy_goal.outputs)
    assert len(eres.candidates) == 2
    assert len({tuple(c.sequence) for c in eres.candidates}) == 2
    ediv = eres.diagnostics["diversity"]
    assert ediv["latent_operators_used"] == ["viterbi_decode#layered_argmin_path"]
    assert "greedy_threshold_controller" in ediv["operator_usage"]
    assert eres.diagnostics["branch"]["prune_reasons"]["visited_state"] > 0
    assert eres.diagnostics["type_graph"]["reused_type_transitions"] > 0
    assert 0.0 < eres.diagnostics["type_graph"]["type_graph_reuse_ratio"] <= 1.0
    # Diagnostics never leak any case values.
    blob = json.dumps(eres.diagnostics)
    for forbidden in ("milp_optimum_cost", "true_load_kw", "true_price_per_kwh"):
        assert forbidden not in blob


def test_execution_observability_sanitizes_and_reports_real_worker_facts():
    meta = {
        "sandbox_ok": True,
        "wall_ms": 12.5,
        "wall_ms_parent": 30.1,
        "peak_rss_bytes": 123456,
        "limits": {"cpu_seconds": 20, "fsize_bytes": 0},
        "guards": ["socket_disabled", "file_write_disabled"],
        "python": "3.12.0",
        "pid": 4242,
        "returncode": 0,
        "stderr_tail": "SECRET STDERR",
        "raw_payload": {"inputs": "SECRET INPUT"},
    }
    clean = sanitize_sandbox_meta(meta)
    assert "stderr_tail" not in clean and "raw_payload" not in clean
    assert clean["limits"]["cpu_seconds"] == 20 and clean["pid"] == 4242

    fake_eval = {
        "digest": "d1",
        "sequence": ["csv_parse"],
        "node_count": 1,
        "verified": True,
        "wall_ms": 21.0,
        "plan": {"nodes": [{"id": "n0", "op_key": "csv_parse"}]},
        "worker_meta": meta,
        "case_results": [
            {
                "case_id": "case-1",
                "ok": True,
                "wall_ms": 3.5,
                "outputs": {"SECRET": "raw output"},
                "inputs": {"raw": "SECRET INPUT"},
                "expected": {"x": "SECRET EXPECTED"},
                "output_hashes": {"out": "abc123"},
                "node_timings_ms": {"n0": 1.25},
                "error": "should not be copied",
            }
        ],
    }
    obs = build_execution_observability([fake_eval])
    blob = json.dumps(obs)
    for secret in ("SECRET INPUT", "SECRET EXPECTED", "raw output", "SECRET STDERR", "should not be copied"):
        assert secret not in blob
    assert obs["contains_inputs"] is False
    assert obs["contains_expected_values"] is False
    assert obs["contains_raw_outputs"] is False
    assert obs["schema"] == "mori.observability.execution.v1"
    assert obs["sandbox_ok"] is True and obs["workers_observed"] == 1
    assert obs["worker_pids"] == [4242]
    assert obs["limits"] == {"cpu_seconds": 20, "fsize_bytes": 0}
    assert obs["guards"] == ["file_write_disabled", "socket_disabled"]
    assert obs["peak_rss_bytes"] == 123456
    assert obs["cases_total"] == 1 and obs["cases_executed"] == 1
    assert obs["output_hashes_total"] == 1
    plan = obs["plans"][0]
    assert plan["case_timings_ms"] == {"case-1": 3.5}
    assert plan["node_timing_totals_ms"] == {"n0": 1.25}
    assert plan["output_hashes"] == [{"case_id": "case-1", "hashes": {"out": "abc123"}}]


def test_pipeline_run_attaches_search_and_execution_observability_without_leak():
    run = run_discovery("features")
    obs = run["observability"]
    assert obs["schema"] == "mori.observability.v1"
    assert obs["search"]["branch"]["candidates_found"] == 2
    assert obs["search"]["diversity"]["latent_operators_used"] == [
        "knapsack_cargo_planner#additive_budget_selection"
    ]
    assert run["search"]["unique_recipes"] == 2
    assert run["search"]["prune_reasons"]["no_binding"] > 0
    assert run["search"]["diagnostics"] == obs["search"]
    ex = obs["execution"]
    assert ex["schema"] == "mori.observability.execution.v1"
    assert ex["plans_evaluated"] == 2
    assert ex["cases_total"] == 20 and ex["cases_executed"] == 20
    assert ex["sandbox_ok"] is True
    assert ex["workers_observed"] >= 1
    assert isinstance(ex["peak_rss_bytes"], int) and ex["peak_rss_bytes"] > 0
    assert ex["limits"].get("cpu_seconds") == 20
    assert "socket_disabled" in ex["guards"] and "file_write_disabled" in ex["guards"]
    assert ex["output_hashes_total"] > 0
    assert ex["contains_inputs"] is False and ex["contains_expected_values"] is False
    assert all("stderr_tail" not in p["sandbox"] for p in ex["plans"])
    assert all("stderr_tail" not in c["sandbox"] for c in run["candidates"])
    blob = json.dumps(obs)
    for forbidden in ("optimum_gain", "true_groups", "milp_optimum_cost", "greedy_gain"):
        assert forbidden not in blob


def test_diagnostics_observability_api_and_missing_legacy_field(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB", str(tmp_path / "obs.sqlite3"))
    storage_mod.reset_default_store()
    try:
        with TestClient(app) as client:
            r = client.get("/api/search-diagnostics", params={"goal_id": "energy"})
            assert r.status_code == 200
            payload = r.json()
            assert payload["goal_id"] == "energy"
            assert payload["diagnostics"]["diversity"]["latent_operators_used"] == [
                "viterbi_decode#layered_argmin_path"
            ]
            assert payload["diagnostics"]["branch"]["prune_reasons"]
            assert [c["sequence"][-1] for c in payload["candidates"]] == [
                "certify_battery_schedule",
                "certify_battery_schedule",
            ]
            assert client.get("/api/search-diagnostics", params={"goal_id": "nope"}).status_code == 404

            run = client.post("/api/discover", json={"goal_id": "features"}).json()["run"]
            r = client.get(f"/api/runs/{run['id']}/observability")
            assert r.status_code == 200
            body = r.json()
            assert body["available"] is True and body["run_id"] == run["id"]
            assert body["execution"]["sandbox_ok"] is True
            assert body["search"]["diversity"]["unique_recipes"] == 2
            # Legacy record without observability reports unavailable, never fabricated.
            legacy = {"id": "run_legacy_obs", "created_at": "2025-01-01T00:00:00+00:00", "goal_id": "features", "request": "x"}
            storage_mod.default_store().save_run(legacy)
            r = client.get("/api/runs/run_legacy_obs/observability")
            assert r.status_code == 200
            body = r.json()
            assert body["available"] is False and "unavailable" in body["message"]
    finally:
        storage_mod.reset_default_store()
