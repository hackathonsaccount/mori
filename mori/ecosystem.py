"""Controlled component ecosystem registry (MORI 3.0, Phase 7).

This is a *controlled* registry, not a public code marketplace and not an
arbitrary-Python loader:

* Manifests are declarative metadata validated against a strict schema.
* Implementations must reference a bounded ACIE template component (or carry
  an exported bundle source that is re-evaluated locally).  Arbitrary Python
  source cannot be submitted through the manifest API.
* Evaluation executes source only inside the isolated ACIE worker subprocess
  with restricted builtins, audit hook and rlimits; the API process never
  executes it.
* Trust is assigned by the registry after deterministic checks; authors cannot
  self-declare a trust level.
* Activation is explicit and never automatic.  Revocation is recorded and
  blocks activation/evaluation.
* Import ignores any claimed verification/activation from the bundle and
  requires local re-evaluation.

Honest limitation: the built-in discovery worker does not dynamically load
ecosystem components as plugins.  Activated components are a reviewed local
catalog plus exportable artifacts; executing one always goes through the
isolated generated-component worker, never through an in-process plugin hook.
"""

from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from . import __version__
from .acie import (
    TEMPLATES,
    audit_generated_source,
    get_invention,
    run_generated_batch,
    validate_template_case,
    _compare_values,
)
from .json_safe import sanitize_json
from .storage import RunStore, default_store

SCHEMA = "mori.ecosystem.manifest.v1"
SCHEMA_BUNDLE = "mori.ecosystem.bundle.v1"
SCHEMA_EVALUATION = "mori.ecosystem.evaluation.v1"
NAMESPACE = "ecosystem_components"
EVENT_NAMESPACE = "ecosystem_events"
TRUST_LEVELS = ("unverified", "verified_local", "evaluation_failed", "revoked")
ALLOWED_PERMISSIONS = {"read_supplied_inputs", "pure_computation"}
ALLOWED_STATUSES = ("submitted_unverified", "evaluation_failed", "evaluated_verified", "active", "revoked")
ID_RE = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
SEMVER_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:[-+][0-9A-Za-z.-]+)?$")
FORBIDDEN_MANIFEST_KEYS = {
    "code", "source", "source_code", "python", "py", "script", "command", "cmd", "shell",
    "exec", "eval", "callable", "callable_path", "module", "module_path", "import", "imports",
    "implementation_code", "trust_level", "verified", "activated", "signature", "path", "url",
}


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _record_id(component_id: str, version: str) -> str:
    return f"{component_id}@{version}"


def _event(store: RunStore, action: str, subject: str, detail: Mapping[str, Any], *, actor: str = "api") -> None:
    ev = store.add_audit_event(actor=actor, action=f"ecosystem.{action}", subject=subject, detail=dict(detail))
    store.put_record(
        EVENT_NAMESPACE,
        f"evt_{ev.get('id')}",
        {
            "event": action,
            "actor": actor,
            "action": f"ecosystem.{action}",
            "subject": subject,
            "detail": dict(detail),
            "created_at": ev.get("ts"),
        },
    )


# ---------------------------------------------------------------------------
# Semver & dependencies
# ---------------------------------------------------------------------------


def parse_semver(version: str) -> tuple[int, int, int] | None:
    m = SEMVER_RE.match(str(version))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def compare_semver(a: str, b: str) -> int:
    pa = parse_semver(a)
    pb = parse_semver(b)
    if pa is None or pb is None:
        raise ValueError("invalid semantic version")
    return (pa > pb) - (pa < pb)


def version_satisfies(version: str, constraint: str) -> bool:
    v = parse_semver(version)
    if v is None:
        return False
    c = (constraint or "*").strip()
    if not c or c in ("*", "x", "latest"):
        return True
    parts = [p.strip() for p in re.split(r"[,\s]+", c) if p.strip()]
    for part in parts:
        if part.startswith("^"):
            base = parse_semver(part[1:])
            if base is None or v < base or v[0] != base[0]:
                return False
        elif part.startswith("~"):
            base = parse_semver(part[1:])
            if base is None or v < base or v[:2] != base[:2]:
                return False
        elif part.startswith(">="):
            base = parse_semver(part[2:])
            if base is None or v < base:
                return False
        elif part.startswith(">"):
            base = parse_semver(part[1:])
            if base is None or v <= base:
                return False
        elif part.startswith("<="):
            base = parse_semver(part[2:])
            if base is None or v > base:
                return False
        elif part.startswith("<"):
            base = parse_semver(part[1:])
            if base is None or v >= base:
                return False
        elif part.startswith("="):
            base = parse_semver(part[1:])
            if base is None or v != base:
                return False
        else:
            base = parse_semver(part)
            if base is None or v != base:
                return False
    return True


def _list_records(store: RunStore, limit: int = 500) -> list[dict[str, Any]]:
    return [r for r in store.list_records(NAMESPACE, limit=limit) if isinstance(r, Mapping)]


def _versions_for(component_id: str, store: RunStore, overlay: Mapping[str, list[dict[str, Any]]] | None = None) -> list[dict[str, Any]]:
    out = [r for r in _list_records(store, 500) if r.get("component_id") == component_id]
    if overlay and component_id in overlay:
        out.extend(overlay[component_id])
    return out


