"""Tests for MORI 2.0 phases 1-3: hypotheses, refinement, certificates."""

from __future__ import annotations

import copy
import datetime as dt

import pytest
from fastapi.testclient import TestClient

import mori.components  # noqa: F401 - register default library
from mori import storage as storage_mod
from mori.api import app
from mori.certificates import (
    CERTIFICATE_SCHEMA,
    EXPIRED_OR_VERSION_MISMATCH,
    INSUFFICIENT_EVIDENCE,
    REJECTED,
    VERIFIED,
    VERIFIED_WITH_LIMITATIONS,
    build_certificate_artifact,
    sha256_json,
    verify_certificate,
)
from mori.core import REGISTRY, Registry
from mori.goals import GOALS
from mori.hypotheses import (
    STATUSES,
    LifecycleError,
    analyze_component_implementation,
    empirical_test_hypothesis,
    generate_hypotheses,
    generate_type_checked_hypotheses,
    hypothesis_catalog,
)
from mori.pipeline import run_discovery
from mori.refinement import (
    RefinementLimits,
    classify_failure,
    propose_amendments,
    refine_evaluations,
)


# ---------------------------------------------------------------------------
# Phase 1: autonomous hypotheses
# ---------------------------------------------------------------------------


def test_generic_hypothesis_generation_from_component_information():
    hyps_a = generate_hypotheses(REGISTRY)
    hyps_b = generate_hypotheses(REGISTRY)
    assert [h.id for h in hyps_a] == [h.id for h in hyps_b]
    assert [h.id for h in hyps_a] == [h.to_dict()["id"] for h in hyps_b]

    by_key = {(h.component_id, h.role_id): h for h in hyps_a}
    assert ("viterbi_decode", "layered_argmin_path") in by_key
    assert ("knapsack_cargo_planner", "additive_budget_selection") in by_key
    # Additional inferred roles beyond the two hand-authored latent roles.
    assert ("interval_scheduler", "weighted_interval_selection") in by_key
    assert ("dijkstra_shortest_path", "generic_shortest_path") in by_key
    assert ("circular_shift_coupling_test", "generic_surrogate_significance") in by_key
    assert len(hyps_a) >= 7

    for h in hyps_a:
        assert h.status == "PROPOSED"
        assert h.confidence == 0.0
        assert h.confidence_calibrated is False
        assert h.evidence_strength == "none"
        assert h.claim and h.rationale and h.assumptions and h.limitations
        assert h.contract.inputs and h.contract.outputs and h.contract.guarantee
        prov = h.provenance
        assert prov["generated_by"] == "mori.hypotheses/v1"
        assert prov["source_component_id"] == h.component_id
        assert prov["implementation_digest"] and prov["metadata_digest"]
        kinds = {e["kind"] for e in prov["evidence"]}
        assert kinds == {"contract_metadata", "implementation_call_graph", "archetype_match"}
        assert prov["matched_signals"]


def test_static_analysis_is_real_ast_and_call_graph_evidence():
    fp = analyze_component_implementation(REGISTRY.get("knapsack_cargo_planner"))
    assert fp.functions and fp.source_digest
    assert fp.max_loop_depth >= 1
    assert any("knapsack" in c.lower() for c in fp.names)
    fp_surrogate = analyze_component_implementation(REGISTRY.get("circular_shift_coupling_test"))
    assert "default_rng" in fp_surrogate.calls and "roll" in fp_surrogate.calls
    assert "permutations" in fp_surrogate.names and "p_value" in fp_surrogate.names


def test_lifecycle_transitions_and_type_compatibility_never_verify():
    h = next(h for h in generate_type_checked_hypotheses(REGISTRY, GOALS) if h.component_id == "knapsack_cargo_planner")
    assert h.status == "TYPE_CHECKED"
    assert h.goal_compatibility
    assert any(g["goal_id"] == "features" and g["compatible"] for g in h.goal_compatibility)
    assert all(g["checked_by"] == "static_type_reachability" for g in h.goal_compatibility)
    assert "requires_empirical_test" in next(g for g in h.goal_compatibility if g["compatible"])

    with pytest.raises(LifecycleError):
        h.transition("VERIFIED")

    # Reject illegal transition from terminal VERIFIED back to testing.
    h.transition("TESTING", reason="test", evidence={"empirical": True, "goal_id": "features"})
    with pytest.raises(LifecycleError):
        h.transition("PROPOSED")
    assert set(STATUSES) == {
        "PROPOSED",
        "TYPE_CHECKED",
        "TESTING",
        "REJECTED",
        "VERIFIED",
        "NEEDS_MORE_EVIDENCE",
    }


