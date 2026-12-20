"""Independent certificate artifacts and untrusted verification.

The verifier in this module deliberately does **not** import the planner or the
proof-lab certificate builder. It receives a serialisable artifact and checks:

* artifact/evidence digests (tampering),
* MORI version, certificate schema, registry fingerprint, goal identity and
  optional expiry (version/identity mismatches),
* plan structure and operator registration against the trusted registry,
* completeness and internal consistency of raw evidence (case records,
  singleton/surface/ablation/reproducibility/validator-audit/sandbox data),
* recomputation of every declared certificate check from that evidence.

Optional ``revalidate=True`` additionally executes the plan in a fresh worker
through the executor and re-judges every case with the goal's independent
validator, comparing output hashes with the artifact evidence.

Classifications returned by :func:`verify_certificate`:

``VERIFIED``
    Full latent certificate, all evidence present and consistent.
``VERIFIED_WITH_LIMITATIONS``
    Valid composed capability certificate or a certificate with declared
    scope limitations; verified within the declared library only.
``INSUFFICIENT_EVIDENCE``
    Evidence or required checks are missing, or the plan passes suites but
    necessity/emergence checks are incomplete.
``REJECTED``
    Digest tampering, invalid plan, failed tests, contradictory evidence or
    a certificate with no capability claim.
``EXPIRED_OR_VERSION_MISMATCH``
    Schema/MORI version mismatch, expired artifact, or registry/goal identity
    mismatch.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import inspect
import json
import re
from typing import Any, Mapping

from . import __version__
from .core import Registry
from .goals import GOALS, resolve_goal
from .json_safe import sanitize_json

CERTIFICATE_SCHEMA = "mori.certificate.v2"
VERIFICATION_SCHEMA = "mori.certificate_verification.v1"

VERIFIED = "VERIFIED"
VERIFIED_WITH_LIMITATIONS = "VERIFIED_WITH_LIMITATIONS"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
REJECTED = "REJECTED"
EXPIRED_OR_VERSION_MISMATCH = "EXPIRED_OR_VERSION_MISMATCH"

VERIFICATION_CLASSIFICATIONS = (
    VERIFIED,
    VERIFIED_WITH_LIMITATIONS,
    INSUFFICIENT_EVIDENCE,
    REJECTED,
    EXPIRED_OR_VERSION_MISMATCH,
)

KNOWN_CHECKS = (
    "passes_all_suites",
    "no_single_component_solves_it",
    "no_advertised_only_composition_survives",
    "every_component_is_essential",
    "reproducible_in_fresh_worker",
    "validator_catches_corruptions",
    "sandboxed_execution",
)

_NODE_ID_RE = re.compile(r"^n\d+$")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    return value.isoformat(timespec="milliseconds")


def _parse_iso(value: str) -> dt.datetime | None:
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed
    except (ValueError, TypeError, AttributeError):
        return None


def _safe_source_digest(obj: Any) -> str:
    if obj is None:
        return "none"
    try:
        src = inspect.getsource(obj)
    except (OSError, TypeError):
        src = f"{getattr(obj, '__module__', '')}:{getattr(obj, '__qualname__', repr(obj))}"
    return hashlib.sha256(src.encode("utf-8")).hexdigest()[:16]


def registry_fingerprint(registry: Registry) -> str:
    """Deterministic fingerprint of declared components, contracts and callables."""
    entries = []
    for comp in registry.all():
        entries.append(
            {
                "id": comp.id,
                "name": comp.name,
                "family": comp.family,
                "stage": comp.stage,
                "summary": comp.summary,
                "tags": list(comp.tags),
                "inputs": [[p.name, str(p.type), list(p.requires), list(p.provides)] for p in comp.inputs],
                "outputs": [[p.name, str(p.type), list(p.requires), list(p.provides)] for p in comp.outputs],
                "effects": list(comp.effects),
                "callable": getattr(comp.callable, "__qualname__", repr(comp.callable)),
                "source": _safe_source_digest(comp.callable),
                "latent_roles": [
                    {
                        "id": r.id,
                        "inputs": [[p.name, str(p.type), list(p.requires), list(p.provides)] for p in r.inputs],
                        "outputs": [[p.name, str(p.type), list(p.requires), list(p.provides)] for p in r.outputs],
                        "callable": getattr(r.callable, "__qualname__", repr(r.callable)),
                        "source": _safe_source_digest(r.callable),
                    }
                    for r in comp.latent_roles
                ],
            }
        )
    return sha256_json({"components": entries})


def goal_identity(goal: Any) -> dict[str, Any]:
    cases = goal.cases()
    return {
        "goal_id": goal.id,
        "title": goal.title,
        "family": goal.family,
        "inputs": [[p.key, str(p.type), list(p.qualities)] for p in goal.inputs],
        "outputs": [[p.key, str(p.type), list(p.qualities)] for p in goal.outputs],
        "cases": [[c.id, c.suite] for c in cases],
        "case_count": len(cases),
    }


def goal_identity_digest(goal: Any) -> str:
    return sha256_json(goal_identity(goal))


def _normalise_case_record(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "case_id": raw.get("case_id"),
        "suite": raw.get("suite"),
        "passed": bool(raw.get("passed")),
        "execution_ok": bool(raw.get("execution_ok", raw.get("ok", False))),
        "checks": [
            {"name": str(c.get("name")), "passed": bool(c.get("passed")), "detail": str(c.get("detail", ""))[:300]}
            for c in (raw.get("checks") or [])
            if isinstance(c, Mapping)
        ],
        "counterexamples": [str(x)[:400] for x in (raw.get("counterexamples") or [])[:5]],
        "execution_ms": raw.get("execution_ms", raw.get("wall_ms")),
        "output_hashes": copy.deepcopy(raw.get("output_hashes")),
    }


def _find_primary_candidate(run: Mapping[str, Any]) -> dict[str, Any] | None:
    target = run.get("verified_candidate")
    for c in run.get("candidates") or []:
        if c.get("verified") and (not target or c.get("digest") == target):
            return c
    return None


def build_certificate_artifact(
    run: Mapping[str, Any],
    goal: Any | None = None,
    registry: Registry | None = None,
    *,
    expires_at: str | None = None,
) -> dict[str, Any]:
    """Build a standalone, hash-sealed certificate artifact from a run payload."""
    if registry is None:
        from .core import REGISTRY

        registry = REGISTRY
    cert = run.get("certificate") or {}
    if goal is None:
        goal_id = run.get("goal_id")
        if not goal_id:
            raise ValueError("Run has no known goal_id")
        goal = resolve_goal(str(goal_id))

    primary = _find_primary_candidate(run)
    claim_type = "verified_capability" if primary is not None else "no_viable_capability"
    plan = copy.deepcopy(primary.get("plan")) if primary and primary.get("plan") else None
    raw_cases = []
    if primary is not None:
        for c in primary.get("cases") or []:
            raw_cases.append(_normalise_case_record(c))
    raw_cases.sort(key=lambda c: str(c.get("case_id")))

    singleton = run.get("singleton") or {}
    surface = run.get("surface_closure") or {}
    ablation = run.get("ablation") or {}
    repro = run.get("reproducibility") or {}
    audit = run.get("validator_audit") or {}
    sandbox = (primary or {}).get("sandbox") or run.get("sandbox") or {}
    search = run.get("search") or {}

    evidence = {
        "cases": raw_cases,
        "suites": copy.deepcopy(cert.get("suite_counts") or {}),
        "counts": copy.deepcopy(cert.get("counts") or {}),
        "execution": {
            "sandbox_ok": bool(sandbox.get("sandbox_ok", False)),
            "worker": {
                "pid": sandbox.get("pid"),
                "peak_rss_bytes": sandbox.get("peak_rss_bytes"),
                "limits": copy.deepcopy(sandbox.get("limits")),
                "guards": copy.deepcopy(sandbox.get("guards")),
            },
            "candidate_wall_ms": (primary or {}).get("wall_ms"),
        },
        "singleton": {
            "checked": bool(singleton.get("checked", bool(singleton))),
            "operators_indexed": singleton.get("operators_indexed"),
            "candidates_found": int(singleton.get("candidates_found", 0) or 0),
            "verified": int(singleton.get("verified", 0) or 0),
            "verified_sequences": copy.deepcopy(singleton.get("verified_sequences") or []),
            "pass": bool(singleton.get("pass", False)),
        },
        "surface_closure": {
            "checked": bool(surface.get("checked", bool(surface))),
            "include_latent": bool(surface.get("include_latent", False)),
            "candidates_found": int(surface.get("candidates_found", 0) or 0),
            "verified": int(surface.get("verified", 0) or 0),
            "verified_sequences": copy.deepcopy(surface.get("verified_sequences") or []),
            "pass": bool(surface.get("pass", False)),
        },
        "ablation": {
            "primary_plan_digest": ablation.get("primary_plan_digest"),
            "components_tested": int(ablation.get("components_tested", 0) or 0),
            "all_essential": bool(ablation.get("all_essential", False)),
            "essential_components": list(ablation.get("essential_components") or []),
            "redundant_components": list(ablation.get("redundant_components") or []),
            "tests": [
                {
                    "component_id": t.get("component_id"),
                    "essential": bool(t.get("essential")),
                    "candidates_found": int(t.get("candidates_found", 0) or 0),
                    "verified_found": int(t.get("verified_found", 0) or 0),
                    "verified_sequences": copy.deepcopy(t.get("verified_sequences") or []),
                }
                for t in (ablation.get("tests") or [])
                if isinstance(t, Mapping)
            ],
        },
        "reproducibility": {
            "reproducible": bool(repro.get("reproducible", False)),
            "fresh_worker": bool(repro.get("fresh_worker", False)),
            "original_worker_pid": repro.get("original_worker_pid"),
            "rerun_worker_pid": repro.get("rerun_worker_pid"),
            "cases_compared": int(repro.get("cases_compared", 0) or 0),
            "mismatches": copy.deepcopy(repro.get("mismatches") or []),
            "rerun_passed": repro.get("rerun_passed"),
            "rerun_total": repro.get("rerun_total"),
            "wall_ms": repro.get("wall_ms"),
        },
        "validator_audit": {
            "cases_tested": int(audit.get("cases_tested", 0) or 0),
            "mutants_tested": int(audit.get("mutants_tested", 0) or 0),
            "mutants_rejected": int(audit.get("mutants_rejected", 0) or 0),
            "detection_rate": audit.get("detection_rate"),
            "clean_controls": int(audit.get("clean_controls", 0) or 0),
            "clean_controls_passed": int(audit.get("clean_controls_passed", 0) or 0),
            "all_correct": bool(audit.get("all_correct", False)),
            "disagreements": copy.deepcopy(audit.get("disagreements") or []),
            "records_count": len(audit.get("records") or []),
        },
        "search": copy.deepcopy(search),
    }

    limitations: list[str] = []
    if cert.get("classification") == "composed":
        limitations.append("Composed capability: verified within the declared library; no latent-emergence claim is made.")
    elif cert.get("classification") == "verified_uncertified":
        limitations.append("Plan validation passed but the full necessity/emergence certificate was not achieved.")
    elif claim_type != "verified_capability":
        limitations.append("No capability was verified; the artifact records a no_viable_capability result.")

    created = _parse_iso(str(run.get("completed_at") or run.get("created_at") or "")) or _now()
    if expires_at is None:
        expires_at = _iso(created + dt.timedelta(days=365))

    artifact: dict[str, Any] = {
        "schema": CERTIFICATE_SCHEMA,
        "claim_type": claim_type,
        "created_at": _iso(created),
        "expires_at": expires_at,
        "mori_version": __version__,
        "registry": {
            "fingerprint": registry_fingerprint(registry),
            "components": len(registry),
            "operators": len(registry.operators(include_latent=True)),
        },
        "goal": {
            "id": goal.id,
            "identity_digest": goal_identity_digest(goal),
            "case_count": len(goal.cases()),
        },
        "classification": cert.get("classification"),
        "claim": cert.get("claim"),
        "all_passed": bool(cert.get("all_passed", False)),
        "verified_plan": copy.deepcopy(cert.get("verified_plan")),
        "plan": plan,
        "checks": copy.deepcopy(cert.get("checks") or []),
        "evidence": evidence,
        "limitations": limitations,
        "scope": {
            "library_scoped": True,
            "mathematical_proof": False,
            "external_replication": False,
            "scope_note": cert.get("scope_note"),
        },
        "run_id": run.get("id"),
    }
    artifact["evidence_digest"] = sha256_json(evidence)
    artifact["artifact_digest"] = sha256_json({k: v for k, v in artifact.items() if k != "artifact_digest"})
    return sanitize_json(artifact)


# ---------------------------------------------------------------------------
# Independent verification
# ---------------------------------------------------------------------------


def _result(
    classification: str,
    reasons: list[str],
    *,
    artifact: Mapping[str, Any] | None = None,
    checks: list[dict[str, Any]] | None = None,
    revalidated: bool = False,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "schema": VERIFICATION_SCHEMA,
        "classification": classification,
        "verified": classification in (VERIFIED, VERIFIED_WITH_LIMITATIONS),
        "reasons": reasons,
        "checks": checks or [],
        "revalidated": bool(revalidated),
        "artifact_digest": (artifact or {}).get("artifact_digest"),
        "artifact_schema": (artifact or {}).get("schema"),
        "goal_id": ((artifact or {}).get("goal") or {}).get("id") if isinstance((artifact or {}).get("goal"), Mapping) else None,
        "verified_at": _iso(_now()),
        "verifier": "mori.certificates.verify_certificate/v1",
        "does_not_trust_planner": True,
    }
    if extra:
        out.update(extra)
    return sanitize_json(out)


def _validate_plan_structure(plan: Any, goal: Any, registry: Registry) -> list[str]:
    errors: list[str] = []
    if not isinstance(plan, Mapping):
        return ["Plan snapshot is missing or not an object."]
    nodes = plan.get("nodes")
    outputs = plan.get("outputs")
    if not isinstance(nodes, list) or not isinstance(outputs, Mapping):
        return ["Plan snapshot must contain a nodes list and outputs object."]
    if len(nodes) > 64:
        errors.append("Plan exceeds the 64-node execution limit.")
    goal_input_keys = {p.key for p in goal.inputs}
    goal_output_keys = {p.key for p in goal.outputs}
    if set(outputs.keys()) != goal_output_keys:
        errors.append(f"Plan outputs {sorted(outputs)} do not match goal outputs {sorted(goal_output_keys)}.")
    seen_ids: set[str] = set()
    produced: set[str] = set(f"input:{k}" for k in goal_input_keys)
    for idx, node in enumerate(nodes):
        if not isinstance(node, Mapping):
            errors.append(f"Node {idx} is not an object.")
            continue
        nid = node.get("id")
        if not isinstance(nid, str) or not _NODE_ID_RE.match(nid):
            errors.append(f"Node {idx} has invalid id {nid!r}.")
            continue
        if nid in seen_ids:
            errors.append(f"Duplicate node id {nid}.")
        seen_ids.add(nid)
        op_key = node.get("op_key")
        try:
            op = registry.operator(str(op_key))
        except KeyError:
            errors.append(f"Node {nid} references unregistered operator {op_key!r}.")
            continue
        if node.get("component_id") != op.component_id or node.get("mode") != op.mode:
            errors.append(f"Node {nid} component/mode does not match registered operator {op.key}.")
        inputs = node.get("inputs")
        if not isinstance(inputs, Mapping):
            errors.append(f"Node {nid} has no inputs mapping.")
            continue
        op_input_names = {p.name for p in op.inputs}
        if set(inputs.keys()) != op_input_names:
            errors.append(f"Node {nid} inputs {sorted(inputs)} do not match operator ports {sorted(op_input_names)}.")
        for port, ref in inputs.items():
            if ref not in produced:
                errors.append(f"Node {nid} input {port!r} references unavailable artifact {ref!r}.")
        for outp in op.outputs:
            produced.add(f"{nid}:{outp.name}")
    for key, ref in outputs.items():
        if ref not in produced:
            errors.append(f"Plan output {key!r} references unavailable artifact {ref!r}.")
    return errors


def _recompute_from_evidence(artifact: Mapping[str, Any], goal: Any, registry: Registry) -> tuple[list[dict[str, Any]], list[str], list[str], dict[str, Any]]:
    """Return (recomputed checks, missing evidence reasons, rejection reasons, derived)."""
    checks: list[dict[str, Any]] = []
    missing: list[str] = []
    rejected: list[str] = []
    evidence = artifact.get("evidence")
    if not isinstance(evidence, Mapping):
        return checks, ["Evidence object is missing."], rejected, {}

    # ---- plan structural checks ----
    plan = artifact.get("plan")
    verified_plan = artifact.get("verified_plan") or {}
    if artifact.get("claim_type") != "verified_capability" or not isinstance(plan, Mapping):
        rejected.append("Artifact does not contain a verified capability claim and plan.")
        return checks, missing, rejected, {}
    plan_errors = _validate_plan_structure(plan, goal, registry)
    if plan_errors:
        rejected.extend(plan_errors)
    actual_plan_digest = sha256_json(plan)
    if actual_plan_digest != verified_plan.get("digest"):
        rejected.append("Plan digest does not match the verified_plan digest in the artifact.")
    sequence = [str(n.get("op_key")) for n in plan.get("nodes", []) if isinstance(n, Mapping)]
    latent_ops = [s for s in sequence if "#" in s]
    if verified_plan.get("sequence") != sequence:
        rejected.append("Verified plan sequence does not match the plan snapshot.")
    if int(verified_plan.get("node_count", -1)) != len(plan.get("nodes", [])):
        rejected.append("Verified plan node_count does not match the plan snapshot.")
    if (verified_plan.get("latent_ops") or []) != latent_ops:
        rejected.append("Verified plan latent_ops list does not match the plan snapshot.")
    distinct_components = {
        str(n.get("component_id")) for n in plan.get("nodes", []) if isinstance(n, Mapping)
    }

    # ---- cases ----
    cases = evidence.get("cases")
    expected_cases = {c.id: c.suite for c in goal.cases()}
    if not isinstance(cases, list) or not cases:
        missing.append("Case evidence records are missing.")
        cases = []
    seen_case_ids: set[str] = set()
    suite_counts: dict[str, dict[str, int]] = {}
    for expected_suite in expected_cases.values():
        suite_counts.setdefault(expected_suite, {"passed": 0, "total": 0})
    case_failures: list[str] = []
    for c in cases:
        if not isinstance(c, Mapping):
            missing.append("Malformed case evidence record.")
            continue
        cid = c.get("case_id")
        if cid in seen_case_ids:
            rejected.append(f"Duplicate case evidence for {cid}.")
        seen_case_ids.add(str(cid))
        expected_suite = expected_cases.get(str(cid))
        if expected_suite is None:
            rejected.append(f"Case evidence contains unknown case id {cid!r}.")
            continue
        if c.get("suite") != expected_suite:
            rejected.append(f"Case {cid} suite {c.get('suite')!r} does not match goal suite {expected_suite!r}.")
        suite_counts.setdefault(expected_suite, {"passed": 0, "total": 0})
        suite_counts[expected_suite]["total"] += 1
        if c.get("passed") and c.get("execution_ok"):
            suite_counts[expected_suite]["passed"] += 1
        else:
            case_failures.append(str(cid))
        if c.get("execution_ok") and not isinstance(c.get("output_hashes"), Mapping):
            missing.append(f"Case {cid} executed OK but has no output_hashes evidence.")
    missing_case_ids = sorted(set(expected_cases) - seen_case_ids)
    if missing_case_ids:
        missing.append(f"Evidence is missing case record(s): {', '.join(missing_case_ids[:5])}{'…' if len(missing_case_ids) > 5 else ''}")
    all_cases_ok = len(case_failures) == 0 and not missing_case_ids and len(seen_case_ids) == len(expected_cases)

    checks.append(
        {
            "name": "passes_all_suites",
            "passed": bool(all_cases_ok),
            "detail": f"{sum(v['passed'] for v in suite_counts.values())}/{sum(v['total'] for v in suite_counts.values())} case evidence records executed and passed",
        }
    )

    # ---- sandbox ----
    execution = evidence.get("execution") or {}
    sandbox_ok = bool(execution.get("sandbox_ok")) and all(
        isinstance(c, Mapping) and bool(c.get("execution_ok")) for c in cases
    ) if cases else False
    if "sandbox_ok" not in execution:
        missing.append("Sandbox execution evidence is missing.")
    checks.append(
        {
            "name": "sandboxed_execution",
            "passed": bool(sandbox_ok),
            "detail": "every case executed in the isolated worker with sandbox metadata" if sandbox_ok else "sandbox execution evidence failed or incomplete",
        }
    )

    # ---- singleton ----
    singleton = evidence.get("singleton")
    if not isinstance(singleton, Mapping) or not singleton:
        missing.append("Singleton-check evidence is missing.")
        singleton_ok = False
    else:
        cand = int(singleton.get("candidates_found", 0) or 0)
        ver = int(singleton.get("verified", 0) or 0)
        singleton_ok = ver == 0 and cand >= 0 and singleton.get("pass") is True
        if ver > cand or (singleton.get("verified_sequences") and ver == 0):
            rejected.append("Singleton evidence is internally inconsistent.")
        if ver > 0 and singleton.get("pass") is True:
            rejected.append("Singleton evidence claims no verified singleton while recording verified singletons.")
    checks.append(
        {
            "name": "no_single_component_solves_it",
            "passed": bool(singleton_ok),
            "detail": "no verified single-operator plan recorded" if singleton_ok else "singleton evidence absent or reports a verified single-operator solution",
        }
    )

    # ---- surface closure ----
    surface = evidence.get("surface_closure")
    if not isinstance(surface, Mapping) or not surface or "verified" not in surface:
        missing.append("Advertised-only surface-closure evidence is missing.")
        surface_ok = False
        surface_verified = None
    else:
        surface_verified = int(surface.get("verified", 0) or 0)
        surface_ok = surface_verified == 0 and surface.get("pass") is True
        if surface_verified > 0 and surface.get("pass") is True:
            rejected.append("Surface-closure evidence claims pass while recording a verified advertised-only plan.")
    checks.append(
        {
            "name": "no_advertised_only_composition_survives",
            "passed": bool(surface_ok),
            "detail": "no verified advertised-only composition recorded" if surface_ok else "advertised-only evidence absent or a composition survived",
        }
    )

    # ---- ablation ----
    ablation = evidence.get("ablation")
    if not isinstance(ablation, Mapping) or not ablation:
        missing.append("Leave-one-out ablation evidence is missing.")
        ablation_ok = False
    else:
        tests = ablation.get("tests") or []
        essential = list(ablation.get("essential_components") or [])
        redundant = list(ablation.get("redundant_components") or [])
        tested = int(ablation.get("components_tested", 0) or 0)
        ablation_ok = (
            bool(ablation.get("all_essential"))
            and tested > 0
            and tested == len(distinct_components)
            and not redundant
            and set(essential) == distinct_components
            and len(tests) == tested
            and all(isinstance(t, Mapping) and t.get("essential") is True and int(t.get("verified_found", 0) or 0) == 0 for t in tests)
        )
        if ablation.get("all_essential") and not ablation_ok:
            rejected.append("Ablation evidence claims all components essential but test detail is incomplete or inconsistent.")
        if ablation.get("primary_plan_digest") not in (None, verified_plan.get("digest")):
            rejected.append("Ablation evidence refers to a different primary plan digest.")
    checks.append(
        {
            "name": "every_component_is_essential",
            "passed": bool(ablation_ok),
            "detail": f"all {len(distinct_components)} plan component(s) essential in leave-one-out evidence" if ablation_ok else "ablation evidence missing or not all components essential",
        }
    )

    # ---- reproducibility ----
    repro = evidence.get("reproducibility")
    if not isinstance(repro, Mapping) or not repro:
        missing.append("Fresh-worker reproducibility evidence is missing.")
        repro_ok = False
    else:
        mismatches = repro.get("mismatches") or []
        pids = (repro.get("original_worker_pid"), repro.get("rerun_worker_pid"))
        repro_ok = (
            bool(repro.get("reproducible"))
            and bool(repro.get("fresh_worker"))
            and int(repro.get("cases_compared", 0) or 0) == len(expected_cases)
            and len(mismatches) == 0
            and pids[0] is not None
            and pids[1] is not None
            and pids[0] != pids[1]
        )
        if repro.get("reproducible") and not repro_ok:
            rejected.append("Reproducibility evidence claims reproducibility but has mismatches, missing worker PIDs, or wrong case count.")
    checks.append(
        {
            "name": "reproducible_in_fresh_worker",
            "passed": bool(repro_ok),
            "detail": "fresh-worker replay identical across all cases" if repro_ok else "fresh-worker reproducibility evidence missing or failed",
        }
    )

    # ---- validator audit ----
    audit = evidence.get("validator_audit")
    if not isinstance(audit, Mapping) or not audit:
        missing.append("Validator mutation-audit evidence is missing.")
        audit_ok = False
    else:
        mt = int(audit.get("mutants_tested", 0) or 0)
        mr = int(audit.get("mutants_rejected", 0) or 0)
        cc = int(audit.get("clean_controls", 0) or 0)
        cp = int(audit.get("clean_controls_passed", 0) or 0)
        disagreements = audit.get("disagreements") or []
        audit_ok = (
            bool(audit.get("all_correct"))
            and mt > 0
            and mr == mt
            and cc > 0
            and cp == cc
            and len(disagreements) == 0
            and int(audit.get("cases_tested", 0) or 0) > 0
        )
        if audit.get("all_correct") and not audit_ok:
            rejected.append("Validator-audit evidence claims correctness but mutant/control counts disagree.")
    checks.append(
        {
            "name": "validator_catches_corruptions",
            "passed": bool(audit_ok),
            "detail": "all mutated outputs rejected and all clean controls accepted" if audit_ok else "validator-audit evidence missing or inconsistent",
        }
    )

    derived = {
        "all_cases_ok": all_cases_ok,
        "suite_counts": suite_counts,
        "case_failures": case_failures,
        "latent_ops": latent_ops,
        "surface_verified": surface_verified,
        "distinct_components": sorted(distinct_components),
    }
    return checks, missing, rejected, derived


def _revalidate_plan(artifact: Mapping[str, Any], goal: Any) -> tuple[bool, list[str]]:
    """Optionally re-execute the plan in a fresh worker and independently validate."""
    from .executor import run_jobs

    plan = artifact.get("plan")
    if not isinstance(plan, Mapping):
        return False, ["No plan to revalidate."]
    cases = goal.cases()
    job = {
        "job_id": "verify-" + str(artifact.get("artifact_digest", ""))[:16],
        "plan": plan,
        "cases": [{"case_id": c.id, "inputs": c.inputs} for c in cases],
    }
    run = run_jobs([job], timeout_s=90.0, cpu_seconds=30)
    if not run.ok or not run.results:
        return False, [f"Fresh-worker revalidation did not complete: {run.error or 'unknown worker error'}"]
    raw_cases = run.results[0].get("cases") or []
    by_id = {r.get("case_id"): r for r in raw_cases if isinstance(r, Mapping)}
    stored = {c.get("case_id"): c for c in (artifact.get("evidence") or {}).get("cases") or [] if isinstance(c, Mapping)}
    problems: list[str] = []
    for case in cases:
        raw = by_id.get(case.id)
        if not raw or not raw.get("ok"):
            problems.append(f"Revalidation failed execution on {case.id}: {(raw or {}).get('error') or 'missing result'}")
            continue
        try:
            check = goal.validate_case(case, raw.get("outputs"))
        except Exception as exc:  # noqa: BLE001
            problems.append(f"Revalidation validator raised on {case.id}: {type(exc).__name__}: {exc}")
            continue
        if not check.passed:
            problems.append(f"Revalidation failed validation on {case.id}: {check.counterexamples[:1]}")
        prior = stored.get(case.id) or {}
        if prior.get("output_hashes") is not None and raw.get("output_hashes") != prior.get("output_hashes"):
            problems.append(f"Revalidation output hashes differ from artifact evidence on {case.id}")
    return len(problems) == 0, problems


def verify_certificate(
    artifact: Mapping[str, Any] | None,
    *,
    registry: Registry | None = None,
    goal: Any | None = None,
    goals: Mapping[str, Any] | None = None,
    now: dt.datetime | None = None,
    current_version: str | None = None,
    revalidate: bool = False,
    expected_goal_id: str | None = None,
) -> dict[str, Any]:
    """Verify an untrusted certificate artifact without trusting planner claims."""
    if registry is None:
        from .core import REGISTRY

        registry = REGISTRY
    now = now or _now()
    current_version = current_version or __version__
    if not isinstance(artifact, Mapping):
        return _result(REJECTED, ["Certificate artifact is missing or not an object."])

    # 1. Version/schema first (identity mismatch classification).
    if artifact.get("schema") != CERTIFICATE_SCHEMA:
        return _result(
            EXPIRED_OR_VERSION_MISMATCH,
            [f"Certificate schema {artifact.get('schema')!r} does not match supported schema {CERTIFICATE_SCHEMA!r}."],
            artifact=artifact,
        )
    if artifact.get("mori_version") != current_version:
        return _result(
            EXPIRED_OR_VERSION_MISMATCH,
            [f"Certificate MORI version {artifact.get('mori_version')!r} does not match running version {current_version!r}."],
            artifact=artifact,
        )
    expires = artifact.get("expires_at")
    if expires:
        exp = _parse_iso(str(expires))
        if exp is None or exp <= now:
            return _result(EXPIRED_OR_VERSION_MISMATCH, [f"Certificate expired at {expires!r}."], artifact=artifact)

    # 2. Digest tamper check.
    declared_digest = artifact.get("artifact_digest")
    recomputed_digest = sha256_json({k: v for k, v in artifact.items() if k != "artifact_digest"})
    if not isinstance(declared_digest, str) or declared_digest != recomputed_digest:
        return _result(REJECTED, ["Artifact digest mismatch: certificate content was tampered with or incompletely sealed."], artifact=artifact)
    evidence = artifact.get("evidence")
    if not isinstance(evidence, Mapping):
        return _result(REJECTED, ["Evidence section is missing or not an object."], artifact=artifact)
    if artifact.get("evidence_digest") != sha256_json(evidence):
        return _result(REJECTED, ["Evidence digest mismatch: evidence section does not match its seal."], artifact=artifact)

    # 3. Registry fingerprint.
    declared_fp = (artifact.get("registry") or {}).get("fingerprint")
    actual_fp = registry_fingerprint(registry)
    if declared_fp != actual_fp:
        return _result(
            EXPIRED_OR_VERSION_MISMATCH,
            ["Registry fingerprint mismatch: the certificate was issued against a different component library."],
            artifact=artifact,
            extra={"declared_registry_fingerprint": declared_fp, "actual_registry_fingerprint": actual_fp},
        )

    # 4. Goal identity.
    artifact_goal = artifact.get("goal") or {}
    goal_id = artifact_goal.get("id")
    if expected_goal_id is not None and goal_id != expected_goal_id:
        return _result(
            EXPIRED_OR_VERSION_MISMATCH,
            [f"Goal identity mismatch: expected {expected_goal_id!r}, artifact is for {goal_id!r}."],
            artifact=artifact,
        )
    if goal is None:
        if goals is not None:
            if goal_id not in goals:
                return _result(REJECTED, [f"Artifact references unknown goal {goal_id!r}."], artifact=artifact)
            goal = goals[goal_id]
        elif goal_id in GOALS:
            goal = GOALS[goal_id]
        else:
            try:
                goal = resolve_goal(goal_id)
            except KeyError:
                return _result(REJECTED, [f"Artifact references unknown goal {goal_id!r}."], artifact=artifact)
    if goal.id != goal_id:
        return _result(
            EXPIRED_OR_VERSION_MISMATCH,
            [f"Goal identity mismatch: artifact says {goal_id!r}, supplied goal is {goal.id!r}."],
            artifact=artifact,
        )
    actual_goal_identity = goal_identity_digest(goal)
    if artifact_goal.get("identity_digest") != actual_goal_identity:
        return _result(
            EXPIRED_OR_VERSION_MISMATCH,
            ["Goal identity digest mismatch: the goal contract or deterministic case set changed since issuance."],
            artifact=artifact,
        )

    # 5. Claim type.
    claim_type = artifact.get("claim_type")
    if claim_type != "verified_capability":
        return _result(
            REJECTED,
            [f"Artifact records claim_type={claim_type!r}; no verified capability claim is present."],
            artifact=artifact,
        )

    # 6. Recompute checks from raw evidence.
    recomputed_checks, missing, rejected, derived = _recompute_from_evidence(artifact, goal, registry)
    declared_checks = artifact.get("checks")
    if not isinstance(declared_checks, list):
        missing.append("Declared checks list is missing.")
        declared_checks = []
    declared_by_name = {str(c.get("name")): bool(c.get("passed")) for c in declared_checks if isinstance(c, Mapping)}
    recomputed_by_name = {c["name"]: bool(c["passed"]) for c in recomputed_checks}
    for name in KNOWN_CHECKS:
        if name not in recomputed_by_name:
            continue
        if name in declared_by_name and declared_by_name[name] != recomputed_by_name[name]:
            rejected.append(f"Declared check {name!r} ({declared_by_name[name]}) contradicts recomputed evidence ({recomputed_by_name[name]}).")
    declared_class = artifact.get("classification")
    required_checks = list(KNOWN_CHECKS)
    if declared_class == "composed":
        required_checks = [c for c in KNOWN_CHECKS if c != "no_advertised_only_composition_survives"]
    for name in required_checks:
        if name not in recomputed_by_name:
            missing.append(f"Missing check evidence for required check {name!r}.")
        elif name not in declared_by_name:
            missing.append(f"Certificate does not declare required check {name!r}.")
    if not rejected and not missing:
        # Classification consistency
        if declared_class == "latent":
            if not derived.get("latent_ops"):
                rejected.append("Certificate claims latent classification but the plan uses no latent operator.")
            if derived.get("surface_verified") is None:
                missing.append("Surface-closure evidence is required for latent classification.")
            elif int(derived.get("surface_verified") or 0) > 0:
                rejected.append("Certificate claims latent classification while advertised-only evidence records a verified plan.")
        elif declared_class == "composed":
            if not derived.get("all_cases_ok"):
                rejected.append("Composed certificate does not have all case evidence passing.")
        elif declared_class == "verified_uncertified":
            if not derived.get("all_cases_ok"):
                rejected.append("Uncertified plan evidence also fails case validation.")
        else:
            rejected.append(f"Unsupported capability classification {declared_class!r}.")

    if not declared_by_name and not missing:
        missing.append("No declared checks are present in the certificate.")

    if declared_checks:
        claimed_all = all(bool(c.get("passed")) for c in declared_checks) and len(declared_checks) > 0
        if bool(artifact.get("all_passed")) != claimed_all:
            rejected.append("Artifact all_passed flag disagrees with its declared check outcomes.")
        if artifact.get("all_passed") and not all(recomputed_by_name.get(n, False) for n in required_checks):
            rejected.append("Artifact claims all_passed but recomputed required checks do not all pass.")

    if rejected:
        return _result(REJECTED, rejected, artifact=artifact, checks=recomputed_checks, extra={"derived": derived})
    if missing:
        base_reason = "Evidence is incomplete: " + " ".join(missing)
        if artifact.get("classification") == "verified_uncertified" and derived.get("all_cases_ok"):
            return _result(INSUFFICIENT_EVIDENCE, [base_reason, "Plan validation passed, but the necessity/emergence certificate is incomplete."], artifact=artifact, checks=recomputed_checks, extra={"derived": derived})
        return _result(INSUFFICIENT_EVIDENCE, [base_reason], artifact=artifact, checks=recomputed_checks, extra={"derived": derived})

    if artifact.get("classification") == "verified_uncertified":
        return _result(
            INSUFFICIENT_EVIDENCE,
            ["Plan validation passes, but the full necessity/emergence certificate was not achieved."],
            artifact=artifact,
            checks=recomputed_checks,
            extra={"derived": derived},
        )

    required_ok = all(recomputed_by_name.get(n, False) for n in required_checks)
    if not required_ok:
        return _result(
            INSUFFICIENT_EVIDENCE,
            ["One or more required certificate checks did not pass in recomputed evidence."],
            artifact=artifact,
            checks=recomputed_checks,
            extra={"derived": derived},
        )

    revalidation_problems: list[str] = []
    if revalidate:
        ok, problems = _revalidate_plan(artifact, goal)
        if not ok:
            tamper_or_failure = any("differ" in p or "failed validation" in p or "failed execution" in p for p in problems)
            return _result(
                REJECTED if tamper_or_failure else INSUFFICIENT_EVIDENCE,
                ["Fresh-worker revalidation disagreed with the artifact evidence.", *problems[:5]],
                artifact=artifact,
                checks=recomputed_checks,
                revalidated=True,
                extra={"derived": derived},
            )

    limitations = list(artifact.get("limitations") or [])
    if artifact.get("classification") == "composed":
        limitations.append("Composed capability: advertised-only composition verified within the declared library; no latent-emergence claim.")
    if limitations:
        return _result(
            VERIFIED_WITH_LIMITATIONS,
            [
                "Certificate evidence is complete, internally consistent and matches the current version, registry and goal identity.",
                *limitations[:6],
            ],
            artifact=artifact,
            checks=recomputed_checks,
            revalidated=bool(revalidate),
            extra={"derived": derived, "limitations": limitations},
        )
    return _result(
        VERIFIED,
        [
            "All latent-capability evidence is present, recomputed checks pass, and version/registry/goal identity match.",
            "Scope is the declared component library and deterministic suites; this is not a mathematical proof or external replication.",
        ],
        artifact=artifact,
        checks=recomputed_checks,
        revalidated=bool(revalidate),
        extra={"derived": derived, "limitations": []},
    )


__all__ = [
    "CERTIFICATE_SCHEMA",
    "EXPIRED_OR_VERSION_MISMATCH",
    "INSUFFICIENT_EVIDENCE",
    "KNOWN_CHECKS",
    "REJECTED",
    "VERIFICATION_CLASSIFICATIONS",
    "VERIFIED",
    "VERIFIED_WITH_LIMITATIONS",
    "build_certificate_artifact",
    "goal_identity_digest",
    "registry_fingerprint",
    "verify_certificate",
]
