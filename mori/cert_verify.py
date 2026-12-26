"""Standalone certificate verification (MORI 3.0, Phase 6).

Verifies either a signed envelope (``mori.signed_certificate.v1``, Ed25519
authenticity + bound certificate evidence) or a legacy hash-sealed artifact
(``mori.certificate.v2``).  The legacy artifact has no authenticity signature;
its verification result explicitly records that distinction.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Mapping

from . import __version__
from .certificates import (
    CERTIFICATE_SCHEMA,
    EXPIRED_OR_VERSION_MISMATCH,
    INSUFFICIENT_EVIDENCE,
    REJECTED,
    VERIFIED,
    VERIFIED_WITH_LIMITATIONS,
    verify_certificate,
)
from .signing import SCHEMA_ENVELOPE, verify_signed_envelope

VERIFICATION_SCHEMA = "mori.certificate_verification.v2"


def verify_certificate_document(
    document: Any,
    *,
    trusted_public_keys: Mapping[str, str | bytes] | None = None,
    require_signature: bool = False,
    revalidate: bool = False,
    now: dt.datetime | None = None,
    registry: Any | None = None,
    goal: Any | None = None,
    current_version: str | None = None,
) -> dict[str, Any]:
    """Verify a certificate document (signed envelope or legacy artifact)."""
    current_version = current_version or __version__
    if not isinstance(document, Mapping):
        return {
            "schema": VERIFICATION_SCHEMA,
            "classification": REJECTED,
            "verified": False,
            "reasons": ["Certificate document must be a JSON object."],
            "checks": [],
            "document_type": None,
            "signature_checked": False,
            "signature_valid": None,
            "authenticity": "rejected",
            "verifier_version": current_version,
        }
    schema = document.get("schema")
    if schema == SCHEMA_ENVELOPE:
        result = verify_signed_envelope(
            document,
            registry=registry,
            goal=goal,
            now=now,
            current_version=current_version,
            revalidate=revalidate,
            trusted_public_keys=trusted_public_keys,
        )
        out = dict(result)
        out.update(
            {
                "schema": VERIFICATION_SCHEMA,
                "document_type": "signed_envelope",
                "signature_checked": True,
                "signature_valid": bool(result.get("signature_valid")),
                "verified": result.get("classification") in (VERIFIED, VERIFIED_WITH_LIMITATIONS),
                "authenticity": "ed25519_signature" if result.get("signature_valid") else "rejected",
                "verifier_version": current_version,
                "non_claims": [
                    "A valid signature proves who signed this artifact and that it was not modified; it does not prove the certificate's empirical claims beyond the re-run checks.",
                    "Signature verification trusts the supplied public key or local key directory.",
                ],
            }
        )
        return out
    if schema == CERTIFICATE_SCHEMA:
        if require_signature:
            return {
                "schema": VERIFICATION_SCHEMA,
                "classification": REJECTED,
                "verified": False,
                "reasons": ["Unsigned legacy certificate artifact presented where a signed envelope is required."],
                "checks": [],
                "document_type": "unsigned_artifact",
                "signature_checked": False,
                "signature_valid": False,
                "authenticity": "unsigned",
                "artifact_digest": document.get("artifact_digest"),
                "verifier_version": current_version,
            }
        result = verify_certificate(
            document,
            registry=registry,
            goal=goal,
            now=now,
            current_version=current_version,
            revalidate=revalidate,
        )
        out = dict(result)
        out.update(
            {
                "schema": VERIFICATION_SCHEMA,
                "document_type": "unsigned_artifact",
                "signature_checked": False,
                "signature_valid": None,
                "verified": result.get("classification") in (VERIFIED, VERIFIED_WITH_LIMITATIONS),
                "authenticity": "hash_seal_only_no_authenticity_signature",
                "verifier_version": current_version,
                "non_claims": [
                    "Legacy artifact_digest is an integrity hash, not an authenticity signature; anyone can recompute it.",
                ],
            }
        )
        return out
    # Some exported bundles wrap the certificate; be strict rather than guessing.
    return {
        "schema": VERIFICATION_SCHEMA,
        "classification": EXPIRED_OR_VERSION_MISMATCH,
        "verified": False,
        "reasons": [f"Unsupported certificate document schema {schema!r}."],
        "checks": [],
        "document_type": "unsupported",
        "signature_checked": False,
        "signature_valid": False,
        "authenticity": "rejected",
        "verifier_version": current_version,
    }


def load_document(path: str | Path) -> Any:
    text = Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def build_reproduction_bundle(run: Mapping[str, Any], *, include_signed_artifact: bool = True, key_id: str | None = None) -> dict[str, Any]:
    """Portable reproduction bundle: run, artifact, signed envelope and instructions."""
    from .signing import DEFAULT_KEY_ID, build_signed_artifact
    from .studio_exports import repro_bundle

    base = repro_bundle(dict(run))
    envelope = None
    if include_signed_artifact and run.get("certificate"):
        try:
            envelope = build_signed_artifact(run, key_id=key_id or DEFAULT_KEY_ID)
        except Exception as exc:  # noqa: BLE001
            envelope = None
            base["signing_error"] = f"{type(exc).__name__}: {exc}"
    bundle = {
        "schema": "mori.reproduction_bundle.v1",
        "mori_version": __version__,
        "base_repro_bundle": base,
        "certificate_artifact": base.get("certificate_artifact") or base.get("artifact"),
        "signed_certificate": envelope,
        "verification": {
            "standalone_cli": "mori verify-certificate <saved-envelope.json> --require-signature --json",
            "api": "POST /api/certificates/verify",
            "instructions": [
                "Save signed_certificate to a file and run the standalone verifier.",
                "For independent trust, pass --trusted-key <public_key.pem> obtained out of band.",
                "Use --revalidate to re-execute the certified plan in a fresh isolated worker.",
            ],
        },
        "limitations": [
            "A reproduction bundle contains declarative plans and evidence, not executable model weights.",
            "Re-validation requires the matching MORI version, registry and Python runtime.",
        ],
    }
    return bundle


__all__ = [
    "VERIFICATION_SCHEMA",
    "build_reproduction_bundle",
    "load_document",
    "verify_certificate_document",
]
