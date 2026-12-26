"""Tests for MORI 3.0 Phase 8: structured research missions."""

from __future__ import annotations

from mori.missions import (
    NAMESPACE,
    approve_mission,
    cancel_mission,
    create_mission,
    get_mission,
    list_missions,
    run_mission,
)
from mori.storage import RunStore


def test_approval_gate_and_bounded_invention_mission(tmp_path):
    store = RunStore(tmp_path / "missions.sqlite3")
    mission = create_mission("Clamp 2x+1 between -10 and 10", require_approval=True, store=store)
    assert mission["schema"] == "mori.research_mission.v1"
    assert mission["status"] == "awaiting_approval"
    assert mission["approval"]["required"] is True
    assert mission["approval"]["approved"] is False
    assert mission["approval"]["reasons"]
    assert mission["hypotheses"] and mission["experiment_plan"]
    assert all(h["status"] == "untested" for h in mission["hypotheses"])
    assert mission["budget"]["limit_usd"] == 0.0
    assert "local deterministic" in mission["budget"]["note"].lower()

    blocked = run_mission(mission["id"], store=store)
    assert blocked["ok"] is False
    assert blocked["status"] == "awaiting_approval"
    assert any("approval" in e.lower() for e in blocked["errors"])
    mid = get_mission(mission["id"], store=store)
    assert mid["status"] == "awaiting_approval"
    assert mid["experiments"] == []

    approved = approve_mission(mission["id"], approver="lead", note="looks bounded", store=store)
    assert approved["ok"] is True
    mid = get_mission(mission["id"], store=store)
    assert mid["approval"]["approved"] is True
    assert mid["approval"]["approved_by"] == "lead"
    assert any("approv" in h["event"].lower() for h in mid["history"])

    res = run_mission(mission["id"], store=store)
    assert res["ok"] is True
    assert res["status"] == "completed"
    assert res["outcome"] == "bounded_component_invented"

    full = get_mission(mission["id"], store=store)
    assert len(full["mission_digest"]) == 64
    assert full["completed_at"]
    assert len(full["experiments"]) == 1
    exp = full["experiments"][0]
    assert exp["experiment_id"] == "exp-1"
    assert exp["operation"] == "invention"
    assert exp["invention_status"] == "REGISTERED"
    assert exp["invention_id"]
    assert exp["verification"]["independent_oracle"] is True
    assert exp["verification"]["cases_passed"] == exp["verification"]["cases_total"] > 0
    assert exp["verification"]["cases_total"] >= 12
    assert exp["component_id"].startswith("gen_")
    assert exp["source_digest"] and len(exp["source_digest"]) == 64
    assert exp["rejection_reasons"] == []

    hyps = {h["name"]: h for h in full["hypotheses"]}
    assert hyps["bounded_invention_feasible"]["status"] == "supported"
    assert hyps["unsupported_scope"]["status"] == "rejected"
    assert hyps["unsupported_scope"].get("verdict")
    # Only supported/rejected hypotheses exist; nothing unverified is claimed verified.
    assert all(h["status"] in ("supported", "rejected") for h in full["hypotheses"])
    assert full["architecture_comparison"]
    assert full["unsupported_claims"]
    assert full["final_report"]["schema"] == "mori.research_mission.report.v1"
    assert full["final_report"]["outcome"] == "bounded_component_invented"
    assert full["final_report"]["hypotheses_supported"] == ["bounded_invention_feasible"]
    assert full["final_report"]["hypotheses_rejected"] == ["unsupported_scope"]
    md = full["final_report"]["markdown"]
    assert "Objective" in md
    assert "Competing hypotheses" in md and "bounded_invention_feasible" in md
    assert len(full["final_report"]["evidence_digest"]) == 64
    assert full["reproducibility"]
    assert full["limitations"] and full["explicit_non_claims"]
    assert any(x["id"] == mission["id"] for x in list_missions(store=store))
    assert store.get_record(NAMESPACE, mission["id"]) is not None


