"""Open Discovery Studio: validated declarative component registration.

The Open Studio boundary is deliberately narrow and honest:

* A registration payload is *declarative JSON metadata only* — typed ports,
  contracts, effects, permissions, costs and optional symbolic
  ``trusted_callable`` reference. Arbitrary source code, module paths,
  commands and callable objects are rejected.
* Validation never accepts a spec that collides with the declared library or
  requests sandbox-incompatible permissions (network sockets, filesystem
  writes, shell/subprocess execution).
* A validated submission is persisted as ``unregistered_not_executable``.
  It can ONLY become executable through an in-process trusted path that
  supplies a real Python callable from an explicit trusted callable table.
  The API process never imports, eval's, or executes submitted source.
* Even after a trusted callable is attached to an in-process ``Registry``,
  the isolated execution worker imports only ``mori.components``. Sandbox
  execution therefore additionally requires that trusted callable to be
  installed in the worker environment; this boundary is reported explicitly.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import re
import threading
from typing import Any, Callable, Mapping

from .core import ComponentSpec, Port, REGISTRY, Registry, Type
from .storage import RunStore

SCHEMA = "mori.open_studio.v1"
SCHEMA_RECORD = "mori.open_studio.registration.v1"
ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,63}$")
NAME_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{2,120}$")
TYPE_TOKEN = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*|[<>,])")
ALLOWED_STAGES = ("ingest", "shape", "infer", "verify", "report")
FORBIDDEN_KEYS = {
    "code",
    "source",
    "source_code",
    "python",
    "py",
    "script",
    "command",
    "cmd",
    "shell",
    "exec",
    "eval",
    "callable",
    "callable_path",
    "module",
    "module_path",
    "import",
    "imports",
    "implementation",
    "function",
    "fn",
    "path",
    "url",
    "endpoint",
}
ALLOWED_TOP_KEYS = {
    "id",
    "name",
    "family",
    "stage",
    "summary",
    "inputs",
    "outputs",
    "effects",
    "contribution",
    "preconditions",
    "postconditions",
    "constraints",
    "side_effects",
    "permissions",
    "failure_modes",
    "verification",
    "determinism",
    "pure",
    "params",
    "tags",
    "cost_units",
    "latency_ms",
    "reliability",
    "trusted_callable",
    "notes",
}
UNSAFE_PERMISSION_PATTERN = re.compile(
    r"\b(network|socket|http|https|fetch|download|upload|write|filesystem|shell|subprocess|exec|execute|spawn|install|delete|remove|eval)\b",
    re.IGNORECASE,
)
DEFAULT_PERMISSIONS = ("read supplied inputs only",)
MAX_INPUTS = 16
MAX_OUTPUTS = 16
MAX_TEXT = 4000
MAX_LIST = 64


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


class OpenStudioError(ValueError):
    """Raised when an Open Studio operation is invalid."""


# ---------------------------------------------------------------------------
# Type expression parser
# ---------------------------------------------------------------------------


def parse_type_expr(text: Any) -> Type:
    """Parse a ground type expression such as ``Table<LoadRow>`` into ``Type``."""
    if not isinstance(text, str):
        raise ValueError("type must be a string")
    raw = text.strip()
    if not raw or len(raw) > 160:
        raise ValueError("type must be a non-empty string of at most 160 characters")
    tokens: list[str] = []
    pos = 0
    while pos < len(raw):
        match = TYPE_TOKEN.match(raw, pos)
        if not match:
            raise ValueError(f"invalid type expression near {raw[pos:pos + 24]!r}")
        tokens.append(match.group(1))
        pos = match.end()
    if not tokens:
        raise ValueError("empty type expression")
    index = 0

    def parse_one() -> Type:
        nonlocal index
        if index >= len(tokens) or not re.match(r"^[A-Za-z_]", tokens[index]):
            raise ValueError("expected type constructor name")
        name = tokens[index]
        index += 1
        args: list[Type] = []
        if index < len(tokens) and tokens[index] == "<":
            index += 1
            while True:
                args.append(parse_one())
                if index >= len(tokens):
                    raise ValueError("unterminated generic type: missing '>'")
                if tokens[index] == ",":
                    index += 1
                    continue
                if tokens[index] == ">":
                    index += 1
                    break
                raise ValueError(f"expected ',' or '>' in type expression, got {tokens[index]!r}")
            if not args:
                raise ValueError("generic type requires at least one type argument")
        return Type(name, tuple(args))

    result = parse_one()
    if index != len(tokens):
        raise ValueError(f"unexpected token {tokens[index]!r} in type expression")
    if result.variables():  # pragma: no cover - parser never produces vars
        raise ValueError("type variables are not allowed in component declarations")
    return result


def _find_forbidden_keys(value: Any, path: str = "root") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, sub in value.items():
            key_str = str(key)
            if key_str.lower() in FORBIDDEN_KEYS:
                found.append(f"{path}.{key_str}")
            found.extend(_find_forbidden_keys(sub, f"{path}.{key_str}"))
    elif isinstance(value, list):
        for i, sub in enumerate(value):
            found.extend(_find_forbidden_keys(sub, f"{path}[{i}]"))
    return found


def _string_list(
    payload: dict[str, Any],
    field: str,
    errors: list[str],
    *,
    required: bool = False,
    default: tuple[str, ...] = (),
    max_items: int = MAX_LIST,
    max_len: int = 240,
) -> list[str]:
    if field not in payload:
        if required:
            errors.append(f"{field}: required list of strings")
        return list(default)
    value = payload[field]
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        errors.append(f"{field}: must be a list of non-empty strings")
        return list(default)
    if len(value) > max_items:
        errors.append(f"{field}: at most {max_items} items allowed")
    cleaned: list[str] = []
    for i, item in enumerate(value):
        s = item.strip()
        if len(s) > max_len:
            errors.append(f"{field}[{i}]: must be at most {max_len} characters")
        cleaned.append(s)
    return cleaned


def _validate_ports(
    payload: dict[str, Any],
    field: str,
    errors: list[str],
    *,
    max_ports: int,
) -> list[dict[str, Any]]:
    value = payload.get(field)
    if not isinstance(value, list) or not value:
        errors.append(f"{field}: required non-empty list of typed ports")
        return []
    if len(value) > max_ports:
        errors.append(f"{field}: at most {max_ports} ports allowed")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for i, item in enumerate(value):
        where = f"{field}[{i}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: must be an object")
            continue
        allowed = {"name", "type", "description", "role", "requires", "provides"}
        extra = sorted(k for k in item if k not in allowed)
        if extra:
            errors.append(f"{where}: unknown port field(s) {extra}")
        name = item.get("name")
        if not isinstance(name, str) or not ID_PATTERN.match(name):
            errors.append(f"{where}.name: must match lowercase snake_case {ID_PATTERN.pattern}")
            continue
        if name in seen:
            errors.append(f"{where}.name: duplicate port name {name!r}")
            continue
        seen.add(name)
        type_text = item.get("type")
        type_obj: Type | None = None
        try:
            type_obj = parse_type_expr(type_text)
        except ValueError as exc:
            errors.append(f"{where}.type: {exc}")
        description = item.get("description", "")
        if not isinstance(description, str) or len(description) > MAX_TEXT:
            errors.append(f"{where}.description: must be a string of at most {MAX_TEXT} characters")
            description = ""
        role = item.get("role", "")
        if not isinstance(role, str) or len(role) > 240:
            errors.append(f"{where}.role: must be a string of at most 240 characters")
            role = ""
        req = _string_list(item, "requires", errors, default=(), max_items=24, max_len=120)
        prov = _string_list(item, "provides", errors, default=(), max_items=24, max_len=120)
        out.append(
            {
                "name": name,
                "type": str(type_obj) if type_obj is not None else str(type_text),
                "description": description.strip(),
                "role": role.strip(),
                "requires": req,
                "provides": prov,
            }
        )
    return out


def validate_component_definition(
    payload: Any,
    *,
    registry: Registry = REGISTRY,
    existing_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Validate a declarative component definition. Pure metadata check, no execution."""
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(payload, dict):
        return {"ok": False, "errors": ["definition must be a JSON object"], "warnings": [], "normalized": None}

    forbidden_paths = _find_forbidden_keys(payload)
    if forbidden_paths:
        errors.append(
            "forbidden field(s) "
            + ", ".join(sorted(set(forbidden_paths))[:8])
            + ": Open Studio accepts declarative metadata only; source code, module paths, commands and callable objects are not allowed in JSON"
        )
    unknown_top = sorted(k for k in payload if k not in ALLOWED_TOP_KEYS and k.lower() not in FORBIDDEN_KEYS)
    if unknown_top:
        errors.append(f"unknown top-level field(s): {unknown_top}")

    cid = payload.get("id")
    if not isinstance(cid, str) or not ID_PATTERN.match(cid):
        errors.append(f"id: required lowercase snake_case matching {ID_PATTERN.pattern}")
        cid = ""
    else:
        known = {c.id for c in registry.all()}
        if existing_ids:
            known |= set(existing_ids)
        if cid in known:
            errors.append(f"id: {cid!r} already exists in the declared library or registrations")

    name = payload.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        errors.append("name: required non-empty string of at most 120 characters")
    family = payload.get("family")
    if not isinstance(family, str) or not family.strip() or len(family) > 60:
        errors.append("family: required non-empty string of at most 60 characters")
    stage = payload.get("stage")
    if stage not in ALLOWED_STAGES:
        errors.append(f"stage: must be one of {list(ALLOWED_STAGES)}")
    summary = payload.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > MAX_TEXT:
        errors.append(f"summary: required non-empty string of at most {MAX_TEXT} characters")
    contribution = payload.get("contribution")
    if not isinstance(contribution, str) or not contribution.strip() or len(contribution) > MAX_TEXT:
        errors.append(f"contribution: required non-empty string of at most {MAX_TEXT} characters")

    inputs = _validate_ports(payload, "inputs", errors, max_ports=MAX_INPUTS)
    outputs = _validate_ports(payload, "outputs", errors, max_ports=MAX_OUTPUTS)

    effects = _string_list(payload, "effects", errors, required=True, max_items=24, max_len=160)
    if "effects" in payload and isinstance(payload.get("effects"), list) and not payload["effects"]:
        errors.append("effects: at least one explicit effect is required")

    pre = _string_list(payload, "preconditions", errors, default=())
    post = _string_list(payload, "postconditions", errors, default=())
    constraints = _string_list(payload, "constraints", errors, default=())
    side_effects = _string_list(
        payload,
        "side_effects",
        errors,
        default=("none — pure computation on supplied values",),
    )
    permissions = _string_list(payload, "permissions", errors, default=DEFAULT_PERMISSIONS)
    if "permissions" in payload and isinstance(payload.get("permissions"), list) and not payload["permissions"]:
        errors.append("permissions: at least one explicit permission declaration is required")
    for perm in permissions:
        if UNSAFE_PERMISSION_PATTERN.search(perm):
            errors.append(
                f"permissions: {perm!r} requests network, filesystem, shell or process privileges; "
                "the isolated worker forbids these and such components cannot be declared executable"
            )
        if perm != "read supplied inputs only" and "supplied inputs" not in perm and "computation" not in perm:
            warnings.append(
                f"permission {perm!r} is recorded but not covered by the default read-only worker policy; "
                "no live execution is implied"
            )
    failure_modes = _string_list(payload, "failure_modes", errors, default=())
    verification = _string_list(payload, "verification", errors, default=())

    pure = payload.get("pure", True)
    if not isinstance(pure, bool):
        errors.append("pure: must be a boolean")
    determinism = payload.get("determinism", "deterministic")
    if not isinstance(determinism, str) or not determinism.strip() or len(determinism) > 80:
        errors.append("determinism: must be a non-empty string of at most 80 characters")

    cost_units = payload.get("cost_units", 1.0)
    if isinstance(cost_units, bool) or not isinstance(cost_units, (int, float)) or not (0 <= float(cost_units) <= 1e6):
        errors.append("cost_units: must be a number between 0 and 1e6")
    latency_ms = payload.get("latency_ms", 1.0)
    if isinstance(latency_ms, bool) or not isinstance(latency_ms, (int, float)) or not (0 <= float(latency_ms) <= 1e6):
        errors.append("latency_ms: must be a number between 0 and 1e6")
    reliability = payload.get("reliability", 0.99)
    if isinstance(reliability, bool) or not isinstance(reliability, (int, float)) or not (0 <= float(reliability) <= 1):
        errors.append("reliability: must be a number between 0 and 1")

    params = payload.get("params", {})
    if not isinstance(params, dict) or len(params) > 64:
        errors.append("params: must be a JSON object with at most 64 keys")
        params = {}
    else:
        try:
            encoded = json.dumps(params, allow_nan=False)
            if len(encoded) > 16000:
                errors.append("params: serialized size must be at most 16000 bytes")
        except (TypeError, ValueError) as exc:
            errors.append(f"params: must be finite JSON values ({exc})")

    trusted_callable = payload.get("trusted_callable")
    if trusted_callable is not None:
        if not isinstance(trusted_callable, str) or not NAME_PATTERN.match(trusted_callable):
            errors.append(f"trusted_callable: must be a symbolic reference matching {NAME_PATTERN.pattern}")
            trusted_callable = None

    tags = _string_list(payload, "tags", errors, default=(), max_items=24, max_len=60)
    notes = payload.get("notes", "")
    if not isinstance(notes, str) or len(notes) > MAX_TEXT:
        errors.append(f"notes: must be a string of at most {MAX_TEXT} characters")
        notes = ""

    normalized = {
        "id": cid,
        "name": name.strip() if isinstance(name, str) else "",
        "family": family.strip() if isinstance(family, str) else "",
        "stage": stage,
        "summary": summary.strip() if isinstance(summary, str) else "",
        "inputs": inputs,
        "outputs": outputs,
        "effects": effects,
        "contribution": contribution.strip() if isinstance(contribution, str) else "",
        "preconditions": pre,
        "postconditions": post,
        "constraints": constraints,
        "side_effects": side_effects,
        "permissions": permissions,
        "failure_modes": failure_modes,
        "verification": verification,
        "determinism": determinism.strip() if isinstance(determinism, str) else "deterministic",
        "pure": pure if isinstance(pure, bool) else True,
        "params": copy.deepcopy(params),
        "tags": tags,
        "cost_units": float(cost_units) if isinstance(cost_units, (int, float)) and not isinstance(cost_units, bool) else 1.0,
        "latency_ms": float(latency_ms) if isinstance(latency_ms, (int, float)) and not isinstance(latency_ms, bool) else 1.0,
        "reliability": float(reliability) if isinstance(reliability, (int, float)) and not isinstance(reliability, bool) else 0.99,
        "trusted_callable": trusted_callable,
        "notes": notes.strip(),
    }
    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "normalized": normalized if not errors else None,
    }


