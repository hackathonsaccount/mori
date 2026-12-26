"""Tests for MORI 3.0 Phase 3: Architecture Discovery Intelligence (ADI)."""

from __future__ import annotations

import pytest

from mori.adi import (
    NAMESPACE,
    adi_ablation,
    adi_status,
    build_advice,
    guided_search,
    ingest_run,
)
from mori.pipeline import run_discovery
from mori.storage import RunStore


@pytest.fixture(scope="module")
def discovered():
    # Certified composed run, reused read-only by this module's tests.
    return run_discovery("csv_dedupe")


def test_ingest_and_advice_are_advisory_and_separated(tmp_path, discovered):
    store = RunStore(tmp_path / "adi.sqlite3")
    assert adi_status(store)["architecture_records"] == 0
    rec = ingest_run(discovered, store=store, persist=True)
    assert rec["goal_id"] == "csv_dedupe"
    assert rec["run_id"] == discovered["id"]
    assert store.get_record(NAMESPACE, rec["run_id"]) is not None
    st = adi_status(store)
    assert st["architecture_records"] == 1
    assert "advisory" in st["separation"]

    advice = build_advice("csv_dedupe", store=store)
    assert advice["schema"] == "mori.adi.advice.v1"
    assert advice["goal_id"] == "csv_dedupe"
    assert advice["history_records_considered"] >= 1
    assert advice["separation"]["verification_authority"] == "none"
    assert advice["separation"]["deterministic_validation_still_required"] is True
    assert advice["selection_reasons"]
    # Recommendations are explicitly labelled suggestions, never verification.
    for item in advice["recommendations"]:
        assert item["verification_status"] == "suggestion_only"
    assert advice["retrieved_architectures"]
    # Similar-goal transfer: retrieval is ranked with a similarity score and reasons.
    retrieved = advice["retrieved_architectures"][0]
    assert retrieved["similarity"] >= 0.0
    assert retrieved["sequence"]


def test_ingest_is_idempotent_per_run(tmp_path, discovered):
    store = RunStore(tmp_path / "adi.sqlite3")
    first = ingest_run(discovered, store=store, persist=True)
    second = ingest_run(discovered, store=store, persist=True)
    assert first["run_id"] == second["run_id"] == discovered["id"]
    assert len(store.list_records(NAMESPACE, limit=50)) == 1


def test_guided_search_returns_unverified_candidates_and_differs_by_memory(tmp_path):
    store = RunStore(tmp_path / "adi.sqlite3")
    before = guided_search("text_normalize", store=store, use_memory=True)
    assert before["goal_id"] == "text_normalize"
    assert before["candidate_count"] >= 1
    assert before["verification_status"] == "candidates_are_unverified_until_proof_lab"
    assert isinstance(before["advice"], dict)
    # No history yet -> ADI was a no-op, reported honestly.
    assert before["advice"]["history_records_considered"] == 0
    assert "No similar historical architecture records" in " ".join(before["advice"]["selection_reasons"])

    # With memory the candidate surface remains type-safe and verification is still required.
    run = run_discovery("text_normalize")
    ingest_run(run, store=store, persist=True)
    after = guided_search("text_normalize", store=store, use_memory=True)
    assert after["candidate_count"] >= 1
    assert after["advice"]["history_records_considered"] >= 1
    assert after["verification_status"] == "candidates_are_unverified_until_proof_lab"
    assert after["candidates"][0]["plan"]["nodes"]


def test_adi_ablation_does_not_regress_verified_candidates(tmp_path):
    store = RunStore(tmp_path / "adi.sqlite3")
    run = run_discovery("csv_dedupe")
    ingest_run(run, store=store, persist=True)
    res = adi_ablation(["csv_dedupe"], store=store, evaluate=True)
    assert res["schema"] == "mori.adi.ablation.v1"
    assert res["evaluate"] is True
    assert res["goal_ids"] == ["csv_dedupe"]
    summary = res["summary"]
    assert summary["goals"] == 1
    assert summary["goals_with_verified_baseline"] == 1
    assert summary["goals_with_verified_guided"] == 1
    assert summary["candidate_verification_preserved"] == 1
    assert summary["regressions"] == []
    row = res["rows"][0]
    assert row["goal_id"] == "csv_dedupe"
    assert row["evaluated"] is True
    assert row["candidate_verification_preserved"] is True
    assert row["guided_verified"] >= row["baseline_verified"] >= 1
    assert row["baseline_candidates"] >= 1
    assert "not" in res["scope_note"].lower() or "outside" in res["scope_note"].lower()


def test_adi_ablation_without_evaluation_is_fast_and_honest(tmp_path):
    store = RunStore(tmp_path / "adi.sqlite3")
    res = adi_ablation(["csv_parse", "text_normalize"], store=store, evaluate=False)
    assert res["evaluate"] is False
    assert len(res["rows"]) == 2
    for row in res["rows"]:
        assert "evaluated" not in row or row["evaluated"] is not True
        assert row["baseline_candidates"] >= 1
        assert row["guided_candidates"] >= 1
    assert "evaluated" not in res["summary"] or res["summary"].get("goals_with_verified_baseline") is None
