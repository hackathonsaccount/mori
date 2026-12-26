"""Tests for MORI 3.0 Phase 6: Ed25519 signing, keys, standalone verification."""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import subprocess
import sys

import pytest

from mori import components as _components  # noqa: F401
from mori.cert_verify import build_reproduction_bundle, verify_certificate_document
from mori.certificates import (
    EXPIRED_OR_VERSION_MISMATCH,
    REJECTED,
    VERIFIED,
    VERIFIED_WITH_LIMITATIONS,
    build_certificate_artifact,
)
from mori.pipeline import run_discovery
from mori.signing import (
    SCHEMA_ENVELOPE,
    build_signed_artifact,
    build_signed_manifest,
    ensure_keypair,
    key_index,
    public_key_pem,
    revoke_key,
    set_key_expiry,
    verify_signed_envelope,
)


@pytest.fixture(scope="module")
def run():
    # csv_dedupe is a certified composed capability (all checks pass), so the
    # certificate verifier can confirm both signature and evidence.
    r = run_discovery("csv_dedupe")
    assert r["classification"] == "composed"
    assert r["certificate"]["all_passed"] is True
    return r


@pytest.fixture()
def key_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_KEY_DIR", str(tmp_path / "keys"))
    return tmp_path / "keys"


def test_key_generation_metadata_only(key_env):
    meta = ensure_keypair("test-key")
    assert meta["key_id"] == "test-key"
    assert meta["algorithm"] == "Ed25519"
    assert len(meta["fingerprint"]) == 64
    assert "private" not in json.dumps(meta).lower()
    # Private key file exists with restrictive permissions and is never returned by index.
    index = key_index()
    assert index and index[0]["key_id"] == "test-key"
    assert "PRIVATE KEY" not in json.dumps(index)
    priv = key_env / "test-key.ed25519.key"
    assert priv.exists()


def test_signed_envelope_verifies_and_tamper_is_rejected(run, key_env):
    envelope = build_signed_artifact(run, key_id="test-key")
    assert envelope["schema"] == SCHEMA_ENVELOPE
    assert envelope["signature"]["algorithm"] == "Ed25519"
    res = verify_certificate_document(envelope)
    assert res["signature_checked"] is True
    assert res["signature_valid"] is True
    assert res["verified"] is True
    assert res["classification"] in (VERIFIED, VERIFIED_WITH_LIMITATIONS)
    assert res["document_type"] == "signed_envelope"
    assert res["authenticity"] == "ed25519_signature"

    # Tamper with the artifact's goal without re-signing -> binding error.
    tampered = copy.deepcopy(envelope)
    tampered["artifact"]["goal"]["id"] = "audit"
    bad = verify_certificate_document(tampered)
    assert bad["classification"] == REJECTED
    assert bad["verified"] is False
    assert any("goal_id" in r for r in bad["reasons"])

    # Tamper with manifest field only -> signature invalid.
    tampered2 = copy.deepcopy(envelope)
    tampered2["manifest"]["run_id"] = "run_fake"
    bad2 = verify_certificate_document(tampered2)
    assert bad2["classification"] == REJECTED
    assert bad2["signature_valid"] is False
    assert any("signature" in r.lower() for r in bad2["reasons"])

    # Tamper with artifact evidence without updating manifest digests -> rejected.
    tampered3 = copy.deepcopy(envelope)
    tampered3["artifact"]["classification"] = "latent"
    bad3 = verify_certificate_document(tampered3)
    assert bad3["classification"] == REJECTED


def test_manifest_expiry_and_version_mismatch(run, key_env):
    artifact = build_certificate_artifact(run)
    expired = build_signed_manifest(
        artifact,
        key_id="expiry-key",
        expires_at="2020-01-01T00:00:00+00:00",
    )
    res = verify_certificate_document(expired)
    assert res["classification"] == EXPIRED_OR_VERSION_MISMATCH
    assert res["verified"] is False

    fresh = build_signed_artifact(run, key_id="expiry-key")
    future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=400)
    # Valid now...
    assert verify_certificate_document(fresh)["verified"] is True
    # ...but version mismatch is an explicit expiry/version classification.
    mismatch = verify_certificate_document(fresh, current_version="2.0.0")
    assert mismatch["classification"] == EXPIRED_OR_VERSION_MISMATCH


