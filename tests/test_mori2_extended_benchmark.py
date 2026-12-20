"""Tests for MORI 2.0 phase 4: extended benchmark, generalisation, honesty."""

from __future__ import annotations

import copy
import json
from collections import Counter

import pytest
from fastapi.testclient import TestClient

import mori.components  # noqa: F401
from mori import storage as storage_mod
from mori.api import app
from mori.benchmark.baselines import run_coding_agent, run_surface_search
from mori.benchmark.llm import OllamaClient
from mori.benchmark.methodology import DOMAINS, SPLIT_ORDER, coverage_manifest
from mori.benchmark.runner import run_benchmark
from mori.core import REGISTRY
from mori.executor import run_plan_cases
from mori.generalisation import (
    evaluate_generalisation,
    evaluate_perturbation,
    evaluate_plan_splits,
    evaluate_transfer,
    plan_binding,
)
from mori.goals import GOALS, GOAL_ORDER, resolve_goal, resolve_goal_order
from mori.goals.extended import EXTENDED_GOALS, EXTENDED_ORDER
from mori.goals.extended_base import EXTRA_HELDOUT_GOAL_IDS, digest_value
from mori.planner import discover


def _requires_truthy(goal, case) -> None:
    # Hidden context must never expose scenario answers or expected values.
    ctx = goal.public_context(case)
    text = json.dumps(ctx, default=str)
    for forbidden in (
        "milp_optimum_cost",
        "true_groups",
        "optimum_gain",
        "true_lag_samples",
        "true_coupled",
        "true_recoverable",
    ):
        assert forbidden not in text


def test_extended_registry_counts_domains_and_splits():
    assert list(GOAL_ORDER) == ["energy", "features", "sensors", "audit"]
    assert len(GOALS) == 4 and sum(len(g.cases()) for g in GOALS.values()) == 43
    assert len(EXTENDED_GOALS) == 44 and len(EXTENDED_ORDER) == 44
    assert len(set(EXTENDED_ORDER)) == 44 and not (set(EXTENDED_ORDER) & set(GOAL_ORDER))
    all_ids = list(resolve_goal_order())
    assert len(all_ids) == 48
    manifest = coverage_manifest()
    assert manifest["schema"] == "mori.methodology.v1"
    assert manifest["goals_total"] == 48
    assert manifest["core_goals_total"] == 4 and manifest["extended_goals_total"] == 44
    assert manifest["cases_total"] == 500
    assert set(manifest["by_domain"]) == set(DOMAINS) and len(DOMAINS) == 8
    assert sum(v["goals"] for v in manifest["by_domain"].values()) == 48
    assert sum(v["cases"] for v in manifest["by_domain"].values()) == 500
    assert all(v["goals"] > 0 and v["cases"] > 0 for v in manifest["by_domain"].values())
    cs = manifest["case_summary"]
    assert cs["split_counts"] == {
        "development": 88,
        "public": 144,
        "heldout": 165,
        "adversarial": 103,
    }
    assert cs["exposed_context_cases"] == 232 and cs["hidden_cases"] == 268
    assert manifest["unavailable_measurements"]["docker_isolation"]["status"] == "unavailable"
    assert manifest["unavailable_measurements"]["frontier_llm_baselines"]["status"] == "unavailable"

    extended_cases = 0
    for gid in EXTENDED_ORDER:
        goal = resolve_goal(gid)
        assert goal.id == gid
        assert getattr(goal, "domain", None) in DOMAINS
        cases = goal.cases()
        expected_count = 11 if gid in EXTRA_HELDOUT_GOAL_IDS else 10
        assert len(cases) == expected_count, gid
        extended_cases += len(cases)
        suites = Counter(c.suite for c in cases)
        assert set(suites) == {"development", "public", "heldout", "adversarial"}
        assert suites["development"] == 2 and suites["public"] == 3
        assert suites["heldout"] == (4 if gid in EXTRA_HELDOUT_GOAL_IDS else 3)
        assert suites["adversarial"] == 2
        assert len({c.id for c in cases}) == len(cases)
    assert extended_cases == 457
    assert len(EXTRA_HELDOUT_GOAL_IDS) == 17