def definition_to_component_spec(
    definition: Mapping[str, Any],
    *,
    callable: Callable[..., Any] | None = None,
) -> ComponentSpec:
    """Materialise a validated definition into a ``ComponentSpec``.

    The callable is supplied explicitly by trusted Python code; it is never
    read from the JSON payload.
    """
    if callable is not None and not _is_callable(callable):
        raise OpenStudioError("callable must be callable")

    def ports(items: Any) -> tuple[Port, ...]:
        return tuple(
            Port(
                name=str(p["name"]),
                type=parse_type_expr(str(p["type"])),
                description=str(p.get("description", "")),
                role=str(p.get("role", "")),
                requires=tuple(p.get("requires", ())),
                provides=tuple(p.get("provides", ())),
            )
            for p in items
        )

    return ComponentSpec(
        id=str(definition["id"]),
        name=str(definition["name"]),
        family=str(definition["family"]),
        stage=str(definition["stage"]),
        summary=str(definition["summary"]),
        inputs=ports(definition["inputs"]),
        outputs=ports(definition["outputs"]),
        effects=tuple(definition["effects"]),
        contribution=str(definition["contribution"]),
        preconditions=tuple(definition.get("preconditions", ())),
        postconditions=tuple(definition.get("postconditions", ())),
        constraints=tuple(definition.get("constraints", ())),
        side_effects=tuple(definition.get("side_effects", ())),
        cost_units=float(definition.get("cost_units", 1.0)),
        latency_ms=float(definition.get("latency_ms", 1.0)),
        reliability=float(definition.get("reliability", 0.99)),
        permissions=tuple(definition.get("permissions", DEFAULT_PERMISSIONS)),
        failure_modes=tuple(definition.get("failure_modes", ())),
        verification=tuple(definition.get("verification", ())),
        determinism=str(definition.get("determinism", "deterministic")),
        pure=bool(definition.get("pure", True)),
        params=copy.deepcopy(dict(definition.get("params", {}))),
        latent_roles=(),
        callable=callable,
        tags=tuple(definition.get("tags", ())),
    )