def resolve_dependencies(
    component_id: str,
    dependencies: Sequence[Mapping[str, Any]],
    store: RunStore,
    *,
    overlay: Mapping[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Resolve dependency constraints against stored (and optional bundle) manifests."""
    resolved: list[dict[str, Any]] = []
    errors: list[str] = []
    visited: set[str] = set()
    all_docs: dict[str, dict[str, Any]] = {}

    def latest_matching(dep_id: str, constraint: str) -> dict[str, Any] | None:
        candidates = []
        for rec in _versions_for(dep_id, store, overlay):
            manifest = rec.get("manifest") if isinstance(rec.get("manifest"), Mapping) else rec
            version = str((manifest or {}).get("version") or "")
            if not version_satisfies(version, constraint):
                continue
            if rec.get("status") == "revoked" or rec.get("revoked"):
                continue
            candidates.append((parse_semver(version) or (0, 0, 0), rec))
        if not candidates:
            return None
        candidates.sort(key=lambda pair: pair[0], reverse=True)
        return candidates[0][1]

    def walk(current_id: str, deps: Sequence[Mapping[str, Any]], chain: list[str]) -> None:
        for dep in deps:
            dep_id = str(dep.get("component_id") or "")
            constraint = str(dep.get("version_constraint") or "*")
            if dep_id == component_id:
                errors.append(f"dependency cycle: {' -> '.join(chain + [dep_id])}")
                continue
            if dep_id in visited:
                continue
            visited.add(dep_id)
            found = latest_matching(dep_id, constraint)
            if found is None:
                errors.append(f"dependency {dep_id} {constraint!r} is unavailable or all matching versions are revoked")
                continue
            found_manifest = found.get("manifest") if isinstance(found.get("manifest"), Mapping) else found
            resolved_version = str((found_manifest or {}).get("version") or "")
            resolved.append(
                {
                    "component_id": dep_id,
                    "constraint": constraint,
                    "resolved_version": resolved_version,
                    "resolved_record_id": _record_id(dep_id, resolved_version),
                    "status": found.get("status"),
                }
            )
            all_docs[dep_id] = dict(found_manifest or {})
            walk(dep_id, list((found_manifest or {}).get("dependencies") or []), chain + [dep_id, f"{dep_id}@{resolved_version}"])

    walk(component_id, dependencies, [component_id])
    return {
        "ok": not errors,
        "resolved": resolved,
        "errors": errors,
        "checked_at": _now_iso(),
        "note": "Dependency resolution checks manifest availability, semver constraints, revocation and simple cycles. It is metadata resolution; template source remains self-contained.",
    }


# ---------------------------------------------------------------------------
# Manifest validation
# ---------------------------------------------------------------------------


def _find_forbidden(value: Any, path: str = "manifest") -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        for k, v in value.items():
            ks = str(k)
            if ks.lower() in FORBIDDEN_MANIFEST_KEYS:
                found.append(f"{path}.{ks}")
            found.extend(_find_forbidden(v, f"{path}.{ks}"))
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found.extend(_find_forbidden(item, f"{path}[{i}]"))
    return found


def _str_list(value: Any, *, min_items: int = 0, max_items: int = 20, max_len: int = 300) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        return [], ["must be a list of non-empty strings"]
    if len(value) < min_items:
        errors.append(f"must contain at least {min_items} item(s)")
    if len(value) > max_items:
        errors.append(f"at most {max_items} items allowed")
    out = []
    for i, x in enumerate(value):
        if len(x.strip()) > max_len:
            errors.append(f"item {i} exceeds {max_len} characters")
        out.append(x.strip()[:max_len])
    return out, errors


def validate_manifest(
    raw: Any,
    *,
    store: RunStore | None = None,
    overlay: Mapping[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Strictly validate a component manifest. Returns {ok, errors, manifest, invention?}."""
    store = store or default_store()
    errors: list[str] = []
    if not isinstance(raw, Mapping):
        return {"ok": False, "errors": ["manifest must be a JSON object"], "manifest": None}
    forbidden = _find_forbidden(raw)
    if forbidden:
        errors.append(f"forbidden keys (code/trust cannot be self-declared): {', '.join(forbidden[:6])}")
    if raw.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA!r}")
    component_id = str(raw.get("component_id") or "").strip()
    if not ID_RE.match(component_id):
        errors.append("component_id must match ^[a-z][a-z0-9_]{2,63}$")
    version = str(raw.get("version") or "").strip()
    if parse_semver(version) is None:
        errors.append("version must be semantic version MAJOR.MINOR.PATCH (optional -prerelease)")
    name = str(raw.get("name") or "").strip()
    if not (2 <= len(name) <= 120):
        errors.append("name must be 2..120 characters")
    description = str(raw.get("description") or "").strip()
    if len(description) > 1200:
        errors.append("description must be at most 1200 characters")
    author = raw.get("author")
    author_clean: dict[str, Any] = {}
    if not isinstance(author, Mapping):
        errors.append("author must be an object with at least name")
    else:
        aname = str(author.get("name") or "").strip()
        if not (1 <= len(aname) <= 120):
            errors.append("author.name must be 1..120 characters")
        author_clean = {
            "name": aname,
            "organization": str(author.get("organization") or "").strip()[:160] or None,
            "contact": str(author.get("contact") or "").strip()[:200] or None,
        }
    # Implementation must reference a bounded ACIE template invention (or an
    # imported bundle's recorded source matching the same bounded template).
    impl = raw.get("implementation")
    invention = None
    source = None
    if not isinstance(impl, Mapping):
        errors.append("implementation must be an object referencing an ACIE invention")
    else:
        if impl.get("kind") != "acie_invention":
            errors.append("implementation.kind must be 'acie_invention' (arbitrary code manifests are rejected)")
        inv_id = str(impl.get("invention_id") or "").strip()
        if not inv_id:
            errors.append("implementation.invention_id is required")
        else:
            invention = get_invention(inv_id, store=store)
            if invention is None:
                errors.append(f"ACIE invention {inv_id!r} not found in the generated-component catalog")
            elif invention.get("status") not in ("REGISTERED", "VERIFIED"):
                errors.append(f"ACIE invention {inv_id!r} has status {invention.get('status')!r}; only verified/registered inventions may be packaged")
            else:
                source = invention.get("source")
                src_digest = invention.get("source_digest")
                if impl.get("source_digest") and impl.get("source_digest") != src_digest:
                    errors.append("implementation.source_digest does not match the referenced invention")
                template_kind = invention.get("kind")
                if template_kind not in TEMPLATES:
                    errors.append("referenced invention uses an unsupported template")
        if "template_kind" in impl and impl.get("template_kind") not in TEMPLATES:
            errors.append("implementation.template_kind is unknown")
    src_digest = _sha256_text(str(source)) if isinstance(source, str) else None
    # Contract
    contract = raw.get("contract")
    contract_clean: dict[str, Any] = {}
    if not isinstance(contract, Mapping):
        errors.append("contract must be an object")
    else:
        inputs = contract.get("inputs")
        outputs = contract.get("outputs")
        if not isinstance(inputs, list) or not inputs or len(inputs) > 8:
            errors.append("contract.inputs must be a non-empty list (max 8)")
        if not isinstance(outputs, list) or not outputs or len(outputs) > 8:
            errors.append("contract.outputs must be a non-empty list (max 8)")
        # Use the same strict type expression parser as Open Studio.
        try:
            from .studio_open import parse_type_expr

            def clean_ports(ports: Any, label: str) -> list[dict[str, Any]]:
                out = []
                if not isinstance(ports, list):
                    return out
                for i, p in enumerate(ports):
                    if not isinstance(p, Mapping):
                        errors.append(f"contract.{label}[{i}] must be an object")
                        continue
                    nm = str(p.get("name") or "").strip()
                    if not nm:
                        errors.append(f"contract.{label}[{i}].name is required")
                    try:
                        ty = str(parse_type_expr(p.get("type")))
                    except Exception as exc:  # noqa: BLE001
                        errors.append(f"contract.{label}[{i}].type invalid: {exc}")
                        ty = ""
                    out.append({"name": nm, "type": ty, "description": str(p.get("description") or "")[:400]})
                return out

            in_ports = clean_ports(inputs, "inputs")
            out_ports = clean_ports(outputs, "outputs")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"contract ports invalid: {exc}")
            in_ports, out_ports = [], []
        pre, pre_err = _str_list(contract.get("preconditions"), min_items=1, max_items=16)
        post, post_err = _str_list(contract.get("postconditions"), min_items=1, max_items=16)
        errors.extend(f"contract.preconditions {e}" for e in pre_err)
        errors.extend(f"contract.postconditions {e}" for e in post_err)
        constraints, _ = _str_list(contract.get("constraints", []), max_items=20)
        if invention is not None and isinstance(invention.get("component_spec"), Mapping):
            inv_contract = invention["component_spec"]
            inv_in = str((inv_contract.get("inputs") or [{}])[0].get("type") or "")
            inv_out = str((inv_contract.get("outputs") or [{}])[0].get("type") or "")
            if in_ports and in_ports[0]["type"] != inv_in:
                errors.append(f"contract input type {in_ports[0]['type']!r} does not match invention contract {inv_in!r}")
            if out_ports and out_ports[0]["type"] != inv_out:
                errors.append(f"contract output type {out_ports[0]['type']!r} does not match invention contract {inv_out!r}")
        contract_clean = {
            "inputs": in_ports,
            "outputs": out_ports,
            "preconditions": pre,
            "postconditions": post,
            "constraints": constraints,
        }
    # Permissions
    perms = raw.get("permissions")
    if not isinstance(perms, list) or not perms or any(not isinstance(p, str) for p in perms):
        errors.append("permissions must be a non-empty list of strings")
        perms_clean: list[str] = []
    else:
        perms_clean = sorted(set(perms))
        bad = [p for p in perms_clean if p not in ALLOWED_PERMISSIONS]
        if bad:
            errors.append(f"permissions not allowed (only pure supplied-input computations): {bad}")
    # Dependencies
    deps_clean: list[dict[str, str]] = []
    deps = raw.get("dependencies", [])
    if not isinstance(deps, list) or len(deps) > 12:
        errors.append("dependencies must be a list of at most 12 entries")
    else:
        for i, dep in enumerate(deps):
            if not isinstance(dep, Mapping):
                errors.append(f"dependencies[{i}] must be an object")
                continue
            dep_id = str(dep.get("component_id") or "").strip()
            constraint = str(dep.get("version_constraint") or "*").strip()
            if not ID_RE.match(dep_id):
                errors.append(f"dependencies[{i}].component_id invalid")
            if dep_id == component_id:
                errors.append("component cannot depend on itself")
            deps_clean.append({"component_id": dep_id, "version_constraint": constraint[:80]})
    # Author tests: strictly declarative input/expected vectors.
    tests = raw.get("tests")
    tests_clean: list[dict[str, Any]] = []
    if not isinstance(tests, list) or not tests:
        errors.append("tests must be a non-empty declarative list of test vectors")
    elif len(tests) > 20:
        errors.append("at most 20 test vectors allowed")
    else:
        seen_tids: set[str] = set()
        for i, t in enumerate(tests):
            if not isinstance(t, Mapping):
                errors.append(f"tests[{i}] must be an object")
                continue
            tid = str(t.get("id") or f"test-{i+1}").strip()[:80]
            if tid in seen_tids:
                errors.append(f"duplicate test id {tid!r}")
            seen_tids.add(tid)
            if not isinstance(t.get("inputs"), Mapping):
                errors.append(f"tests[{i}].inputs must be an object")
                continue
            exp = t.get("expected")
            exp_err = t.get("expect_error")
            if exp is None and exp_err is None:
                errors.append(f"tests[{i}] must provide expected output or expect_error")
                continue
            if exp is not None and not isinstance(exp, Mapping):
                errors.append(f"tests[{i}].expected must be an object")
                continue
            if exp_err is not None:
                if isinstance(exp_err, str):
                    exp_err = [exp_err]
                if not isinstance(exp_err, list) or any(not isinstance(x, str) for x in exp_err):
                    errors.append(f"tests[{i}].expect_error must be a string or list of strings")
                    exp_err = None
            tests_clean.append(
                {
                    "id": tid,
                    "inputs": copy.deepcopy(dict(t["inputs"])),
                    "expected": copy.deepcopy(dict(exp)) if isinstance(exp, Mapping) else None,
                    "expect_error": list(exp_err) if exp_err else None,
                }
            )
    # Compatibility declarations
    compat_clean: dict[str, Any] = {}
    compat = raw.get("compatibility")
    if compat is not None:
        if not isinstance(compat, Mapping):
            errors.append("compatibility must be an object when supplied")
        else:
            compat_clean = {
                "mori_version": str(compat.get("mori_version") or "").strip()[:40] or None,
                "platforms": [str(x)[:40] for x in (compat.get("platforms") or [])][:8] if isinstance(compat.get("platforms"), list) else [],
                "notes": str(compat.get("notes") or "")[:600] or None,
            }
    # Dependency resolution requires a syntactically valid manifest.
    dependency_resolution = None
    if not errors:
        dependency_resolution = resolve_dependencies(component_id, deps_clean, store, overlay=overlay)
        if not dependency_resolution["ok"]:
            errors.extend(dependency_resolution["errors"])
    if errors:
        return {"ok": False, "errors": errors, "manifest": None, "invention": invention}
    manifest_clean = {
        "schema": SCHEMA,
        "component_id": component_id,
        "version": version,
        "name": name,
        "description": description,
        "author": author_clean,
        "contract": contract_clean,
        "implementation": {
            "kind": "acie_invention",
            "invention_id": str(impl.get("invention_id")),
            "source_digest": src_digest,
            "template_kind": invention.get("kind") if invention else impl.get("template_kind"),
            "params": copy.deepcopy(invention.get("params")) if invention else (copy.deepcopy(impl.get("params")) if isinstance(impl.get("params"), Mapping) else None),
        },
        "permissions": perms_clean,
        "dependencies": deps_clean,
        "tests": tests_clean,
        "compatibility": compat_clean,
    }
    return {
        "ok": True,
        "errors": [],
        "manifest": manifest_clean,
        "invention": invention,
        "source": source,
        "source_digest": src_digest,
        "dependency_resolution": dependency_resolution,
    }


