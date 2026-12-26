"""MORI 3.0 API router (Phases 1–9).

Mounted onto the existing FastAPI app *before* the frontend catch-all route so
all MORI 2.0 endpoints keep working unchanged.  The router exposes real,
backed operations only: nothing here fabricates a result, and generated code
never executes inside the API process (ACIE/ecosystem evaluation always runs in
an isolated subprocess worker).

Cross-cutting controls
----------------------
* Optional API-key auth for mutations: set ``MORI_API_KEY`` in the environment.
  Callers then supply ``X-API-Key`` or ``Authorization: Bearer <key>``.  When
  the variable is unset the local single-user mode stays open, matching MORI
  2.0 behaviour.  ``MORI_REQUIRE_API_KEY=1`` also protects read endpoints.
* Rate limiting: ``MORI_RATE_LIMIT`` requests per minute per client IP
  (default 240, ``0`` disables).
* Audit log: mutations append a secret-free event to the SQLite audit log.
* Structured errors: HTTP errors carry ``{"detail": {"code", "message"}}``.
* Secrets are never accepted from request bodies nor returned in payloads.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse

from . import __version__
from . import components as _components  # noqa: F401 - registers the declared library
from .core import REGISTRY
from .json_safe import sanitize_json
from .llm_provider import provider_status
from .storage import RunStore, default_store

ROOT = Path(__file__).resolve().parents[1]
KEY_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

router = APIRouter(prefix="/api/v3", tags=["mori3"])

# ---------------------------------------------------------------------------
# Cross-cutting: rate limit, auth, audit, structured errors
# ---------------------------------------------------------------------------

_RATE_LOCK = threading.Lock()
_RATE_HITS: dict[str, deque[float]] = {}
_RATE_WINDOW_S = 60.0


def _store() -> RunStore:
    return default_store()


def _err(status_code: int, code: str, message: str, **extra: Any) -> HTTPException:
    detail: dict[str, Any] = {"code": code, "message": message}
    if extra:
        detail["details"] = extra
    return HTTPException(status_code=status_code, detail=detail)


def _rate_limit(request: Request) -> None:
    raw = os.environ.get("MORI_RATE_LIMIT", "240").strip()
    try:
        limit = int(float(raw))
    except ValueError:
        limit = 240
    if limit <= 0:
        return
    key = request.client.host if request.client is not None else "unknown"
    now = time.monotonic()
    with _RATE_LOCK:
        if len(_RATE_HITS) > 4096:
            # Bound memory use from many distinct client addresses.
            for old in list(_RATE_HITS)[:2048]:
                _RATE_HITS.pop(old, None)
        hits = _RATE_HITS.setdefault(key, deque())
        while hits and now - hits[0] >= _RATE_WINDOW_S:
            hits.popleft()
        if len(hits) >= limit:
            retry = max(1, int(_RATE_WINDOW_S - (now - hits[0])))
            raise HTTPException(
                status_code=429,
                detail={"code": "rate_limited", "message": f"Rate limit of {limit} requests/minute exceeded.", "retry_after_s": retry},
                headers={"Retry-After": str(retry)},
            )
        hits.append(now)


def _api_key_expected() -> str | None:
    key = os.environ.get("MORI_API_KEY")
    return key.strip() if key and key.strip() else None


def _require_api_key_configured() -> bool:
    return os.environ.get("MORI_REQUIRE_API_KEY", "").strip().lower() in ("1", "true", "yes", "on")


def _extract_key(request: Request) -> str | None:
    header = request.headers.get("x-api-key")
    if header and header.strip():
        return header.strip()
    auth = request.headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    return None


def _check_auth(request: Request) -> None:
    expected = _api_key_expected()
    if not expected:
        return
    provided = _extract_key(request)
    if not provided or not secrets.compare_digest(provided, expected):
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "A valid API key is required (X-API-Key header or Authorization: Bearer)."},
            headers={"WWW-Authenticate": "Bearer"},
        )


def _read_guard(request: Request) -> None:
    if _require_api_key_configured():
        _check_auth(request)


def _write_actor(request: Request) -> str:
    _check_auth(request)
    actor = (request.headers.get("x-mori-actor") or "api").strip()[:80]
    return actor or "api"


def _audit(store: RunStore, actor: str, action: str, subject: str, detail: Mapping[str, Any] | None = None) -> None:
    safe_detail: dict[str, Any] = {}
    for k, v in (detail or {}).items():
        if isinstance(v, str):
            safe_detail[str(k)[:60]] = v[:300]
        elif isinstance(v, (int, float, bool)) or v is None:
            safe_detail[str(k)[:60]] = v
        elif isinstance(v, (list, tuple)):
            safe_detail[str(k)[:60]] = [str(x)[:80] for x in list(v)[:12]]
        else:
            safe_detail[str(k)[:60]] = str(v)[:200]
    try:
        store.add_audit_event(actor=actor[:80] or "api", action=action[:120], subject=str(subject)[:200], detail=safe_detail)
    except Exception:  # noqa: BLE001 - auditing must never crash an operation
        pass


def _body_dict(body: Any, *, name: str = "body") -> dict[str, Any]:
    if not isinstance(body, Mapping):
        raise _err(400, "invalid_body", f"{name} must be a JSON object.")
    return dict(body)


def _require_str(data: Mapping[str, Any], key: str, *, max_len: int = 4000, allow_empty: bool = False) -> str:
    value = data.get(key)
    if not isinstance(value, str):
        raise _err(400, "validation_error", f"{key!r} must be a string.")
    value = value.strip()
    if not value and not allow_empty:
        raise _err(400, "validation_error", f"{key!r} must not be empty.")
    if len(value) > max_len:
        raise _err(400, "validation_error", f"{key!r} must be at most {max_len} characters.")
    return value


def _optional_str(data: Mapping[str, Any], key: str, *, max_len: int = 4000) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _err(400, "validation_error", f"{key!r} must be a string.")
    if len(value) > max_len:
        raise _err(400, "validation_error", f"{key!r} must be at most {max_len} characters.")
    return value.strip()


def _int_in_range(data: Mapping[str, Any], key: str, default: int, *, lo: int, hi: int) -> int:
    raw = data.get(key, default)
    if raw is None:
        raw = default
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise _err(400, "validation_error", f"{key!r} must be an integer.")
    value = int(raw)
    if value < lo or value > hi:
        raise _err(400, "validation_error", f"{key!r} must be between {lo} and {hi}.")
    return value


def _require_goal(goal_id: str) -> Any:
    from .goals import resolve_goal

    try:
        return resolve_goal(goal_id)
    except KeyError:
        raise _err(404, "unknown_goal", f"Unknown goal: {goal_id}")


def _jsonable(value: Any) -> Any:
    return sanitize_json(value)


# Apply cross-cutting guards once per request: per-client rate limiting and
# (when MORI_REQUIRE_API_KEY=1) API-key auth on reads as well.  Mutation routes
# additionally resolve the actor through _write_actor, which always checks the
# key when MORI_API_KEY is configured.
router.dependencies.extend([Depends(_rate_limit), Depends(_read_guard)])


# ---------------------------------------------------------------------------
# Status / capabilities
# ---------------------------------------------------------------------------


@router.get("/status")
def status() -> dict[str, Any]:
    from .acie import SANDBOX_DESCRIPTION, acie_capabilities
    from .adi import adi_status
    from .ecosystem import EVENT_NAMESPACE, NAMESPACE as ECO_NAMESPACE, ecosystem_overview
    from .missions import NAMESPACE as MISSION_NAMESPACE
    from .network import NAMESPACE as NETWORK_NAMESPACE, network_overview
    from .robustness import NAMESPACE as ROBUST_NAMESPACE
    from .signing import key_index

    store = _store()
    llm = provider_status()
    caps: dict[str, Any] = {
        "mori_version": __version__,
        "registry_components": len(REGISTRY),
        "registry_operators": len(REGISTRY.operators(include_latent=True)),
        "llm": llm,
        "modules": {
            "universal_discovery": {"available": True, "route": "/api/v3/universal/run"},
            "acie": {"available": True, **{k: acie_capabilities().get(k) for k in ("lifecycle", "templates")}},
            "adi": {"available": True, **adi_status(store)},
            "robustness": {"available": True, "experiments": len(store.list_records(ROBUST_NAMESPACE, limit=500))},
            "certificates": {"available": True, "keys": len(key_index()), "signed_envelope_schema": "mori.signed_certificate.v1"},
            "arena": {"available": True, "output_dir": str(_arena_dir())},
            "ecosystem": {"available": True, "components": len(store.list_records(ECO_NAMESPACE, limit=500)), "events": len(store.list_records(EVENT_NAMESPACE, limit=500))},
            "missions": {"available": True, "missions": len(store.list_records(MISSION_NAMESPACE, limit=500))},
            "network": {"available": True, "overview": {k: network_overview(store=store).get(k) for k in ("records_total", "identity_counts")}},
        },
        "counts": {
            "runs": store.count(),
            "audit_events": len(store.list_audit_events(limit=500)),
            "network_records": len(store.list_records(NETWORK_NAMESPACE, limit=500)),
        },
        "sandbox": SANDBOX_DESCRIPTION,
        "isolation": {
            "plan_execution": "fresh isolated subprocess worker (mori.executor)",
            "generated_component_execution": "fresh isolated subprocess worker (mori.acie_worker) with restricted builtins, audit hook, rlimits and temp cwd; never in API process",
            "container_isolation": "unavailable in this environment; no Docker/container isolation is claimed",
        },
        "unavailable": [
            item
            for item in (
                "LLM provider not configured; deterministic discovery remains active" if not llm.get("available") else None,
                "Docker/container isolation unavailable",
                "MORI_API_KEY not set — API is in open local single-user mode" if not _api_key_expected() else None,
            )
            if item
        ],
        "explicit_non_claims": [
            "Passing declared tests is empirical evidence, not a mathematical correctness proof.",
            "Generated components are bounded to reviewed templates and validated only on declared input domains.",
        ],
    }
    return _jsonable(caps)


# ---------------------------------------------------------------------------
# Phase 1 — Universal natural-language discovery
# ---------------------------------------------------------------------------


@router.post("/universal/interpret")
def universal_interpret(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from .llm_provider import LLMClient
    from .universal import interpret_request

    data = _body_dict(body)
    request = _require_str(data, "request", max_len=4000)
    mode = str(data.get("mode") or "local").strip().lower()
    if mode not in ("local", "auto", "llm"):
        raise _err(400, "validation_error", "mode must be one of: local, auto, llm")
    client = LLMClient() if mode in ("auto", "llm") else None
    return _jsonable(interpret_request(request, mode=mode, client=client))


@router.get("/universal/goals")
def universal_goals() -> dict[str, Any]:
    from .universal import universal_goal_catalog

    return _jsonable({"goals": universal_goal_catalog()})


@router.post("/universal/run")
def universal_run(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .llm_provider import LLMClient
    from .universal import run_goal_pipeline

    data = _body_dict(body)
    request = _require_str(data, "request", max_len=4000)
    mode = str(data.get("mode") or "auto").strip().lower()
    if mode not in ("local", "auto", "llm"):
        raise _err(400, "validation_error", "mode must be one of: local, auto, llm")
    excludes = data.get("exclude_components") or []
    if not isinstance(excludes, list) or len(excludes) > 12 or any(not isinstance(x, str) or len(x) > 80 for x in excludes):
        raise _err(400, "validation_error", "exclude_components must be a list of at most 12 component id strings.")
    persist = bool(data.get("persist", True))
    client = LLMClient() if mode in ("auto", "llm") else None
    store = _store()
    out = run_goal_pipeline(request, mode=mode, client=client, exclude_components=excludes)
    run = out.get("run")
    if run and persist:
        store.save_run(run)
        out["persisted"] = True
        adi_ingested = False
        try:
            from .adi import ingest_run

            ingest_run(run, store=store, persist=True)
            adi_ingested = True
        except Exception as exc:  # noqa: BLE001 - ADI must never break discovery
            out["adi_error"] = f"{type(exc).__name__}"
        out["adi_ingested"] = adi_ingested
    _audit(
        store,
        actor,
        "universal.run",
        str((run or {}).get("id") or "unsupported"),
        {"goal_id": out.get("goal_id"), "status": out.get("status"), "executed": out.get("executed"), "classification": (run or {}).get("classification")},
    )
    return _jsonable(out)


# ---------------------------------------------------------------------------
# Phase 2 — Autonomous Capability Invention Engine (ACIE)
# ---------------------------------------------------------------------------


@router.get("/acie/capabilities")
def acie_capabilities_route() -> dict[str, Any]:
    from .acie import acie_capabilities

    return _jsonable(acie_capabilities())


@router.post("/acie/invent")
def acie_invent(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .acie import invent_component

    data = _body_dict(body)
    request = _optional_str(data, "request", max_len=2000)
    kind = _optional_str(data, "kind", max_len=64) or None
    objective = _optional_str(data, "objective", max_len=500) or None
    params = data.get("params")
    if params is not None and not isinstance(params, dict):
        raise _err(400, "validation_error", "params must be an object when provided.")
    if not request and not kind and not params:
        raise _err(400, "validation_error", "Provide request, kind or params for component invention.")
    store = _store()
    inv = invent_component(request=request, kind=kind or None, params=params, objective=objective, store=store, persist=True, actor=actor)
    _audit(
        store,
        actor,
        "acie.invent",
        str(inv.get("id") or "invention"),
        {"status": inv.get("status"), "kind": inv.get("kind"), "component_id": inv.get("component_id"), "registered": bool(inv.get("registered"))},
    )
    return _jsonable(inv)


@router.get("/acie/inventions")
def acie_inventions(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    from .acie import list_inventions

    return _jsonable({"inventions": list_inventions(_store(), limit=limit)})


@router.get("/acie/inventions/{invention_id}")
def acie_invention_detail(invention_id: str) -> dict[str, Any]:
    from .acie import get_invention

    inv = get_invention(invention_id, _store())
    if inv is None:
        raise _err(404, "not_found", f"Invention {invention_id!r} not found.")
    return _jsonable(inv)


@router.post("/acie/gap")
def acie_gap(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from .acie import analyze_goal_gap

    data = _body_dict(body)
    goal_id = _require_str(data, "goal_id", max_len=80)
    _require_goal(goal_id)
    excludes = data.get("exclude_components") or []
    if not isinstance(excludes, list) or len(excludes) > 12:
        raise _err(400, "validation_error", "exclude_components must be a list of at most 12 component ids.")
    return _jsonable(analyze_goal_gap(goal_id, exclude_components=excludes, include_latent=bool(data.get("include_latent", True))))


@router.post("/acie/failures")
def acie_failures(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from .acie import analyze_run_failures

    data = _body_dict(body)
    run_id = _require_str(data, "run_id", max_len=120)
    run = _store().get_run(run_id)
    if run is None:
        raise _err(404, "not_found", f"Run {run_id!r} not found.")
    return _jsonable(analyze_run_failures(run))


# ---------------------------------------------------------------------------
# Phase 3 — Architecture Discovery Intelligence (ADI)
# ---------------------------------------------------------------------------


@router.get("/adi/status")
def adi_status_route() -> dict[str, Any]:
    from .adi import adi_status

    return _jsonable(adi_status(_store()))


@router.post("/adi/ingest")
def adi_ingest(body: dict[str, Any] = Body(default={}), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .adi import ingest_run

    data = _body_dict(body)
    store = _store()
    run_id = _optional_str(data, "run_id", max_len=120)
    if run_id:
        run = store.get_run(run_id)
        if run is None:
            raise _err(404, "not_found", f"Run {run_id!r} not found.")
        res = ingest_run(run, store=store, persist=True)
        _audit(store, actor, "adi.ingest", run_id, {"goal_id": run.get("goal_id")})
        return _jsonable({"ok": True, "ingested": 1, "record": res})
    if data.get("all_runs"):
        runs = store.list_runs(limit=100)
        count = 0
        errors: list[str] = []
        for r in runs:
            full = store.get_run(str(r.get("id")))
            if full is None:
                continue
            try:
                ingest_run(full, store=store, persist=True)
                count += 1
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{r.get('id')}: {type(exc).__name__}")
        _audit(store, actor, "adi.ingest_all", "runs", {"ingested": count, "errors": len(errors)})
        return _jsonable({"ok": not errors, "ingested": count, "errors": errors[:10]})
    raise _err(400, "validation_error", "Provide run_id or all_runs=true.")


@router.post("/adi/advice")
def adi_advice(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from .adi import build_advice

    data = _body_dict(body)
    goal_id = _require_str(data, "goal_id", max_len=80)
    _require_goal(goal_id)
    excludes = data.get("exclude_components") or []
    if not isinstance(excludes, list) or len(excludes) > 12:
        raise _err(400, "validation_error", "exclude_components must be a list of at most 12 component ids.")
    return _jsonable(
        build_advice(
            goal_id,
            request=_optional_str(data, "request", max_len=2000),
            excluded_components=excludes,
            include_latent=bool(data.get("include_latent", True)),
            store=_store(),
        )
    )


@router.post("/adi/guided-search")
def adi_guided_search(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from .adi import guided_search

    data = _body_dict(body)
    goal_id = _require_str(data, "goal_id", max_len=80)
    _require_goal(goal_id)
    excludes = data.get("exclude_components") or []
    if not isinstance(excludes, list) or len(excludes) > 12:
        raise _err(400, "validation_error", "exclude_components must be a list of at most 12 component ids.")
    return _jsonable(
        guided_search(
            goal_id,
            request=_optional_str(data, "request", max_len=2000),
            excluded_components=excludes,
            include_latent=bool(data.get("include_latent", True)),
            max_candidates=_int_in_range(data, "max_candidates", 6, lo=1, hi=12),
            max_expansions=_int_in_range(data, "max_expansions", 2400, lo=100, hi=8000),
            store=_store(),
            use_memory=bool(data.get("use_memory", True)),
        )
    )


@router.post("/adi/ablation")
def adi_ablation_route(body: dict[str, Any] = Body(default={}), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .adi import adi_ablation
    from .goals import GOAL_ORDER

    data = _body_dict(body)
    goal_ids = data.get("goal_ids")
    if goal_ids is None:
        goal_ids = list(GOAL_ORDER)
    if not isinstance(goal_ids, list) or not goal_ids or len(goal_ids) > 12 or any(not isinstance(g, str) for g in goal_ids):
        raise _err(400, "validation_error", "goal_ids must be a non-empty list of at most 12 goal id strings.")
    for gid in goal_ids:
        _require_goal(gid)
    excludes = data.get("exclude_components") or []
    if not isinstance(excludes, list) or len(excludes) > 12:
        raise _err(400, "validation_error", "exclude_components must be a list of at most 12 component ids.")
    res = adi_ablation(
        goal_ids,
        excluded_components=excludes,
        include_latent=bool(data.get("include_latent", True)),
        max_candidates=_int_in_range(data, "max_candidates", 6, lo=1, hi=12),
        store=_store(),
        evaluate=bool(data.get("evaluate", True)),
    )
    _audit(_store(), actor, "adi.ablation", ",".join(goal_ids)[:200], {"goals": len(goal_ids), "evaluate": bool(data.get("evaluate", True))})
    return _jsonable(res)


# ---------------------------------------------------------------------------
# Phase 5 — Robustness Laboratory
# ---------------------------------------------------------------------------


@router.post("/robustness/run")
def robustness_run(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .generalisation import extract_verified_plan
    from .robustness import run_robustness

    data = _body_dict(body)
    store = _store()
    goal_id = _optional_str(data, "goal_id", max_len=80)
    run_id = _optional_str(data, "run_id", max_len=120)
    run = None
    if run_id:
        run = store.get_run(run_id)
        if run is None:
            raise _err(404, "not_found", f"Run {run_id!r} not found.")
        goal_id = goal_id or str(run.get("goal_id") or "")
    if not goal_id:
        raise _err(400, "validation_error", "Provide goal_id or run_id.")
    _require_goal(goal_id)
    if run is None:
        # Prefer the newest stored run for the goal that has a verified plan.
        for summary in store.list_runs(limit=50, goal_id=goal_id):
            candidate_run = store.get_run(str(summary.get("id")))
            if candidate_run and extract_verified_plan(candidate_run):
                run = candidate_run
                break
    if run is None:
        from .pipeline import run_discovery

        run = run_discovery(goal_id, request=_optional_str(data, "request", max_len=2000) or "")
        store.save_run(run)
    if str(run.get("goal_id")) != goal_id:
        raise _err(400, "validation_error", f"Run {run.get('id')} is for goal {run.get('goal_id')!r}, not {goal_id!r}.")
    plan = extract_verified_plan(run)
    if plan is None:
        raise _err(400, "no_verified_plan", f"Run {run.get('id')!r} has no verified plan to probe; run discovery first or choose another run.")
    seed_raw = data.get("seed")
    if seed_raw is not None and (isinstance(seed_raw, bool) or not isinstance(seed_raw, (int, float)) or int(seed_raw) < 0 or int(seed_raw) > 2**31 - 1):
        raise _err(400, "validation_error", "seed must be an integer between 0 and 2^31-1 when provided.")
    seed = int(seed_raw) if seed_raw is not None else None
    per_category = _int_in_range(data, "per_category", 4, lo=1, hi=12)
    res = run_robustness(goal_id, plan, seed=seed, per_category=per_category, store=store, persist=True, run_id=str(run.get("id")), actor=actor)
    _audit(
        store,
        actor,
        "robustness.run",
        str(res.get("id") or "experiment"),
        {"goal_id": goal_id, "run_id": run.get("id"), "seed": res.get("seed"), "cases": (res.get("summary") or {}).get("cases_executed")},
    )
    return _jsonable(res)


@router.get("/robustness/experiments")
def robustness_experiments(limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    from .robustness import list_experiments

    return _jsonable({"experiments": list_experiments(_store(), limit=limit)})


@router.get("/robustness/experiments/{experiment_id}")
def robustness_experiment_detail(experiment_id: str) -> dict[str, Any]:
    from .robustness import NAMESPACE

    rec = _store().get_record(NAMESPACE, experiment_id)
    if rec is None:
        raise _err(404, "not_found", f"Robustness experiment {experiment_id!r} not found.")
    return _jsonable(rec)


@router.post("/robustness/experiments/{experiment_id}/replay")
def robustness_replay(experiment_id: str, actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .robustness import replay_experiment

    store = _store()
    try:
        res = replay_experiment(experiment_id, store=store, persist=True)
    except KeyError:
        raise _err(404, "not_found", f"Robustness experiment {experiment_id!r} not found.")
    _audit(store, actor, "robustness.replay", experiment_id, {"reproducible": res.get("reproducible"), "matched": res.get("matched")})
    return _jsonable(res)


# ---------------------------------------------------------------------------
# Phase 6 — Independent certificates, keys and reproduction bundles
# ---------------------------------------------------------------------------


@router.post("/certificates/verify")
def certificates_verify(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from .cert_verify import verify_certificate_document

    data = _body_dict(body)
    document = data.get("document")
    if not isinstance(document, dict):
        raise _err(400, "validation_error", "document must be a certificate envelope or artifact object.")
    try:
        if len(json.dumps(document, default=str)) > 4 * 1024 * 1024:
            raise _err(400, "validation_error", "document exceeds the 4 MiB verification limit.")
    except TypeError:
        raise _err(400, "validation_error", "document is not JSON-serialisable.")
    trusted = data.get("trusted_public_keys")
    trusted_map: dict[str, str] | None = None
    if trusted is not None:
        if not isinstance(trusted, dict) or len(trusted) > 32:
            raise _err(400, "validation_error", "trusted_public_keys must be an object mapping key id to PEM (at most 32).")
        trusted_map = {}
        for k, v in trusted.items():
            if not isinstance(k, str) or not isinstance(v, str) or len(k) > 200 or len(v) > 8192:
                raise _err(400, "validation_error", "trusted_public_keys entries must be short strings (PEM public keys).")
            trusted_map[k] = v
    res = verify_certificate_document(
        document,
        trusted_public_keys=trusted_map,
        require_signature=bool(data.get("require_signature", False)),
        revalidate=bool(data.get("revalidate", False)),
    )
    return _jsonable(res)


@router.post("/certificates/sign")
def certificates_sign(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .cert_verify import verify_certificate_document
    from .signing import build_signed_artifact

    data = _body_dict(body)
    run_id = _require_str(data, "run_id", max_len=120)
    store = _store()
    run = store.get_run(run_id)
    if run is None:
        raise _err(404, "not_found", f"Run {run_id!r} not found.")
    key_id = (_optional_str(data, "key_id", max_len=64) or "mori-default").strip()
    if not KEY_ID_RE.fullmatch(key_id):
        raise _err(400, "validation_error", "key_id may contain only letters, digits, '.', '_' and '-' (max 64 chars).")
    expires_at = _optional_str(data, "expires_at", max_len=64) or None
    if expires_at is not None:
        import datetime as dt

        try:
            dt.datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
        except ValueError:
            raise _err(400, "validation_error", "expires_at must be an ISO-8601 timestamp.")
    try:
        # The API requires an explicitly managed key; unknown key ids are not
        # silently auto-generated while signing.
        envelope = build_signed_artifact(
            run,
            key_id=key_id,
            expires_at=expires_at,
            actor=actor,
            create_key=False,
        )
    except ValueError as exc:
        raise _err(400, "signing_error", str(exc))
    except (KeyError, FileNotFoundError):
        raise _err(404, "key_not_found", f"Signing key {key_id!r} not found. Create it first via POST /api/v3/keys.")
    verification = verify_certificate_document(envelope)
    _audit(store, actor, "certificate.sign", run_id, {"key_id": key_id, "goal_id": run.get("goal_id"), "classification": verification.get("classification")})
    return _jsonable({"ok": True, "envelope": envelope, "verification": verification})


@router.get("/certificates/reproduction-bundle/{run_id}")
def certificates_reproduction_bundle(run_id: str) -> dict[str, Any]:
    from .cert_verify import build_reproduction_bundle

    run = _store().get_run(run_id)
    if run is None:
        raise _err(404, "not_found", f"Run {run_id!r} not found.")
    return _jsonable(build_reproduction_bundle(run))


@router.get("/keys")
def keys_list() -> dict[str, Any]:
    from .signing import key_dir, key_index

    return _jsonable({"key_dir": str(key_dir()), "keys": key_index(), "note": "Only public key metadata is ever returned; private key material is never exported."})


@router.post("/keys")
def keys_create(body: dict[str, Any] = Body(default={}), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .signing import ensure_keypair

    data = _body_dict(body)
    key_id = (_optional_str(data, "key_id", max_len=64) or "mori-default").strip()
    if not KEY_ID_RE.fullmatch(key_id):
        raise _err(400, "validation_error", "key_id may contain only letters, digits, '.', '_' and '-' (max 64 chars).")
    meta = ensure_keypair(key_id, actor=actor)
    _audit(_store(), actor, "key.create", key_id, {"fingerprint": meta.get("fingerprint")})
    return _jsonable({"ok": True, "key": meta})


@router.get("/keys/{key_id}/public")
def key_public(key_id: str) -> PlainTextResponse:
    from .signing import public_key_pem

    if not KEY_ID_RE.fullmatch(key_id):
        raise _err(400, "validation_error", "invalid key id")
    try:
        pem = public_key_pem(key_id)
    except FileNotFoundError:
        raise _err(404, "not_found", f"Public key {key_id!r} not found.")
    return PlainTextResponse(pem, media_type="application/x-pem-file", headers={"Content-Disposition": f'attachment; filename="{key_id}.ed25519.pub"' })


@router.post("/keys/{key_id}/revoke")
def key_revoke(key_id: str, body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .signing import revoke_key

    if not KEY_ID_RE.fullmatch(key_id):
        raise _err(400, "validation_error", "invalid key id")
    data = _body_dict(body)
    reason = _require_str(data, "reason", max_len=240)
    try:
        meta = revoke_key(key_id, reason, actor=actor)
    except KeyError:
        raise _err(404, "not_found", f"Key {key_id!r} not found.")
    _audit(_store(), actor, "key.revoke", key_id, {"reason": reason})
    return _jsonable({"ok": True, "key": meta})


@router.post("/keys/{key_id}/expiry")
def key_expiry(key_id: str, body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .signing import set_key_expiry

    if not KEY_ID_RE.fullmatch(key_id):
        raise _err(400, "validation_error", "invalid key id")
    data = _body_dict(body)
    not_after = data.get("not_after")
    if not_after is not None and not isinstance(not_after, str):
        raise _err(400, "validation_error", "not_after must be an ISO timestamp or null.")
    try:
        meta = set_key_expiry(key_id, not_after)
    except KeyError:
        raise _err(404, "not_found", f"Key {key_id!r} not found.")
    except ValueError as exc:
        raise _err(400, "validation_error", str(exc))
    _audit(_store(), actor, "key.expiry", key_id, {"not_after": not_after})
    return _jsonable({"ok": True, "key": meta})


# ---------------------------------------------------------------------------
# Phase 4 — Benchmark Arena
# ---------------------------------------------------------------------------


def _arena_dir() -> Path:
    raw = os.environ.get("MORI_ARENA_DIR")
    if raw:
        return Path(raw).expanduser().resolve()
    return ROOT / "benchmark" / "results" / "arena"


@router.get("/arena/latest")
def arena_latest() -> dict[str, Any]:
    d = _arena_dir()
    path = d / "latest.json"
    if not path.exists():
        return {"ok": False, "available": False, "message": "No arena run has been recorded yet. Run the arena to compare MORI with baselines."}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise _err(500, "arena_read_error", f"Stored arena result is unreadable: {type(exc).__name__}")
    report_path = d / "REPORT.md"
    report = report_path.read_text(encoding="utf-8") if report_path.exists() else None
    return _jsonable({"ok": True, "available": True, "result": data, "report_markdown": report})


@router.get("/arena/report")
def arena_report() -> PlainTextResponse:
    path = _arena_dir() / "REPORT.md"
    if not path.exists():
        raise _err(404, "not_found", "No arena report has been generated yet.")
    return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="text/markdown")


@router.post("/arena/run")
def arena_run(body: dict[str, Any] = Body(default={}), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .benchmark.arena import ARENA_METHOD_INFO, DEFAULT_BASELINE, run_arena

    data = _body_dict(body)
    goals = data.get("goals")
    if goals is not None:
        if not isinstance(goals, list) or not goals or len(goals) > 48 or any(not isinstance(g, str) or len(g) > 80 for g in goals):
            raise _err(400, "validation_error", "goals must be a non-empty list of at most 48 goal id strings.")
        for gid in goals:
            _require_goal(gid)
    methods = data.get("methods")
    if methods is not None:
        if not isinstance(methods, list) or not methods or any(not isinstance(m, str) or m not in ARENA_METHOD_INFO for m in methods):
            raise _err(400, "validation_error", f"methods must be a list drawn from: {', '.join(sorted(ARENA_METHOD_INFO))}.")
    trials = _int_in_range(data, "trials", 1, lo=1, hi=5)
    include_extended = bool(data.get("include_extended", False))
    if goals is not None and include_extended:
        pass  # explicit goals win; include_extended is only a scope flag
    # Safe default: the API does not trigger paid LLM calls unless the caller explicitly opts in.
    skip_llm = bool(data.get("skip_llm", True))
    provider = _optional_str(data, "provider", max_len=32) or None
    model = _optional_str(data, "model", max_len=120) or None
    if provider is not None and provider.lower() not in ("auto", "deepseek", "openai_compatible", "openai", "ollama"):
        raise _err(400, "validation_error", "provider must be one of: auto, deepseek, openai_compatible, ollama.")
    if provider == "openai":
        provider = "openai_compatible"
    notes = _optional_str(data, "notes", max_len=500) or ""
    store = _store()
    try:
        result = run_arena(
            goals=goals,
            methods=methods,
            trials=trials,
            provider=provider,
            model=model,
            output_dir=_arena_dir(),
            baseline_path=DEFAULT_BASELINE,
            notes=notes,
            skip_llm=skip_llm,
            include_extended=include_extended,
            log=lambda *_a, **_k: None,
        )
    except ValueError as exc:
        raise _err(400, "validation_error", str(exc))
    _audit(
        store,
        actor,
        "arena.run",
        str(result.get("generated_at") or "arena"),
        {"goals": len(result.get("goals") or []), "methods": len(result.get("methods") or []), "trials": trials, "skip_llm": skip_llm},
    )
    return _jsonable({"ok": True, **result})


# ---------------------------------------------------------------------------
# Phase 7 — Controlled component ecosystem
# ---------------------------------------------------------------------------


@router.get("/ecosystem/overview")
def ecosystem_overview_route() -> dict[str, Any]:
    from .ecosystem import ecosystem_overview

    return _jsonable(ecosystem_overview(_store()))


@router.get("/ecosystem/components")
def ecosystem_components(component_id: str | None = Query(None, max_length=80), limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    from .ecosystem import list_components

    return _jsonable({"components": list_components(store=_store(), component_id=component_id, limit=limit)})


@router.get("/ecosystem/events")
def ecosystem_events(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    from .ecosystem import EVENT_NAMESPACE

    return _jsonable({"events": _store().list_records(EVENT_NAMESPACE, limit=limit)})


@router.get("/ecosystem/components/{component_id}/{version}")
def ecosystem_component_detail(component_id: str, version: str) -> dict[str, Any]:
    from .ecosystem import get_component

    rec = get_component(component_id, version, store=_store())
    if rec is None:
        raise _err(404, "not_found", f"Component {component_id}@{version} not found.")
    return _jsonable(rec)


@router.post("/ecosystem/components")
def ecosystem_submit(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .ecosystem import submit_component

    data = _body_dict(body)
    manifest = data["manifest"] if isinstance(data.get("manifest"), dict) and "schema" not in data else data
    store = _store()
    res = submit_component(manifest, actor=actor, store=store)
    _audit(store, actor, "ecosystem.submit", str((manifest or {}).get("component_id") or "manifest"), {"ok": bool(res.get("ok")), "status": res.get("status"), "errors": len(res.get("errors") or [])})
    return _jsonable(res)


@router.post("/ecosystem/components/{component_id}/{version}/evaluate")
def ecosystem_evaluate(component_id: str, version: str, body: dict[str, Any] = Body(default={}), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .ecosystem import evaluate_component

    data = _body_dict(body)
    store = _store()
    res = evaluate_component(component_id, version, actor=actor, store=store, require_registered_invention=bool(data.get("require_registered_invention", False)))
    _audit(store, actor, "ecosystem.evaluate", f"{component_id}@{version}", {"ok": bool(res.get("ok")), "status": res.get("status")})
    return _jsonable(res)


@router.post("/ecosystem/components/{component_id}/{version}/activate")
def ecosystem_activate(component_id: str, version: str, body: dict[str, Any] = Body(default={}), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .ecosystem import activate_component

    data = _body_dict(body)
    store = _store()
    res = activate_component(component_id, version, actor=actor, acknowledge_local_scope=bool(data.get("acknowledge_local_scope", False)), store=store)
    _audit(store, actor, "ecosystem.activate", f"{component_id}@{version}", {"ok": bool(res.get("ok")), "status": res.get("status")})
    return _jsonable(res)


@router.post("/ecosystem/components/{component_id}/{version}/revoke")
def ecosystem_revoke(component_id: str, version: str, body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .ecosystem import revoke_component

    data = _body_dict(body)
    reason = _require_str(data, "reason", max_len=500)
    store = _store()
    res = revoke_component(component_id, version, reason=reason, actor=actor, store=store)
    _audit(store, actor, "ecosystem.revoke", f"{component_id}@{version}", {"ok": bool(res.get("ok")), "reason": reason})
    return _jsonable(res)


@router.get("/ecosystem/export")
def ecosystem_export(component_ids: list[str] | None = Query(None)) -> dict[str, Any]:
    from .ecosystem import export_bundle

    return _jsonable(export_bundle(component_ids, store=_store()))


@router.post("/ecosystem/import")
def ecosystem_import(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .ecosystem import import_bundle

    data = _body_dict(body)
    bundle = data["bundle"] if isinstance(data.get("bundle"), dict) and "schema" not in data else data
    store = _store()
    res = import_bundle(bundle, actor=actor, store=store)
    _audit(store, actor, "ecosystem.import", "bundle", {"ok": bool(res.get("ok")), "imported": len(res.get("imported") or []), "errors": len(res.get("errors") or [])})
    return _jsonable(res)


# ---------------------------------------------------------------------------
# Phase 8 — Research missions
# ---------------------------------------------------------------------------


@router.post("/missions")
def missions_create(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .missions import create_mission

    data = _body_dict(body)
    objective = _require_str(data, "objective", max_len=4000)
    budget_usd = data.get("budget_usd", 0.0)
    if isinstance(budget_usd, bool) or not isinstance(budget_usd, (int, float)) or budget_usd < 0 or budget_usd > 1_000_000:
        raise _err(400, "validation_error", "budget_usd must be a non-negative number.")
    max_experiments = _int_in_range(data, "max_experiments", 6, lo=1, hi=12)
    store = _store()
    res = create_mission(
        objective,
        budget_usd=float(budget_usd),
        max_experiments=max_experiments,
        require_approval=bool(data.get("require_approval", False)),
        store=store,
        actor=actor,
    )
    _audit(store, actor, "mission.create", str(res.get("id")), {"status": res.get("status"), "goal_id": (res.get("interpretation") or {}).get("goal_id")})
    return _jsonable(res)


@router.get("/missions")
def missions_list(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    from .missions import list_missions

    return _jsonable({"missions": list_missions(store=_store(), limit=limit)})


@router.get("/missions/{mission_id}")
def missions_get(mission_id: str) -> dict[str, Any]:
    from .missions import get_mission

    res = get_mission(mission_id, store=_store())
    if res is None:
        raise _err(404, "not_found", f"Mission {mission_id!r} not found.")
    return _jsonable(res)


@router.post("/missions/{mission_id}/run")
def missions_run(mission_id: str, actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .missions import get_mission, run_mission

    store = _store()
    if get_mission(mission_id, store=store) is None:
        raise _err(404, "not_found", f"Mission {mission_id!r} not found.")
    res = run_mission(mission_id, actor=actor, store=store)
    _audit(store, actor, "mission.run_result", mission_id, {"ok": bool(res.get("ok")), "status": res.get("status"), "outcome": res.get("outcome")})
    return _jsonable(res)


@router.post("/missions/{mission_id}/approve")
def missions_approve(mission_id: str, body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .missions import approve_mission, get_mission

    store = _store()
    if get_mission(mission_id, store=store) is None:
        raise _err(404, "not_found", f"Mission {mission_id!r} not found.")
    data = _body_dict(body)
    approver = _require_str(data, "approver", max_len=120)
    res = approve_mission(
        mission_id,
        approver=approver,
        note=_optional_str(data, "note", max_len=500) or "",
        scope=_optional_str(data, "scope", max_len=200) or "mission_experiments",
        store=store,
    )
    _audit(store, actor, "mission.approve", mission_id, {"ok": bool(res.get("ok")), "approver": approver})
    return _jsonable(res)


@router.post("/missions/{mission_id}/cancel")
def missions_cancel(mission_id: str, body: dict[str, Any] = Body(default={}), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .missions import cancel_mission, get_mission

    store = _store()
    if get_mission(mission_id, store=store) is None:
        raise _err(404, "not_found", f"Mission {mission_id!r} not found.")
    data = _body_dict(body)
    res = cancel_mission(mission_id, reason=_optional_str(data, "reason", max_len=300) or "", actor=actor, store=store)
    _audit(store, actor, "mission.cancel", mission_id, {"ok": bool(res.get("ok"))})
    return _jsonable(res)


@router.get("/missions/{mission_id}/report")
def missions_report(mission_id: str, format: str = Query("json")) -> Any:
    from .missions import get_mission

    res = get_mission(mission_id, store=_store())
    if res is None:
        raise _err(404, "not_found", f"Mission {mission_id!r} not found.")
    report = res.get("final_report")
    if format == "markdown":
        if not report:
            raise _err(404, "not_found", "Mission has no final report yet; run the mission first.")
        return PlainTextResponse(str(report.get("markdown") or ""), media_type="text/markdown")
    return _jsonable({"mission_id": mission_id, "report": report})


# ---------------------------------------------------------------------------
# Phase 9 — Discovery Network (local evidence-first layer)
# ---------------------------------------------------------------------------


@router.get("/network/overview")
def network_overview_route() -> dict[str, Any]:
    from .network import network_overview

    return _jsonable(network_overview(store=_store()))


@router.get("/network/records")
def network_records(identity_type: str | None = Query(None, max_length=40), goal_id: str | None = Query(None, max_length=80), limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    from .network import IDENTITY_TYPES, list_records

    if identity_type is not None and identity_type not in IDENTITY_TYPES:
        raise _err(400, "validation_error", f"identity_type must be one of: {', '.join(IDENTITY_TYPES)}.")
    return _jsonable({"records": list_records(store=_store(), identity_type=identity_type, goal_id=goal_id, limit=limit)})


@router.get("/network/records/{record_id}")
def network_record_detail(record_id: str) -> dict[str, Any]:
    from .network import get_record

    rec = get_record(record_id, store=_store())
    if rec is None:
        raise _err(404, "not_found", f"Network record {record_id!r} not found.")
    return _jsonable(rec)


@router.post("/network/publish")
def network_publish(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .network import publish_record

    data = _body_dict(body)
    run_id = _optional_str(data, "run_id", max_len=120) or None
    envelope = data.get("certificate_envelope") if isinstance(data.get("certificate_envelope"), dict) else None
    artifact = data.get("certificate_artifact") if isinstance(data.get("certificate_artifact"), dict) else None
    if not run_id and envelope is None and artifact is None:
        raise _err(400, "validation_error", "Provide run_id, certificate_envelope or certificate_artifact.")
    identity_type = _optional_str(data, "identity_type", max_len=40) or "original"
    tags = data.get("tags") or []
    if not isinstance(tags, list) or len(tags) > 12 or any(not isinstance(t, str) or len(t) > 40 for t in tags):
        raise _err(400, "validation_error", "tags must be a list of at most 12 short strings.")
    store = _store()
    res = publish_record(
        run_id=run_id,
        envelope=envelope,
        artifact=artifact,
        title=_optional_str(data, "title", max_len=200) or None,
        description=_optional_str(data, "description", max_len=1200) or "",
        publisher=_optional_str(data, "publisher", max_len=120) or "local-user",
        identity_type=identity_type,
        parent_record_id=_optional_str(data, "parent_record_id", max_len=120) or None,
        supersedes=_optional_str(data, "supersedes", max_len=120) or None,
        tags=tags,
        sign=bool(data.get("sign", True)),
        key_id=_optional_str(data, "key_id", max_len=64) or None,
        store=store,
        actor=actor,
    )
    _audit(store, actor, "network.publish", str((res.get("record") or {}).get("id") or "rejected"), {"ok": bool(res.get("ok")), "identity_type": identity_type, "run_id": run_id})
    return _jsonable(res)


@router.post("/network/records/{record_id}/annotate")
def network_annotate(record_id: str, body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .network import annotate_record

    data = _body_dict(body)
    note = _require_str(data, "note", max_len=2000)
    tags = data.get("tags") or []
    if not isinstance(tags, list) or len(tags) > 8 or any(not isinstance(t, str) or len(t) > 40 for t in tags):
        raise _err(400, "validation_error", "tags must be a list of at most 8 short strings.")
    res = annotate_record(record_id, note=note, author=_optional_str(data, "author", max_len=120) or "local-user", tags=tags, store=_store(), actor=actor)
    if res.get("status") == "not_found":
        raise _err(404, "not_found", f"Network record {record_id!r} not found.")
    _audit(_store(), actor, "network.annotate", record_id, {"ok": bool(res.get("ok"))})
    return _jsonable(res)


@router.post("/network/records/{record_id}/replicate")
def network_replicate(record_id: str, body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .network import get_record, replicate_record

    data = _body_dict(body)
    replicator = _require_str(data, "replicator", max_len=120)
    store = _store()
    if get_record(record_id, store=store) is None:
        raise _err(404, "not_found", f"Network record {record_id!r} not found.")
    res = replicate_record(record_id, replicator=replicator, note=_optional_str(data, "note", max_len=500) or "", store=store, actor=actor)
    _audit(store, actor, "network.replicate", record_id, {"ok": bool(res.get("ok")), "status": res.get("status"), "replicator": replicator})
    return _jsonable(res)


@router.post("/network/records/{record_id}/failure-report")
def network_failure_report(record_id: str, body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .network import report_reproduction_failure

    data = _body_dict(body)
    reason = _require_str(data, "reason", max_len=1200)
    evidence = data.get("evidence") if isinstance(data.get("evidence"), dict) else None
    if evidence is not None and len(json.dumps(evidence, default=str)) > 200_000:
        raise _err(400, "validation_error", "evidence is too large (max 200 KB JSON).")
    store = _store()
    res = report_reproduction_failure(record_id, reason=reason, evidence=evidence, reporter=_optional_str(data, "reporter", max_len=120) or "local-user", store=store, actor=actor)
    if res.get("status") == "not_found":
        raise _err(404, "not_found", f"Network record {record_id!r} not found.")
    _audit(store, actor, "network.reproduction_failure", record_id, {"ok": bool(res.get("ok")), "reporter": data.get("reporter") or "local-user"})
    return _jsonable(res)


@router.get("/network/records/{record_id}/related")
def network_related(record_id: str, limit: int = Query(10, ge=1, le=50)) -> dict[str, Any]:
    from .network import related_discoveries

    res = related_discoveries(record_id, store=_store(), limit=limit)
    if res.get("status") == "not_found":
        raise _err(404, "not_found", f"Network record {record_id!r} not found.")
    return _jsonable(res)


@router.get("/network/records/{record_id}/lineage")
def network_lineage(record_id: str) -> dict[str, Any]:
    from .network import component_lineage

    res = component_lineage(record_id, store=_store())
    if res.get("status") == "not_found":
        raise _err(404, "not_found", f"Network record {record_id!r} not found.")
    return _jsonable(res)


@router.post("/network/inspect")
def network_inspect(body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    from .cert_verify import verify_certificate_document
    from .network import inspect_certificate

    data = _body_dict(body)
    record_id = _optional_str(data, "record_id", max_len=120) or None
    if record_id:
        res = inspect_certificate(record_id=record_id, store=_store())
        if res.get("status") == "not_found":
            raise _err(404, "not_found", f"Network record {record_id!r} not found.")
        return _jsonable(res)
    document = data.get("document")
    if not isinstance(document, dict):
        raise _err(400, "validation_error", "Provide record_id or a certificate document.")
    return _jsonable(verify_certificate_document(document, require_signature=bool(data.get("require_signature", False)), revalidate=bool(data.get("revalidate", False))))


@router.get("/network/export")
def network_export(record_ids: list[str] | None = Query(None)) -> dict[str, Any]:
    from .network import export_exchange_bundle

    return _jsonable(export_exchange_bundle(record_ids=record_ids, store=_store()))


@router.post("/network/import")
def network_import(body: dict[str, Any] = Body(...), actor: str = Depends(_write_actor)) -> dict[str, Any]:
    from .network import import_exchange_bundle

    data = _body_dict(body)
    bundle = data["bundle"] if isinstance(data.get("bundle"), dict) and "schema" not in data else data
    store = _store()
    res = import_exchange_bundle(bundle, store=store, actor=actor)
    _audit(store, actor, "network.import", "bundle", {"ok": bool(res.get("ok")), "imported": len(res.get("imported") or []), "errors": len(res.get("errors") or [])})
    return _jsonable(res)


# ---------------------------------------------------------------------------
# Audit log (secret-free)
# ---------------------------------------------------------------------------


@router.get("/audit")
def audit_events(request: Request, limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    _read_guard(request)
    return _jsonable({"events": _store().list_audit_events(limit=limit)})


__all__ = ["router"]
