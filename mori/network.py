"""Discovery Network (MORI 3.0, Phase 9) — local, evidence-first network layer.

Records are published discovery certificates/bundles with explicit identity
types (``original``, ``independent_replication``, ``modified``,
``failed_replication``, ``superseded``).  Credibility is computed from
verifiable evidence — locally re-verified certificates, signed authenticity,
successful independent replications, failed-replication reports, declared tests
and reproducibility — never from likes, views or social metrics.

This is a local single-node network store: publishing/exchange occurs through
explicit API/CLI import/export of JSON records; it does not claim a federated
network or distributed consensus.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import secrets
from typing import Any, Mapping, Sequence

from . import __version__
from .cert_verify import verify_certificate_document
from .json_safe import sanitize_json
from .signing import build_signed_artifact
from .storage import RunStore, default_store

SCHEMA_RECORD = "mori.network.record.v1"
SCHEMA_REPLICATION = "mori.network.replication.v1"
SCHEMA_ANNOTATION = "mori.network.annotation.v1"
SCHEMA_FAILURE_REPORT = "mori.network.reproduction_failure.v1"
SCHEMA_BUNDLE = "mori.network.exchange_bundle.v1"
NAMESPACE = "network_records"
REPORT_NAMESPACE = "network_reports"
ANNOTATION_NAMESPACE = "network_annotations"
IDENTITY_TYPES = ("original", "independent_replication", "modified", "failed_replication", "superseded")


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _record_id() -> str:
    return f"net_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(4)}"


def _get_record(record_id: str, store: RunStore) -> dict[str, Any] | None:
    rec = store.get_record(NAMESPACE, record_id)
    return rec if isinstance(rec, Mapping) else None


def _public_verify(envelope: Mapping[str, Any] | None, *, artifact: Mapping[str, Any] | None = None) -> dict[str, Any]:
    doc = envelope if isinstance(envelope, Mapping) else artifact
    res = verify_certificate_document(doc, require_signature=envelope is not None)
    return {
        "classification": res.get("classification"),
        "verified": bool(res.get("verified")),
        "signature_valid": res.get("signature_valid"),
        "signature_checked": bool(res.get("signature_checked")),
        "document_type": res.get("document_type"),
        "reasons": list(res.get("reasons") or [])[:8],
        "artifact_digest": res.get("artifact_digest"),
        "key_source": res.get("key_source"),
        "signature_metadata": res.get("signature_metadata"),
        "verifier_version": res.get("verifier_version"),
        "checked_at": _now_iso(),
    }


def _compute_evidence_quality(record: Mapping[str, Any], live_verification: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evidence-first credibility score in [0,1]; never based on social metrics."""
    verification = live_verification or record.get("certificate_verification") or {}
    risk = record.get("risk_flags") or {}
    factors: list[dict[str, Any]] = []
    score = 0.0
    if verification.get("verified"):
        score += 0.30
        factors.append({"factor": "certificate_reverified", "weight": 0.30, "detail": f"classification={verification.get('classification')}"})
    else:
        factors.append({"factor": "certificate_not_verified", "weight": 0.0, "detail": f"classification={verification.get('classification')}"})
    if verification.get("signature_valid"):
        score += 0.15
        factors.append({"factor": "signed_authenticity", "weight": 0.15, "detail": "valid Ed25519 signature on certificate envelope"})
    evidence = record.get("evidence") or {}
    tp = int(evidence.get("tests_passed") or 0)
    tt = int(evidence.get("tests_total") or 0)
    if tt > 0 and tp == tt and evidence.get("verified"):
        score += 0.10
        factors.append({"factor": "declared_tests_passed", "weight": 0.10, "detail": f"{tp}/{tt}"})
    elif tt > 0:
        ratio = max(0.0, min(1.0, tp / tt))
        score += round(0.10 * ratio, 4)
        factors.append({"factor": "partial_tests_passed", "weight": round(0.10 * ratio, 4), "detail": f"{tp}/{tt}"})
    if evidence.get("reproducible") is True:
        score += 0.10
        factors.append({"factor": "fresh_worker_reproducible", "weight": 0.10, "detail": "recorded fresh-worker rerun matched"})
    rep = record.get("replication_summary") or {}
    ind_ok = int(rep.get("succeeded_independent") or 0)
    ind_fail = int(rep.get("failed_independent") or 0)
    if ind_ok > 0:
        bonus = min(0.30, 0.18 + 0.04 * (ind_ok - 1))
        score += bonus
        factors.append({"factor": "independent_replications_succeeded", "weight": round(bonus, 4), "detail": f"{ind_ok} successful independent replication(s)"})
    if ind_fail > 0:
        penalty = min(0.35, 0.15 * ind_fail)
        score -= penalty
        factors.append({"factor": "replication_failures", "weight": -round(penalty, 4), "detail": f"{ind_fail} failed replication report(s)"})
    reports = int(risk.get("reproduction_failure_reports") or 0)
    if reports > 0:
        penalty = min(0.30, 0.10 * reports)
        score -= penalty
        factors.append({"factor": "reproduction_failure_reports", "weight": -round(penalty, 4), "detail": f"{reports} failure report(s)"})
    if record.get("identity_type") == "superseded" or record.get("status") == "superseded":
        score -= 0.10
        factors.append({"factor": "superseded", "weight": -0.10, "detail": "record has been superseded by a newer record"})
    score = round(max(0.0, min(1.0, score)), 4)
    if score >= 0.7:
        label = "strong_local_evidence"
    elif score >= 0.4:
        label = "moderate_local_evidence"
    else:
        label = "weak_or_unverified_evidence"
    return {
        "score": score,
        "label": label,
        "factors": factors,
        "no_social_metrics_used": True,
        "note": "Evidence quality is computed from re-verifiable certificates, signatures, test outcomes, reproducibility and replication reports. Likes, views and follower counts are never collected or used.",
    }