def _is_callable(fn: Any) -> bool:
    return callable(fn)


# ---------------------------------------------------------------------------
# Trusted callable allowlist (in-process, explicit, never JSON-controlled)
# ---------------------------------------------------------------------------

_TRUSTED_LOCK = threading.Lock()
_TRUSTED_CALLABLES: dict[str, Callable[..., Any]] = {}


def register_trusted_callable(ref: str, fn: Callable[..., Any]) -> None:
    """Register a trusted in-process callable under a symbolic reference name."""
    if not isinstance(ref, str) or not NAME_PATTERN.match(ref):
        raise OpenStudioError(f"trusted callable ref must match {NAME_PATTERN.pattern}")
    if not callable(fn):
        raise OpenStudioError("trusted callable must be callable")
    with _TRUSTED_LOCK:
        _TRUSTED_CALLABLES[ref] = fn


def unregister_trusted_callable(ref: str) -> bool:
    with _TRUSTED_LOCK:
        return _TRUSTED_CALLABLES.pop(ref, None) is not None


def clear_trusted_callables() -> None:
    with _TRUSTED_LOCK:
        _TRUSTED_CALLABLES.clear()


def trusted_callable_names() -> list[str]:
    with _TRUSTED_LOCK:
        return sorted(_TRUSTED_CALLABLES)


