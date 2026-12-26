"""Tests for MORI 3.0 Phase 7: controlled component ecosystem registry."""

from __future__ import annotations

import copy
import hashlib
import json
import os

import pytest

from mori.acie import invent_component
from mori.ecosystem import (
    NAMESPACE,
    SCHEMA,
    SCHEMA_BUNDLE,
    activate_component,
    ecosystem_overview,
    evaluate_component,
    export_bundle,
    get_component,
    import_bundle,
    list_components,
    revoke_component,
    submit_component,
    validate_manifest,
)
from mori.storage import RunStore


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _manifest(inv, component_id: str, version: str = "1.0.0", **overrides):
    manifest = {
        "schema": SCHEMA,
        "component_id": component_id,
        "version": version,
        "name": f"Test component {component_id}",
        "description": "A bounded generated affine clamp component used in tests.",
        "author": {"name": "pytest-author", "organization": "MORI tests"},
        "contract": {
            "inputs": [{"name": "values", "type": "NumericVector"}],
            "outputs": [{"name": "values", "type": "NumericVector"}],
            "preconditions": ["values is a list of finite numbers"],
            "postconditions": ["output equals clamp(2*x+1, -10, 10) elementwise"],
        },
        "implementation": {
            "kind": "acie_invention",
            "invention_id": inv["id"],
            "source_digest": inv["source_digest"],
        },
        "permissions": ["read_supplied_inputs", "pure_computation"],
        "dependencies": [],
        "tests": [
            {"id": "t1", "inputs": {"values": [0.0, 100.0]}, "expected": {"values": [1.0, 10.0]}},
            {"id": "t2", "inputs": {"values": ["not-a-number"]}, "expect_error": ["TypeError", "ValueError"]},
        ],
    }
    manifest.update(overrides)
    return manifest


@pytest.fixture()
def env(tmp_path):
    # ACIE inventions live in the same store that validates manifests, so each
    # test gets an isolated database containing the referenced invention.
    store = RunStore(tmp_path / "eco.sqlite3")
    invention = invent_component(request="Clamp 2x+1 between -10 and 10", store=store)
    assert invention["status"] == "REGISTERED"
    return store, invention


def test_submit_valid_manifest_and_reject_invalid_or_code_manifests(env):
    store, inv = env
    res = submit_component(_manifest(inv, "eco_valid"), store=store, actor="tester")
    assert res["ok"] is True
    assert res["status"] == "submitted_unverified"
    rec = res["record"]
    assert rec["trust_level"] == "unverified"
    assert rec["activated"] is False
    assert rec["source_available"] is True
    assert rec["implementation"]["template_kind"] == "affine_clamp"
    # Duplicate version refused.
    dup = submit_component(_manifest(inv, "eco_valid"), store=store)
    assert dup["ok"] is False and any("already exists" in e for e in dup["errors"])

    # Forbidden inline code / self-declared trust keys.
    inline = _manifest(inv, "eco_inline")
    inline["source"] = "def run(inputs):\n    return inputs\n"
    bad = submit_component(inline, store=store)
    assert bad["ok"] is False
    assert any("forbidden keys" in e for e in bad["errors"])

    trust = _manifest(inv, "eco_trust", trust_level="verified_local")
    bad2 = submit_component(trust, store=store)
    assert bad2["ok"] is False
    assert any("forbidden keys" in e for e in bad2["errors"])

    code_impl = _manifest(inv, "eco_code")
    code_impl["implementation"] = {"kind": "python_code", "code": "def run(i): return i", "invention_id": inv["id"]}
    bad3 = submit_component(code_impl, store=store)
    assert bad3["ok"] is False
    assert any("acie_invention" in e for e in bad3["errors"])

    unknown = _manifest(inv, "eco_unknown")
    unknown["implementation"] = {"kind": "acie_invention", "invention_id": "inv_missing"}
    bad4 = submit_component(unknown, store=store)
    assert bad4["ok"] is False
    assert any("not found" in e for e in bad4["errors"])

    weird_perm = _manifest(inv, "eco_perm", permissions=["filesystem_write"])
    bad5 = submit_component(weird_perm, store=store)
    assert bad5["ok"] is False
    assert any("permissions not allowed" in e for e in bad5["errors"])

    wrong_type = _manifest(inv, "eco_type")
    wrong_type["contract"] = copy.deepcopy(wrong_type["contract"])
    wrong_type["contract"]["inputs"][0]["type"] = "RawText"
    bad6 = submit_component(wrong_type, store=store)
    assert bad6["ok"] is False
    assert any("does not match invention contract" in e for e in bad6["errors"])

    no_tests = _manifest(inv, "eco_notests", tests=[])
    bad7 = submit_component(no_tests, store=store)
    assert bad7["ok"] is False
    assert any("tests" in e for e in bad7["errors"])

    # Validation function itself never claims a rejected manifest is valid.
    assert validate_manifest({"schema": SCHEMA}, store=store)["ok"] is False