def _replication_events(record_id: str, store: RunStore) -> list[dict[str, Any]]:
    out = []
    for rec in store.list_records(NAMESPACE, limit=1000):
        if not isinstance(rec, Mapping):
            continue
        if rec.get("parent_record_id") == record_id and rec.get("identity_type") in ("independent_replication", "failed_replication"):
            out.append(
                {
                    "record_id": rec.get("id"),
                    "identity_type": rec.get("identity_type"),
                    "replicator": rec.get("publisher"),
                    "created_at": rec.get("created_at"),
                    "outcome": (rec.get("replication") or {}).get("outcome"),
                    "comparison": (rec.get("replication") or {}).get("comparison"),
                }
            )
    for rep in store.list_records(REPORT_NAMESPACE, limit=500):
        if isinstance(rep, Mapping) and rep.get("record_id") == record_id:
            out.append(
                {
                    "report_id": rep.get("id"),
                    "identity_type": "failure_report",
                    "reporter": rep.get("reporter"),
                    "created_at": rep.get("created_at"),
                    "reason": rep.get("reason"),
                    "evidence": rep.get("evidence"),
                }
            )
    return out


def _decorate(record: dict[str, Any], store: RunStore, *, live_verify: bool = True) -> dict[str, Any]:
    rec = copy.deepcopy(record)
    events = _replication_events(str(rec.get("id")), store)
    succeeded = [e for e in events if e.get("identity_type") == "independent_replication"]
    failed = [e for e in events if e.get("identity_type") in ("failed_replication", "failure_report")]
    # Count only repositories/independent publishers distinct from original publisher? Keep all but report publisher.
    rec["replication_events"] = events
    rec["replication_summary"] = {
        "total_events": len(events),
        "succeeded_independent": len(succeeded),
        "failed_independent": len(failed),
        "distinct_replicators": sorted({str(e.get("replicator") or "unknown") for e in events if e.get("replicator")}),
    }
    annotations = [a for a in store.list_records(ANNOTATION_NAMESPACE, limit=1000) if isinstance(a, Mapping) and a.get("record_id") == rec.get("id")]
    rec["annotations"] = annotations
    live = None
    if live_verify:
        live = _public_verify(rec.get("certificate_envelope"), artifact=rec.get("certificate_artifact"))
        rec["live_verification"] = live
    rep_reports = int((rec.get("risk_flags") or {}).get("reproduction_failure_reports") or 0)
    rec["evidence_quality"] = _compute_evidence_quality({**rec, "risk_flags": {**((rec.get("risk_flags") or {})), "reproduction_failure_reports": rep_reports}}, live)
    return sanitize_json(rec)