def test_goal_mission_compares_architectures_and_rejects_failed_hypotheses(tmp_path):
    store = RunStore(tmp_path / "missions.sqlite3")
    mission = create_mission(
        "Remove exact duplicate rows from this CSV while preserving first-seen order.",
        max_experiments=4,
        store=store,
    )
    assert mission["status"] in ("ready", "planned", "pending")
    res = run_mission(mission["id"], store=store)
    assert res["ok"] is True
    assert res["status"] == "completed"
    assert res["outcome"] == "certified_composed"

    full = get_mission(mission["id"], store=store)
    assert full["interpretation"]["goal_id"] == "csv_dedupe"
    ops = [e["operation"] for e in full["experiments"]]
    assert "discovery_surface" in ops and "discovery_full" in ops
    assert "counterfactual" in ops
    by_op = {e["operation"]: e for e in full["experiments"]}
    full_exp = by_op["discovery_full"]
    assert full_exp["verified"] is True
    assert full_exp["certificate_all_passed"] is True
    assert full_exp["classification"] == "composed"
    assert full_exp["tests_passed"] == full_exp["tests_total"] > 0
    assert full_exp["reproducible"] is True
    counter = by_op["counterfactual"]
    assert counter["verified"] is False
    assert counter["classification"] == "no_viable_capability"
    assert counter["certificate_all_passed"] is False
    assert counter["excluded_component"]
    assert counter["excluded_component"] in counter["baseline_full_verified_sequence"]
    assert counter["necessity_observed"] is True
    # A conditional experiment that did not apply is marked skipped, not faked.
    assert by_op["invention"]["skipped"] is True
    assert "verified" not in by_op["invention"]
    # At least one hypothesis is rejected with a concrete reason; failed
    # hypotheses are never promoted to verified.
    rejected = [h for h in full["hypotheses"] if h["status"] == "rejected"]
    assert rejected
    for h in rejected:
        assert h.get("reason") or h.get("verdict")
        assert h["status"] != "supported"
    supported = [h for h in full["hypotheses"] if h["status"] == "supported"]
    assert supported
    assert full["architecture_comparison"]
    assert full["failure_analysis"] is not None
    assert full["final_report"]["experiments_completed"] >= 3
    assert full["final_report"]["markdown"].startswith("# Research mission")
    assert len(full["final_report"]["evidence_digest"]) == 64
    assert full["budget"]["spent_usd"] == 0.0
    assert full["unsupported_claims"] == []
    assert full["limitations"] and full["explicit_non_claims"]
    assert full["history"] and full["history"][0]["event"]


def test_unsupported_objective_makes_no_capability_claim(tmp_path):
    store = RunStore(tmp_path / "missions.sqlite3")
    mission = create_mission("Write a poem and send an email to my boss", require_approval=True, store=store)
    assert mission["status"] == "awaiting_approval"
    approve_mission(mission["id"], approver="lead", store=store)
    res = run_mission(mission["id"], store=store)
    assert res["ok"] is True
    assert res["outcome"] == "unsupported"
    full = get_mission(mission["id"], store=store)
    hyps = {h["name"]: h for h in full["hypotheses"]}
    assert hyps["unsupported_scope"]["status"] == "supported"
    assert hyps["bounded_invention_feasible"]["status"] == "rejected"
    assert hyps["bounded_invention_feasible"].get("reason") or hyps["bounded_invention_feasible"].get("verdict")
    assert any("unsupported" in s.lower() for s in full["unsupported_claims"])
    assert any("no capability is claimed" in s.lower() for s in full["unsupported_claims"])
    assert full["final_report"]["outcome"] == "unsupported"
    assert "unsupported" in full["final_report"]["markdown"].lower()
    # The rejected invention attempt is retained with its rejection reasons.
    assert full["experiments"]
    for exp in full["experiments"]:
        assert exp.get("invention_status") != "REGISTERED"


def test_cancelled_mission_cannot_run(tmp_path):
    store = RunStore(tmp_path / "missions.sqlite3")
    mission = create_mission("Normalize whitespace", store=store)
    cancelled = cancel_mission(mission["id"], reason="not needed", store=store)
    assert cancelled["ok"] is True
    mid = get_mission(mission["id"], store=store)
    assert mid["status"] == "cancelled"
    blocked = run_mission(mission["id"], store=store)
    assert blocked["ok"] is False
    assert blocked["status"] == "cancelled"
    assert any("cancel" in e.lower() for e in blocked["errors"])
