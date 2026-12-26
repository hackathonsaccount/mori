"""Cryptographic signing, key management and signed certificate envelopes.

MORI 2.0 certificates were SHA-256 hash sealed only: that detects accidental
corruption, not forgery.  MORI 3.0 adds optional Ed25519 signatures over the
certificate artifact and a signed manifest.  Hash digests remain for backward
compatibility and tamper evidence; signatures provide *authenticity* relative
to a trusted public key.

Key material is stored only under ``MORI_KEY_DIR`` (default ``data/keys``)
with restrictive file permissions.  Private keys are never returned by API
payloads, logs, artifacts or error strings.
"""

from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import os
import secrets
from pathlib import Path
from typing import Any, Mapping

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from . import __version__
from .certificates import (
    CERTIFICATE_SCHEMA,
    EXPIRED_OR_VERSION_MISMATCH,
    REJECTED,
    VERIFIED,
    VERIFIED_WITH_LIMITATIONS,
    canonical_json,
    sha256_json,
    verify_certificate,
)

SCHEMA_KEY = "mori.signing.key.v1"
SCHEMA_MANIFEST = "mori.signed_manifest.v1"
SCHEMA_ENVELOPE = "mori.signed_certificate.v1"
DEFAULT_KEY_ID = "mori-default"
AUTHORITATIVE_CLASSIFICATIONS = (VERIFIED, VERIFIED_WITH_LIMITATIONS)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    return value.isoformat(timespec="seconds")


def _parse_iso(value: Any) -> dt.datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def key_dir() -> Path:
    raw = os.environ.get("MORI_KEY_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parents[1] / "data" / "keys"


def _store_path(name: str = "keys.json") -> Path:
    return key_dir() / name


def _write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{secrets.token_hex(4)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:  # pragma: no cover
        pass


def _load_key_index() -> dict[str, Any]:
    path = _store_path()
    if not path.exists():
        return {"schema": SCHEMA_KEY, "keys": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("keys"), list):
            return data
    except Exception:  # noqa: BLE001
        pass
    return {"schema": SCHEMA_KEY, "keys": []}


def _save_key_index(index: dict[str, Any]) -> None:
    _write_private(_store_path(), json.dumps(index, indent=2, sort_keys=True).encode("utf-8"))


def _private_path(key_id: str) -> Path:
    if not key_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for ch in key_id):
        raise ValueError("invalid key id")
    return key_dir() / f"{key_id}.ed25519.key"


def _public_path(key_id: str) -> Path:
    if not key_id or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for ch in key_id):
        raise ValueError("invalid key id")
    return key_dir() / f"{key_id}.ed25519.pub"


def public_key_fingerprint(public_key: Ed25519PublicKey) -> str:
    raw = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return hashlib.sha256(raw).hexdigest()


def ensure_keypair(key_id: str = DEFAULT_KEY_ID, *, actor: str = "system") -> dict[str, Any]:
    """Create (or load) an Ed25519 keypair. Returns public metadata only."""
    key_id = (key_id or DEFAULT_KEY_ID).strip()
    priv_path = _private_path(key_id)
    pub_path = _public_path(key_id)
    index = _load_key_index()
    entry = next((k for k in index["keys"] if k.get("key_id") == key_id), None)
    if priv_path.exists() and pub_path.exists():
        public_key = serialization.load_pem_public_key(pub_path.read_bytes())
        if not isinstance(public_key, Ed25519PublicKey):
            raise ValueError("stored public key is not Ed25519")
        fp = public_key_fingerprint(public_key)
        if entry is None:
            entry = {
                "key_id": key_id,
                "algorithm": "Ed25519",
                "fingerprint": fp,
                "created_at": _iso(_now()),
                "revoked": False,
                "revoked_at": None,
                "revocation_reason": None,
                "not_after": None,
                "source": "existing",
            }
            index["keys"].append(entry)
            _save_key_index(index)
        return _public_key_metadata(key_id, entry, include_revoked=True)
    if priv_path.exists() or pub_path.exists():
        raise ValueError("incomplete key material on disk; refusing to overwrite")
    private_key = Ed25519PrivateKey.generate()
    public_key = private_key.public_key()
    private_bytes = private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    public_bytes = public_key.public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    _write_private(priv_path, private_bytes)
    _write_private(pub_path, public_bytes)
    fp = public_key_fingerprint(public_key)
    entry = {
        "key_id": key_id,
        "algorithm": "Ed25519",
        "fingerprint": fp,
        "created_at": _iso(_now()),
        "revoked": False,
        "revoked_at": None,
        "revocation_reason": None,
        "not_after": None,
        "source": "generated",
        "created_by": actor,
    }
    index["keys"].append(entry)
    _save_key_index(index)
    return _public_key_metadata(key_id, entry, include_revoked=True)