def test_evaluate_activate_revoke_lifecycle(env):
    store, inv = env
    manifest = _manifest(inv, "eco_lifecycle")
    assert submit_component(manifest, store=store)["ok"] is True

    # Cannot activate before evaluation.
    early = activate_component("eco_lifecycle", "1.0.0", acknowledge_local_scope=True, store=store)
    assert early["ok"] is False
    assert early["status"] == "submitted_unverified"

    ev = evaluate_component("eco_lifecycle", "1.0.0", store=store, actor="tester")
    assert ev["ok"] is True
    assert ev["status"] == "evaluated_verified"
    assert ev["trust_level"] == "verified_local"
    evaluation = ev["evaluation"]
    assert evaluation["schema"] == "mori.ecosystem.evaluation.v1"
    assert evaluation["passed"] is True
    assert evaluation["classification"] == "VERIFIED_LOCAL"
    assert evaluation["reasons"] == []
    checks = evaluation["checks"]
    assert checks["oracle_independent"] is True
    assert checks["reproducibility"]["reproducible"] is True
    assert checks["reproducibility"]["original_worker_pid"] != checks["reproducibility"]["rerun_worker_pid"]
    assert checks["worker"]["pid"] != os.getpid()
    assert evaluation["sandbox"]["api_process_executed_source"] is False
    assert evaluation["sandbox"]["not_a_container"] is True
    assert checks["case_counts"]["independent_oracle_cases"] > 0
    assert checks["case_counts"]["author_manifest_cases"] == 2
    assert all(c["passed"] for c in checks["case_results"])
    assert any(c["source"] == "independent_oracle" for c in checks["case_results"])
    assert any("not dynamically load" in lim for lim in evaluation["limitations"])

    rec = get_component("eco_lifecycle", "1.0.0", store=store)
    assert rec is not None and rec["status"] == "evaluated_verified"
    assert len(rec["verification_history"]) == 1
    assert rec["verification_history"][0]["passed"] is True

    # Explicit activation requires local-scope acknowledgement.
    no_ack = activate_component("eco_lifecycle", "1.0.0", store=store)
    assert no_ack["ok"] is False and no_ack["status"] == "acknowledgement_required"
    act = activate_component("eco_lifecycle", "1.0.0", acknowledge_local_scope=True, store=store, actor="tester")
    assert act["ok"] is True and act["status"] == "active"
    assert act["record"]["activated"] is True
    assert act["record"]["activation_history"]

    rev = revoke_component("eco_lifecycle", "1.0.0", reason="deprecated in test", store=store, actor="tester")
    assert rev["ok"] is True and rev["status"] == "revoked"
    rec2 = get_component("eco_lifecycle", "1.0.0", store=store)
    assert rec2["revoked"] is True and rec2["activated"] is False
    assert rec2["trust_level"] == "revoked"
    # Revoked versions cannot be evaluated or activated.
    ev2 = evaluate_component("eco_lifecycle", "1.0.0", store=store)
    assert ev2["ok"] is False and ev2["status"] == "revoked"
    act2 = activate_component("eco_lifecycle", "1.0.0", acknowledge_local_scope=True, store=store)
    assert act2["ok"] is False and act2["status"] == "revoked"


def test_author_expected_values_cannot_override_independent_oracle(env):
    store, inv = env
    manifest = _manifest(inv, "eco_bad_expected")
    manifest["tests"] = [
        {"id": "wrong", "inputs": {"values": [0.0, 100.0]}, "expected": {"values": [999.0, 999.0]}},
    ]
    assert submit_component(manifest, store=store)["ok"] is True
    ev = evaluate_component("eco_bad_expected", "1.0.0", store=store)
    assert ev["status"] == "evaluation_failed"
    assert ev["trust_level"] == "evaluation_failed"
    assert ev["evaluation"]["passed"] is False
    assert ev["evaluation"]["classification"] == "REJECTED"
    assert any("author test expected output disagrees with the independent oracle" in r for r in ev["evaluation"]["reasons"])
    rec = get_component("eco_bad_expected", "1.0.0", store=store)
    assert rec["last_evaluation"]["passed"] is False
    assert rec["status"] == "evaluation_failed"
    # Failed evaluation can never be activated.
    act = activate_component("eco_bad_expected", "1.0.0", acknowledge_local_scope=True, store=store)
    assert act["ok"] is False