def test_extended_generation_determinism_and_oracle_provenance():
    for gid in ("csv_parse", "linear_regression", "fft_peaks", "dijkstra_city", "energy_extended", "duplicate_policy_classifier"):
        goal = resolve_goal(gid)
        cases = goal.cases()
        for c in cases:
            assert c.expected["goal_id"] == gid
            assert c.expected["domain"] == goal.domain
            assert c.expected["oracle"]
            assert isinstance(c.expected["reference_digest"], str) and len(c.expected["reference_digest"]) == 64
            # Expected values are not stored in benchmark cases for extended goals.
            for port in goal.outputs:
                assert port.key not in c.expected
            if c.suite not in ("development", "public"):
                assert goal.public_context(c) == {}
                _requires_truthy(goal, c)
        if goal.__class__.__name__ == "ReferenceGoal":
            # Rebuild the spec wrapper from the same spec: deterministic seeds -> identical inputs.
            fresh = goal.spec.build()
        else:
            fresh = goal.__class__()
        fresh_cases = fresh.cases()
        assert [c.id for c in fresh_cases] == [c.id for c in cases]
        assert [digest_value(c.inputs) for c in fresh_cases] == [digest_value(c.inputs) for c in cases]
        assert [c.expected["reference_digest"] for c in fresh_cases] == [
            c.expected["reference_digest"] for c in cases
        ]
    # Mutating emitted input copies cannot affect subsequent generation.
    goal = resolve_goal("csv_parse")
    first = goal.cases()
    digest_before = digest_value(first[0].inputs)
    mutated = copy.deepcopy(first[0].inputs)
    mutated["raw"]["text"] = "corrupted"
    assert digest_value(goal.cases()[0].inputs) == digest_before


@pytest.mark.parametrize("gid", ["csv_parse", "sensor_detrend_zscore", "dijkstra_city", "energy_extended"])
def test_extended_manual_reference_plan_and_validator_mutants(gid):
    goal = resolve_goal(gid)
    cases = goal.cases()
    plan = goal.manual_plan()
    res, meta, _ = run_plan_cases(
        plan,
        [{"case_id": c.id, "inputs": c.inputs} for c in cases],
        timeout_s=120,
    )
    assert meta.get("sandbox_ok") is True
    assert len(res) == len(cases)
    for c, raw in zip(cases, res):
        assert raw.get("ok") is True, f"{gid}/{c.id}: {raw.get('error')}"
        chk = goal.validate_case(c, raw["outputs"])
        assert chk.passed, f"{gid}/{c.id}: {chk.counterexamples}"
    # Validator audit: control must pass, every generic mutant must be rejected.
    case, raw = cases[0], res[0]
    mutants = goal.mutants(case, raw["outputs"])
    assert len(mutants) >= 5
    control = [m for m in mutants if m["name"] == "unmodified reference"]
    assert len(control) == 1
    assert goal.validate_case(case, control[0]["outputs"]).passed is True
    for m in mutants:
        if m["name"] == "unmodified reference":
            continue
        assert goal.validate_case(case, m["outputs"]).passed is False, m["name"]