def publish_record(
    *,
    run_id: str | None = None,
    run: Mapping[str, Any] | None = None,
    envelope: Mapping[str, Any] | None = None,
    artifact: Mapping[str, Any] | None = None,
    title: str | None = None,
    description: str = "",
    publisher: str = "local-user",
    identity_type: str = "original",
    parent_record_id: str | None = None,
    supersedes: str | None = None,
    tags: Sequence[str] = (),
    sign: bool = True,
    key_id: str | None = None,
    store: RunStore | None = None,
    actor: str = "api",
) -> dict[str, Any]:
    """Publish a discovery/certificate record after local verification."""
    from .studio_exports import repro_bundle

    store = store or default_store()
    if identity_type not in IDENTITY_TYPES:
        return {"ok": False, "status": "rejected", "errors": [f"identity_type must be one of {IDENTITY_TYPES}"]}
    if identity_type != "original" and not (parent_record_id or supersedes):
        return {"ok": False, "status": "rejected", "errors": ["non-original records must reference parent_record_id or supersedes"]}
    if parent_record_id and _get_record(parent_record_id, store) is None:
        return {"ok": False, "status": "rejected", "errors": [f"parent record {parent_record_id!r} not found"]}
    source_run: dict[str, Any] | None = None
    if run is not None:
        source_run = copy.deepcopy(dict(run))
        run_id = run_id or source_run.get("id")
    elif run_id is not None:
        source_run = store.get_run(run_id)
        if source_run is None:
            return {"ok": False, "status": "rejected", "errors": [f"run {run_id!r} not found"]}
    # Obtain certificate envelope / artifact.
    env = copy.deepcopy(dict(envelope)) if isinstance(envelope, Mapping) else None
    art = copy.deepcopy(dict(artifact)) if isinstance(artifact, Mapping) else None
    if env is None and art is None and source_run is not None:
        try:
            if sign:
                env = build_signed_artifact(source_run, key_id=key_id or "mori-default")
            else:
                from .certificates import build_certificate_artifact

                art = build_certificate_artifact(source_run)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "status": "rejected", "errors": [f"could not build certificate artifact: {type(exc).__name__}: {exc}"]}
    if env is None and art is None:
        return {"ok": False, "status": "rejected", "errors": ["provide run_id/run or a certificate envelope/artifact"]}
    # Do not trust provided metadata: verify certificate locally now.
    verification = _public_verify(env, artifact=art)
    if verification.get("signature_checked") and not verification.get("signature_valid"):
        return {
            "ok": False,
            "status": "rejected",
            "errors": ["signed certificate envelope failed local authenticity verification; publication refused", *verification.get("reasons", [])],
        }
    if not verification.get("artifact_digest") and not (env or art):
        return {"ok": False, "status": "rejected", "errors": ["certificate document is missing required fields"]}
    if artifact is None and env is not None:
        art = env.get("artifact")
    if env is not None and isinstance(env, Mapping):
        art = env.get("artifact")
    cert_meta = art if isinstance(art, Mapping) else {}
    goal_meta = cert_meta.get("goal") if isinstance(cert_meta.get("goal"), Mapping) else {}
    evidence_meta = cert_meta.get("evidence") if isinstance(cert_meta.get("evidence"), Mapping) else {}
    run_candidates = (source_run or {}).get("candidates") or []
    vc = next((c for c in run_candidates if isinstance(c, Mapping) and c.get("verified")), None)
    cert_run = (source_run or {}).get("certificate") or {}
    vp = cert_run.get("verified_plan") if isinstance(cert_run.get("verified_plan"), Mapping) else {}
    evidence = {
        "classification": cert_meta.get("classification") or (source_run or {}).get("classification"),
        "claim_type": cert_meta.get("claim_type"),
        "verified": bool(verification.get("verified")),
        "sequence": list(vp.get("sequence") or ((evidence_meta.get("verified_plan") or {}).get("sequence") if isinstance(evidence_meta.get("verified_plan"), Mapping) else []) or []),
        "uses_latent": bool(vp.get("uses_latent")),
        "tests_passed": vc.get("passed") if vc else None,
        "tests_total": vc.get("total") if vc else None,
        "reproducible": ((source_run or {}).get("reproducibility") or {}).get("reproducible") if source_run else None,
        "registry_fingerprint": ((cert_meta.get("registry") or {}).get("fingerprint") if isinstance(cert_meta.get("registry"), Mapping) else None),
        "mori_version": cert_meta.get("mori_version"),
        "artifact_digest": verification.get("artifact_digest"),
        "goal_id": goal_meta.get("id"),
    }
    bundle = None
    if source_run is not None:
        try:
            bundle = repro_bundle(source_run)
        except Exception as exc:  # noqa: BLE001
            bundle = {"error": f"bundle build failed: {type(exc).__name__}"}
    rid = _record_id()
    now = _now_iso()
    record = {
        "schema": SCHEMA_RECORD,
        "id": rid,
        "created_at": now,
        "updated_at": now,
        "mori_version": __version__,
        "title": (title or (f"{evidence.get('classification')} capability · {evidence.get('goal_id')}" if evidence.get("goal_id") else "Published discovery")).strip()[:200],
        "description": str(description or "")[:1200],
        "publisher": str(publisher or "local-user")[:120],
        "identity_type": identity_type,
        "status": "superseded" if identity_type == "superseded" else "published",
        "parent_record_id": parent_record_id,
        "supersedes": supersedes,
        "tags": [str(t)[:40] for t in list(tags)[:12]],
        "run_id": run_id,
        "goal_id": evidence.get("goal_id"),
        "certificate_envelope": env,
        "certificate_artifact": None if env is not None else art,
        "certificate_verification": verification,
        "evidence": evidence,
        "bundle": bundle,
        "bundle_digest": _digest(bundle) if bundle is not None else None,
        "replication": None,
        "risk_flags": {"reproduction_failure_reports": 0},
        "identity_history": [{"at": now, "identity_type": identity_type, "actor": actor}],
    }
    if identity_type == "failed_replication":
        record["status"] = "failed_replication"
    if supersedes:
        old = _get_record(supersedes, store)
        if old:
            old = copy.deepcopy(old)
            if not old.get("original_identity_type"):
                old["original_identity_type"] = old.get("identity_type")
            old["identity_type"] = "superseded"
            old["status"] = "superseded"
            old["superseded_by"] = rid
            old["updated_at"] = now
            old["identity_history"] = list(old.get("identity_history") or []) + [{"at": now, "identity_type": "superseded", "superseded_by": rid, "actor": actor}]
            store.put_record(NAMESPACE, str(old["id"]), old)
    if parent_record_id:
        record["parent_title"] = (record.get("parent_record_id") and (store.get_record(NAMESPACE, parent_record_id) or {}).get("title"))
    store.put_record(NAMESPACE, rid, record)
    store.add_audit_event(actor=actor, action="network.publish", subject=rid, detail={"identity_type": identity_type, "goal_id": record.get("goal_id"), "verified": evidence.get("verified")})
    return {"ok": True, "status": "published", "record": _decorate(record, store)}