def test_empirical_verification_requires_real_execution_and_nonexecutable_stays_unverified():
    hs = generate_type_checked_hypotheses(REGISTRY, GOALS)
    knapsack = next(h for h in hs if h.component_id == "knapsack_cargo_planner")
    empirical_test_hypothesis(knapsack, GOALS["features"], REGISTRY)
    assert knapsack.status == "VERIFIED"
    assert knapsack.evidence_strength == "empirical_all_suites"
    assert knapsack.evidence_version >= 1
    assert knapsack.confidence == 1.0 and knapsack.confidence_calibrated is False
    test = knapsack.tests[-1]
    assert test["empirical"] is True and test["passed"] is True
    assert test["total"] == 10 and test["worker_sandbox_ok"] is True
    assert test["suites"]
    assert knapsack.provenance["registered_role_agreement"]["operator_key"] == "knapsack_cargo_planner#additive_budget_selection"

    surrogate = next(h for h in hs if h.component_id == "circular_shift_coupling_test")
    empirical_test_hypothesis(surrogate, GOALS["sensors"], REGISTRY)
    assert surrogate.status == "NEEDS_MORE_EVIDENCE"
    assert surrogate.executable_operator_key is None
    assert surrogate.tests == []
    assert surrogate.evidence_strength == "static_analysis+type_check"
    assert "Empirical verification not performed" in " ".join(surrogate.limitations)

    catalog = hypothesis_catalog(REGISTRY, GOALS)
    assert catalog["count"] == len(generate_hypotheses(REGISTRY))
    assert catalog["status_counts"].get("TYPE_CHECKED") == catalog["count"]


# ---------------------------------------------------------------------------
# Phase 2: counterexample-guided refinement
# ---------------------------------------------------------------------------


def test_failure_classification_and_contract_narrowing():
    cases = [
        ({"error_type": "PreconditionError", "failed_checks": ["soc_limit"], "counterexamples": ["reserve 12 < 20"]}, "constraint_violation"),
        ({"failed_checks": ["optimality"], "metrics": {"total_value": 10}, "counterexamples": ["suboptimal selection total value 10 < 14"]}, "optimality_gap"),
        ({"failed_checks": ["calibrated_test"], "counterexamples": ["p-value 0.04 not calibrated by surrogate test"]}, "statistical_significance_error"),
        ({"failed_checks": ["reproducible_hash"], "counterexamples": ["output hash mismatch"]}, "evidence_mismatch"),
        ({"error_type": "SandboxError", "counterexamples": ["worker crashed"]}, "execution_failure"),
    ]
    for raw, expected in cases:
        cls = classify_failure(raw)
        assert cls.failure_class == expected
        amendments = propose_amendments(cls)
        assert amendments and all(a.field and a.rationale for a in amendments)

    limits = RefinementLimits()
    assert limits.max_iterations >= 1 and limits.max_children >= 1


def test_pipeline_attaches_hypotheses_and_refinement_with_real_evidence():
    run = run_discovery("energy")
    assert run["classification"] == "latent"
    summary = run["hypothesis_summary"]
    assert summary["generated"] >= 7
    assert summary["method"] == "deterministic_static_component_analysis"
    assert "viterbi_decode#layered_argmin_path" in summary["tested_operator_keys"]
    hyps = run["hypotheses"]
    verified = [h for h in hyps if h["status"] == "VERIFIED"]
    assert any(h["component_id"] == "viterbi_decode" and h["role_id"] == "layered_argmin_path" for h in verified)
    assert all(h["confidence_calibrated"] is False for h in hyps)
    assert run["refinement"]["schema"] == "mori.refinement.v1"
    proposals = run["refinement"]["proposals"]
    assert proposals
    prop = proposals[0]
    assert prop["failure_classification"]["failure_class"] == "constraint_violation"
    assert "greedy_threshold_controller" in prop["attributed_operators_excluded"]
    assert prop["status"] == "verified"
    child = prop["child"]
    assert child["parent_id"] == prop["parent_hypothesis_id"]
    assert child["status"] == "VERIFIED"
    assert child["tests"][0]["splits"]["old_visible"]["fully_passed"] is True
    assert child["tests"][0]["splits"]["new_holdout"]["fully_passed"] is True
    assert child["tests"][0]["splits"]["adversarial"]["fully_passed"] is True


