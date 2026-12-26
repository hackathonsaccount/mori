"""Tests for MORI 3.0 Phase 4: Benchmark Arena."""

from __future__ import annotations

import json

import pytest

from mori.benchmark.arena import ARENA_METHOD_ORDER, ARENA_SCHEMA, run_arena


@pytest.fixture(scope="module")
def arena(tmp_path_factory):
    out = tmp_path_factory.mktemp("arena")
    res = run_arena(
        goals=["audit"],
        trials=2,
        skip_llm=True,
        output_dir=out,
        log=lambda *a, **k: None,
    )
    return res, out


def test_arena_schema_methods_and_honest_unavailability(arena):
    res, _out = arena
    assert res["schema"] == ARENA_SCHEMA
    assert res["mori_version"] == "3.0.0"
    assert [m["id"] for m in res["methods"]] == list(ARENA_METHOD_ORDER)
    assert res["configuration"]["skip_llm"] is True
    assert res["configuration"]["trials"] == 2
    assert [g["id"] for g in res["goals"]] == ["audit"]

    by_id = {a["method"]: a for a in res["aggregate"]}
    assert set(by_id) == set(ARENA_METHOD_ORDER)

    # Deterministic local methods completed, with repeated-trial reproducibility.
    for method in ("mori", "manual_predefined", "surface_graph_search", "workflow_orchestration"):
        agg = by_id[method]
        assert agg["available"] is True
        assert agg["completion_rate"] == 1.0
        assert agg["correctness_rate"] == 1.0
        assert agg["invalid_plan_rate"] == 0.0
        assert agg["reproducibility"]["goals_with_repeated_trials"] == 1
        assert agg["reproducibility"]["rate"] == 1.0
        assert agg["completion_wilson_95_ci"] is not None
        assert agg["latency_total_ms_mean"] is not None
        assert agg["estimated_cost_usd_total"] == 0.0
        assert agg["llm_tokens_total"] is None
    assert by_id["mori"]["false_positive_rate"] == 0.0
    assert by_id["mori"]["certified_emergence"]["certified_goals_unique"] == 1
    assert by_id["mori"]["certified_emergence"]["composed_goal_trials"] == 2
    assert by_id["mori"]["certified_emergence"]["latent_goal_trials"] == 0
    assert by_id["mori"]["generalisation"]["hidden_suites"]["rate"] == 1.0

    # LLM / coding-agent baselines were not available in this environment and
    # are reported honestly with reasons, never filled with fabricated numbers.
    for method in ("llm_tool_selection", "llm_assisted_planning", "coding_agent"):
        agg = by_id[method]
        assert agg["available"] is False
        assert agg["completion_rate"] is None
        assert agg["tests_total"] == 0
        assert agg["unavailable_reason"]
        assert agg["failure_analysis"]["counts"].get("unavailable") == 2


def test_arena_rows_raw_exports_and_report(arena):
    res, out = arena
    assert len(res["rows"]) == 7 * 2
    for row in res["rows"]:
        for key in (
            "method",
            "goal_id",
            "available",
            "verified",
            "classification",
            "certified",
            "tests_passed",
            "tests_total",
            "suite_counts",
            "suites",
            "failures",
        ):
            assert key in row
    mori_rows = [r for r in res["rows"] if r["method"] == "mori"]
    assert len(mori_rows) == 2
    for row in mori_rows:
        assert row["verified"] is True and row["certified"] is True
        assert row["tests_passed"] == row["tests_total"] == 11
        assert row["suites"]["holdout"]["passed"] == 4
        assert row["suites"]["adversarial"]["passed"] == 4
        assert row["details"]["verified_sequence"][0] == "csv_parse"

    # Raw per-goal exports are real and self-contained JSON.
    raw_files = res["raw_files"]
    assert len(raw_files) == 7 * 2
    for entry in raw_files:
        p = out / entry["file"]
        assert p.exists(), entry["file"]
        data = json.loads(p.read_text(encoding="utf-8"))
        if "method" in data:
            assert data["method"] == entry["method"]
        else:
            # MORI raw export includes both the summary row and the full run.
            assert data["row"]["method"] == entry["method"]
            assert data["run"]["id"]
        goal_id = data.get("goal_id") or data.get("row", {}).get("goal_id")
        assert goal_id == entry["goal_id"]

    latest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    assert latest["schema"] == ARENA_SCHEMA and latest["generated_at"] == res["generated_at"]
    report = (out / "REPORT.md").read_text(encoding="utf-8")
    assert "# MORI 3.0 Benchmark Arena Report" in report
    assert "LLM" in report and "unavailable" in report.lower()
    assert "mori" in report


def test_arena_baseline_comparison_and_per_domain(arena):
    res, _out = arena
    assert set(res["per_domain"]) == set(ARENA_METHOD_ORDER)
    assert res["per_domain"]["mori"]["audit"]["verified"] == 2
    assert res["per_domain"]["mori"]["audit"]["completion_rate"] == 1.0
    assert res["per_domain"]["manual_predefined"]["audit"]["verified"] == 2

    baseline = res["baseline_comparison"]
    assert baseline["available"] is True
    assert baseline["baseline_schema"] == "mori.benchmark.v2"
    assert baseline["total_regressions"] == 0
    assert baseline["regressions_reported_honestly"] is True
    mori_cmp = baseline["matched_by_method"]["mori"]
    assert mori_cmp["matched_goal_trials"] >= 1
    assert mori_cmp["regression_count"] == 0
    assert mori_cmp["has_regressions"] is False
    # Every aggregate reports failure analysis by category, including honestly
    # counted unavailable baseline rows.
    by_id = {a["method"]: a for a in res["aggregate"]}
    assert by_id["llm_tool_selection"]["failure_analysis"]["counts"].get("unavailable") == 2
    assert by_id["llm_tool_selection"]["failure_analysis"]["failed_goal_trials"] == 2
    assert by_id["mori"]["failure_analysis"]["counts"] == {}
    assert by_id["mori"]["failure_analysis"]["failed_goal_trials"] == 0

    # Environment metadata never contains secrets.
    env = res["environment"]
    assert env["isolation"]["container_isolation"].lower().startswith("unavailable")
    assert env["llm"]["api_key_present"] in (True, False, None)
    assert "sk-" not in json.dumps(env)
    assert res["limitations"] and res["explicit_non_claims"]


def test_arena_rejects_unknown_method(tmp_path):
    with pytest.raises(ValueError, match="unknown arena method"):
        run_arena(
            goals=["audit"],
            methods=["not_a_method"],
            skip_llm=True,
            output_dir=tmp_path / "arena",
            log=lambda *a, **k: None,
        )
