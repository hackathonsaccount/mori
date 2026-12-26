"""FastAPI application: discovery streaming, capability catalogue, proof runs, benchmark."""

from __future__ import annotations

import asyncio
import json
import queue as _queue_mod  # noqa: F401 - kept for type parity in older clients
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from .catalog import build_catalog, component_detail
from .benchmark.methodology import coverage_manifest
from .certificates import build_certificate_artifact, verify_certificate
from .core import REGISTRY
from .generalisation import evaluate_generalisation, extract_verified_plan
from .observability import build_search_diagnostics
from .goals import GOALS, GOAL_ORDER, goal_summary, get_goal, match_goal, resolve_goal, resolve_goal_order
from .hypotheses import hypothesis_catalog
from .json_safe import sanitize_json
from .studio_open import (
    activate_component_registration,
    open_studio_catalog,
    submit_component_definition,
    validate_component_definition,
)
from .pipeline import DiscoveryCancelled, run_discovery
from .planner import discover as planner_discover
from .storage import RunStore, default_store
from .studio_core import (
    attach_studio_fields,
    compare_runs,
    predict_counterfactual,
    replay_events,
    reproduce_compare,
)
from .studio_exports import certificate_html, certificate_markdown, certificate_report, repro_bundle
from .studio_library import (
    atlas_entries,
    build_challenges,
    build_connections,
    failed_archive,
    lineage_for_run,
)

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_DIR = ROOT / "benchmark" / "results"
FRONTEND_DIST = ROOT / "frontend" / "dist"