def test_refinement_limits_keep_children_unverified_when_bounded():
    run = run_discovery("features")
    mutations = [c for c in run["candidates"] if not c["verified"]]
    assert mutations
    assert run["refinement"]["proposals"][0]["failure_classification"]["failure_class"] == "optimality_gap"
    assert run["refinement"]["proposals"][0]["child"]["status"] == "VERIFIED"

    # Any run with zero rejected evaluations must produce an empty report, not padded proposals.
    empty = refine_evaluations(GOALS["features"], REGISTRY, None, [], limits=RefinementLimits())
    assert empty["proposals"] == [] and empty["child_hypotheses"] == []


# ---------------------------------------------------------------------------
# Phase 3: independent certificate verification
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def latent_run():
    return run_discovery("energy")


@pytest.fixture(scope="module")
def composed_run():
    return run_discovery("sensors")


def _reseal(artifact: dict) -> dict:
    artifact["evidence_digest"] = sha256_json(artifact["evidence"])
    artifact["artifact_digest"] = sha256_json({k: v for k, v in artifact.items() if k != "artifact_digest"})
    return artifact


def test_certificate_verifier_accepts_latent_and_composed(latent_run, composed_run):
    latent = build_certificate_artifact(latent_run)
    res = verify_certificate(latent)
    assert res["classification"] == VERIFIED and res["verified"] is True
    assert res["does_not_trust_planner"] is True
    assert {c["name"] for c in res["checks"]} >= {
        "passes_all_suites",
        "no_single_component_solves_it",
        "no_advertised_only_composition_survives",
        "every_component_is_essential",
        "reproducible_in_fresh_worker",
        "validator_catches_corruptions",
        "sandboxed_execution",
    }

    composed = build_certificate_artifact(composed_run)
    res2 = verify_certificate(composed)
    assert res2["classification"] == VERIFIED_WITH_LIMITATIONS and res2["verified"] is True
    assert any("Composed capability" in r for r in res2["reasons"])


def test_certificate_verifier_detects_tampering_and_resealed_contradictions(latent_run):
    art = build_certificate_artifact(latent_run)

    tampered = copy.deepcopy(art)
    tampered["evidence"]["cases"][0]["passed"] = False
    res = verify_certificate(tampered)
    assert res["classification"] == REJECTED

    tampered_plan = copy.deepcopy(art)
    tampered_plan["plan"]["nodes"][0]["op_key"] = "not_registered#x"
    assert verify_certificate(tampered_plan)["classification"] == REJECTED

    resealed = copy.deepcopy(art)
    resealed["evidence"]["cases"][0]["passed"] = False
    _reseal(resealed)
    res = verify_certificate(resealed)
    assert res["classification"] == REJECTED
    assert any("contradicts recomputed evidence" in r for r in res["reasons"])

    resealed_singleton = copy.deepcopy(art)
    resealed_singleton["evidence"]["singleton"]["verified"] = 1
    _reseal(resealed_singleton)
    assert verify_certificate(resealed_singleton)["classification"] == REJECTED

    resealed_repro = copy.deepcopy(art)
    resealed_repro["evidence"]["reproducibility"]["mismatches"] = ["case-1 mismatch"]
    _reseal(resealed_repro)
    assert verify_certificate(resealed_repro)["classification"] == REJECTED


def test_certificate_verifier_missing_evidence_is_insufficient(latent_run):
    art = build_certificate_artifact(latent_run)

    missing = copy.deepcopy(art)
    missing["checks"] = [c for c in missing["checks"] if c["name"] != "sandboxed_execution"]
    _reseal(missing)
    res = verify_certificate(missing)
    assert res["classification"] == INSUFFICIENT_EVIDENCE

    missing_ablation = copy.deepcopy(art)
    missing_ablation["evidence"].pop("ablation")
    _reseal(missing_ablation)
    res = verify_certificate(missing_ablation)
    assert res["classification"] in (INSUFFICIENT_EVIDENCE, REJECTED)
    assert res["classification"] != VERIFIED