# ---------------------------------------------------------------------------
# Registry operations
# ---------------------------------------------------------------------------


def _get_record(component_id: str, version: str, store: RunStore) -> dict[str, Any] | None:
    return store.get_record(NAMESPACE, _record_id(component_id, version))


def _put_record(record: dict[str, Any], store: RunStore) -> dict[str, Any]:
    rid = _record_id(record["component_id"], str(record["manifest"]["version"]))
    return store.put_record(NAMESPACE, rid, record)


def submit_component(
    raw_manifest: Any,
    *,
    actor: str = "api",
    store: RunStore | None = None,
) -> dict[str, Any]:
    store = store or default_store()
    validation = validate_manifest(raw_manifest, store=store)
    if not validation["ok"]:
        return {"ok": False, "status": "rejected", "errors": validation["errors"]}
    manifest = validation["manifest"]
    rid = _record_id(manifest["component_id"], manifest["version"])
    if store.get_record(NAMESPACE, rid) is not None:
        return {"ok": False, "status": "rejected", "errors": [f"component version {rid!r} already exists; publish a new semantic version"]}
    now = _now_iso()
    record = {
        "schema": "mori.ecosystem.component.v1",
        "record_id": rid,
        "component_id": manifest["component_id"],
        "version": manifest["version"],
        "manifest": manifest,
        "source_digest": validation["source_digest"],
        "source": validation["source"],
        "origin": "acie_registry",
        "status": "submitted_unverified",
        "trust_level": "unverified",
        "activated": False,
        "revoked": False,
        "created_at": now,
        "updated_at": now,
        "created_by": actor,
        "dependency_resolution": validation["dependency_resolution"],
        "verification_history": [],
        "activation_history": [],
        "revocation_history": [],
        "compatibility_history": [],
    }
    _put_record(record, store)
    _event(store, "submit", rid, {"component_id": manifest["component_id"], "version": manifest["version"], "trust": "unverified"}, actor=actor)
    return {"ok": True, "status": "submitted_unverified", "record": sanitize_json(_public_record(record))}