def test_key_revocation_and_expiry_reject_signatures(run, key_env):
    envelope = build_signed_artifact(run, key_id="revoke-key")
    assert verify_certificate_document(envelope)["verified"] is True
    revoke_key("revoke-key", "test compromise", actor="pytest")
    res = verify_certificate_document(envelope)
    assert res["classification"] == REJECTED
    assert res["signature_valid"] is False
    assert any("revoked" in r.lower() for r in res["reasons"])
    with pytest.raises(ValueError):
        build_signed_artifact(run, key_id="revoke-key")

    env2 = build_signed_artifact(run, key_id="expire-key")
    set_key_expiry("expire-key", "2020-01-01T00:00:00+00:00")
    res2 = verify_certificate_document(env2)
    assert res2["classification"] == EXPIRED_OR_VERSION_MISMATCH
    assert res2["verified"] is False


def test_explicit_trust_store_verification(run, key_env):
    envelope = build_signed_artifact(run, key_id="trust-key")
    pem = public_key_pem("trust-key")
    # Delete local key files so verification can only succeed from explicit trust.
    for f in key_env.iterdir():
        if f.name.startswith("trust-key"):
            f.unlink()
    res = verify_certificate_document(envelope, trusted_public_keys={"out-of-band": pem})
    assert res["verified"] is True
    assert res["signature_valid"] is True
    assert res.get("key_source") == "explicit_trust_store"

    # With no trusted key at all the envelope must be rejected, never silently accepted.
    res2 = verify_certificate_document(envelope)
    assert res2["classification"] == REJECTED
    assert res2["signature_valid"] is False


def test_legacy_artifact_is_hash_sealed_not_authenticated(run, key_env):
    artifact = build_certificate_artifact(run)
    legacy = verify_certificate_document(artifact)
    assert legacy["verified"] is True
    assert legacy["document_type"] == "unsigned_artifact"
    assert legacy["signature_checked"] is False
    assert legacy["signature_valid"] is None
    assert "hash_seal_only" in legacy["authenticity"]

    strict = verify_certificate_document(artifact, require_signature=True)
    assert strict["classification"] == REJECTED
    assert strict["verified"] is False
    assert "signed envelope is required" in strict["reasons"][0].lower()

    bad = copy.deepcopy(artifact)
    bad["classification"] = "latent"
    assert verify_certificate_document(bad)["classification"] == REJECTED


def test_reproduction_bundle_contains_signed_certificate(run, key_env):
    bundle = build_reproduction_bundle(run)
    assert bundle["schema"] == "mori.reproduction_bundle.v1"
    assert bundle["signed_certificate"]["schema"] == SCHEMA_ENVELOPE
    res = verify_certificate_document(bundle["signed_certificate"])
    assert res["verified"] is True


def test_standalone_verify_cli(run, key_env, tmp_path):
    envelope = build_signed_artifact(run, key_id="cli-key")
    path = tmp_path / "signed.json"
    path.write_text(json.dumps(envelope), encoding="utf-8")
    env = dict(os.environ)
    proc = subprocess.run(
        [sys.executable, "-m", "mori", "verify-certificate", str(path), "--require-signature", "--json"],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["verified"] is True
    assert data["classification"] in (VERIFIED, VERIFIED_WITH_LIMITATIONS)
    assert data["signature_valid"] is True

    # Tampering makes the CLI exit non-zero.
    tampered = copy.deepcopy(envelope)
    tampered["artifact"]["artifact_digest"] = "0" * 64
    bad_path = tmp_path / "tampered.json"
    bad_path.write_text(json.dumps(tampered), encoding="utf-8")
    proc2 = subprocess.run(
        [sys.executable, "-m", "mori", "verify-certificate", str(bad_path), "--require-signature", "--json"],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
        cwd=os.path.dirname(os.path.dirname(__file__)),
    )
    assert proc2.returncode == 1
    data2 = json.loads(proc2.stdout)
    assert data2["verified"] is False
    assert data2["classification"] == REJECTED
