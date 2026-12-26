"""Tests for MORI 3.0 Phase 9: evidence-first Discovery Network."""

from __future__ import annotations

import copy
import json
import os
import tempfile

import pytest

from mori.network import (
    IDENTITY_TYPES,
    NAMESPACE,
    SCHEMA_BUNDLE,
    SCHEMA_RECORD,
    annotate_record,
    component_lineage,
    export_exchange_bundle,
    get_record,
    import_exchange_bundle,
    inspect_certificate,
    list_records,
    network_overview,
    publish_record,
    related_discoveries,
    replicate_record,
    report_reproduction_failure,
)
from mori.pipeline import run_discovery
from mori.storage import RunStore


@pytest.fixture(scope="module")
def key_env():
    old = os.environ.get("MORI_KEY_DIR")
    key_dir = tempfile.mkdtemp(prefix="mori3-net-keys-")
    os.environ["MORI_KEY_DIR"] = key_dir
    yield key_dir
    if old is None:
        os.environ.pop("MORI_KEY_DIR", None)
    else:
        os.environ["MORI_KEY_DIR"] = old


@pytest.fixture(scope="module")
def certified_run():
    run = run_discovery("csv_dedupe")
    assert run["certificate"]["all_passed"] is True
    return run


@pytest.fixture(scope="module")
def plain_run():
    return run_discovery("text_normalize")


@pytest.fixture()
def store(tmp_path):
    return RunStore(tmp_path / "network.sqlite3")


def _publish_certified(store, run, **kwargs):
    pub = publish_record(run=run, title="CSV duplicate removal", sign=True, store=store, **kwargs)
    assert pub["ok"] is True, pub
    return pub["record"]


def test_publish_inspect_annotate_related_and_lineage(store, certified_run, key_env):
    rec = _publish_certified(store, certified_run)
    rid = rec["id"]
    assert rec["schema"] == SCHEMA_RECORD
    assert rec["identity_type"] == "original"
    assert rec["status"] == "published"
    assert rec["bundle_digest"] and len(rec["bundle_digest"]) == 64
    assert rec["certificate_envelope"]["schema"] == "mori.signed_certificate.v1"
    assert rec["certificate_verification"]["classification"] in ("VERIFIED", "VERIFIED_WITH_LIMITATIONS")
    assert rec["certificate_verification"]["signature_valid"] is True

    q = rec["evidence_quality"]
    assert q["no_social_metrics_used"] is True
    factors = {f["factor"]: f for f in q["factors"]}
    assert "certificate_reverified" in factors
    assert "signed_authenticity" in factors
    assert "declared_tests_passed" in factors
    assert 0.0 < q["score"] <= 1.0
    assert "never collected or used" in q["note"].lower()
    # No social metrics exist anywhere on the record.
    assert not any(k in rec for k in ("likes", "views", "followers", "upvotes"))
    # Stored in the local registry namespace.
    assert store.get_record(NAMESPACE, rid) is not None

    inspect = inspect_certificate(record_id=rid, store=store)
    assert inspect["ok"] is True
    assert inspect["record_id"] == rid
    assert inspect["verification"]["verified"] is True
    assert inspect["verification"]["signature_valid"] is True
    assert inspect["verification"]["signature_checked"] is True
    assert inspect["verification"]["document_type"] == "signed_envelope"
    assert inspect["trust_notes"]

    # Annotations are commentary only and must not move the evidence score.
    before = q["score"]
    ann = annotate_record(rid, note="Independent check requested", author="reviewer", tags=["needs-review"], store=store)
    assert ann["ok"] is True and ann["status"] == "annotated"
    assert ann["annotation"]["schema"] == "mori.network.annotation.v1"
    assert "commentary only" in ann["annotation"]["note_on_credibility"].lower()
    after_rec = get_record(rid, store=store)
    assert after_rec["evidence_quality"]["score"] == before
    assert any(a["id"] == ann["annotation"]["id"] for a in after_rec["annotations"])

    lineage = component_lineage(rid, store=store)
    assert lineage["ok"] is True
    assert "csv_parse" in lineage["component_ids"]
    assert "table_dedupe" in lineage["component_ids"]
    assert lineage["registry_fingerprint"]
    assert len(lineage["components"]) == len(lineage["component_ids"])
    assert isinstance(lineage["lineage_edges"], list)
    assert lineage["records_sharing_components"] == []

    rel = related_discoveries(rid, store=store)
    assert rel["ok"] is True
    assert isinstance(rel["related"], list)
    assert "likes" not in json.dumps(rel).lower()