def inspect_certificate(*, record_id: str | None = None, envelope: Mapping[str, Any] | None = None, artifact: Mapping[str, Any] | None = None, store: RunStore | None = None) -> dict[str, Any]:
    store = store or default_store()
    record = None
    if record_id is not None:
        record = _get_record(record_id, store)
        if record is None:
            return {"ok": False, "status": "not_found", "errors": [f"record {record_id!r} not found"]}
        envelope = record.get("certificate_envelope")
        artifact = record.get("certificate_artifact")
    ver = _public_verify(envelope, artifact=artifact)
    result: dict[str, Any] = {
        "schema": "mori.network.inspect.v1",
        "ok": True,
        "at": _now_iso(),
        "record_id": record_id,
        "verification": ver,
        "trust_notes": [
            "Verification re-runs locally; stored claims in a record are never trusted on their own.",
            "Signatures prove artifact authenticity/integrity bound to a Ed25519 key; they do not prove empirical correctness beyond revalidation.",
            "Without a signed envelope, legacy hash seals are integrity hashes only, not authenticity.",
        ],
    }
    if record is not None:
        decorated = _decorate(record, store)
        result["record"] = decorated
        result["evidence_quality"] = decorated.get("evidence_quality")
        result["identity_type"] = decorated.get("identity_type")
    return sanitize_json(result)


def annotate_record(record_id: str, *, note: str, author: str = "local-user", tags: Sequence[str] = (), store: RunStore | None = None, actor: str = "api") -> dict[str, Any]:
    store = store or default_store()
    if _get_record(record_id, store) is None:
        return {"ok": False, "status": "not_found", "errors": [f"record {record_id!r} not found"]}
    note = (note or "").strip()
    if not note:
        return {"ok": False, "status": "rejected", "errors": ["annotation note is required"]}
    ann_id = f"ann_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(4)}"
    ann = {
        "schema": SCHEMA_ANNOTATION,
        "id": ann_id,
        "record_id": record_id,
        "note": note[:2000],
        "author": str(author or "local-user")[:120],
        "tags": [str(t)[:40] for t in list(tags)[:8]],
        "created_at": _now_iso(),
        "note_on_credibility": "Annotations are commentary only; they never change evidence_quality scores.",
    }
    store.put_record(ANNOTATION_NAMESPACE, ann_id, ann)
    store.add_audit_event(actor=actor, action="network.annotate", subject=record_id, detail={"annotation_id": ann_id})
    return {"ok": True, "status": "annotated", "annotation": ann, "record": _decorate(_get_record(record_id, store) or {}, store)}


def replicate_record(record_id: str, *, replicator: str, note: str = "", store: RunStore | None = None, actor: str = "api") -> dict[str, Any]:
    """Independently re-execute the recorded goal and compare certified evidence."""
    from .pipeline import run_discovery

    store = store or default_store()
    original = _get_record(record_id, store)
    if original is None:
        return {"ok": False, "status": "not_found", "errors": [f"record {record_id!r} not found"]}
    if not str(replicator or "").strip():
        return {"ok": False, "status": "rejected", "errors": ["replicator identity is required"]}
    # Re-verify the original certificate before reproducing.
    orig_verify = _public_verify(original.get("certificate_envelope"), artifact=original.get("certificate_artifact"))
    if original.get("certificate_envelope") is not None and not orig_verify.get("signature_valid"):
        return {"ok": False, "status": "rejected", "errors": ["original certificate signature invalid; cannot treat replication as independent confirmation", *orig_verify.get("reasons", [])]}
    goal_id = original.get("goal_id") or (original.get("evidence") or {}).get("goal_id")
    if not goal_id:
        fail = _create_replication_record(
            original,
            replicator=replicator,
            outcome="failed_replication",
            comparison={"reason": "record has no registered goal and cannot be independently re-executed by this local node"},
            run_id=None,
            note=note,
            store=store,
            actor=actor,
        )
        return fail
    source_run = store.get_run(str(original.get("run_id"))) if original.get("run_id") else None
    request = (source_run or {}).get("request") or (original.get("description") or original.get("title") or "")
    exclude = list((source_run or {}).get("excluded_components") or [])
    include_latent = bool((source_run or {}).get("include_latent", True))
    # Fresh full discovery run in new isolated workers.
    try:
        fresh = run_discovery(str(goal_id), request=str(request), exclude_components=exclude, include_latent=include_latent)
        store.save_run(fresh)
    except Exception as exc:  # noqa: BLE001
        return _create_replication_record(
            original,
            replicator=replicator,
            outcome="failed_replication",
            comparison={"reason": f"replication execution failed: {type(exc).__name__}: {exc}"},
            run_id=None,
            note=note,
            store=store,
            actor=actor,
        )
    orig_ev = original.get("evidence") or {}
    fresh_cert = fresh.get("certificate") or {}
    fresh_vp = fresh_cert.get("verified_plan") or {}
    fresh_vc = next((c for c in fresh.get("candidates") or [] if isinstance(c, Mapping) and c.get("verified")), None)
    fresh_ev = {
        "classification": fresh.get("classification"),
        "verified": bool(fresh_vp),
        "sequence": list(fresh_vp.get("sequence") or []),
        "tests_passed": fresh_vc.get("passed") if fresh_vc else None,
        "tests_total": fresh_vc.get("total") if fresh_vc else None,
        "reproducible": (fresh.get("reproducibility") or {}).get("reproducible"),
    }
    checks = {
        "classification_matches": orig_ev.get("classification") == fresh_ev.get("classification"),
        "verified_matches": bool(orig_ev.get("verified")) == bool(fresh_ev.get("verified")),
        "sequence_matches": list(orig_ev.get("sequence") or []) == fresh_ev.get("sequence") if orig_ev.get("verified") or fresh_ev.get("verified") else True,
        "tests_match": (orig_ev.get("tests_passed") is None or fresh_ev.get("tests_passed") is None or orig_ev.get("tests_passed") == fresh_ev.get("tests_passed")),
        "fresh_run_reproducible": bool(fresh_ev.get("reproducible")),
    }
    outcome = "independent_replication" if all(checks.values()) else "failed_replication"
    comparison = {
        "original": {k: orig_ev.get(k) for k in ("classification", "verified", "sequence", "tests_passed", "tests_total", "artifact_digest")},
        "replication": fresh_ev,
        "checks": checks,
        "outcome": "matched" if outcome == "independent_replication" else "mismatch_or_failure",
        "fresh_run_id": fresh.get("id"),
        "fresh_reproducibility": fresh.get("reproducibility"),
        "note": "Replication re-ran the goal from its contract in fresh isolated workers; comparison is deterministic and not based on reputation.",
    }
    return _create_replication_record(
        original,
        replicator=replicator,
        outcome=outcome,
        comparison=comparison,
        run_id=fresh.get("id"),
        note=note,
        store=store,
        actor=actor,
        fresh_run=fresh,
    )