def evaluate_component(
    component_id: str,
    version: str,
    *,
    actor: str = "api",
    store: RunStore | None = None,
    require_registered_invention: bool = False,
) -> dict[str, Any]:
    """Sandbox-evaluate a stored component against independent oracle + tests."""
    store = store or default_store()
    record = _get_record(component_id, version, store)
    if record is None:
        return {"ok": False, "status": "not_found", "errors": [f"component {component_id}@{version} not found"]}
    if record.get("revoked"):
        return {"ok": False, "status": "revoked", "errors": ["component version is revoked"]}
    manifest = record.get("manifest") or {}
    impl = manifest.get("implementation") or {}
    source = record.get("source")
    evaluation_id = f"eval_{component_id}_{version}_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')}"
    reasons: list[str] = []
    checks: dict[str, Any] = {}
    if not isinstance(source, str) or not source:
        reasons.append("component source is unavailable for evaluation")
        evaluation = {"schema": SCHEMA_EVALUATION, "id": evaluation_id, "component_id": component_id, "version": version, "at": _now_iso(), "passed": False, "classification": "REJECTED", "reasons": reasons, "checks": checks}
        return _store_evaluation(record, evaluation, store, actor)
    if _sha256_text(source) != record.get("source_digest") or _sha256_text(source) != impl.get("source_digest"):
        reasons.append("stored source digest does not match the manifest/sealed source digest")
    invention = None
    if impl.get("kind") == "acie_invention":
        invention = get_invention(str(impl.get("invention_id") or ""), store=store)
        if require_registered_invention and (invention is None or invention.get("status") != "REGISTERED"):
            reasons.append("registered ACIE invention no longer available")
        if invention is not None:
            if invention.get("source_digest") != _sha256_text(source):
                reasons.append("source does not match referenced ACIE invention source digest")
    # Determine template kind + params independently from the sealed manifest/invention.
    kind = impl.get("template_kind")
    params = None
    params_source = None
    if invention is not None and invention.get("kind") == kind:
        params = copy.deepcopy(invention.get("params"))
        params_source = "acie_invention_record"
    elif isinstance(record.get("imported_template_params"), Mapping):
        params = copy.deepcopy(record["imported_template_params"])
        params_source = "imported_bundle"
    elif isinstance(impl.get("params"), Mapping):
        params = copy.deepcopy(impl["params"])
        params_source = "sealed_manifest_params"
    if kind in TEMPLATES and isinstance(params, Mapping):
        from .acie import _validate_params

        validated_params, param_errors = _validate_params(str(kind), params)
        if param_errors:
            reasons.extend(f"template params invalid: {e}" for e in param_errors[:5])
            params = None
        elif validated_params is not None:
            params = validated_params
    if kind not in TEMPLATES or not isinstance(params, Mapping):
        reasons.append("bounded template kind/params are unavailable; cannot run independent oracle")
    ast_audit = audit_generated_source(source)
    checks["static_audit"] = ast_audit
    if not ast_audit["ok"]:
        reasons.extend(f"static audit: {r}" for r in ast_audit["reasons"])
    # Manifest tests + template oracle cases.
    manifest_cases: list[dict[str, Any]] = []
    for t in manifest.get("tests") or []:
        manifest_cases.append(
            {
                "id": f"manifest:{t['id']}",
                "suite": "manifest_test",
                "inputs": copy.deepcopy(t.get("inputs")),
                "expected": copy.deepcopy(t.get("expected")),
                "expect_error": list(t.get("expect_error") or []) or None,
            }
        )
    template_cases: list[dict[str, Any]] = []
    if kind in TEMPLATES and isinstance(params, Mapping):
        for c in TEMPLATES[kind]["cases"](params):
            cc = copy.deepcopy(c)
            cc["id"] = f"oracle:{c['id']}"
            cc["suite"] = f"oracle_{c.get('suite', 'test')}"
            template_cases.append(cc)
    all_cases = template_cases + manifest_cases
    checks["case_counts"] = {"independent_oracle_cases": len(template_cases), "author_manifest_cases": len(manifest_cases)}
    if not template_cases:
        reasons.append("no independent oracle test cases could be generated")
    case_results: list[dict[str, Any]] = []
    repro = {"reproducible": False, "cases_compared": 0, "mismatches": ["not run"]}
    worker_meta: dict[str, Any] = {}
    if kind in TEMPLATES and isinstance(params, Mapping) and all_cases and not reasons:
        run1 = run_generated_batch(source, all_cases)
        worker_meta = dict(run1.get("worker") or {})
        raw_by_id = {r.get("case_id"): r for r in run1.get("results") or []}
        for c in all_cases:
            chk = validate_template_case(kind, params, c, raw_by_id.get(c["id"]))
            passed = bool(chk["passed"])
            problems = list(chk.get("problems") or [])
            # Author-declared expected values are also checked against the
            # independent oracle; they can never override oracle semantics.
            if c in manifest_cases and c.get("expected") is not None and not c.get("expect_error"):
                oracle_out = TEMPLATES[kind]["oracle"](params, c["inputs"])
                if _compare_values(kind, oracle_out, c["expected"]):
                    passed = False
                    problems.append("author test expected output disagrees with the independent oracle")
            if c in manifest_cases and c.get("expected") is not None and not c.get("expect_error") and raw_by_id.get(c["id"], {}).get("ok"):
                oracle_out = TEMPLATES[kind]["oracle"](params, c["inputs"])
                if _compare_values(kind, oracle_out, c["expected"]):
                    passed = False
                    problems.append("author manifest expected output disagrees with independent oracle")
            case_results.append(
                {
                    "case_id": c["id"],
                    "suite": c.get("suite"),
                    "passed": passed and bool(chk["passed"]),
                    "problems": problems,
                    "source": "author_manifest" if c in manifest_cases else "independent_oracle",
                }
            )
        # Fresh worker reproducibility on the same cases.
        run2 = run_generated_batch(source, all_cases)
        raw2_by_id = {r.get("case_id"): r for r in run2.get("results") or []}
        mismatches = []
        compared = 0
        for c in all_cases:
            a = raw_by_id.get(c["id"])
            b = raw2_by_id.get(c["id"])
            if a is None or b is None:
                mismatches.append(f"{c['id']}: missing rerun result")
                continue
            compared += 1
            if bool(a.get("ok")) != bool(b.get("ok")) or (a.get("ok") and _canonical(a.get("outputs")) != _canonical(b.get("outputs"))):
                mismatches.append(f"{c['id']}: fresh-worker output differed")
        repro = {
            "reproducible": not mismatches and compared == len(all_cases) and (run1.get("worker") or {}).get("pid") != (run2.get("worker") or {}).get("pid"),
            "cases_compared": compared,
            "mismatches": mismatches,
            "original_worker_pid": (run1.get("worker") or {}).get("pid"),
            "rerun_worker_pid": (run2.get("worker") or {}).get("pid"),
        }
        passed_cases = sum(1 for r in case_results if r["passed"])
        checks["case_results"] = case_results
        checks["worker"] = worker_meta
        checks["reproducibility"] = repro
        checks["oracle_independent"] = True
        if passed_cases != len(case_results):
            failed = [r for r in case_results if not r["passed"]]
            reasons.extend(f"{r['case_id']}: {'; '.join(r['problems'])[:200]}" for r in failed[:5])
            reasons.append(f"case validation {passed_cases}/{len(case_results)} passed")
        if not repro["reproducible"]:
            reasons.append("fresh-worker reproducibility failed")
    # Dependency re-resolution at evaluation time.
    dep_res = resolve_dependencies(component_id, list(manifest.get("dependencies") or []), store)
    checks["dependency_resolution"] = dep_res
    if not dep_res["ok"]:
        reasons.extend(dep_res["errors"])
    passed = not reasons and bool(case_results)
    evaluation = {
        "schema": SCHEMA_EVALUATION,
        "id": evaluation_id,
        "component_id": component_id,
        "version": version,
        "at": _now_iso(),
        "passed": passed,
        "classification": "VERIFIED_LOCAL" if passed else "REJECTED",
        "reasons": reasons,
        "checks": checks,
        "source_digest": record.get("source_digest"),
        "bounded_template": {"kind": kind, "params_source": params_source, "params_digest": _sha256_text(_canonical(params)) if params else None},
        "sandbox": {
            "type": "fresh restricted subprocess (mori.acie_worker)",
            "api_process_executed_source": False,
            "restrictions": "restricted builtins, audit hook blocking open/network/subprocess, rlimits, timeout, minimal env",
            "not_a_container": True,
        },
        "limitations": [
            "Verification is local to the bounded template semantics, declared contract tests and this platform/runtime.",
            "Activation is explicit and does not dynamically load the component into the trusted discovery worker.",
            "Trust is not a cryptographic endorsement; source portability and operator review remain required.",
        ],
    }
    return _store_evaluation(record, evaluation, store, actor)


