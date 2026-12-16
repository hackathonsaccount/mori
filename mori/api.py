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
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from .catalog import build_catalog, component_detail
from .core import REGISTRY
from .goals import GOALS, GOAL_ORDER, goal_summary, get_goal, match_goal
from .json_safe import sanitize_json
from .pipeline import DiscoveryCancelled, run_discovery
from .storage import RunStore, default_store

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
    exclude_components: list[str] = Field(default_factory=list)


@app.post("/api/discover")
def discover_sync(body: DiscoverRequest) -> dict[str, Any]:
    match: dict[str, Any] | None = None
    goal_id = body.goal_id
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
        exclude_components=body.exclude_components,
    )
    _store().save_run(run)
    return sanitize_json({"status": "ok", "match": match, "run": run})


@app.get("/api/discover/stream")
async def discover_stream(
    request: Request,
    prompt: str | None = Query(None, max_length=2000),
    goal_id: str | None = Query(None),
    exclude: list[str] = Query(default_factory=list),
) -> StreamingResponse:
    loop = asyncio.get_running_loop()
    match_payload: dict[str, Any] | None = None
    resolved_goal_id = goal_id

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
                on_event=emit,
                should_cancel=cancelled.is_set,
            )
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
            yield _sse("open", {"type": "open", "goal_id": resolved_goal_id, "exclude": list(exclude)})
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


@app.get("/api/runs")
def runs(limit: int = Query(20, ge=1, le=100), goal_id: str | None = None) -> dict[str, Any]:
    return {"runs": _store().list_runs(limit=limit, goal_id=goal_id)}


@app.get("/api/runs/{run_id}")
def run_detail(run_id: str) -> dict[str, Any]:
    run = _store().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"Unknown run: {run_id}")
    return run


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