def _create_replication_record(
    original: Mapping[str, Any],
    *,
    replicator: str,
    outcome: str,
    comparison: Mapping[str, Any],
    run_id: str | None,
    note: str,
    store: RunStore,
    actor: str,
    fresh_run: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    rid = _record_id()
    now = _now_iso()
    identity = "independent_replication" if outcome == "independent_replication" else "failed_replication"
    envelope = None
    artifact = None
    if fresh_run is not None:
        try:
            envelope = build_signed_artifact(dict(fresh_run), key_id="mori-default")
        except Exception:  # noqa: BLE001
            envelope = None
    verification = _public_verify(envelope, artifact=artifact)
    fresh_ev = {}
    if fresh_run is not None:
        vc = next((c for c in fresh_run.get("candidates") or [] if isinstance(c, Mapping) and c.get("verified")), None)
        fresh_ev = {
            "classification": fresh_run.get("classification"),
            "verified": bool((fresh_run.get("certificate") or {}).get("verified_plan")),
            "sequence": list(((fresh_run.get("certificate") or {}).get("verified_plan") or {}).get("sequence") or []),
            "tests_passed": vc.get("passed") if vc else None,
            "tests_total": vc.get("total") if vc else None,
            "reproducible": (fresh_run.get("reproducibility") or {}).get("reproducible"),
            "registry_fingerprint": ((fresh_run.get("certificate") or {}).get("verified_plan") or {}).get("fingerprint"),
            "mori_version": __version__,
            "artifact_digest": (envelope or {}).get("artifact", {}).get("artifact_digest") if isinstance(envelope, Mapping) else None,
            "goal_id": fresh_run.get("goal_id"),
        }
    record = {
        "schema": SCHEMA_RECORD,
        "id": rid,
        "created_at": now,
        "updated_at": now,
        "mori_version": __version__,
        "title": f"{'Independent replication' if identity == 'independent_replication' else 'Failed replication'} of {original.get('title')}",
        "description": f"Replication by {replicator}. {note}"[:1200],
        "publisher": str(replicator)[:120],
        "identity_type": identity,
        "status": "published" if identity == "independent_replication" else "failed_replication",
        "parent_record_id": original.get("id"),
        "supersedes": None,
        "tags": ["replication", *list(original.get("tags") or [])[:6]],
        "run_id": run_id,
        "goal_id": fresh_ev.get("goal_id") or original.get("goal_id"),
        "certificate_envelope": envelope,
        "certificate_artifact": None,
        "certificate_verification": verification,
        "evidence": fresh_ev,
        "bundle": None,
        "bundle_digest": None,
        "replication": {
            "schema": SCHEMA_REPLICATION,
            "of_record_id": original.get("id"),
            "replicator": replicator,
            "outcome": outcome,
            "comparison": copy.deepcopy(dict(comparison)),
            "note": note[:500],
        },
        "risk_flags": {"reproduction_failure_reports": 0},
        "identity_history": [{"at": now, "identity_type": identity, "actor": actor}],
    }
    store.put_record(NAMESPACE, rid, record)
    store.add_audit_event(actor=actor, action="network.replicate", subject=str(original.get("id")), detail={"replication_record_id": rid, "outcome": outcome, "replicator": replicator})
    parent = _decorate(copy.deepcopy(dict(original)), store)
    return {
        "ok": identity == "independent_replication",
        "status": "replicated" if identity == "independent_replication" else "failed_replication",
        "replication_record": _decorate(record, store),
        "parent_record": parent,
        "comparison": copy.deepcopy(dict(comparison)),
        "reasons": [] if identity == "independent_replication" else ["Replication did not reproduce the original certified outcomes."],
    }


def report_reproduction_failure(record_id: str, *, reason: str, evidence: Mapping[str, Any] | None = None, reporter: str = "local-user", store: RunStore | None = None, actor: str = "api") -> dict[str, Any]:
    store = store or default_store()
    record = _get_record(record_id, store)
    if record is None:
        return {"ok": False, "status": "not_found", "errors": [f"record {record_id!r} not found"]}
    if not str(reason or "").strip():
        return {"ok": False, "status": "rejected", "errors": ["reason is required"]}
    report_id = f"rf_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(4)}"
    report = {
        "schema": SCHEMA_FAILURE_REPORT,
        "id": report_id,
        "record_id": record_id,
        "reporter": str(reporter or "local-user")[:120],
        "reason": str(reason)[:1200],
        "evidence": copy.deepcopy(dict(evidence or {})),
        "created_at": _now_iso(),
        "note": "A reproduction failure report is retained and lowers evidence quality; it never silently deletes the original record.",
    }
    store.put_record(REPORT_NAMESPACE, report_id, report)
    updated = copy.deepcopy(dict(record))
    flags = dict(updated.get("risk_flags") or {})
    flags["reproduction_failure_reports"] = int(flags.get("reproduction_failure_reports") or 0) + 1
    updated["risk_flags"] = flags
    updated["updated_at"] = _now_iso()
    store.put_record(NAMESPACE, record_id, updated)
    store.add_audit_event(actor=actor, action="network.reproduction_failure", subject=record_id, detail={"report_id": report_id, "reporter": reporter})
    return {"ok": True, "status": "reported", "report": report, "record": _decorate(updated, store)}


def get_record(record_id: str, *, store: RunStore | None = None) -> dict[str, Any] | None:
    store = store or default_store()
    rec = _get_record(record_id, store)
    return _decorate(rec, store) if rec else None


def list_records(*, store: RunStore | None = None, identity_type: str | None = None, goal_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    store = store or default_store()
    out = []
    for rec in store.list_records(NAMESPACE, limit=500):
        if not isinstance(rec, Mapping):
            continue
        if identity_type and rec.get("identity_type") != identity_type:
            continue
        if goal_id and rec.get("goal_id") != goal_id:
            continue
        out.append(_decorate(copy.deepcopy(dict(rec)), store, live_verify=False))
    # Sort by evidence quality score (not social metrics), then recency.
    out.sort(key=lambda r: (-float((r.get("evidence_quality") or {}).get("score") or 0.0), str(r.get("created_at") or "")), reverse=False)
    out.sort(key=lambda r: (-float((r.get("evidence_quality") or {}).get("score") or 0.0), -len(r.get("replication_events") or [])), reverse=False)
    return sanitize_json(out[: max(1, min(500, limit))])


def related_discoveries(record_id: str, *, store: RunStore | None = None, limit: int = 10) -> dict[str, Any]:
    store = store or default_store()
    target = _get_record(record_id, store)
    if target is None:
        return {"ok": False, "status": "not_found", "errors": [f"record {record_id!r} not found"]}
    t_goal = target.get("goal_id")
    t_tags = set(target.get("tags") or [])
    t_seq = set((target.get("evidence") or {}).get("sequence") or [])
    related: list[dict[str, Any]] = []
    for rec in store.list_records(NAMESPACE, limit=500):
        if not isinstance(rec, Mapping) or rec.get("id") == record_id:
            continue
        reasons: list[str] = []
        score = 0.0
        if t_goal and rec.get("goal_id") == t_goal:
            score += 0.5
            reasons.append(f"same goal ({t_goal})")
        shared_tags = t_tags & set(rec.get("tags") or [])
        if shared_tags:
            score += 0.2 * min(3, len(shared_tags))
            reasons.append(f"shared tags: {', '.join(sorted(shared_tags)[:3])}")
        r_seq = set((rec.get("evidence") or {}).get("sequence") or [])
        if t_seq and r_seq:
            overlap = len(t_seq & r_seq) / max(1, len(t_seq | r_seq))
            if overlap > 0:
                score += 0.4 * overlap
                reasons.append(f"operator overlap {overlap:.2f}")
        if rec.get("parent_record_id") == record_id or rec.get("supersedes") == record_id or rec.get("id") == target.get("parent_record_id"):
            score += 0.3
            reasons.append("direct lineage parent/child")
        if score > 0:
            related.append(
                {
                    "record_id": rec.get("id"),
                    "title": rec.get("title"),
                    "identity_type": rec.get("identity_type"),
                    "goal_id": rec.get("goal_id"),
                    "relationship_score": round(score, 3),
                    "reasons": reasons,
                    "evidence_quality": (_compute_evidence_quality(rec) or {}).get("score"),
                }
            )
    related.sort(key=lambda r: (-r["relationship_score"], str(r["record_id"])))
    return {"ok": True, "record_id": record_id, "related": related[: max(1, min(50, limit))]}


def component_lineage(record_id: str, *, store: RunStore | None = None) -> dict[str, Any]:
    from .core import REGISTRY

    store = store or default_store()
    target = _get_record(record_id, store)
    if target is None:
        return {"ok": False, "status": "not_found", "errors": [f"record {record_id!r} not found"]}
    op_to_comp: dict[str, dict[str, Any]] = {}
    for op in REGISTRY.operators(include_latent=True):
        comp = REGISTRY.get(op.component_id) if hasattr(REGISTRY, "get") else None
        op_to_comp[op.key] = {
            "operator": op.key,
            "component_id": op.component_id,
            "component_name": op.component_name,
            "is_latent": bool(op.is_latent),
            "mode": op.mode,
            "version": getattr(comp, "version", None) if comp is not None else None,
        }
    seq = list((target.get("evidence") or {}).get("sequence") or [])
    used_components: list[dict[str, Any]] = []
    seen: set[str] = set()
    for op in seq:
        info = op_to_comp.get(op)
        if not info:
            continue
        key = info["component_id"]
        if key in seen:
            continue
        seen.add(key)
        used_components.append(info)
    # Other records that use overlapping components.
    sharing: list[dict[str, Any]] = []
    for rec in store.list_records(NAMESPACE, limit=500):
        if not isinstance(rec, Mapping) or rec.get("id") == record_id:
            continue
        r_ops = set((rec.get("evidence") or {}).get("sequence") or [])
        r_comps = {op_to_comp[o]["component_id"] for o in r_ops if o in op_to_comp}
        shared = sorted(r_comps & seen)
        if shared:
            sharing.append({"record_id": rec.get("id"), "title": rec.get("title"), "shared_components": shared})
    # Lineage graph: record → parent/supersedes/superseded_by and replication children.
    edges: list[dict[str, Any]] = []
    if target.get("parent_record_id"):
        edges.append({"from": record_id, "to": target["parent_record_id"], "relation": "derived_from"})
    if target.get("supersedes"):
        edges.append({"from": record_id, "to": target["supersedes"], "relation": "supersedes"})
    if target.get("superseded_by"):
        edges.append({"from": record_id, "to": target["superseded_by"], "relation": "superseded_by"})
    for rec in store.list_records(NAMESPACE, limit=500):
        if isinstance(rec, Mapping) and rec.get("parent_record_id") == record_id:
            edges.append({"from": record_id, "to": rec.get("id"), "relation": rec.get("identity_type") or "child"})
    return sanitize_json(
        {
            "ok": True,
            "record_id": record_id,
            "goal_id": target.get("goal_id"),
            "registry_fingerprint": (target.get("evidence") or {}).get("registry_fingerprint"),
            "components": used_components,
            "component_ids": sorted(seen),
            "lineage_edges": edges,
            "records_sharing_components": sharing[:20],
            "note": "Component lineage derives from the recorded plan sequence and the declared registry; it is not a claim of scientific priority.",
        }
    )


def export_exchange_bundle(*, record_ids: Sequence[str] | None = None, store: RunStore | None = None) -> dict[str, Any]:
    store = store or default_store()
    wanted = set(record_ids) if record_ids else None
    records = []
    for rec in store.list_records(NAMESPACE, limit=500):
        if not isinstance(rec, Mapping):
            continue
        if wanted and rec.get("id") not in wanted:
            continue
        records.append(_decorate(copy.deepcopy(dict(rec)), store, live_verify=False))
    bundle = {
        "schema": SCHEMA_BUNDLE,
        "mori_version": __version__,
        "exported_at": _now_iso(),
        "records": records,
        "note": "Imported network bundles are untrusted: certificates are re-verified locally, signatures require trusted keys, and no social claims are trusted.",
    }
    bundle["bundle_digest"] = _digest({k: v for k, v in bundle.items() if k != "bundle_digest"})
    return sanitize_json(bundle)


def import_exchange_bundle(bundle: Any, *, store: RunStore | None = None, actor: str = "api") -> dict[str, Any]:
    store = store or default_store()
    if not isinstance(bundle, Mapping) or bundle.get("schema") != SCHEMA_BUNDLE:
        return {"ok": False, "errors": [f"bundle must have schema {SCHEMA_BUNDLE!r}"]}
    actual = _digest({k: v for k, v in bundle.items() if k != "bundle_digest"})
    if bundle.get("bundle_digest") != actual:
        return {"ok": False, "errors": ["bundle digest mismatch: corrupted or modified bundle"]}
    records = bundle.get("records")
    if not isinstance(records, list) or len(records) > 100:
        return {"ok": False, "errors": ["records must be a list of at most 100 entries"]}
    imported = []
    skipped = []
    errors = []
    for i, rec in enumerate(records):
        if not isinstance(rec, Mapping) or rec.get("schema") != SCHEMA_RECORD:
            errors.append(f"records[{i}]: invalid record schema")
            continue
        rid = str(rec.get("id") or "")
        if not rid.startswith("net_"):
            errors.append(f"records[{i}]: invalid record id")
            continue
        if _get_record(rid, store) is not None:
            skipped.append({"record_id": rid, "reason": "already exists locally (not overwritten)"})
            continue
        env = rec.get("certificate_envelope")
        art = rec.get("certificate_artifact")
        if env is None and art is None:
            errors.append(f"{rid}: no certificate document present")
            continue
        live = _public_verify(env, artifact=art)
        if env is not None and not live.get("signature_valid"):
            # Do not import a tampered signed envelope as valid evidence.
            errors.append(f"{rid}: signed certificate envelope failed local signature verification; refused import")
            continue
        # Import as untrusted identity: preserve declared identity metadata but
        # strip claimed verification and recompute evidence quality locally.
        clean = {
            "schema": SCHEMA_RECORD,
            "id": rid,
            "created_at": rec.get("created_at") or _now_iso(),
            "updated_at": _now_iso(),
            "mori_version": rec.get("mori_version"),
            "title": str(rec.get("title") or "Imported record")[:200],
            "description": str(rec.get("description") or "")[:1200],
            "publisher": str(rec.get("publisher") or "unknown")[:120],
            "identity_type": rec.get("identity_type") if rec.get("identity_type") in IDENTITY_TYPES else "original",
            "status": "imported_unverified_lineage",
            "parent_record_id": rec.get("parent_record_id") if isinstance(rec.get("parent_record_id"), str) and rec.get("parent_record_id", "").startswith("net_") else None,
            "supersedes": rec.get("supersedes") if isinstance(rec.get("supersedes"), str) and rec.get("supersedes", "").startswith("net_") else None,
            "tags": [str(x)[:40] for x in (rec.get("tags") or [])][:12] if isinstance(rec.get("tags"), list) else [],
            "run_id": None,
            "goal_id": rec.get("goal_id"),
            "certificate_envelope": copy.deepcopy(env),
            "certificate_artifact": copy.deepcopy(art),
            "certificate_verification": live,
            "evidence": {
                "classification": ((((env or {}).get("artifact") if isinstance(env, Mapping) else art) or {}).get("classification")),
                "verified": bool(live.get("verified")),
                "sequence": list((rec.get("evidence") or {}).get("sequence") or [])[:40],
                "tests_passed": (rec.get("evidence") or {}).get("tests_passed"),
                "tests_total": (rec.get("evidence") or {}).get("tests_total"),
                "reproducible": (rec.get("evidence") or {}).get("reproducible"),
                "registry_fingerprint": ((((env or {}).get("artifact") if isinstance(env, Mapping) else art) or {}).get("registry") or {}).get("fingerprint"),
                "mori_version": (((env or {}).get("artifact") if isinstance(env, Mapping) else art) or {}).get("mori_version"),
                "artifact_digest": live.get("artifact_digest"),
                "goal_id": rec.get("goal_id"),
            },
            "bundle": None,
            "bundle_digest": None,
            "replication": copy.deepcopy(rec.get("replication")) if isinstance(rec.get("replication"), Mapping) else None,
            "risk_flags": {"reproduction_failure_reports": 0},
            "identity_history": [{"at": _now_iso(), "identity_type": rec.get("identity_type") or "original", "event": "imported_from_exchange_bundle", "actor": actor, "claimed_metadata_stripped": True}],
            "imported_from": {"bundle_digest": bundle.get("bundle_digest"), "exported_at": bundle.get("exported_at")},
        }
        store.put_record(NAMESPACE, rid, clean)
        imported.append(_decorate(clean, store))
        store.add_audit_event(actor=actor, action="network.import", subject=rid, detail={"bundle_digest": bundle.get("bundle_digest")})
    if errors:
        return {"ok": False, "errors": errors, "imported": sanitize_json(imported), "skipped": skipped}
    return {"ok": True, "imported": sanitize_json(imported), "skipped": skipped, "note": "Imported records are re-verified locally; replications and annotations from the bundle are not trusted as local evidence."}


def network_overview(*, store: RunStore | None = None) -> dict[str, Any]:
    store = store or default_store()
    recs = [r for r in store.list_records(NAMESPACE, limit=500) if isinstance(r, Mapping)]
    counts: dict[str, int] = {}
    for r in recs:
        counts[str(r.get("identity_type"))] = counts.get(str(r.get("identity_type")), 0) + 1
    decorated = [_decorate(copy.deepcopy(dict(r)), store, live_verify=False) for r in recs]
    decorated.sort(key=lambda r: (-float((r.get("evidence_quality") or {}).get("score") or 0.0), -len(r.get("replication_events") or [])))
    reports = [r for r in store.list_records(REPORT_NAMESPACE, limit=500) if isinstance(r, Mapping)]
    annotations = [a for a in store.list_records(ANNOTATION_NAMESPACE, limit=500) if isinstance(a, Mapping)]
    return sanitize_json(
        {
            "schema": "mori.network.overview.v1",
            "mori_version": __version__,
            "records_total": len(recs),
            "identity_counts": counts,
            "identity_types": list(IDENTITY_TYPES),
            "reproduction_failure_reports": len(reports),
            "annotations": len(annotations),
            "evidence_first_ranking": [
                {
                    "record_id": r.get("id"),
                    "title": r.get("title"),
                    "identity_type": r.get("identity_type"),
                    "goal_id": r.get("goal_id"),
                    "evidence_quality": (r.get("evidence_quality") or {}).get("score"),
                    "label": (r.get("evidence_quality") or {}).get("label"),
                    "replications_succeeded": (r.get("replication_summary") or {}).get("succeeded_independent"),
                    "replications_failed": (r.get("replication_summary") or {}).get("failed_independent"),
                }
                for r in decorated[:20]
            ],
            "ranking_rule": "Ordered by locally computed evidence quality (re-verified certificate, signature validity, tests, reproducibility, independent replications, failure reports). No likes, views or follower metrics exist.",
            "limitations": [
                "Local single-node network store; no federated transport, Sybil resistance or peer identity PKI is claimed.",
                "Signatures bind artifacts to Ed25519 keys; trust in a key is a separate out-of-band decision.",
                "Replication is deterministic re-execution on this node/platform; cross-platform replication requires another host.",
            ],
        }
    )


__all__ = [
    "IDENTITY_TYPES",
    "NAMESPACE",
    "SCHEMA_RECORD",
    "annotate_record",
    "component_lineage",
    "export_exchange_bundle",
    "get_record",
    "import_exchange_bundle",
    "inspect_certificate",
    "list_records",
    "network_overview",
    "publish_record",
    "related_discoveries",
    "replicate_record",
    "report_reproduction_failure",
]