def _store_evaluation(record: dict[str, Any], evaluation: dict[str, Any], store: RunStore, actor: str) -> dict[str, Any]:
    rid = str(record.get("record_id"))
    updated = copy.deepcopy(record)
    history = list(updated.get("verification_history") or [])
    history.append(
        {
            "evaluation_id": evaluation.get("id"),
            "at": evaluation.get("at"),
            "passed": bool(evaluation.get("passed")),
            "classification": evaluation.get("classification"),
            "reasons": list(evaluation.get("reasons") or [])[:10],
            "actor": actor,
            "source_digest": evaluation.get("source_digest"),
            "worker_pid": ((evaluation.get("checks") or {}).get("worker") or {}).get("pid"),
            "reproducible": bool(((evaluation.get("checks") or {}).get("reproducibility") or {}).get("reproducible")),
        }
    )
    updated["verification_history"] = history[-40:]
    updated["last_evaluation"] = evaluation
    updated["updated_at"] = _now_iso()
    if evaluation.get("passed"):
        updated["status"] = "evaluated_verified"
        updated["trust_level"] = "verified_local"
    else:
        updated["status"] = "evaluation_failed"
        updated["trust_level"] = "evaluation_failed"
        updated["activated"] = False
    _put_record(updated, store)
    _event(
        store,
        "evaluate",
        rid,
        {"passed": bool(evaluation.get("passed")), "classification": evaluation.get("classification"), "reasons": evaluation.get("reasons", [])[:5]},
        actor=actor,
    )
    return {"ok": True, "status": updated["status"], "trust_level": updated["trust_level"], "evaluation": sanitize_json(evaluation), "record": sanitize_json(_public_record(updated))}