def test_independent_replication_raises_evidence_and_failure_report_lowers_it(store, certified_run, key_env):
    rec = _publish_certified(store, certified_run)
    rid = rec["id"]
    score_before = rec["evidence_quality"]["score"]

    rep = replicate_record(rid, replicator="second-lab", note="fresh worker rerun", store=store)
    assert rep["ok"] is True
    assert rep["status"] == "replicated"
    rep_rec = rep["replication_record"]
    assert rep_rec["identity_type"] == "independent_replication"
    assert rep_rec["parent_record_id"] == rid
    assert rep_rec["replication"]["schema"] == "mori.network.replication.v1"
    assert rep_rec["replication"]["outcome"] == "independent_replication"
    assert rep_rec["replication"]["of_record_id"] == rid
    assert rep["comparison"]["outcome"] == "matched"
    assert all(rep["comparison"]["checks"].values())
    assert rep["reasons"] == []
    score_after_rep = rep["parent_record"]["evidence_quality"]["score"]
    assert score_after_rep > score_before

    parent = get_record(rid, store=store)
    assert parent["replication_summary"]["succeeded_independent"] == 1
    assert parent["replication_summary"]["failed_independent"] == 0
    assert parent["evidence_quality"]["score"] == score_after_rep
    rel = related_discoveries(rid, store=store)
    assert rel["ok"] is True
    assert any(item["record_id"] == rep_rec["id"] for item in rel["related"])
    # Lineage now has a parent -> replication edge and shared component records.
    lineage = component_lineage(rid, store=store)
    assert any(edge["to"] == rep_rec["id"] and edge["relation"] == "independent_replication" for edge in lineage["lineage_edges"])
    assert any(item["record_id"] == rep_rec["id"] for item in lineage["records_sharing_components"])

    # A reproduction failure report is recorded as an editable, evidence-bearing
    # event and lowers the parent's evidence quality.
    fr = report_reproduction_failure(rid, reason="Failed to reproduce on a second host", reporter="third-lab", store=store)
    assert fr["ok"] is True and fr["status"] == "reported"
    assert fr["report"]["schema"] == "mori.network.reproduction_failure.v1"
    assert fr["report"]["reason"] == "Failed to reproduce on a second host"
    scored_after_failure = fr["record"]["evidence_quality"]["score"]
    assert scored_after_failure < score_after_rep
    parent2 = get_record(rid, store=store)
    assert parent2["risk_flags"]["reproduction_failure_reports"] == 1
    assert parent2["replication_summary"]["succeeded_independent"] == 1
    assert parent2["replication_summary"]["failed_independent"] == 1
    assert len(parent2["replication_events"]) == 2


def test_failed_replication_of_uncertified_record_is_never_claimed_as_success(store, plain_run, key_env):
    pub = publish_record(run=plain_run, title="Whitespace normalize", sign=True, store=store)
    assert pub["ok"] is True
    rec = pub["record"]
    assert rec["certificate_verification"]["classification"] == "INSUFFICIENT_EVIDENCE"
    assert rec["evidence_quality"]["score"] < 0.5
    rep = replicate_record(rec["id"], replicator="second-lab", store=store)
    assert rep["ok"] is False
    assert rep["status"] == "failed_replication"
    rep_rec = rep["replication_record"]
    assert rep_rec["identity_type"] == "failed_replication"
    assert rep_rec["status"] == "failed_replication"
    assert rep_rec["replication"]["outcome"] == "failed_replication"
    assert rep["comparison"]["outcome"] == "mismatch_or_failure"
    assert any("did not reproduce" in r.lower() for r in rep["reasons"])
    # Parent evidence did not improve.
    assert get_record(rec["id"], store=store)["evidence_quality"]["score"] <= rec["evidence_quality"]["score"]