def _public_key_metadata(key_id: str, entry: Mapping[str, Any], *, include_revoked: bool = True) -> dict[str, Any]:
    out = {
        "key_id": key_id,
        "algorithm": entry.get("algorithm", "Ed25519"),
        "fingerprint": entry.get("fingerprint"),
        "created_at": entry.get("created_at"),
        "revoked": bool(entry.get("revoked", False)),
        "not_after": entry.get("not_after"),
    }
    if include_revoked:
        out.update({"revoked_at": entry.get("revoked_at"), "revocation_reason": entry.get("revocation_reason")})
    return out


def load_private_key(key_id: str = DEFAULT_KEY_ID) -> Ed25519PrivateKey:
    path = _private_path(key_id)
    if not path.exists():
        raise FileNotFoundError(f"private key {key_id!r} not found")
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("stored private key is not Ed25519")
    return key


def load_public_key(key_id: str = DEFAULT_KEY_ID) -> Ed25519PublicKey:
    path = _public_path(key_id)
    if not path.exists():
        raise FileNotFoundError(f"public key {key_id!r} not found")
    key = serialization.load_pem_public_key(path.read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("stored public key is not Ed25519")
    return key


def public_key_pem(key_id: str = DEFAULT_KEY_ID) -> str:
    return _public_path(key_id).read_text(encoding="utf-8")


def key_index() -> list[dict[str, Any]]:
    """Public key inventory (never private material)."""
    return [
        _public_key_metadata(str(k.get("key_id")), k, include_revoked=True)
        for k in _load_key_index().get("keys", [])
        if isinstance(k, Mapping) and k.get("key_id")
    ]


def revoke_key(key_id: str, reason: str, *, actor: str = "admin") -> dict[str, Any]:
    index = _load_key_index()
    entry = next((k for k in index["keys"] if k.get("key_id") == key_id), None)
    if entry is None:
        raise KeyError(f"unknown key {key_id!r}")
    entry["revoked"] = True
    entry["revoked_at"] = _iso(_now())
    entry["revocation_reason"] = str(reason or "revoked")[:240]
    entry["revoked_by"] = actor
    _save_key_index(index)
    return _public_key_metadata(key_id, entry, include_revoked=True)


def set_key_expiry(key_id: str, not_after: str | None) -> dict[str, Any]:
    index = _load_key_index()
    entry = next((k for k in index["keys"] if k.get("key_id") == key_id), None)
    if entry is None:
        raise KeyError(f"unknown key {key_id!r}")
    if not_after is not None and _parse_iso(not_after) is None:
        raise ValueError("not_after must be an ISO timestamp or null")
    entry["not_after"] = not_after
    _save_key_index(index)
    return _public_key_metadata(key_id, entry, include_revoked=True)


def _sign_bytes(private_key: Ed25519PrivateKey, payload: Mapping[str, Any]) -> str:
    data = canonical_json(payload).encode("utf-8")
    return base64.b64encode(private_key.sign(data)).decode("ascii")


def _verify_signature(public_key: Ed25519PublicKey, payload: Mapping[str, Any], signature_b64: str) -> bool:
    try:
        sig = base64.b64decode(signature_b64.encode("ascii"), validate=True)
        public_key.verify(sig, canonical_json(payload).encode("utf-8"))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


def build_signed_manifest(
    artifact: Mapping[str, Any],
    *,
    key_id: str = DEFAULT_KEY_ID,
    expires_at: str | None = None,
    issued_at: str | None = None,
    extra: Mapping[str, Any] | None = None,
    actor: str = "system",
    create_key: bool = True,
) -> dict[str, Any]:
    """Sign a certificate artifact and return a portable signed envelope."""
    try:
        entry = next((k for k in _load_key_index()["keys"] if k.get("key_id") == key_id), None)
    except Exception:  # noqa: BLE001
        entry = None
    if entry is None and create_key:
        ensure_keypair(key_id, actor=actor)
    elif entry is None:
        raise KeyError(f"unknown signing key {key_id!r}")
    entry = next(k for k in _load_key_index()["keys"] if k.get("key_id") == key_id)
    if entry.get("revoked"):
        raise ValueError(f"signing key {key_id!r} is revoked")
    private_key = load_private_key(key_id)
    issued = _parse_iso(issued_at) if issued_at else _now()
    if issued is None:
        issued = _now()
    if expires_at is None:
        artifact_exp = _parse_iso(artifact.get("expires_at"))
        if artifact_exp is not None:
            expires_at = _iso(artifact_exp)
    payload: dict[str, Any] = {
        "schema": SCHEMA_MANIFEST,
        "purpose": "mori.certificate",
        "issued_at": _iso(issued),
        "expires_at": expires_at,
        "mori_version": __version__,
        "certificate_schema": artifact.get("schema"),
        "artifact_digest": artifact.get("artifact_digest"),
        "evidence_digest": artifact.get("evidence_digest"),
        "run_id": artifact.get("run_id"),
        "goal_id": (artifact.get("goal") or {}).get("id"),
        "registry_fingerprint": (artifact.get("registry") or {}).get("fingerprint"),
        "key_id": key_id,
        "key_fingerprint": entry.get("fingerprint"),
        "nonce": secrets.token_hex(12),
    }
    if extra:
        payload["extra"] = json.loads(json.dumps(extra, default=str))
    signature = _sign_bytes(private_key, payload)
    return {
        "schema": SCHEMA_ENVELOPE,
        "artifact": json.loads(json.dumps(artifact, default=str)),
        "manifest": payload,
        "signature": {
            "algorithm": "Ed25519",
            "encoding": "base64",
            "value": signature,
        },
    }


def build_signed_artifact(
    run: Mapping[str, Any],
    *,
    goal: Any | None = None,
    registry: Any | None = None,
    expires_at: str | None = None,
    key_id: str = DEFAULT_KEY_ID,
    actor: str = "system",
    create_key: bool = True,
) -> dict[str, Any]:
    """Convenience: build the hash-sealed artifact, then sign it."""
    from .certificates import build_certificate_artifact

    artifact = build_certificate_artifact(run, goal=goal, registry=registry, expires_at=expires_at)
    return build_signed_manifest(artifact, key_id=key_id, expires_at=expires_at, actor=actor, create_key=create_key)


def public_key_from_pem(pem: str | bytes) -> Ed25519PublicKey:
    key = serialization.load_pem_public_key(pem.encode("utf-8") if isinstance(pem, str) else pem)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("public key is not Ed25519")
    return key


def verify_signed_envelope(
    envelope: Mapping[str, Any] | None,
    *,
    registry: Any | None = None,
    goal: Any | None = None,
    now: dt.datetime | None = None,
    current_version: str | None = None,
    revalidate: bool = False,
    trusted_public_keys: Mapping[str, str | bytes] | None = None,
    expected_goal_id: str | None = None,
) -> dict[str, Any]:
    """Verify both Ed25519 authenticity and the underlying certificate evidence.

    ``trusted_public_keys`` maps key id or fingerprint to PEM/bytes.  When
    omitted, the local key directory is used (clearly reported).  A valid
    signature with a valid certificate is required for ``VERIFIED`` /
    ``VERIFIED_WITH_LIMITATIONS``.  Any signature, revocation or expiry failure
    is rejected and never silently downgraded.
    """
    now = now or _now()
    current_version = current_version or __version__
    if not isinstance(envelope, Mapping):
        return {"classification": REJECTED, "reasons": ["Signed envelope is missing or not an object."], "signature_valid": False, "reasons_detailed": []}
    if envelope.get("schema") != SCHEMA_ENVELOPE:
        return {"classification": EXPIRED_OR_VERSION_MISMATCH, "reasons": [f"Unsupported envelope schema {envelope.get('schema')!r}."], "signature_valid": False}
    artifact = envelope.get("artifact")
    manifest = envelope.get("manifest")
    signature = envelope.get("signature")
    if not isinstance(artifact, Mapping) or not isinstance(manifest, Mapping) or not isinstance(signature, Mapping):
        return {"classification": REJECTED, "reasons": ["Envelope is missing artifact, manifest or signature."], "signature_valid": False}
    if manifest.get("schema") != SCHEMA_MANIFEST:
        return {"classification": REJECTED, "reasons": ["Manifest schema is invalid."], "signature_valid": False}
    if signature.get("algorithm") != "Ed25519":
        return {"classification": REJECTED, "reasons": ["Unsupported signature algorithm."], "signature_valid": False}
    key_id = str(manifest.get("key_id") or "")
    key_fp = str(manifest.get("key_fingerprint") or "")
    # Resolve key.
    public_key = None
    key_source = None
    if trusted_public_keys:
        for ident, pem in trusted_public_keys.items():
            try:
                candidate = public_key_from_pem(pem)
                fp = public_key_fingerprint(candidate)
            except Exception:  # noqa: BLE001
                continue
            if ident in (key_id, key_fp) or fp == key_fp:
                public_key, key_source = candidate, "explicit_trust_store"
                break
    if public_key is None:
        try:
            candidate = load_public_key(key_id)
            fp = public_key_fingerprint(candidate)
            if fp == key_fp:
                public_key, key_source = candidate, "local_key_directory"
        except Exception:  # noqa: BLE001
            public_key = None
    if public_key is None:
        return {
            "classification": REJECTED,
            "reasons": [f"No trusted public key matches key_id={key_id!r} fingerprint={key_fp!r}."],
            "signature_valid": False,
            "key_source": None,
        }
    # Key status (revocation / expiry) from local index only when key id present.
    entry = next((k for k in _load_key_index().get("keys", []) if k.get("key_id") == key_id), None)
    if entry and entry.get("revoked"):
        return {
            "classification": REJECTED,
            "reasons": [f"Signing key {key_id!r} was revoked at {entry.get('revoked_at')}."],
            "signature_valid": False,
            "key_source": key_source,
        }
    key_not_after = _parse_iso(entry.get("not_after")) if entry else None
    if key_not_after is not None and key_not_after <= now:
        return {
            "classification": EXPIRED_OR_VERSION_MISMATCH,
            "reasons": [f"Signing key {key_id!r} expired at {entry.get('not_after')}."],
            "signature_valid": False,
            "key_source": key_source,
        }
    # Manifest bindings and expiry.
    manifest_expires = _parse_iso(manifest.get("expires_at"))
    if manifest.get("expires_at") and (manifest_expires is None or manifest_expires <= now):
        return {
            "classification": EXPIRED_OR_VERSION_MISMATCH,
            "reasons": [f"Signed manifest expired at {manifest.get('expires_at')!r}."],
            "signature_valid": False,
            "key_source": key_source,
        }
    if manifest.get("mori_version") != current_version:
        return {
            "classification": EXPIRED_OR_VERSION_MISMATCH,
            "reasons": [f"Manifest MORI version {manifest.get('mori_version')!r} does not match running version {current_version!r}."],
            "signature_valid": False,
            "key_source": key_source,
        }
    binding_errors: list[str] = []
    if manifest.get("artifact_digest") != artifact.get("artifact_digest"):
        binding_errors.append("Manifest artifact_digest does not match the artifact.")
    if manifest.get("evidence_digest") != artifact.get("evidence_digest"):
        binding_errors.append("Manifest evidence_digest does not match the artifact evidence.")
    if manifest.get("goal_id") != (artifact.get("goal") or {}).get("id"):
        binding_errors.append("Manifest goal_id does not match the artifact goal.")
    if manifest.get("registry_fingerprint") != (artifact.get("registry") or {}).get("fingerprint"):
        binding_errors.append("Manifest registry fingerprint does not match the artifact registry.")
    if manifest.get("certificate_schema") != artifact.get("schema"):
        binding_errors.append("Manifest certificate schema does not match the artifact schema.")
    if binding_errors:
        return {"classification": REJECTED, "reasons": binding_errors, "signature_valid": False, "key_source": key_source}
    signature_valid = _verify_signature(public_key, manifest, str(signature.get("value") or ""))
    if not signature_valid:
        return {
            "classification": REJECTED,
            "reasons": ["Ed25519 signature is invalid: manifest was modified or signed by a different key."],
            "signature_valid": False,
            "key_source": key_source,
        }
    base = verify_certificate(
        artifact,
        registry=registry,
        goal=goal,
        now=now,
        current_version=current_version,
        revalidate=revalidate,
        expected_goal_id=expected_goal_id,
    )
    classification = base.get("classification")
    reasons = list(base.get("reasons") or [])
    if signature_valid and classification in (VERIFIED, VERIFIED_WITH_LIMITATIONS):
        reasons.insert(0, f"Ed25519 signature valid (key {key_id}, fingerprint {key_fp[:16]}…, source {key_source}).")
    out = dict(base)
    out.update(
        {
            "classification": classification,
            "reasons": reasons,
            "signature_valid": True,
            "key_source": key_source,
            "signature_metadata": {
                "key_id": key_id,
                "key_fingerprint": key_fp,
                "algorithm": "Ed25519",
                "issued_at": manifest.get("issued_at"),
                "expires_at": manifest.get("expires_at"),
                "manifest_schema": SCHEMA_MANIFEST,
                "note": (
                    "Signature authenticity verified against the local key directory; for independent "
                    "verification supply the trusted public key explicitly."
                    if key_source == "local_key_directory"
                    else "Signature authenticity verified against an explicit trusted public key."
                ),
            },
        }
    )
    return out


def inspect_envelope(envelope: Mapping[str, Any]) -> dict[str, Any]:
    """Secret-free summary for UI/API listing."""
    manifest = envelope.get("manifest") if isinstance(envelope, Mapping) else None
    artifact = envelope.get("artifact") if isinstance(envelope, Mapping) else None
    if not isinstance(manifest, Mapping) or not isinstance(artifact, Mapping):
        return {"schema": SCHEMA_ENVELOPE, "valid_shape": False}
    return {
        "schema": envelope.get("schema"),
        "valid_shape": True,
        "manifest": dict(manifest),
        "artifact_digest": artifact.get("artifact_digest"),
        "goal_id": (artifact.get("goal") or {}).get("id"),
        "classification": artifact.get("classification"),
        "run_id": artifact.get("run_id"),
        "signature_algorithm": (envelope.get("signature") or {}).get("algorithm"),
    }


__all__ = [
    "AUTHORITATIVE_CLASSIFICATIONS",
    "DEFAULT_KEY_ID",
    "SCHEMA_ENVELOPE",
    "SCHEMA_MANIFEST",
    "build_signed_artifact",
    "build_signed_manifest",
    "ensure_keypair",
    "inspect_envelope",
    "key_index",
    "public_key_fingerprint",
    "public_key_pem",
    "revoke_key",
    "set_key_expiry",
    "verify_signed_envelope",
]