def test_export_import_reevaluates_locally_in_fresh_store_and_tamper_rejected(env, tmp_path):
    store_a, inv = env
    assert submit_component(_manifest(inv, "eco_portable"), store=store_a)["ok"] is True
    assert evaluate_component("eco_portable", "1.0.0", store=store_a)["ok"] is True
    assert activate_component("eco_portable", "1.0.0", acknowledge_local_scope=True, store=store_a)["ok"] is True
    bundle = export_bundle(store=store_a)
    assert bundle["schema"] == SCHEMA_BUNDLE
    assert bundle["bundle_digest"] == _sha256_text(_canonical({k: v for k, v in bundle.items() if k != "bundle_digest"}))
    assert len(bundle["components"]) == 1

    # Tampering with the bundle invalidates its digest and import refuses it.
    tampered = copy.deepcopy(bundle)
    tampered["components"][0]["manifest"]["description"] = "tampered description"
    store_t = RunStore(tmp_path / "t.sqlite3")
    bad = import_bundle(tampered, store=store_t)
    assert bad["ok"] is False
    assert any("digest mismatch" in e for e in bad["errors"])
    assert list_components(store=store_t) == []

    # Valid import lands unverified; claimed evaluation evidence is ignored.
    store_b = RunStore(tmp_path / "b.sqlite3")
    imported = import_bundle(bundle, store=store_b, actor="importer")
    assert imported["ok"] is True
    assert imported["note"]
    entry = imported["imported"][0]
    assert entry["component_id"] == "eco_portable"
    assert entry["status"] == "submitted_unverified"
    assert entry["trust_level"] == "unverified"
    assert entry["activated"] is False
    assert entry["origin"] == "imported_bundle"
    raw = store_b.get_record(NAMESPACE, "eco_portable@1.0.0")
    assert raw["imported_from"]["claimed_evaluation_ignored"] is True
    assert raw["verification_history"] == []
    # Before local evaluation activation must fail.
    assert activate_component("eco_portable", "1.0.0", acknowledge_local_scope=True, store=store_b)["ok"] is False
    ev = evaluate_component("eco_portable", "1.0.0", store=store_b)
    assert ev["status"] == "evaluated_verified"
    assert ev["evaluation"]["passed"] is True
    assert ev["evaluation"]["sandbox"]["api_process_executed_source"] is False
    assert activate_component("eco_portable", "1.0.0", acknowledge_local_scope=True, store=store_b)["ok"] is True


def test_import_rejects_arbitrary_code_even_with_valid_bundle_digest(env, tmp_path):
    store_a, inv = env
    assert submit_component(_manifest(inv, "eco_code_import"), store=store_a)["ok"] is True
    bundle = export_bundle(store=store_a)
    modified = copy.deepcopy(bundle)
    modified["components"][0]["manifest"]["implementation"] = {
        "kind": "python_code",
        "code": "def run(inputs):\n    return inputs\n",
        "source_digest": bundle["components"][0]["source_digest"],
    }
    modified["bundle_digest"] = _sha256_text(_canonical({k: v for k, v in modified.items() if k != "bundle_digest"}))
    store_b = RunStore(tmp_path / "b.sqlite3")
    res = import_bundle(modified, store=store_b)
    assert res["ok"] is False
    assert res["errors"]
    assert store_b.list_records(NAMESPACE) == []


def test_dependency_resolution_records_and_enforces_semver(env):
    store, inv = env
    assert submit_component(_manifest(inv, "eco_base", "1.2.0"), store=store)["ok"] is True
    with_dep = _manifest(inv, "eco_with_dep", "1.0.0", dependencies=[{"component_id": "eco_base", "version_constraint": "^1.0.0"}])
    res = submit_component(with_dep, store=store)
    assert res["ok"] is True
    dep = res["record"]["dependency_resolution"]
    assert dep["ok"] is True
    assert any(d.get("component_id") == "eco_base" and d.get("resolved_version") == "1.2.0" for d in dep.get("resolved") or [])
    bad_dep = _manifest(inv, "eco_bad_dep", "1.0.0", dependencies=[{"component_id": "eco_base", "version_constraint": "^2.0.0"}])
    res2 = submit_component(bad_dep, store=store)
    assert res2["ok"] is False
    assert any("eco_base" in e or "satisf" in e for e in res2["errors"])
    # Unknown dependency rejected.
    missing = _manifest(inv, "eco_missing_dep", "1.0.0", dependencies=[{"component_id": "eco_nope"}])
    res3 = submit_component(missing, store=store)
    assert res3["ok"] is False


def test_ecosystem_overview_is_honest_about_scope(env):
    store, _inv = env
    ov = ecosystem_overview(store)
    assert ov["schema"] == "mori.ecosystem.overview.v1"
    assert ov["components"] == 0
    assert ov["allowed_permissions"] == ["pure_computation", "read_supplied_inputs"]
    assert any("not dynamically load" in lim for lim in ov["limitations"])
    assert any("bounded ACIE template" in lim for lim in ov["limitations"])
    assert ov["trust_model"]["verified_local"].startswith("Passed local sandboxed evaluation")