def test_certificate_verifier_version_identity_and_expiry_mismatches(latent_run):
    art = build_certificate_artifact(latent_run)

    old_version = copy.deepcopy(art)
    old_version["mori_version"] = "0.0.0"
    assert verify_certificate(old_version)["classification"] == EXPIRED_OR_VERSION_MISMATCH

    old_schema = copy.deepcopy(art)
    old_schema["schema"] = "mori.certificate.v1"
    assert verify_certificate(old_schema)["classification"] == EXPIRED_OR_VERSION_MISMATCH

    expired = copy.deepcopy(art)
    expired["expires_at"] = "2001-01-01T00:00:00.000+00:00"
    assert verify_certificate(expired)["classification"] == EXPIRED_OR_VERSION_MISMATCH

    assert verify_certificate(art, expected_goal_id="features")["classification"] == EXPIRED_OR_VERSION_MISMATCH

    # Expiry check with an explicit clock.
    assert verify_certificate(art, now=dt.datetime(2999, 1, 1, tzinfo=dt.timezone.utc))["classification"] == EXPIRED_OR_VERSION_MISMATCH

    # Registry fingerprint mismatch: modify one component contract/metadata.
    from dataclasses import replace

    modified = Registry()
    for comp in REGISTRY.all():
        modified.register(replace(comp, summary=comp.summary + " [changed]") if comp.id == "viterbi_decode" else comp)
    res = verify_certificate(art, registry=modified)
    assert res["classification"] == EXPIRED_OR_VERSION_MISMATCH
    assert "Registry fingerprint mismatch" in res["reasons"][0]

    assert art["schema"] == CERTIFICATE_SCHEMA


def test_certificate_optional_fresh_worker_revalidation(latent_run):
    art = build_certificate_artifact(latent_run)
    res = verify_certificate(art, revalidate=True)
    assert res["classification"] == VERIFIED and res["revalidated"] is True

    # A resolved plan whose hashes contradict the stored evidence must be rejected on replay.
    tampered = copy.deepcopy(art)
    tampered["evidence"]["cases"][0]["output_hashes"] = {"tampered": "digest"}
    _reseal(tampered)
    res2 = verify_certificate(tampered, revalidate=True)
    assert res2["classification"] == REJECTED
    assert any("output hashes differ" in r for r in res2["reasons"])


# ---------------------------------------------------------------------------
# API integration
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB", str(tmp_path / "mori2-api.sqlite3"))
    storage_mod.reset_default_store()
    with TestClient(app) as c:
        yield c
    storage_mod.reset_default_store()


def test_api_hypotheses_and_certificate_verification(client):
    r = client.get("/api/hypotheses")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] >= 7
    assert body["method"].startswith("Hypotheses are generated from component metadata")
    assert body["statuses"] == list(STATUSES)
    sample = body["hypotheses"][0]
    assert sample["provenance"]["generated_by"] == "mori.hypotheses/v1"
    assert sample["confidence_calibrated"] is False

    r = client.post("/api/discover", json={"goal_id": "features"})
    assert r.status_code == 200
    run = r.json()["run"]
    rid = run["id"]
    assert len(run["hypotheses"]) >= 7
    assert run["hypothesis_summary"]["generated"] >= 7
    assert run["refinement"]["proposals"]

    r = client.get(f"/api/runs/{rid}/certificate-artifact")
    assert r.status_code == 200
    artifact = r.json()
    assert artifact["schema"] == CERTIFICATE_SCHEMA
    assert verify_certificate(artifact)["classification"] == VERIFIED

    r = client.post(f"/api/runs/{rid}/verify-certificate")
    assert r.status_code == 200
    payload = r.json()
    assert payload["verification"]["classification"] == VERIFIED
    assert payload["artifact"]["artifact_digest"] == artifact["artifact_digest"]

    stored = client.get(f"/api/runs/{rid}").json()
    assert stored["certificate_verification"]["classification"] == VERIFIED
    assert stored["certificate_artifact_digest"] == artifact["artifact_digest"]

    assert client.post("/api/runs/nope/verify-certificate").status_code == 404
