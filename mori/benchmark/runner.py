"""Benchmark runner: executes every baseline for real on all four goals.

Usage: ``uv run mori benchmark`` (or ``python -m mori.benchmark.runner``).
Outputs ``benchmark/results/latest.json``, ``benchmark/results/REPORT.md`` and
per-run raw logs under ``benchmark/results/raw/``. No result is synthesised:
if a baseline cannot run (e.g. Ollama is unavailable), its row is marked
unavailable with the real error and reported as such.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import os
import platform
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from .. import __version__
from .. import components as _components  # noqa: F401
from ..adversary import ProofLab
from ..core import REGISTRY
from ..goals import GOAL_ORDER, resolve_goal, resolve_goal_order
from ..goals.base import suite_counts, ordered_suite_names
from ..json_safe import sanitize_json
from ..storage import ROOT
from .baselines import (
    METHOD_INFO,
    METHOD_ORDER,
    run_coding_agent,
    run_llm_tool_selection,
    run_manual,
    run_mori,
    run_surface_search,
    run_workflow,
)
from .llm import OllamaClient

DEFAULT_OUT_DIR = ROOT / "benchmark" / "results"


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _versions() -> dict[str, str]:
    out: dict[str, str] = {}
    for name in ("numpy", "scipy", "fastapi", "pydantic"):
        try:
            mod = __import__(name)
            out[name] = getattr(mod, "__version__", "unknown")
        except Exception:  # noqa: BLE001
            out[name] = "unavailable"
    return out


def _env_info(client: OllamaClient) -> dict[str, Any]:
    avail = client.availability()
    return {
        "mori_version": __version__,
        "registry_components": len(REGISTRY),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "cpu_count": os.cpu_count(),
        "packages": _versions(),
        "ollama": {
            "host": client.host,
            "configured_model": client.model,
            "num_ctx": client.num_ctx,
            "available": avail["available"],
            "reason": avail["reason"],
            "model_info": avail.get("model_info"),
            "installed_models": avail.get("models", []),
        },
    }


def _goal_public(goal_id: str) -> dict[str, Any]:
    goal = resolve_goal(goal_id)
    counts = suite_counts(goal.cases())
    return {
        "id": goal.id,
        "title": goal.title,
        "short_title": goal.short_title,
        "family": goal.family,
        "domain": getattr(goal, "domain", goal.family),
        "accent": goal.accent,
        "question": goal.question,
        "expected_class": goal.expected_class,
        "inputs": [{"key": p.key, "type": str(p.type)} for p in goal.inputs],
        "outputs": [{"key": p.key, "type": str(p.type)} for p in goal.outputs],
        "suite_counts": counts,
        "cases_total": sum(counts.values()),
    }


def _light_row(row: dict[str, Any]) -> dict[str, Any]:
    """Compact copy for latest.json; full detail stays in the raw file."""
    light = copy.deepcopy(row)
    det = light.get("details") or {}
    keep = {
        "model",
        "num_ctx",
        "unavailable_reason",
        "certificate",
        "cover",
        "search",
        "timings",
        "proposed",
        "all_candidates",
        "trace",
        "proposed_sequence",
        "bind_error",
        "verified_sequence",
        "rejected_sequence",
        "sequence",
        "node_count",
        "latent_ops",
        "sandbox_ok",
        "digest",
        "is_reference",
        "authoring_ms",
        "best_attempt",
        "best_attempt_label",
        "best_first_failure",
        "binding",
        "bound_plans",
        "code_chars",
        "execution",
    }
    det_light = {k: v for k, v in det.items() if k in keep}
    if "execution" in det_light and isinstance(det_light["execution"], dict):
        det_light["execution"] = {k: v for k, v in det_light["execution"].items() if k != "cases"}
    if "certificate" in det_light and isinstance(det_light["certificate"], dict):
        cert = det_light["certificate"]
        det_light["certificate"] = {
            k: v
            for k, v in cert.items()
            if k not in ("raw_evidence",)
        }
    attempts = det.get("attempts")
    if isinstance(attempts, list):
        summaries = []
        for a in attempts:
            s: dict[str, Any] = {"attempt": a.get("attempt"), "generation": a.get("generation", {})}
            for key in ("strategy", "parse_error", "parsed_operators", "bind_error", "bound_sequence", "validation", "code_chars", "generation_error"):
                if key in a:
                    s[key] = a[key]
            if isinstance(a.get("binding"), dict):
                s["binding"] = {k: a["binding"].get(k) for k in ("ok", "error", "sequence", "node_count", "notes")}
            if isinstance(a.get("execution"), dict):
                s["execution"] = {k: v for k, v in a["execution"].items() if k in ("verified", "passed", "total", "pass_rate", "suites", "failures", "wall_ms", "first_failure")}
            summaries.append(s)
        det_light["attempts"] = summaries
    # Do not embed full model outputs in the summary file (kept in raw logs).
    for key in ("best_code", "raw_text"):
        det_light.pop(key, None)
    light["details"] = det_light
    return light


def _aggregate(method_id: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    info = METHOD_INFO[method_id]
    all_rows = [r for r in rows if r["method"] == method_id]
    avail_rows = [r for r in all_rows if r.get("available")]
    n_goals = len({r["goal_id"] for r in all_rows})
    verified_rows = [r for r in avail_rows if r.get("verified")]
    certified_rows = [r for r in avail_rows if r.get("certified")]
    latent_rows = [r for r in certified_rows if r.get("classification") == "latent"]
    composed_rows = [r for r in certified_rows if r.get("classification") == "composed"]
    no_viable_rows = [r for r in avail_rows if r.get("classification") == "no_viable_capability"]

    def _sum(key: str, source: list[dict[str, Any]] = avail_rows) -> float:
        return round(sum(float(r.get(key) or 0.0) for r in source), 3)

    def _avg(key: str) -> float | None:
        vals = [float(r[key]) for r in avail_rows if r.get(key) is not None]
        return round(sum(vals) / len(vals), 3) if vals else None

    tests_passed = int(sum(int(r.get("tests_passed") or 0) for r in avail_rows))
    tests_total = int(sum(int(r.get("tests_total") or 0) for r in avail_rows))
    agg: dict[str, Any] = {
        "method": method_id,
        "name": info["name"],
        "kind": info["kind"],
        "short": info["short"],
        "description": info["description"],
        "boundary": info["boundary"],
        "available": bool(avail_rows),
        "unavailable_goals": [r["goal_id"] for r in all_rows if not r.get("available")],
        "goals_total": n_goals,
        "goals_attempted": len(avail_rows),
        "goals_verified": len(verified_rows),
        "verified_goal_ids": [r["goal_id"] for r in verified_rows],
        "visible_only_success_goals": [r["goal_id"] for r in avail_rows if r.get("visible_only_success")],
        "false_positive_declarations": sum(1 for r in avail_rows if r.get("visible_only_success")),
        "candidates_proposed": int(sum(int(r.get("candidates_proposed") or 0) for r in avail_rows)),
        "valid_plans": int(sum(int(r.get("valid_plans") or 0) for r in avail_rows)),  # bound executable plans
        "invalid_plans": int(sum(int(r.get("invalid_plans") or 0) for r in avail_rows)),  # proposals that failed to bind
        "verified_plans": int(sum(int(r.get("verified_plans") or 0) for r in avail_rows)),
        "tests_passed": tests_passed,
        "tests_total": tests_total,
        "pass_rate": round(tests_passed / tests_total, 4) if tests_total else 0.0,
        "certified_goals": len(certified_rows),
        "certified_latent": len(latent_rows),
        "certified_composed": len(composed_rows),
        "no_viable_capability": len(no_viable_rows),
        "no_certificate": method_id != "mori",
        "avg_search_ms": _avg("search_ms"),
        "sum_search_ms": _sum("search_ms"),
        "sum_execution_ms": _sum("execution_ms"),
        "sum_total_ms": _sum("total_ms"),
        "states_expanded": int(sum(int(r.get("states_expanded") or 0) for r in avail_rows if r.get("states_expanded") is not None)),
        "peak_rss_bytes": max([int(r["peak_rss_bytes"]) for r in avail_rows if r.get("peak_rss_bytes")], default=None),
        "llm_ms": _sum("llm_ms") if any(r.get("llm_ms") is not None for r in avail_rows) else None,
        "llm_tokens": int(sum(int(r.get("llm_tokens") or 0) for r in avail_rows if r.get("llm_tokens") is not None)) if any(r.get("llm_tokens") is not None for r in avail_rows) else None,
    }
    if method_id == "mori":
        covers = [(r.get("details") or {}).get("cover") or {} for r in avail_rows]
        mutants_tested = sum(int(c.get("validator_mutants_tested") or 0) for c in covers)
        mutants_rejected = sum(int(c.get("validator_mutants_rejected") or 0) for c in covers)
        agg["validator_mutants_tested"] = mutants_tested
        agg["validator_mutants_rejected"] = mutants_rejected
        agg["validator_detection_rate"] = round(mutants_rejected / mutants_tested, 4) if mutants_tested else None
        agg["validator_controls_passed"] = sum(int(c.get("validator_controls_passed") or 0) for c in covers)
        agg["validator_controls"] = sum(int(c.get("validator_controls") or 0) for c in covers)
        agg["reproducible_goals"] = sum(1 for c in covers if c.get("reproducible"))
        agg["all_essential_goals"] = sum(1 for c in covers if c.get("ablation_all_essential"))
        agg["single_component_solves"] = sum(int(c.get("singleton_verified") or 0) for c in covers)
        agg["emergence_certified_goals"] = sum(1 for r in avail_rows if r.get("classification") == "latent")
    else:
        agg["validator_mutants_tested"] = None
        agg["validator_mutants_rejected"] = None
        agg["validator_detection_rate"] = None
        agg["reproducible_goals"] = None
        agg["all_essential_goals"] = None
        agg["single_component_solves"] = None
        agg["emergence_certified_goals"] = 0
    return agg


def _fmt_ms(v: float | None) -> str:
    if v is None:
        return "—"
    if v >= 1000:
        return f"{v / 1000:.2f} s"
    return f"{v:.1f} ms"


def _suite_columns(suites: list[str]) -> list[tuple[str, str]]:
    labels = {
        "visible": "Visible",
        "development": "Development",
        "public": "Public",
        "holdout": "Holdout",
        "heldout": "Held-out",
        "adversarial": "Adversarial",
    }
    return [(s, labels.get(s, s.replace("_", " ").title())) for s in suites]


def _write_report(path: Path, data: dict[str, Any]) -> None:
    agg = data["aggregate"]
    by_method = {a["method"]: a for a in agg}
    goals = data["goals"]
    rows = data["rows"]
    env = data["environment"]
    methodology = data.get("methodology") or {}
    suite_names = list(methodology.get("suites") or [])
    suite_cols = _suite_columns(suite_names)
    cases_total = int(methodology.get("cases_total") or sum(g.get("cases_total", 0) for g in goals))
    goal_count = len(goals)
    library_count = env.get("registry_components") or len(REGISTRY)
    lines: list[str] = []
    lines.append("# MORI benchmark report")
    lines.append("")
    lines.append(f"Generated: {data['generated_at']} · MORI {env['mori_version']} · Python {env['python']} · {env['platform']} · {env['cpu_count']} CPUs")
    if data.get("notes"):
        lines.append("")
        lines.append(f"Note: {data['notes']}")
    lines.append("")
    suite_text = " / ".join(suite_names or ["visible", "holdout", "adversarial"])
    lines.append(f"All numbers below come from a real execution of every method on the same {cases_total} test cases ({goal_count} goals × {suite_text} suites). Unavailable methods are reported as unavailable, never replaced with estimates.")
    lines.append("")
    lines.append("## Headline")
    lines.append("")
    lines.append("| Method | Goals verified | Certified latent / composed | Tests passed | Proposals → bound plans | Visible-only successes | Avg. search / generation | Total wall time |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for mid in METHOD_ORDER:
        a = by_method.get(mid)
        if a is None:
            continue
        if not a["available"]:
            lines.append(f"| {a['name']} | unavailable | — | — | — | — | — | — |")
            continue
        cert = f"{a['certified_latent']} / {a['certified_composed']}" if a["method"] == "mori" else "—"
        lines.append(
            f"| {a['name']} | {a['goals_verified']}/{a['goals_attempted']} | {cert} | {a['tests_passed']}/{a['tests_total']} ({a['pass_rate'] * 100:.1f}%) | "
            f"{a['candidates_proposed']} → {a['valid_plans']} | {a['false_positive_declarations']} | {_fmt_ms(a['avg_search_ms'])} | {_fmt_ms(a['sum_total_ms'])} |"
        )
    lines.append("")
    lines.append("## Per-goal results")
    lines.append("")
    header_suites = " | ".join(label for _, label in suite_cols)
    align_suites = "".join("---:|" for _ in suite_cols)
    lines.append(f"| Goal | Method | Verified | Tests passed | {header_suites} | Classification | Search / generation | Total |")
    lines.append(f"|---|---|---:|---:|{align_suites}---|---:|---:|")
    for g in goals:
        for mid in METHOD_ORDER:
            r = next((x for x in rows if x["method"] == mid and x["goal_id"] == g["id"]), None)
            if r is None:
                continue
            if not r.get("available"):
                dashes = " | ".join("—" for _ in suite_cols)
                lines.append(f"| {g['short_title']} | {METHOD_INFO[mid]['name']} | — | unavailable | {dashes} | unavailable | — | — |")
                continue
            s = r.get("suites") or {}

            def _fmt_suite(key: str) -> str:
                v = s.get(key)
                return f"{v['passed']}/{v['total']}" if v else "—"

            suite_cells = " | ".join(_fmt_suite(name) for name, _ in suite_cols)
            cls = r.get("classification") or ("verified" if r.get("verified") else "rejected")
            lines.append(
                f"| {g['short_title']} | {METHOD_INFO[mid]['name']} | {'yes' if r.get('verified') else 'no'} | {r['tests_passed']}/{r['tests_total']} | "
                f"{suite_cells} | {cls} | {_fmt_ms(r.get('search_ms'))} | {_fmt_ms(r.get('total_ms'))} |"
            )
    lines.append("")
    lines.append("## Method boundaries")
    lines.append("")
    for mid in METHOD_ORDER:
        if mid not in by_method:
            continue
        m = METHOD_INFO[mid]
        lines.append(f"- **{m['name']}** — {m['short']}. {m['description']} *Boundary:* {m['boundary']}")
    lines.append("")
    lines.append("## Provenance & caveats")
    lines.append("")
    oll = env.get("ollama") or {}
    lines.append(f"- Local LLM baseline: Ollama at `{oll.get('host')}`, model `{oll.get('configured_model')}`, num_ctx {oll.get('num_ctx')}. Available at run time: {oll.get('available')}. This is a small local model, not a frontier model, so LLM numbers should not be read as state-of-the-art LLM tool-selection performance.")
    if oll.get("model_info"):
        mi = oll["model_info"]
        lines.append(f"- Model metadata: name `{mi.get('name')}`, digest `{str(mi.get('digest'))[:16]}…`, size {mi.get('size_bytes')} bytes, quantization {mi.get('quantization_level')}, runner {mi.get('runner')}.")
    lines.append("- `manual_predefined` is an upper-bound reference that encodes the answer; search time is zero by definition. It is not an automated method.")
    lines.append("- Every plan produced by a plan-based baseline is executed and validated with the same isolated worker and the same validators used for MORI. The coding agent's Python code runs in a separate restricted worker and is judged by the same validators.")
    lines.append(f"- MORI's certificate and necessity claims are relative to the declared {library_count}-component library and the selected goal contracts; they are not claims of world-first novelty or general natural-language understanding.")
    lines.append("- Hidden test expectations are never shown to any method, planner, executor or model prompt.")
    lines.append("- Extended goals use explicit provenance splits: development and public cases are exposed contexts, while held-out and adversarial cases are hidden. Coding-agent rows without a declared specification remain honestly unavailable.")
    lines.append("")
    lines.append("## Reproduction")
    lines.append("")
    lines.append("```bash")
    lines.append("uv run mori benchmark")
    lines.append("# include the extended MORI 2.0 goal suite:")
    lines.append("uv run mori benchmark --extended --skip-llm")
    lines.append("# skip the local LLM baselines (reported as skipped, not as failures):")
    lines.append("uv run mori benchmark --skip-llm")
    lines.append("```")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")

def run_benchmark(
    *,
    output_dir: str | os.PathLike[str] | None = None,
    skip_llm: bool = False,
    skip_coding_agent: bool = False,
    notes: str = "",
    client: OllamaClient | None = None,
    log: Any = print,
    methods: list[str] | None = None,
    goals: list[str] | None = None,
    include_extended: bool = False,
) -> dict[str, Any]:
    out_dir = Path(output_dir) if output_dir is not None else DEFAULT_OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_dir = out_dir / "raw" / stamp
    raw_dir.mkdir(parents=True, exist_ok=True)
    client = client or OllamaClient()
    env = _env_info(client)
    if goals:
        selected_goals = list(goals)
    elif include_extended:
        selected_goals = list(resolve_goal_order())
    else:
        selected_goals = list(GOAL_ORDER)
    selected_methods = list(methods or METHOD_ORDER)
    all_rows: list[dict[str, Any]] = []
    raw_entries: list[dict[str, Any]] = []
    started = time.perf_counter()
    t_started_iso = _now_iso()

    for gid in selected_goals:
        goal = resolve_goal(gid)
        log(f"\n=== GOAL {gid} — {goal.title} ({len(goal.cases())} cases) ===")
        for mid in selected_methods:
            t0 = time.perf_counter()
            if mid == "mori":
                row, raw = run_mori(gid)
                rel = raw_dir / f"mori__{gid}.json"
                rel.write_text(json.dumps(sanitize_json(raw), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
                raw_entries.append({"method": mid, "goal_id": gid, "file": str(rel.relative_to(out_dir))})
            elif mid == "manual_predefined":
                row = run_manual(gid, ProofLab(goal, REGISTRY))
            elif mid == "surface_graph_search":
                row = run_surface_search(gid, ProofLab(goal, REGISTRY))
            elif mid == "workflow_orchestration":
                row = run_workflow(gid, ProofLab(goal, REGISTRY))
            elif mid == "llm_tool_selection":
                if skip_llm:
                    row = _skipped_row(gid, mid, "skipped by --skip-llm")
                else:
                    row = run_llm_tool_selection(gid, ProofLab(goal, REGISTRY), client)
            elif mid == "coding_agent":
                if skip_llm:
                    row = _skipped_row(gid, mid, "skipped by --skip-llm")
                elif skip_coding_agent:
                    row = _skipped_row(gid, mid, "skipped by --skip-coding-agent")
                else:
                    row = run_coding_agent(gid, client)
            else:
                raise ValueError(f"unknown method {mid}")
            if mid not in ("mori",):
                rel = raw_dir / f"{mid}__{gid}.json"
                rel.write_text(json.dumps(sanitize_json(row), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
                raw_entries.append({"method": mid, "goal_id": gid, "file": str(rel.relative_to(out_dir))})
            row["raw_file"] = str((raw_dir / f"{mid}__{gid}.json").relative_to(out_dir))
            row["wall_ms_runner"] = round((time.perf_counter() - t0) * 1000.0, 1)
            all_rows.append(row)
            if row.get("available"):
                log(
                    f"  {mid:<24} verified={str(bool(row['verified'])):<5} passed={row['tests_passed']}/{row['tests_total']} "
                    f"search={_fmt_ms(row.get('search_ms'))} total={_fmt_ms(row.get('total_ms'))} "
                    + (f"class={row.get('classification')}" if row.get("classification") else "")
                )
            else:
                log(f"  {mid:<24} UNAVAILABLE — {row.get('notes')}")
    elapsed = round(time.perf_counter() - started, 2)

    aggregate = [_aggregate(mid, all_rows) for mid in selected_methods]
    goals_public = [_goal_public(gid) for gid in selected_goals]
    all_cases = [c for gid in selected_goals for c in resolve_goal(gid).cases()]
    actual_suites = ordered_suite_names(all_cases)
    cases_total = len(all_cases)
    data: dict[str, Any] = {
        "schema": "mori.benchmark.v2",
        "generated_at": _now_iso(),
        "started_at": t_started_iso,
        "runner_wall_s": elapsed,
        "notes": notes,
        "mori_version": __version__,
        "environment": env,
        "goals": goals_public,
        "methods": [
            {
                "id": mid,
                **{k: v for k, v in METHOD_INFO[mid].items() if k not in ("name",)},
                "name": METHOD_INFO[mid]["name"],
            }
            for mid in selected_methods
        ],
        "aggregate": aggregate,
        "rows": [_light_row(r) for r in all_rows],
        "raw_files": raw_entries,
        "methodology": {
            "version": "mori.benchmark.meta.v2",
            "cases_total": cases_total,
            "goals_total": len(selected_goals),
            "cases_by_suite": {s: sum(1 for c in all_cases if c.suite == s) for s in actual_suites},
            "schemas": {"report": "mori.benchmark.v2", "legacy_report": "mori.benchmark.v1"},
            "suites": actual_suites,
            "verification_rule": "A candidate is verified only if it executes in the isolated worker and every check passes on every declared case for the goal.",
            "visible_only_success": "Counts goals where a method passed every exposed context suite (visible, or public/development for extended goals) but failed at least one hidden or adversarial case; a generalisation-gap diagnostic.",
            "context_suites": ["visible", "development", "public"],
            "hidden_suites": ["holdout", "heldout", "adversarial"],
            "split_provenance": "Extended goals declare development/public (exposed contexts) and heldout/adversarial (hidden) split provenance; core goals retain visible/holdout/adversarial.",
            "search_time": "Wall-clock for the method to propose its plan(s): planner search + proof pipeline for MORI, surface search for surface graph search, greedy chaining for workflow orchestration, LLM generation wall time for LLM tool selection and coding agent. The manual reference is zero by definition.",
            "llm_protocol": {"tool_selection_attempts_per_goal": 3, "coding_agent_attempts_per_goal": 2, "temperature": 0, "seed": 0, "think": False, "num_ctx": client.num_ctx},
            "hidden_data": "Hidden expected values are never shown to any method. LLM prompts contain only the typed goal contract, the operator catalogue (for tool selection) or the I/O specification (for the coding agent).",
            "manual_reference": "Hand-authored plan per goal, an upper-bound reference that encodes the answer; not an automated discovery method.",
            "code_execution": "MORI executes only declarative plans of registered operators in its sandbox worker. The coding-agent baseline's generated Python runs in a separate restricted worker with sockets disabled, file writes denied, CPU and wall-clock limits.",
        },
        "raw_logs_directory": str(raw_dir),
    }
    latest = out_dir / "latest.json"
    tmp = out_dir / "latest.json.tmp"
    tmp.write_text(json.dumps(sanitize_json(data), ensure_ascii=False, allow_nan=False), encoding="utf-8")
    os.replace(tmp, latest)
    report_path = out_dir / "REPORT.md"
    _write_report(report_path, data)
    log(f"\nWrote {latest} ({latest.stat().st_size / 1024:.1f} KB), {report_path}, raw logs in {raw_dir}")
    log("Aggregate:")
    for a in aggregate:
        if a["available"]:
            log(
                f"  {a['name']:<22} goals_verified={a['goals_verified']}/{a['goals_attempted']} tests={a['tests_passed']}/{a['tests_total']} "
                f"certified_latent={a['certified_latent']} certified_composed={a['certified_composed']} valid_plans={a['valid_plans']}/{a['candidates_proposed']} "
                f"visible_only={a['false_positive_declarations']}"
            )
        else:
            log(f"  {a['name']:<22} UNAVAILABLE")
    return data


def _skipped_row(goal_id: str, method: str, reason: str) -> dict[str, Any]:
    from .baselines import _empty_row

    goal = resolve_goal(goal_id)
    row = _empty_row(method, goal, goal.cases(), available=False)
    row["notes"] = reason
    row["details"] = {"skipped": True, "reason": reason}
    return row


def run_benchmark_cli(args: argparse.Namespace) -> int:
    skip_llm = bool(getattr(args, "skip_llm", False))
    skip_coding = bool(getattr(args, "skip_coding_agent", False))
    out_dir = getattr(args, "output_dir", None)
    notes = getattr(args, "notes", "") or ""
    include_extended = bool(getattr(args, "extended", False))
    goal_list = getattr(args, "goals", None)
    run_benchmark(
        output_dir=out_dir,
        skip_llm=skip_llm,
        skip_coding_agent=skip_coding,
        notes=notes,
        include_extended=include_extended,
        goals=goal_list,
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mori-benchmark", description="Run the MORI benchmark.")
    parser.add_argument("--skip-llm", action="store_true")
    parser.add_argument("--skip-coding-agent", action="store_true")
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--notes", default="")
    parser.add_argument("--extended", action="store_true", help="include the 44 extended MORI 2.0 benchmark goals")
    parser.add_argument("--goals", nargs="+", default=None, help="explicit list of core/extended goal ids")
    args = parser.parse_args(argv)
    return run_benchmark_cli(args)


if __name__ == "__main__":
    raise SystemExit(main())