def resolve_trusted_callable(
    ref: str | None,
    extra: Mapping[str, Callable[..., Any]] | None = None,
) -> Callable[..., Any] | None:
    if not ref:
        return None
    if extra and ref in extra and callable(extra[ref]):
        return extra[ref]
    with _TRUSTED_LOCK:
        fn = _TRUSTED_CALLABLES.get(ref)
    return fn if callable(fn) else None


# ---------------------------------------------------------------------------
# Registration records
# ---------------------------------------------------------------------------


def _preview_from_definition(definition: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": definition.get("id"),
        "name": definition.get("name"),
        "family": definition.get("family"),
        "stage": definition.get("stage"),
        "summary": definition.get("summary"),
        "inputs": [
            {"name": p.get("name"), "type": p.get("type"), "requires": list(p.get("requires", ()))}
            for p in definition.get("inputs", [])
        ],
        "outputs": [
            {"name": p.get("name"), "type": p.get("type"), "provides": list(p.get("provides", ()))}
            for p in definition.get("outputs", [])
        ],
        "effects": list(definition.get("effects", ())),
        "permissions": list(definition.get("permissions", ())),
        "trusted_callable": definition.get("trusted_callable"),
    }


def submit_component_definition(
    payload: Any,
    *,
    store: RunStore | None = None,
    registry: Registry = REGISTRY,
    strict_id: bool = True,
) -> dict[str, Any]:
    """Validate and persist a declarative registration without making it executable."""
    existing: set[str] = set()
    if store is not None:
        for rec in store.list_component_registrations():
            rid = rec.get("registration_id") or rec.get("id")
            if rid:
                existing.add(str(rid))
    elif strict_id:
        existing = set()
    validation = validate_component_definition(payload, registry=registry, existing_ids=existing if strict_id else None)
    if not validation["ok"]:
        return {
            "ok": False,
            "schema": SCHEMA,
            "errors": validation["errors"],
            "warnings": validation["warnings"],
            "record": None,
            "executable": False,
            "registered_in_live_registry": False,
        }
    definition = validation["normalized"]
    assert definition is not None
    now = _now_iso()
    record: dict[str, Any] = {
        "schema": SCHEMA_RECORD,
        "registration_id": definition["id"],
        "id": definition["id"],
        "name": definition["name"],
        "status": "unregistered_not_executable",
        "registration_state": "unregistered",
        "executable": False,
        "registered_in_live_registry": False,
        "status_reason": "no_trusted_callable_attached",
        "trusted_callable": definition.get("trusted_callable"),
        "trusted_callable_resolved": False,
        "worker_sandbox_available": False,
        "definition": definition,
        "preview": _preview_from_definition(definition),
        "validation": {"ok": True, "errors": [], "warnings": validation["warnings"]},
        "created_at": now,
        "updated_at": now,
    }
    if store is not None:
        store.save_component_registration(record)
    return {
        "ok": True,
        "schema": SCHEMA,
        "errors": [],
        "warnings": validation["warnings"],
        "record": record,
        "executable": False,
        "registered_in_live_registry": False,
    }