def activate_component(
    component_id: str,
    version: str,
    *,
    actor: str = "api",
    acknowledge_local_scope: bool = False,
    store: RunStore | None = None,
) -> dict[str, Any]:
    store = store or default_store()
    record = _get_record(component_id, version, store)
    if record is None:
        return {"ok": False, "status": "not_found", "errors": [f"component {component_id}@{version} not found"]}
    if record.get("revoked"):
        return {"ok": False, "status": "revoked", "errors": ["cannot activate a revoked component version"]}
    if record.get("status") != "evaluated_verified":
        return {"ok": False, "status": record.get("status"), "errors": ["component must pass sandboxed evaluation before explicit activation"]}
    if not acknowledge_local_scope:
        return {
            "ok": False,
            "status": "acknowledgement_required",
            "errors": ["explicit acknowledgment required: activation is local-scope and does not load generated code into the API/discovery worker"],
        }
    updated = copy.deepcopy(record)
    now = _now_iso()
    updated["activated"] = True
    updated["activated_at"] = now
    updated["status"] = "active"
    updated["updated_at"] = now
    updated["activation_history"] = list(updated.get("activation_history") or []) + [
        {"at": now, "actor": actor, "acknowledged_local_scope": True, "note": "Activated in controlled local registry; execution remains isolated via generated-component worker."}
    ]
    _put_record(updated, store)
    _event(store, "activate", str(record["record_id"]), {"acknowledged_local_scope": True}, actor=actor)
    return {"ok": True, "status": "active", "record": sanitize_json(_public_record(updated))}


def revoke_component(
    component_id: str,
    version: str,
    *,
    reason: str,
    actor: str = "api",
    store: RunStore | None = None,
) -> dict[str, Any]:
    store = store or default_store()
    record = _get_record(component_id, version, store)
    if record is None:
        return {"ok": False, "status": "not_found", "errors": [f"component {component_id}@{version} not found"]}
    if not str(reason or "").strip():
        return {"ok": False, "status": "rejected", "errors": ["revocation reason is required"]}
    updated = copy.deepcopy(record)
    now = _now_iso()
    updated["revoked"] = True
    updated["activated"] = False
    updated["status"] = "revoked"
    updated["trust_level"] = "revoked"
    updated["updated_at"] = now
    updated["revocation_history"] = list(updated.get("revocation_history") or []) + [{"at": now, "reason": str(reason)[:300], "actor": actor}]
    _put_record(updated, store)
    _event(store, "revoke", str(record["record_id"]), {"reason": str(reason)[:300]}, actor=actor)
    return {"ok": True, "status": "revoked", "record": sanitize_json(_public_record(updated))}


def _public_record(record: Mapping[str, Any]) -> dict[str, Any]:
    hist = list(record.get("verification_history") or [])
    out = {
        "record_id": record.get("record_id"),
        "component_id": record.get("component_id"),
        "version": record.get("version"),
        "name": (record.get("manifest") or {}).get("name"),
        "description": (record.get("manifest") or {}).get("description"),
        "author": (record.get("manifest") or {}).get("author"),
        "contract": (record.get("manifest") or {}).get("contract"),
        "implementation": (record.get("manifest") or {}).get("implementation"),
        "permissions": (record.get("manifest") or {}).get("permissions"),
        "dependencies": (record.get("manifest") or {}).get("dependencies"),
        "compatibility": (record.get("manifest") or {}).get("compatibility"),
        "status": record.get("status"),
        "trust_level": record.get("trust_level"),
        "activated": bool(record.get("activated")),
        "activated_at": record.get("activated_at"),
        "revoked": bool(record.get("revoked")),
        "source_digest": record.get("source_digest"),
        "origin": record.get("origin"),
        "created_at": record.get("created_at"),
        "updated_at": record.get("updated_at"),
        "created_by": record.get("created_by"),
        "verification_history": hist,
        "last_evaluation": record.get("last_evaluation"),
        "activation_history": list(record.get("activation_history") or []),
        "revocation_history": list(record.get("revocation_history") or []),
        "compatibility_history": list(record.get("compatibility_history") or []),
        "dependency_resolution": record.get("dependency_resolution"),
        "source_available": bool(record.get("source")),
        "note": "Controlled local registry. Generated source is never imported into the API/discovery process; activation does not create an in-process plugin.",
    }
    return out


