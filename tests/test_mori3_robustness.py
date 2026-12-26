"""Tests for MORI 3.0 Phase 5: Robustness Laboratory."""

from __future__ import annotations

import os

import pytest

from mori.generalisation import extract_verified_plan
from mori.pipeline import run_discovery
from mori.robustness import (
    CATEGORIES,
    NAMESPACE,
    generate_robustness_cases,
    list_experiments,
    replay_experiment,
    run_robustness,
)
from mori.storage import RunStore


@pytest.fixture(scope="module")
def csv_parse_run():
    run = run_discovery("csv_parse")
    plan = extract_verified_plan(run)
    assert plan is not None
    return run, plan


def test_generated_cases_cover_all_declared_mutation_families():
    gen = generate_robustness_cases("csv_parse", seed=123, per_category=2)
    assert gen["extended_goal"] is True
    assert gen["seed"] == 123
    for cat in CATEGORIES:
        assert len(gen["categories"][cat]) == 2, cat
    assert gen["unavailable"] == []
    # Same seed -> same generated case ids/inputs; fresh seed -> different inputs.
    gen_same = generate_robustness_cases("csv_parse", seed=123, per_category=2)
    assert [c.id for c in gen["categories"]["noise"]] == [c.id for c in gen_same["categories"]["noise"]]
    assert [c.inputs for c in gen["categories"]["noise"]] == [c.inputs for c in gen_same["categories"]["noise"]]
    gen_other = generate_robustness_cases("csv_parse", seed=124, per_category=2)
    assert [c.inputs for c in gen["categories"]["noise"]] != [c.inputs for c in gen_other["categories"]["noise"]]


def test_robustness_persists_reproducible_experiment_and_replays(tmp_path, csv_parse_run):
    run, plan = csv_parse_run
    store = RunStore(tmp_path / "rob.sqlite3")
    res = run_robustness("csv_parse", plan, seed=42, per_category=2, store=store, persist=True, run_id=run["id"])
    assert res["schema"] == "mori.robustness.experiment.v1"
    assert res["goal_id"] == "csv_parse"
    assert res["seed"] == 42
    assert res["replayable"] is True
    assert res["plan_digest"]
    assert res["distributions_tested"] == list(CATEGORIES)
    for cat in CATEGORIES:
        block = res["categories"][cat]
        assert block["available"] is True
        assert block["generated_cases"] == 2
        assert block["executed"] == 2
        assert len(block["wilson_95_ci"]) == 2
        assert 0.0 <= block["wilson_95_ci"][0] <= block["wilson_95_ci"][1] <= 1.0
    summary = res["summary"]
    assert summary["cases_generated"] == 2 * len(CATEGORIES)
    assert summary["cases_executed"] == summary["cases_generated"]
    assert summary["passed"] + summary["failed"] == summary["cases_executed"]
    assert summary["pass_rate"] is not None
    assert summary["wilson_95_ci"] is not None
    assert isinstance(summary["failure_categories"], dict)
    assert res["declared_replay"]["cases_total"] > 0
    assert res["reproducibility"]["fresh_worker_rerun"] is True
    assert res["reproducibility"]["reproducible"] == (
        not res["reproducibility"]["mismatches"] and res["reproducibility"]["cases_compared"] > 0
    )
    assert res["reproducibility"]["original_worker_pid"] != res["reproducibility"]["rerun_worker_pid"]
    # Cross-platform is honestly reported unavailable, not inferred.
    assert res["cross_platform_reproducibility"]["available"] is False
    assert res["cross_platform_reproducibility"]["status"] == "unavailable"
    assert res["limitations"]
    assert res["explicit_non_claims"]
    # Stored and listable.
    stored = store.get_record(NAMESPACE, res["id"])
    assert stored is not None and stored["id"] == res["id"]
    listed = list_experiments(store)
    assert any(x["id"] == res["id"] for x in listed)

    # Deterministic replay with the recorded seed/plan/params.
    replay = replay_experiment(res["id"], store=store, persist=True)
    assert replay["schema"] == "mori.robustness.replay.v1"
    assert replay["available"] is True
    assert replay["reproducible"] is True
    assert replay["mismatches"] == []
    assert replay["declared_mismatches"] == []
    assert replay["cases_compared"] == summary["cases_executed"]
    assert replay["replay_worker"]["pid"] != os.getpid()
    assert replay["replay_worker"]["sandbox_ok"] is True


def test_robustness_is_deterministic_for_same_seed(tmp_path, csv_parse_run):
    _run, plan = csv_parse_run
    store = RunStore(tmp_path / "rob.sqlite3")
    a = run_robustness("csv_parse", plan, seed=7, per_category=1, store=store, persist=False)
    b = run_robustness("csv_parse", plan, seed=7, per_category=1, store=store, persist=False)
    assert a["result_digest"] == b["result_digest"]
    assert a["summary"]["passed"] == b["summary"]["passed"]
    assert a["summary"]["failed"] == b["summary"]["failed"]


def test_core_goal_reports_semantic_perturbation_unavailable_honestly(tmp_path):
    # Core hand-authored goals have no parameterised generator + independent
    # oracle, so the lab must say so rather than fabricate perturbation cases.
    run = run_discovery("features")
    plan = extract_verified_plan(run)
    assert plan is not None
    store = RunStore(tmp_path / "rob.sqlite3")
    res = run_robustness("features", plan, seed=11, per_category=2, store=store, persist=True)
    assert res["goal_id"] == "features"
    assert res["summary"]["cases_generated"] == 0
    assert res["summary"]["cases_executed"] == 0
    assert res["summary"]["pass_rate"] is None
    assert res["distributions_tested"] == []
    assert res["unavailable"]
    assert any("perturbation" in str(u).lower() or "core" in str(u).lower() for u in res["unavailable"])
    assert any("core" in lim.lower() for lim in res["limitations"])
    # Declared-suite replay still runs in fresh workers and is evidence.
    assert res["declared_replay"]["cases_total"] > 0
    assert res["declared_replay"]["reproducible"] is True


def test_replay_unknown_experiment_raises_keyerror(tmp_path):
    store = RunStore(tmp_path / "rob.sqlite3")
    with pytest.raises(KeyError):
        replay_experiment("rob_missing", store=store)