app = FastAPI(
    title="MORI — Discover what becomes possible.",
    description="Latent-affordance capability discovery with necessity certificates.",
    version=__version__,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _store() -> RunStore:
    return default_store()


def _sse(event: str, payload: Any) -> str:
    data = json.dumps(sanitize_json(payload), ensure_ascii=False, allow_nan=False)
    return f"event: {event}\ndata: {data}\n\n"


# ---------------------------------------------------------------------------
# Health / areas
# ---------------------------------------------------------------------------


@app.get("/api/health")
def health() -> dict[str, Any]:
    catalog_stats = build_catalog()["stats"]
    store = _store()
    return sanitize_json(
        {
            "status": "ok",
            "name": "MORI",
            "tagline": "Discover what becomes possible.",
            "version": __version__,
            "components": len(REGISTRY),
            "operators": len(REGISTRY.operators(include_latent=True)),
            "latent_roles": catalog_stats["latent_roles"],
            "goals": list(GOAL_ORDER),
            "runs_stored": store.count(),
            "benchmark_available": (BENCHMARK_DIR / "latest.json").exists(),
            "frontend_built": (FRONTEND_DIST / "index.html").exists(),
        }
    )


@app.get("/api/goals")
def goals() -> dict[str, Any]:
    return {"goals": [goal_summary(get_goal(g)) for g in GOAL_ORDER]}


@app.get("/api/goals/{goal_id}")
def goal_detail(goal_id: str) -> dict[str, Any]:
    if goal_id not in GOALS:
        raise HTTPException(status_code=404, detail=f"Unknown goal: {goal_id}")
    return goal_summary(get_goal(goal_id))


class MatchRequest(BaseModel):
    prompt: str = Field("", max_length=2000)


@app.post("/api/match")
def match(body: MatchRequest) -> dict[str, Any]:
    return match_goal(body.prompt).to_dict()


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------


@app.get("/api/catalog")
def catalog() -> dict[str, Any]:
    return build_catalog()


@app.get("/api/hypotheses")
def hypotheses_catalog() -> dict[str, Any]:
    """Autonomous latent-capability hypotheses generated from component information."""
    return sanitize_json(hypothesis_catalog(REGISTRY, GOALS))


@app.get("/api/components/{component_id}")
def component(component_id: str) -> dict[str, Any]:
    detail = component_detail(component_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"Unknown component: {component_id}")
    return detail


# ---------------------------------------------------------------------------
# Discovery (sync + SSE)
# ---------------------------------------------------------------------------


class DiscoverRequest(BaseModel):
    prompt: str | None = Field(None, max_length=2000)
    goal_id: str | None = None
    exclude_components: list[str] = Field(default_factory=list, max_length=20)
    include_latent: bool = True
    max_candidates: int = Field(10, ge=1, le=20)


def _validate_excludes(exclude_components: list[str]) -> list[str]:
    cleaned = list(dict.fromkeys(c.strip() for c in exclude_components if isinstance(c, str) and c.strip()))
    if len(cleaned) > 20:
        raise HTTPException(status_code=400, detail="At most 20 components can be removed in one counterfactual")
    known = {c["id"] for c in build_catalog()["components"]}
    unknown = [c for c in cleaned if c not in known]
    if unknown:
        raise HTTPException(status_code=400, detail=f"Unknown component(s): {', '.join(unknown)}. They are not in the declared library.")
    return cleaned


@app.post("/api/discover")
def discover_sync(body: DiscoverRequest) -> dict[str, Any]:
    match: dict[str, Any] | None = None
    goal_id = body.goal_id
    excluded = _validate_excludes(body.exclude_components)
    if goal_id is None:
        if not body.prompt:
            raise HTTPException(status_code=400, detail="Provide either prompt or goal_id")
        m = match_goal(body.prompt)
        match = m.to_dict()
        if m.goal_id is None:
            return {"status": "unsupported", "match": match, "run": None}
        goal_id = m.goal_id
    if goal_id not in GOALS:
        raise HTTPException(status_code=404, detail=f"Unknown goal: {goal_id}")
    if match is None and body.prompt:
        m = match_goal(body.prompt)
        if m.goal_id == goal_id:
            match = m.to_dict()
    goal = get_goal(goal_id)
    run = run_discovery(
        goal_id,
        request=(body.prompt or goal.question).strip(),
        exclude_components=excluded,
        include_latent=body.include_latent,
        max_candidates=body.max_candidates,
        match=match,
    )
    run = attach_studio_fields(run, match=match)
    _store().save_run(run)
    return sanitize_json({"status": "ok", "match": match, "run": run})


@app.get("/api/discover/stream")
async def discover_stream(
    request: Request,
    prompt: str | None = Query(None, max_length=2000),
    goal_id: str | None = Query(None),
    exclude: list[str] = Query(default_factory=list),
    include_latent: bool = Query(True),
    max_candidates: int = Query(10, ge=1, le=20),
) -> StreamingResponse:
    loop = asyncio.get_running_loop()
    match_payload: dict[str, Any] | None = None
    resolved_goal_id = goal_id
    exclude = _validate_excludes(exclude)

    if resolved_goal_id is None:
        if not prompt:
            raise HTTPException(status_code=400, detail="Provide either prompt or goal_id")
        m = match_goal(prompt)
        match_payload = m.to_dict()
        if m.goal_id is None:
            async def unsupported_stream():
                yield _sse("unsupported", {"type": "unsupported", "match": match_payload})
                yield _sse("done", {"type": "done", "status": "unsupported"})

            return StreamingResponse(
                unsupported_stream(),
                media_type="text/event-stream",
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )
        resolved_goal_id = m.goal_id
    elif resolved_goal_id not in GOALS:
        raise HTTPException(status_code=404, detail=f"Unknown goal: {resolved_goal_id}")
    elif prompt:
        m = match_goal(prompt)
        if m.goal_id == resolved_goal_id:
            match_payload = m.to_dict()

    goal = get_goal(resolved_goal_id)
    run_request = (prompt or goal.question).strip()
    event_queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
    cancelled = threading.Event()

    def emit(event: dict[str, Any]) -> None:
        try:
            loop.call_soon_threadsafe(event_queue.put_nowait, event)
        except RuntimeError:
            pass

    def worker() -> None:
        try:
            run = run_discovery(
                resolved_goal_id,
                request=run_request,
                exclude_components=list(exclude),
                include_latent=include_latent,
                max_candidates=max_candidates,
                match=match_payload,
                on_event=emit,
                should_cancel=cancelled.is_set,
            )
            run = attach_studio_fields(run, match=match_payload)
            _store().save_run(run)
            emit(
                {
                    "type": "result",
                    "match": match_payload,
                    "run": run,
                    "t_ms": run.get("timings", {}).get("total_ms"),
                }
            )
        except DiscoveryCancelled:
            pass
        except Exception as exc:  # noqa: BLE001
            emit({"type": "error", "error": f"{type(exc).__name__}: {exc}"})
        finally:
            cancelled.set()
            try:
                loop.call_soon_threadsafe(event_queue.put_nowait, None)
            except RuntimeError:
                pass

    threading.Thread(target=worker, name=f"mori-discover-{resolved_goal_id}", daemon=True).start()

    async def event_stream():
        try:
            yield _sse("open", {"type": "open", "goal_id": resolved_goal_id, "exclude": list(exclude), "include_latent": include_latent})
            while True:
                if await request.is_disconnected():
                    cancelled.set()
                    break
                try:
                    event = await asyncio.wait_for(event_queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                if event is None:
                    break
                yield _sse(event.get("type", "message"), event)
                if event.get("type") in ("result", "error"):
                    break
        except asyncio.CancelledError:
            cancelled.set()
            raise
        finally:
            cancelled.set()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


# ---------------------------------------------------------------------------
# Runs
# ---------------------------------------------------------------------------


def _get_run_or_404(run_id: str) -> dict[str, Any]:
    run = _store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    return run


def _enriched_run(run_id: str) -> dict[str, Any]:
    return attach_studio_fields(_get_run_or_404(run_id))


@app.get("/api/runs")
def runs(limit: int = Query(20, ge=1, le=100), goal_id: str | None = None) -> dict[str, Any]:
    return {"runs": _store().list_runs(limit=limit, goal_id=goal_id)}


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict[str, Any]:
    return sanitize_json(_enriched_run(run_id))


# ---------------------------------------------------------------------------
# Discovery Studio: interpretation, DNA, replay, lineage, exports, reproduce
# ---------------------------------------------------------------------------


@app.get("/api/runs/{run_id}/interpretation")
def run_interpretation(run_id: str) -> dict[str, Any]:
    return sanitize_json(_enriched_run(run_id)["interpretation"])


@app.get("/api/runs/{run_id}/dna")
def run_dna(run_id: str) -> dict[str, Any]:
    return sanitize_json(_enriched_run(run_id)["dna"])


@app.get("/api/runs/{run_id}/replay")
def run_replay(run_id: str) -> dict[str, Any]:
    return sanitize_json(replay_events(_enriched_run(run_id)))


@app.get("/api/runs/{run_id}/lineage")
def run_lineage(run_id: str) -> dict[str, Any]:
    run = _enriched_run(run_id)
    others = _store().list_full_runs(limit=300)
    return sanitize_json(lineage_for_run(run, others))


@app.get("/api/runs/{run_id}/certificate")
def run_certificate(
    run_id: str,
    format: str = Query("json", pattern="^(json|markdown|html)$"),
    download: bool = Query(False),
) -> Response:
    run = _enriched_run(run_id)
    report = certificate_report(run)
    if format == "markdown":
        content, media, ext = certificate_markdown(report), "text/markdown; charset=utf-8", "md"
    elif format == "html":
        content, media, ext = certificate_html(report), "text/html; charset=utf-8", "html"
    else:
        content, media, ext = json.dumps(sanitize_json(report), indent=2, ensure_ascii=False), "application/json", "json"
    headers = {"Content-Disposition": f'attachment; filename="mori-certificate-{run_id}.{ext}"'} if download else {}
    return Response(content=content, media_type=media, headers=headers)


@app.get("/api/runs/{run_id}/certificate-artifact")
def run_certificate_artifact(run_id: str) -> dict[str, Any]:
    run = _enriched_run(run_id)
    try:
        artifact = build_certificate_artifact(run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return sanitize_json(artifact)


@app.post("/api/runs/{run_id}/verify-certificate")
def run_verify_certificate(
    run_id: str,
    revalidate: bool = Query(False),
) -> dict[str, Any]:
    """Independently verify the certificate artifact for a stored run.

    The verifier does not trust the planner or the stored certificate claims;
    it recomputes checks from raw evidence against the current registry,
    goal identity and MORI version. Optional ``revalidate=true`` re-executes
    the plan in a fresh isolated worker and re-judges every case.
    """
    run = _get_run_or_404(run_id)
    try:
        artifact = build_certificate_artifact(run)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    verification = verify_certificate(artifact, registry=REGISTRY, revalidate=revalidate)
    run["certificate_verification"] = verification
    run["certificate_artifact_digest"] = artifact.get("artifact_digest")
    _store().save_run(run)
    return sanitize_json(
        {
            "run_id": run_id,
            "artifact": artifact,
            "verification": verification,
        }
    )


# ---------------------------------------------------------------------------
# Search diagnostics, execution observability, Open Studio
# ---------------------------------------------------------------------------


@app.get("/api/search-diagnostics")
def search_diagnostics(
    goal_id: str = Query(..., max_length=80),
    include_latent: bool = Query(True),
    exclude: list[str] = Query(default_factory=list),
) -> dict[str, Any]:
    """Run the typed planner only (no execution) and return search diagnostics."""
    try:
        goal = resolve_goal(goal_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Unknown goal: {goal_id}") from exc
    excluded = _validate_excludes(list(exclude))
    result = planner_discover(
        REGISTRY,
        goal.inputs,
        goal.outputs,
        include_latent=include_latent,
        excluded_ops=excluded,
    )
    diagnostics = build_search_diagnostics(
        result,
        REGISTRY,
        goal_inputs=goal.inputs,
        goal_outputs=goal.outputs,
    )
    return sanitize_json(
        {
            "goal_id": goal.id,
            "include_latent": include_latent,
            "excluded_components": excluded,
            "candidates": [
                {
                    "sequence": list(c.sequence),
                    "node_count": c.node_count,
                    "latent_ops": list(c.latent_ops),
                    "cost_units": c.cost_units,
                    "pre_score": c.pre_score,
                }
                for c in result.candidates
            ],
            "diagnostics": diagnostics,
        }
    )


@app.get("/api/runs/{run_id}/observability")
def run_observability(run_id: str) -> dict[str, Any]:
    run = _enriched_run(run_id)
    obs = run.get("observability")
    if not isinstance(obs, dict):
        return {
            "run_id": run_id,
            "available": False,
            "schema": "mori.observability.v1",
            "message": "This stored run predates MORI 2.0 observability recording; fields are unavailable rather than reconstructed from guesses.",
        }
    return sanitize_json({"run_id": run_id, "available": True, **obs})


@app.get("/api/open-studio")
def open_studio() -> dict[str, Any]:
    """List validated declarative registrations and the Open Studio trust boundary."""
    return sanitize_json(open_studio_catalog(_store(), registry=REGISTRY))


class OpenStudioSubmitRequest(BaseModel):
    definition: dict[str, Any]


@app.post("/api/open-studio/validate")
def open_studio_validate(body: OpenStudioSubmitRequest) -> dict[str, Any]:
    """Validate a declarative component definition without storing or executing it."""
    existing = {rec.get("registration_id") or rec.get("id") for rec in _store().list_component_registrations()}
    result = validate_component_definition(body.definition, registry=REGISTRY, existing_ids=existing)
    return sanitize_json(result)


@app.post("/api/open-studio/registrations")
def open_studio_submit(body: OpenStudioSubmitRequest) -> dict[str, Any]:
    """Validate and store a declarative definition as unregistered/non-executable."""
    result = submit_component_definition(body.definition, store=_store(), registry=REGISTRY)
    if not result.get("ok"):
        raise HTTPException(status_code=422, detail={"errors": result.get("errors", []), "warnings": result.get("warnings", [])})
    return sanitize_json(result)


@app.get("/api/open-studio/registrations")
def open_studio_registrations() -> dict[str, Any]:
    records = _store().list_component_registrations()
    return sanitize_json({"schema": "mori.open_studio.v1", "registrations": records, "count": len(records)})


@app.get("/api/open-studio/registrations/{registration_id}")
def open_studio_registration(registration_id: str) -> dict[str, Any]:
    rec = _store().get_component_registration(registration_id)
    if rec is None:
        raise HTTPException(status_code=404, detail=f"Unknown component registration: {registration_id}")
    return sanitize_json(rec)


@app.post("/api/open-studio/registrations/{registration_id}/activate")
def open_studio_activate(registration_id: str) -> dict[str, Any]:
    """Attempt trusted activation. JSON requests cannot supply code or a callable."""
    if _store().get_component_registration(registration_id) is None:
        raise HTTPException(status_code=404, detail=f"Unknown component registration: {registration_id}")
    try:
        result = activate_component_registration(registration_id, store=_store(), registry=REGISTRY)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return sanitize_json(result)


# ---------------------------------------------------------------------------
# Generalisation / methodology
# ---------------------------------------------------------------------------


class GeneralisationRequest(BaseModel):
    goal_id: str | None = None
    run_id: str | None = None
    plan: dict[str, Any] | None = None
    include_perturbation: bool = True
    include_transfer: bool = True


def _run_generalisation(
    *,
    goal_id: str | None,
    plan: dict[str, Any] | None,
    include_perturbation: bool = True,
    include_transfer: bool = True,
) -> dict[str, Any]:
    if not goal_id:
        raise HTTPException(status_code=422, detail="goal_id is required")
    return sanitize_json(
        evaluate_generalisation(
            goal_id,
            plan,
            registry=REGISTRY,
            include_perturbation=include_perturbation,
            include_transfer=include_transfer,
        )
    )


@app.get("/api/methodology")
def methodology() -> dict[str, Any]:
    """Recomputed benchmark coverage/provenance metadata (never hand-entered totals)."""
    return sanitize_json(coverage_manifest())


@app.get("/api/goals-extended")
def goals_extended() -> dict[str, Any]:
    """All declared goal summaries (core + extended benchmark suite)."""
    return sanitize_json(
        {
            "core_goal_ids": list(GOAL_ORDER),
            "goals": [goal_summary(resolve_goal(g)) for g in resolve_goal_order()],
        }
    )


@app.post("/api/generalisation/evaluate")
def generalisation_evaluate(body: GeneralisationRequest) -> dict[str, Any]:
    """Evaluate a plan on declared splits, fresh perturbations and typed sibling goals."""
    plan = body.plan
    goal_id = body.goal_id
    if plan is None and body.run_id:
        run = _get_run_or_404(body.run_id)
        plan = extract_verified_plan(run)
        if plan is None:
            raise HTTPException(status_code=422, detail="Stored run has no verified plan to evaluate")
        goal_id = goal_id or run.get("goal_id")
    if not isinstance(plan, dict) or not isinstance(plan.get("nodes"), list):
        raise HTTPException(status_code=422, detail="Provide a run_id with a verified plan or a declarative plan object")
    if not goal_id:
        raise HTTPException(status_code=422, detail="goal_id is required when evaluating a raw plan")
    try:
        resolve_goal(goal_id)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=404, detail=f"Unknown goal: {goal_id}") from exc
    return _run_generalisation(
        goal_id=goal_id,
        plan=plan,
        include_perturbation=body.include_perturbation,
        include_transfer=body.include_transfer,
    )


@app.post("/api/runs/{run_id}/generalisation")
def run_generalisation(
    run_id: str,
    include_perturbation: bool = Query(True),
    include_transfer: bool = Query(True),
) -> dict[str, Any]:
    """Evaluate the stored run's verified plan; never estimates unavailable components."""
    run = _enriched_run(run_id)
    plan = extract_verified_plan(run)
    if plan is None:
        raise HTTPException(status_code=422, detail="Stored run has no verified plan to evaluate")
    result = _run_generalisation(
        goal_id=run.get("goal_id"),
        plan=plan,
        include_perturbation=include_perturbation,
        include_transfer=include_transfer,
    )
    run["generalisation"] = result
    _store().save_run(run)
    return result


@app.get("/api/runs/{run_id}/bundle")
def run_bundle(run_id: str) -> Response:
    run = _enriched_run(run_id)
    bundle = sanitize_json(repro_bundle(run))
    content = json.dumps(bundle, indent=2, ensure_ascii=False)
    return Response(
        content=content,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="mori-repro-{run_id}.json"'},
    )


@app.post("/api/runs/{run_id}/reproduce")
def run_reproduce(run_id: str) -> dict[str, Any]:
    original = _enriched_run(run_id)
    fresh = run_discovery(
        original["goal_id"],
        request=original.get("request") or get_goal(original["goal_id"]).question,
        exclude_components=list(original.get("excluded_components") or []),
        include_latent=bool(original.get("include_latent", True)),
    )
    fresh = attach_studio_fields(fresh)
    _store().save_run(fresh)
    comparison = reproduce_compare(original, fresh)
    return sanitize_json(
        {
            "original_run_id": run_id,
            "fresh_run": fresh,
            "comparison": comparison,
        }
    )


class AnnotationRequest(BaseModel):
    starred: bool | None = None
    note: str | None = Field(None, max_length=4000)
    tags: list[str] | None = Field(None, max_length=20)


@app.get("/api/runs/{run_id}/annotation")
def get_annotation(run_id: str) -> dict[str, Any]:
    _get_run_or_404(run_id)
    ann = _store().get_annotation(run_id)
    return ann or {"run_id": run_id, "starred": False, "note": "", "tags": [], "updated_at": None}


@app.put("/api/runs/{run_id}/annotation")
def put_annotation(run_id: str, body: AnnotationRequest) -> dict[str, Any]:
    _get_run_or_404(run_id)
    if body.tags is not None:
        for t in body.tags:
            if len(str(t)) > 40:
                raise HTTPException(status_code=400, detail="Each tag must be at most 40 characters")
    return sanitize_json(_store().set_annotation(run_id, starred=body.starred, note=body.note, tags=body.tags))


# ---------------------------------------------------------------------------
# Atlas, connections, challenges, failed archive
# ---------------------------------------------------------------------------


@app.get("/api/atlas")
def atlas(
    q: str | None = Query(None, max_length=200),
    classification: str | None = Query(None, max_length=40),
    goal_id: str | None = Query(None, max_length=40),
    starred: bool | None = Query(None),
) -> dict[str, Any]:
    all_runs = _store().list_full_runs(limit=300)
    notes = _store().all_annotations()
    payload = atlas_entries(all_runs, notes)
    entries = payload["entries"]
    if q:
        needle = q.strip().lower()
        entries = [
            e
            for e in entries
            if needle in " ".join(
                [
                    e.get("name") or "",
                    e.get("description") or "",
                    e.get("request") or "",
                    " ".join(e.get("tags") or []),
                    " ".join(e["architecture"].get("component_names") or []),
                    e["architecture"].get("sequence") and " ".join(e["architecture"]["sequence"]) or "",
                ]
            ).lower()
        ]
    if classification:
        entries = [e for e in entries if e.get("classification") == classification]
    if goal_id:
        entries = [e for e in entries if e.get("goal_id") == goal_id]
    if starred is not None:
        entries = [e for e in entries if bool(e.get("starred")) == starred]
    return sanitize_json({"entries": entries, "stats": payload["stats"], "total": payload["total"], "filtered": len(entries)})


@app.put("/api/annotations/{run_id}")
def put_annotation_alias(run_id: str, body: AnnotationRequest) -> dict[str, Any]:
    return put_annotation(run_id, body)


@app.get("/api/connections")
def connections() -> dict[str, Any]:
    return sanitize_json(build_connections())


@app.get("/api/archive/failed")
def archive_failed() -> dict[str, Any]:
    return sanitize_json(failed_archive(_store().list_full_runs(limit=300)))


@app.get("/api/challenges")
def challenges() -> dict[str, Any]:
    return sanitize_json(build_challenges(_store().list_full_runs(limit=300)))


# ---------------------------------------------------------------------------
# Counterfactual Laboratory
# ---------------------------------------------------------------------------


class CounterfactualPredictRequest(BaseModel):
    run_id: str
    exclude_components: list[str] = Field(default_factory=list, max_length=20)
    include_latent: bool = True


@app.post("/api/counterfactual/predict")
def counterfactual_predict(body: CounterfactualPredictRequest) -> dict[str, Any]:
    run = _enriched_run(body.run_id)
    excluded = _validate_excludes(body.exclude_components)
    return sanitize_json(predict_counterfactual(run, excluded, body.include_latent))


class CounterfactualCompareRequest(BaseModel):
    a_run_id: str
    b_run_id: str


@app.post("/api/counterfactual/compare")
def counterfactual_compare(body: CounterfactualCompareRequest) -> dict[str, Any]:
    a = _enriched_run(body.a_run_id)
    b = _enriched_run(body.b_run_id)
    return sanitize_json(compare_runs(a, b))


class CounterfactualRequest(BaseModel):
    base_run_id: str | None = None
    goal_id: str | None = None
    prompt: str | None = Field(None, max_length=2000)
    exclude_components: list[str] = Field(default_factory=list, max_length=20)
    include_latent: bool = True
    max_candidates: int = Field(10, ge=1, le=20)


@app.post("/api/counterfactual")
def counterfactual_run(body: CounterfactualRequest) -> dict[str, Any]:
    base: dict[str, Any] | None = None
    if body.base_run_id:
        base = _enriched_run(body.base_run_id)
        base = attach_studio_fields(base)
    goal_id = body.goal_id or (base.get("goal_id") if base else None)
    if not goal_id:
        raise HTTPException(status_code=400, detail="Provide base_run_id or goal_id")
    if goal_id not in GOALS:
        raise HTTPException(status_code=404, detail=f"Unknown goal: {goal_id}")
    excluded = _validate_excludes(body.exclude_components)
    if not excluded and body.include_latent:
        raise HTTPException(status_code=400, detail="Choose at least one component to remove, or disable latent roles for an advertised-only experiment.")
    request = (body.prompt or (base.get("request") if base else None) or get_goal(goal_id).question).strip()
    run = run_discovery(
        goal_id,
        request=request,
        exclude_components=excluded,
        include_latent=body.include_latent,
        max_candidates=body.max_candidates,
    )
    run = attach_studio_fields(run)
    _store().save_run(run)
    comparison = compare_runs(base, run) if base else None
    return sanitize_json(
        {
            "status": "ok",
            "run": run,
            "baseline_run_id": base.get("id") if base else None,
            "comparison": comparison,
        }
    )


# ---------------------------------------------------------------------------
# Benchmark
# ---------------------------------------------------------------------------


@app.get("/api/benchmark")
def benchmark() -> dict[str, Any]:
    latest = BENCHMARK_DIR / "latest.json"
    if not latest.exists():
        return {
            "available": False,
            "message": "The benchmark has not been run yet. Run `uv run mori benchmark` to produce real results.",
        }
    try:
        data = json.loads(latest.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "message": f"Benchmark results could not be read: {exc}"}
    report_path = BENCHMARK_DIR / "REPORT.md"
    data["available"] = True
    data["report_markdown_available"] = report_path.exists()
    return sanitize_json(data)


@app.get("/api/benchmark/report")
def benchmark_report() -> PlainTextResponse:
    report_path = BENCHMARK_DIR / "REPORT.md"
    if not report_path.exists():
        raise HTTPException(status_code=404, detail="Benchmark report not found")
    return PlainTextResponse(report_path.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8")


@app.get("/api/benchmark/raw")
def benchmark_raw() -> FileResponse:
    latest = BENCHMARK_DIR / "latest.json"
    if not latest.exists():
        raise HTTPException(status_code=404, detail="Benchmark results not found")
    return FileResponse(latest, media_type="application/json", filename="mori-benchmark-latest.json")


# ---------------------------------------------------------------------------
# Meta / method
# ---------------------------------------------------------------------------


@app.get("/api/method")
def method() -> dict[str, Any]:
    return {
        "tagline": "Discover what becomes possible.",
        "definition": (
            "A capability is certified as emergent relative to the declared component library when a synthesised "
            "composition passes visible, held-out and adversarial validation; no single operator binds the raw inputs "
            "to the goal outputs; no advertised-only composition survives validation; every component used by the "
            "verified plan is necessary under leave-one-out ablation; and the result reproduces bit-for-bit in a fresh "
            "isolated worker, while the validator rejects deliberately corrupted outputs."
        ),
        "not_claimed": [
            "Not world-first novelty: emergence is always relative to the declared library.",
            "Not general natural-language understanding: the entry point matches four formal goal contracts.",
            "Not neural program synthesis: the engine searches a typed operator space; any LLM baseline is measured separately.",
            "Not unrestricted code execution: plans are declarative DAGs of registered operators run in a guarded worker.",
        ],
        "pipeline": [
            {"id": "decompose", "title": "Decompose", "text": "Match the request to a formal goal contract (typed inputs, outputs, proof obligation). Unsupported requests are refused."},
            {"id": "search", "title": "Search", "text": "Best-first search over bindings of surface and latent operators, with additive relaxation and capability-dominance pruning."},
            {"id": "synthesise", "title": "Synthesise", "text": "Bind operators into a declarative dataflow DAG, exposing the latent functional form and its assumptions."},
            {"id": "execute", "title": "Execute & validate", "text": "Run every candidate over visible, held-out and adversarial cases in a fresh sandboxed worker; validate with independent oracles, never the plan's own certificate."},
            {"id": "adversarial", "title": "Adversarial proof", "text": "Check singletons, advertised-only closure, fresh-worker hash reproducibility, and validator quality with mutated outputs."},
            {"id": "certify", "title": "Certify", "text": "Leave-one-out ablation of every component; classify as latent, composed, or no viable capability; issue a necessity certificate."},
        ],
        "classification": {
            "latent": "A verified plan exists, uses a latent affordance, no surface-only plan or singleton survives, every component is essential, and the run reproduces.",
            "composed": "A verified plan exists that uses only advertised contracts (or a surface-only verified plan exists). No necessity-of-latent claim is made.",
            "no_viable_capability": "No candidate plan survived validation. Rejections are reported with concrete counterexamples.",
        },
        "evidence_levels": {
            "note": "KNOWN, COMPOSED, EMERGENT and VERIFIED are separate claims and are never used interchangeably.",
            "known": "Achievable by a single existing component/operator; tested by the singleton search. KNOWN can coexist with VERIFIED.",
            "composed": "Produced by a verified combination of advertised component contracts. Makes no latent-necessity claim.",
            "emergent": "Relative to the declared library: a verified plan relies on a latent affordance, no advertised-only composition survives, and every used component is essential under leave-one-out ablation, with fresh-worker reproducibility and a mutation-audited validator.",
            "verified": "The candidate plan passed every recorded visible, held-out and adversarial case in independent validation. VERIFIED is orthogonal to COMPOSED/EMERGENT.",
        },
        "reasoning_separation": {
            "reasoning_layer": "Deterministic local goal interpretation, requirement decomposition and explanation. It may describe the contract and suggest hypotheses; it never executes or certifies a capability.",
            "deterministic_engine": "Typed best-first search, type unification, constraint checks, candidate ranking, execution sandbox and adversarial proof lab. No AI output is used as validation evidence.",
            "proof_lab": "Independent goal oracles, fresh isolated worker execution, mutation audit, reproducibility replay, singleton/advertised-only closure and leave-one-out ablation produce the certificate.",
            "rule": "No model certifies its own output and no unrestricted generated code is executed: plans are declarative DAGs of registered deterministic operators.",
        },
        "studio_features": [
            "Discovery Studio: goal space, requirement map, interactive capability landscape, candidate science cards and evidence views.",
            "Discovery DNA: deterministic visual fingerprint of a recorded discovery and its construction decisions.",
            "Discovery Replay: play/pause/step/scrub timeline built only from recorded stage and log events.",
            "Counterfactual Laboratory: prediction clearly separated from real re-executed experiments; multi-component removal and advertised-only search.",
            "Discovery Atlas: searchable, sortable, comparable library with annotations persisted in SQLite.",
            "Discovery Lineage: structural relationships between recorded experiments, not claims of scientific lineage.",
            "Unexpected Connections: explicitly labelled hypotheses derived from declared contracts only.",
            "Proof Certificates: JSON, Markdown and printable HTML reports plus reproducibility bundles and one-click re-verification.",
            "Failed Discovery Archive: rejected candidates and counterfactual failures preserved with counterexamples and next steps.",
            "Discovery Challenges: goal-based challenges whose progress is computed from real stored runs.",
        ],
        "references": [
            {"title": "ToolLLM: Facilitating Large Language Models to Master 16000+ Real-world APIs", "venue": "ICLR 2024", "url": "https://arxiv.org/abs/2307.16789"},
            {"title": "AFlow: Automating Agentic Workflow Generation", "venue": "ICLR 2025", "url": "https://arxiv.org/abs/2410.10762"},
            {"title": "Automated Design of Agentic Systems", "venue": "ICLR 2025", "url": "https://arxiv.org/abs/2408.08435"},
            {"title": "Mathematical discoveries from program search with large language models (FunSearch)", "venue": "Nature 625, 468–475 (2024)", "url": "https://www.nature.com/articles/s41586-023-06924-6"},
            {"title": "LLM+P: Empowering Large Language Models with Optimal Planning Proficiency", "venue": "arXiv 2304.11477 (2023)", "url": "https://arxiv.org/abs/2304.11477"},
            {"title": "A Survey on Automated Web Service Composition", "venue": "Rao & Su", "url": "https://doi.org/10.1007/978-3-642-16132-2_19"},
            {"title": "SEMAPLAN: Combining Planning with Semantic Matching to Achieve Web Service Composition", "venue": "ICAPS 2006", "url": "https://ojs.aaai.org/index.php/ICAPS/article/view/13355"},
            {"title": "Model Context Protocol Specification", "venue": "2025-06-18", "url": "https://modelcontextprotocol.io/specification/2025-06-18"},
            {"title": "SyGuS: Syntax-Guided Synthesis", "venue": "sygus-org.github.io", "url": "https://sygus-org.github.io/"},
        ],
    }


# ---------------------------------------------------------------------------
# MORI 3.0 router — must be included before the frontend catch-all below.
# ---------------------------------------------------------------------------

from .api_v3 import router as mori3_router  # noqa: E402

app.include_router(mori3_router)


# ---------------------------------------------------------------------------
# Static frontend (built assets) — keep this catch-all last
# ---------------------------------------------------------------------------


@app.get("/{full_path:path}", include_in_schema=False)
async def frontend(full_path: str) -> Any:
    if full_path.startswith("api/") or full_path == "api":
        raise HTTPException(status_code=404, detail="Unknown API route")
    dist = FRONTEND_DIST
    if not dist.exists() or not (dist / "index.html").exists():
        return JSONResponse(
            {
                "name": "MORI",
                "tagline": "Discover what becomes possible.",
                "api": "/docs",
                "frontend": "not built yet — run `cd frontend && npm run build`",
            }
        )
    dist_root = dist.resolve()
    if full_path:
        candidate = (dist / full_path).resolve()
        try:
            candidate.relative_to(dist_root)
        except ValueError:
            raise HTTPException(status_code=404, detail="Not found")
        if candidate.is_file():
            return FileResponse(candidate)
    return FileResponse(dist_root / "index.html")