def get_component(component_id: str, version: str, *, store: RunStore | None = None) -> dict[str, Any] | None:
    store = store or default_store()
    rec = _get_record(component_id, version, store)
    return _public_record(rec) if rec else None


def list_components(*, store: RunStore | None = None, component_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    store = store or default_store()
    items = []
    for rec in _list_records(store, 500):
        if component_id and rec.get("component_id") != component_id:
            continue
        items.append(_public_record(rec))
    items.sort(key=lambda r: (str(r.get("component_id")), str(r.get("version"))), reverse=True)
    return items[: max(1, min(500, limit))]


def export_bundle(component_ids: Sequence[str] | None = None, *, store: RunStore | None = None) -> dict[str, Any]:
    """Export components + evidence + source for portable import (untrusted on arrival)."""
    store = store or default_store()
    records = _list_records(store, 500)
    if component_ids:
        wanted = set(component_ids)
        records = [r for r in records if r.get("component_id") in wanted or r.get("record_id") in wanted]
    components = []
    for rec in records:
        components.append(
            {
                "manifest": copy.deepcopy(rec.get("manifest")),
                "source": rec.get("source"),
                "source_digest": rec.get("source_digest"),
                "imported_template_params": copy.deepcopy(
                    rec.get("imported_template_params")
                    or ((rec.get("manifest") or {}).get("implementation") or {}).get("params")
                ),
                "last_evaluation": copy.deepcopy(rec.get("last_evaluation")),
                "verification_history": copy.deepcopy(rec.get("verification_history") or []),
                "revocation_history": copy.deepcopy(rec.get("revocation_history") or []),
            }
        )
    bundle = {
        "schema": SCHEMA_BUNDLE,
        "exported_at": _now_iso(),
        "mori_version": __version__,
        "components": components,
        "note": "Imported evidence is treated as untrusted; local schema validation, dependency resolution and sandboxed re-evaluation are required before activation.",
    }
    bundle["bundle_digest"] = _sha256_text(_canonical({k: v for k, v in bundle.items() if k != "bundle_digest"}))
    return sanitize_json(bundle)


def import_bundle(
    bundle: Any,
    *,
    actor: str = "api",
    store: RunStore | None = None,
) -> dict[str, Any]:
    store = store or default_store()
    if not isinstance(bundle, Mapping) or bundle.get("schema") != SCHEMA_BUNDLE:
        return {"ok": False, "errors": [f"bundle must have schema {SCHEMA_BUNDLE!r}"]}
    declared_digest = bundle.get("bundle_digest")
    actual_digest = _sha256_text(_canonical({k: v for k, v in bundle.items() if k != "bundle_digest"}))
    if declared_digest != actual_digest:
        return {"ok": False, "errors": ["bundle digest mismatch: file is corrupted or was modified after export"]}
    components = bundle.get("components")
    if not isinstance(components, list) or len(components) > 100:
        return {"ok": False, "errors": ["components must be a list of at most 100 entries"]}
    # First pass: validate structural manifest fields without requiring ACIE
    # invention lookup (portable bundle carries source, re-evaluated locally).
    prepared: list[dict[str, Any]] = []
    errors: list[str] = []
    for idx, entry in enumerate(components):
        if not isinstance(entry, Mapping):
            errors.append(f"components[{idx}] must be an object")
            continue
        manifest = entry.get("manifest")
        source = entry.get("source")
        if not isinstance(manifest, Mapping):
            errors.append(f"components[{idx}].manifest must be an object")
            continue
        # Reject forbidden keys in manifest (source must travel outside manifest).
        forbidden = _find_forbidden(manifest)
        if forbidden:
            errors.append(f"components[{idx}].manifest has forbidden keys: {forbidden[:4]}")
            continue
        if not isinstance(source, str) or not source:
            errors.append(f"components[{idx}].source is required in export bundle")
            continue
        src_digest = _sha256_text(source)
        if entry.get("source_digest") != src_digest or (manifest.get("implementation") or {}).get("source_digest") != src_digest:
            errors.append(f"components[{idx}] source digest does not match manifest/sealed source_digest")
            continue
        prepared.append({"manifest": copy.deepcopy(dict(manifest)), "source": source, "source_digest": src_digest, "imported_template_params": entry.get("imported_template_params")})
    if errors:
        return {"ok": False, "errors": errors}
    # Build overlay versions for dependency resolution among imported manifests.
    overlay: dict[str, list[dict[str, Any]]] = {}
    for item in prepared:
        m = item["manifest"]
        overlay.setdefault(str(m.get("component_id")), []).append({"manifest": m, "status": "submitted_unverified"})
    imported = []
    skipped = []
    # Validate schema + dependencies with an overlay; temporarily validate by
    # direct manifest schema verification without ACIE record lookup.
    from .studio_open import parse_type_expr  # noqa: F401
    for item in prepared:
        m = item["manifest"]
        cid = str(m.get("component_id") or "")
        ver = str(m.get("version") or "")
        rid = _record_id(cid, ver)
        if not ID_RE.match(cid) or parse_semver(ver) is None:
            errors.append(f"{rid}: invalid component_id or version")
            continue
        existing = store.get_record(NAMESPACE, rid)
        if existing is not None:
            skipped.append({"record_id": rid, "reason": "already exists locally (not overwritten)"})
            continue
        deps = m.get("dependencies") or []
        dep_res = resolve_dependencies(cid, deps, store, overlay=overlay)
        if not dep_res["ok"]:
            errors.append(f"{rid}: {'; '.join(dep_res['errors'])}")
            continue
        # Minimal structural validation mirroring submission rules for imported
        # manifests without requiring the original ACIE invention record.
        if m.get("schema") != SCHEMA:
            errors.append(f"{rid}: wrong manifest schema")
            continue
        impl = m.get("implementation") or {}
        if impl.get("kind") != "acie_invention":
            errors.append(f"{rid}: implementation.kind must be acie_invention")
            continue
        template_kind = impl.get("template_kind")
        params = item.get("imported_template_params") if isinstance(item.get("imported_template_params"), Mapping) else impl.get("params")
        if template_kind not in TEMPLATES or not isinstance(params, Mapping):
            errors.append(f"{rid}: imported template_kind/params are unavailable; cannot locally evaluate bounded component")
            continue
        from .acie import _validate_params

        validated_params, param_errors = _validate_params(str(template_kind), params)
        if param_errors or validated_params is None:
            errors.append(f"{rid}: template params invalid: {'; '.join(param_errors[:3])}")
            continue
        params = validated_params
        impl = dict(impl)
        impl["params"] = copy.deepcopy(params)
        m = dict(m)
        m["implementation"] = impl
        # Validate required manifest fields and permissions/tests from bundle.
        perms = m.get("permissions") or []
        if not isinstance(perms, list) or not perms or any(p not in ALLOWED_PERMISSIONS for p in perms):
            errors.append(f"{rid}: permissions missing or unsafe")
            continue
        tests = m.get("tests") or []
        if not isinstance(tests, list) or not tests or len(tests) > 20:
            errors.append(f"{rid}: tests missing or exceed 20 entries")
            continue
        contract = m.get("contract") or {}
        if not isinstance(contract, Mapping) or not isinstance(contract.get("inputs"), list) or not isinstance(contract.get("outputs"), list):
            errors.append(f"{rid}: contract inputs/outputs missing")
            continue
        try:
            for port in list(contract.get("inputs") or []) + list(contract.get("outputs") or []):
                parse_type_expr(port.get("type"))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{rid}: invalid contract type: {exc}")
            continue
        for key in ("preconditions", "postconditions"):
            vals = contract.get(key)
            if not isinstance(vals, list) or not vals or any(not isinstance(x, str) or not x.strip() for x in vals):
                errors.append(f"{rid}: contract.{key} required non-empty string list")
        now = _now_iso()
        record = {
            "schema": "mori.ecosystem.component.v1",
            "record_id": rid,
            "component_id": cid,
            "version": ver,
            "manifest": m,
            "source_digest": item["source_digest"],
            "source": item["source"],
            "imported_template_params": copy.deepcopy(dict(params)),
            "origin": "imported_bundle",
            "status": "submitted_unverified",
            "trust_level": "unverified",
            "activated": False,
            "revoked": False,
            "created_at": now,
            "updated_at": now,
            "created_by": actor,
            "dependency_resolution": dep_res,
            "verification_history": [],
            "activation_history": [],
            "revocation_history": [],
            "compatibility_history": [],
            "imported_from": {"exported_at": bundle.get("exported_at"), "bundle_digest": declared_digest, "claimed_evaluation_ignored": True},
        }
        # Store after all checks for this item pass; manifest key ordering matches schema.
        _put_record(record, store)
        _event(store, "import", rid, {"origin": "bundle", "claimed_evidence_ignored": True}, actor=actor)
        imported.append(_public_record(record))
    if errors:
        return {"ok": False, "errors": errors, "imported": sanitize_json(imported), "skipped": skipped}
    return {
        "ok": True,
        "imported": sanitize_json(imported),
        "skipped": skipped,
        "note": "Imported components are unverified. Claimed evaluation/activation evidence from the bundle was ignored; run sandboxed evaluation and explicit activation locally.",
    }


def ecosystem_overview(store: RunStore | None = None) -> dict[str, Any]:
    store = store or default_store()
    recs = _list_records(store, 500)
    counts: dict[str, int] = {}
    for r in recs:
        counts[str(r.get("status"))] = counts.get(str(r.get("status")), 0) + 1
    from .acie import SANDBOX_DESCRIPTION

    return {
        "schema": "mori.ecosystem.overview.v1",
        "version": __version__,
        "components": len(recs),
        "status_counts": counts,
        "trust_levels": list(TRUST_LEVELS),
        "allowed_permissions": sorted(ALLOWED_PERMISSIONS),
        "trust_model": {
            "unverified": "Manifest accepted; no execution evidence yet.",
            "verified_local": "Passed local sandboxed evaluation against the independent template oracle, declared contract tests, static audit and fresh-worker reproducibility.",
            "evaluation_failed": "Evaluation ran and failed; reasons retained; cannot activate.",
            "revoked": "Explicitly revoked; cannot evaluate or activate; ignored as dependency.",
        },
        "workflow": [
            "1. Generate/verify a bounded component with ACIE (/api/acie/invent) or import a portable bundle.",
            "2. Submit a declarative manifest (no inline code) with author, contract, permissions, dependencies and test vectors.",
            "3. Evaluate in isolated subprocess against independent oracle + author tests + reproducibility.",
            "4. Explicitly activate with local-scope acknowledgment; or revoke with reason.",
            "5. Export/import bundles; imported evidence is ignored and must be re-evaluated locally.",
        ],
        "sandbox": SANDBOX_DESCRIPTION,
        "limitations": [
            "Controlled local registry, not a public marketplace or multi-tenant trust service.",
            "Only bounded ACIE template implementations are supported; arbitrary Python manifests are rejected.",
            "Activation does not dynamically load generated code into the API or discovery worker; execution always uses the isolated generated-component worker.",
            "Dependency resolution is manifest-level semver/interface checking; template source is self-contained and not dynamically linked.",
        ],
    }


__all__ = [
    "ALLOWED_PERMISSIONS",
    "NAMESPACE",
    "SCHEMA",
    "TRUST_LEVELS",
    "activate_component",
    "compare_semver",
    "ecosystem_overview",
    "evaluate_component",
    "export_bundle",
    "get_component",
    "import_bundle",
    "list_components",
    "parse_semver",
    "resolve_dependencies",
    "revoke_component",
    "submit_component",
    "validate_manifest",
    "version_satisfies",
]