def test_generalisation_splits_perturbation_transfer_and_hidden_boundary():
    plan = resolve_goal("dijkstra_city").manual_plan()
    result = evaluate_generalisation("dijkstra_city", plan, include_transfer=True)
    assert result["evaluated"] is True
    declared = result["declared_splits"]
    assert declared["summary"]["fully_passed"] is True
    assert declared["summary"]["cases_total"] == 11
    assert declared["summary"]["passed"] == 11
    assert {s: v["cases_total"] for s, v in declared["splits"].items()} == {
        "development": 2,
        "public": 3,
        "heldout": 4,
        "adversarial": 2,
    }
    assert declared["splits"]["heldout"]["passed"] == 4
    for rec in declared["cases"]:
        if not rec["exposed_context"]:
            assert rec["split"] in ("heldout", "adversarial")
            for key in ("counterexamples", "title", "inputs", "expected", "outputs"):
                assert key not in rec
    # Perturbation probes use fresh seeds, are separate from declared cases, and pass.
    pe = result["perturbation"]
    assert pe["available"] is True and pe["evaluated"] is True
    assert pe["included_in_declared_splits"] is False
    assert pe["cases_total"] == 4 and pe["passed"] == 4
    declared_ids = {c.id for c in resolve_goal("dijkstra_city").cases()}
    assert not ({s["case_id"] for s in pe["seeds"]} & declared_ids)
    assert len({s["seed"] for s in pe["seeds"]}) == 4
    # Same plan transfers to sibling typed contracts only after real validation.
    tr = result["transfer"]
    assert tr["compatible_target_ids"] == ["dijkstra_station", "dijkstra_task"]
    assert tr["verified_transfer_target_ids"] == ["dijkstra_station", "dijkstra_task"]
    assert all(t["transferred"] is True for t in tr["targets"])
    assert tr["candidates_considered"] == 47

    # Incompatible typed goal is rejected statically and never executed.
    binding = plan_binding(plan, resolve_goal("csv_parse"), REGISTRY)
    assert binding["ok"] is False and "unknown artifact" in binding["error"]
    assert plan_binding(plan, resolve_goal("dijkstra_station"), REGISTRY)["ok"] is True

    # Core fixed-scenario goals honestly report perturbation as unavailable.
    core_plan = GOALS["features"].manual_plan()
    core_pe = evaluate_perturbation("features", core_plan)
    assert core_pe["available"] is False and core_pe["evaluated"] is False
    assert core_pe["cases_total"] == 0 and core_pe["pass_rate"] is None
    assert core_pe["unavailable"][0]["status"] == "unavailable"

    # Disabled components report unavailable, never a fabricated pass.
    only_splits = evaluate_generalisation(
        "csv_parse",
        resolve_goal("csv_parse").manual_plan(),
        include_perturbation=False,
        include_transfer=False,
    )
    assert only_splits["perturbation"]["available"] is False
    assert only_splits["transfer"]["available"] is False
    assert {u["component"] for u in only_splits["unavailable"]} >= {"perturbation", "transfer"}


def test_generalisation_reports_actual_failures_without_hidden_leak():
    goal = GOALS["features"]
    greedy = discover(REGISTRY, goal.inputs, goal.outputs, include_latent=False).candidates[0]
    result = evaluate_plan_splits("features", greedy.plan.to_dict())
    assert result["evaluated"] is True
    assert result["goal_id"] == "features"
    assert result["summary"]["fully_passed"] is False
    assert result["summary"]["failed"] > 0
    assert result["summary"]["hidden_failed"] >= 1
    hidden = [r for r in result["cases"] if not r["exposed_context"]]
    assert hidden and all("counterexamples" not in r for r in hidden)
    # Surface-only search on an extended goal is a real baseline row, not an oracle.
    extended_goal = resolve_goal("dijkstra_city")
    row = run_surface_search("dijkstra_city", __import__("mori.adversary", fromlist=["ProofLab"]).ProofLab(extended_goal, REGISTRY))
    assert row["goal_id"] == "dijkstra_city" and row["available"] is True
    assert row["tests_total"] == 11


def test_extended_coding_agent_row_is_honestly_unavailable():
    client = OllamaClient()
    row = run_coding_agent("csv_parse", client)
    assert row["available"] is False
    assert row["details"]["unavailable_reason"] == "no_coding_agent_spec_for_goal"
    assert row["tests_total"] == 11 and row["tests_passed"] == 0
    assert "not fabricated" in row["notes"] or "left unevaluated" in row["notes"]