def get_component_registration(registration_id: str, store: RunStore) -> dict[str, Any] | None:
    return store.get_component_registration(registration_id)


def list_component_registrations(store: RunStore) -> list[dict[str, Any]]:
    return store.list_component_registrations()


def activate_component_registration(
    registration_id: str,
    *,
    store: RunStore | None = None,
    record: dict[str, Any] | None = None,
    registry: Registry | None = None,
    trusted_callables: Mapping[str, Callable[..., Any]] | None = None,
) -> dict[str, Any]:
    """Attach a trusted in-process callable and register into a live ``Registry``.

    This is the only path that can mark an Open Studio component executable.
    Without a callable resolved from the explicit trusted table, the record
    remains ``unregistered_not_executable`` and no registry mutation occurs.
    """
    target_registry = registry if registry is not None else REGISTRY
    rec = copy.deepcopy(record) if record is not None else None
    if rec is None:
        if store is None:
            raise OpenStudioError("store or record is required to activate a registration")
        rec = store.get_component_registration(registration_id)
    if rec is None:
        raise OpenStudioError(f"unknown component registration: {registration_id}")
    if rec.get("schema") != SCHEMA_RECORD or not isinstance(rec.get("definition"), dict):
        raise OpenStudioError("stored registration is malformed")
    validation = validate_component_definition(rec["definition"], registry=target_registry)
    # Re-validate against target registry without self-collision when already registered.
    existing_self = rec.get("registered_in_live_registry") and any(
        c.id == rec["definition"].get("id") for c in target_registry.all()
    )
    if validation["ok"] or (existing_self and not validation["errors"]):
        definition = validation["normalized"] or rec["definition"]
    else:
        errors = [e for e in validation["errors"] if not e.startswith("id:")]
        if errors:
            rec["status_reason"] = "validation_failed_on_activation"
            rec["validation"] = {"ok": False, "errors": errors, "warnings": validation["warnings"]}
            rec["updated_at"] = _now_iso()
            if store is not None:
                store.save_component_registration(rec)
            return {
                "ok": False,
                "activated": False,
                "reason": "; ".join(errors),
                "record": rec,
                "executable": False,
                "registered_in_live_registry": False,
            }
        definition = validation["normalized"] or rec["definition"]

    ref = definition.get("trusted_callable")
    fn = resolve_trusted_callable(ref, trusted_callables)
    if fn is None:
        reason = (
            "no trusted_callable reference was declared"
            if not ref
            else f"trusted callable {ref!r} is not present in the trusted in-process allowlist"
        )
        rec["status"] = "unregistered_not_executable"
        rec["registration_state"] = "unregistered"
        rec["executable"] = False
        rec["registered_in_live_registry"] = False
        rec["status_reason"] = "trusted_callable_unavailable"
        rec["trusted_callable_resolved"] = False
        rec["explanation"] = reason
        rec["updated_at"] = _now_iso()
        if store is not None:
            store.save_component_registration(rec)
        return {
            "ok": False,
            "activated": False,
            "reason": reason,
            "record": rec,
            "executable": False,
            "registered_in_live_registry": False,
        }

    try:
        spec = definition_to_component_spec(definition, callable=fn)
        target_registry.register(spec)
    except Exception as exc:  # noqa: BLE001 - report registration errors as data
        rec["status"] = "unregistered_not_executable"
        rec["registration_state"] = "unregistered"
        rec["executable"] = False
        rec["registered_in_live_registry"] = False
        rec["status_reason"] = "registry_registration_failed"
        rec["explanation"] = str(exc)
        rec["updated_at"] = _now_iso()
        if store is not None:
            store.save_component_registration(rec)
        return {
            "ok": False,
            "activated": False,
            "reason": str(exc),
            "record": rec,
            "executable": False,
            "registered_in_live_registry": False,
        }

    rec["status"] = "registered_executable"
    rec["registration_state"] = "registered"
    rec["executable"] = True
    rec["registered_in_live_registry"] = True
    rec["status_reason"] = "trusted_callable_attached_in_process"
    rec["trusted_callable_resolved"] = True
    rec["trusted_callable"] = ref
    rec["explanation"] = (
        f"Registered into the in-process {len(target_registry)}-component registry with trusted callable {ref!r}. "
        "Sandbox execution in a fresh worker additionally requires this trusted callable to be importable inside the worker environment."
    )
    rec["live_registry_components"] = len(target_registry)
    rec["updated_at"] = _now_iso()
    if store is not None:
        store.save_component_registration(rec)
    return {
        "ok": True,
        "activated": True,
        "reason": None,
        "record": rec,
        "executable": True,
        "registered_in_live_registry": True,
    }