def test_non_original_record_requires_parent_and_invalid_identity_rejected(store, certified_run, key_env):
    bad = publish_record(run=certified_run, identity_type="independent_replication", store=store)
    assert bad["ok"] is False and bad["status"] == "rejected"
    assert any("parent_record_id" in e for e in bad["errors"])
    weird = publish_record(run=certified_run, identity_type="official_verified", store=store)
    assert weird["ok"] is False and weird["status"] == "rejected"
    assert any("identity_type" in e for e in weird["errors"])
    missing_parent = publish_record(run=certified_run, identity_type="modified", parent_record_id="net_missing", store=store)
    assert missing_parent["ok"] is False
    assert set(IDENTITY_TYPES) == {"original", "independent_replication", "modified", "failed_replication", "superseded"}
    assert list_records(store=store) == []


def test_export_import_reverifies_locally_and_rejects_tampering(tmp_path, certified_run, key_env):
    store_a = RunStore(tmp_path / "a.sqlite3")
    rec = _publish_certified(store_a, certified_run)
    replicate_record(rec["id"], replicator="second-lab", store=store_a)
    bundle = export_exchange_bundle(store=store_a)
    assert bundle["schema"] == SCHEMA_BUNDLE
    assert bundle["bundle_digest"] and len(bundle["bundle_digest"]) == 64
    assert len(bundle["records"]) >= 2
    assert "re-verif" in bundle["note"].lower() or "re-ver" in bundle["note"].lower()
    assert "untrusted" in bundle["note"].lower()
    assert any(r["id"] == rec["id"] for r in bundle["records"])

    # Tampering with the bundle (without recomputing digest) is rejected.
    tampered = copy.deepcopy(bundle)
    tampered["records"][0]["title"] = "tampered title"
    store_t = RunStore(tmp_path / "t.sqlite3")
    bad = import_exchange_bundle(tampered, store=store_t)
    assert bad["ok"] is False
    assert any("digest mismatch" in e for e in bad["errors"])
    assert store_t.list_records(NAMESPACE) == []

    # Valid import into a fresh node re-verifies certificates locally and never
    # trusts imported evidence quality, annotations or replication claims.
    store_b = RunStore(tmp_path / "b.sqlite3")
    imp = import_exchange_bundle(bundle, store=store_b, actor="peer-node")
    assert imp["ok"] is True
    assert imp["imported"]
    assert "re-verified" in imp["note"].lower() or "re-verif" in imp["note"].lower()
    assert "not trusted" in imp["note"].lower()
    assert any(r["id"] == rec["id"] for r in imp["imported"])
    imported = get_record(rec["id"], store=store_b)
    assert imported is not None
    assert imported["identity_type"] == "original"
    assert imported["status"] == "imported_unverified_lineage"
    assert imported["certificate_verification"]["signature_valid"] is True
    assert imported["evidence_quality"]["no_social_metrics_used"] is True
    # Imported bundle records do not carry local run references or local trust.
    assert imported["run_id"] is None
    assert imported.get("imported_from")
    # Re-importing the same bundle skips existing records honestly.
    again = import_exchange_bundle(bundle, store=store_b)
    assert again["ok"] is True
    assert again["imported"] == []
    assert len(again["skipped"]) == len(imp["imported"])

    # Overview ranks by locally computed evidence, never social metrics.
    ov = network_overview(store=store_b)
    assert ov["schema"] == "mori.network.overview.v1"
    assert ov["records_total"] >= 1
    ranking = ov["evidence_first_ranking"]
    scores = [item["evidence_quality"] for item in ranking]
    assert scores == sorted(scores, reverse=True)
    assert "No likes, views or follower metrics exist" in ov["ranking_rule"]
    assert ov["limitations"]
    assert "federated" in " ".join(ov["limitations"]).lower()