def test_benchmark_runner_smoke_on_extended_goals(tmp_path):
    data = run_benchmark(
        output_dir=tmp_path,
        skip_llm=True,
        goals=["csv_parse", "dijkstra_city"],
        methods=["manual_predefined", "mori", "surface_graph_search", "workflow_orchestration", "llm_tool_selection"],
        log=lambda *a, **k: None,
    )
    assert data["schema"] == "mori.benchmark.v2"
    assert len(data["goals"]) == 2 and len(data["rows"]) == 10
    assert data["methodology"]["cases_total"] == 22
    assert data["methodology"]["goals_total"] == 2
    assert data["methodology"]["cases_by_suite"] == {
        "development": 4,
        "public": 6,
        "heldout": 8,
        "adversarial": 4,
    }
    by_goal = {g["id"]: g for g in data["goals"]}
    assert by_goal["csv_parse"]["domain"] == "data_and_text"
    assert by_goal["dijkstra_city"]["domain"] == "graphs"
    agg = {a["method"]: a for a in data["aggregate"]}
    for method in ("manual_predefined", "mori", "surface_graph_search", "workflow_orchestration"):
        assert agg[method]["available"] is True
        assert agg[method]["goals_verified"] == 2
        assert agg[method]["tests_passed"] == 22 and agg[method]["tests_total"] == 22
    # Both smoke goals are solved by a single operator, so they pass validation
    # but must not be reported as fully certified (the singleton check fails).
    assert agg["mori"]["certified_goals"] == 0
    assert agg["mori"]["certified_composed"] == 0
    assert agg["llm_tool_selection"]["available"] is False
    assert agg["llm_tool_selection"]["tests_total"] == 0
    # Report and latest JSON are written from the real run.
    assert (tmp_path / "latest.json").exists()
    report = (tmp_path / "REPORT.md").read_text()
    assert "22 test cases" in report and "unavailable" in report
    assert "mori.benchmark.v2" == json.loads((tmp_path / "latest.json").read_text())["schema"]


def test_generalisation_and_methodology_api(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB", str(tmp_path / "gen.sqlite3"))
    storage_mod.reset_default_store()
    try:
        with TestClient(app) as client:
            r = client.get("/api/methodology")
            assert r.status_code == 200
            assert r.json()["cases_total"] == 500 and r.json()["goals_total"] == 48
            r = client.get("/api/goals-extended")
            assert r.status_code == 200 and len(r.json()["goals"]) == 48
            plan = resolve_goal("dijkstra_city").manual_plan()
            r = client.post(
                "/api/generalisation/evaluate",
                json={
                    "goal_id": "dijkstra_city",
                    "plan": plan,
                    "include_perturbation": False,
                    "include_transfer": False,
                },
            )
            assert r.status_code == 200
            body = r.json()
            assert body["declared_splits"]["summary"]["passed"] == 11
            assert body["perturbation"]["available"] is False
            r = client.post("/api/generalisation/evaluate", json={"goal_id": "nope", "plan": plan})
            assert r.status_code == 404
            r = client.post("/api/generalisation/evaluate", json={"goal_id": "csv_parse"})
            assert r.status_code == 422
            # Stored run generalisation endpoint uses the verified plan only.
            run = client.post("/api/discover", json={"goal_id": "features"}).json()["run"]
            rid = run["id"]
            r = client.post(f"/api/runs/{rid}/generalisation?include_perturbation=false&include_transfer=false")
            assert r.status_code == 200
            gen = r.json()
            assert gen["goal_id"] == "features" and gen["declared_splits"]["summary"]["passed"] == 10
            assert gen["perturbation"]["available"] is False
            stored = client.get(f"/api/runs/{rid}").json()
            assert stored["generalisation"]["plan_digest"] == gen["plan_digest"]
            assert client.post("/api/runs/no-such-run/generalisation").status_code == 404
    finally:
        storage_mod.reset_default_store()

def test_benchmark_cli_accepts_extended_and_explicit_goals():
    from mori.cli import build_parser

    args = build_parser().parse_args(
        ["benchmark", "--extended", "--skip-llm", "--goals", "csv_parse", "energy", "--output-dir", "/tmp/mori-bench"]
    )
    assert args.extended is True
    assert args.skip_llm is True
    assert args.goals == ["csv_parse", "energy"]
    assert args.output_dir == "/tmp/mori-bench"