def open_studio_catalog(
    store: RunStore | None = None,
    *,
    registry: Registry = REGISTRY,
) -> dict[str, Any]:
    """Public Open Studio view: validation contract, records, and honest boundaries."""
    records = store.list_component_registrations() if store is not None else []
    return {
        "schema": SCHEMA,
        "declared_library_components": len(registry),
        "registration_count": len(records),
        "registrations": records,
        "trusted_callables_in_process": trusted_callable_names(),
        "allowed_stages": list(ALLOWED_STAGES),
        "allowed_top_level_fields": sorted(ALLOWED_TOP_KEYS),
        "forbidden_fields": sorted(FORBIDDEN_KEYS),
        "rules": [
            "Registration payloads are declarative JSON metadata only; no source code, module path, command, or callable object is accepted.",
            "Typed ports use ground type constructors such as Table<Row>; port names are lowercase snake_case.",
            "Permissions must be compatible with the read-only, network-disabled worker; unsafe privileges are rejected at validation.",
            "Validated definitions are stored unregistered_not_executable until trusted in-process code supplies a real callable via the trusted callable allowlist.",
            "The API process never imports, eval's, or executes arbitrary submitted code; activating a registration requires an in-process trusted callable.",
            "Registering into the parent in-process registry does not by itself make the component available to the fresh sandbox worker, which imports only mori.components.",
        ],
        "unavailable_measurements": {
            "remote_component_marketplace": {"status": "unavailable", "reason": "MORI 2.0 has no remote registry, network fetch, or package download."},
            "worker_side_plugin_loading": {
                "status": "unavailable",
                "reason": "The isolated worker imports only the declared mori.components library; Open Studio registrations never inject code into the worker.",
            },
        },
    }


__all__ = [
    "ALLOWED_STAGES",
    "ALLOWED_TOP_KEYS",
    "DEFAULT_PERMISSIONS",
    "FORBIDDEN_KEYS",
    "OpenStudioError",
    "SCHEMA",
    "SCHEMA_RECORD",
    "activate_component_registration",
    "clear_trusted_callables",
    "definition_to_component_spec",
    "get_component_registration",
    "list_component_registrations",
    "open_studio_catalog",
    "parse_type_expr",
    "register_trusted_callable",
    "resolve_trusted_callable",
    "submit_component_definition",
    "trusted_callable_names",
    "unregister_trusted_callable",
    "validate_component_definition",
]
