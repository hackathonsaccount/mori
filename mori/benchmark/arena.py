"""Benchmark Arena (MORI 3.0, Phase 4).

Extends the MORI 2.0 benchmark without changing its schema or baselines.  All
methods are judged by the *same* goal validators on the *same* declared cases
and execute candidates in the same isolated worker.  Unavailable methods are
reported honestly, never filled with fabricated results.

Methods compared by default:
* ``mori`` — typed latent-aware planner + proof pipeline + certificate
* ``manual_predefined`` — hand-authored upper-bound reference (encodes answers)
* ``surface_graph_search`` — MORI planner with latent affordances disabled
* ``workflow_orchestration`` — greedy keyword/type chaining
* ``llm_tool_selection`` — LLM selects an operator sequence, deterministic binder wires it
* ``llm_assisted_planning`` — LLM provides operator hints, deterministic search still plans/validates
* ``coding_agent`` — LLM writes standalone Python run only in the restricted baseline worker

LLM providers are configurable through ``mori.llm_provider`` (DeepSeek,
OpenAI-compatible or local Ollama).  If no provider/model is available, the LLM
rows are marked unavailable with the real reason.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import math
import os
import platform
import statistics
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

from .. import __version__
from .. import components as _components  # noqa: F401
from ..adversary import ProofLab
from ..core import REGISTRY
from ..goals import GOAL_ORDER, resolve_goal, resolve_goal_order
from ..json_safe import sanitize_json
from ..llm_provider import LLMClient, parse_json_object
from ..planner import discover as planner_discover
from ..storage import ROOT
from .baselines import (
    METHOD_INFO,
    _best_eval,
    _catalog_block,
    _empty_row,
    _apply_eval_to_row,
    run_coding_agent,
    run_llm_tool_selection,
    run_manual,
    run_mori,
    run_surface_search,
    run_workflow,
)
from .methodology import domain_for_goal

ARENA_SCHEMA = "mori.benchmark.arena.v1"
DEFAULT_OUT_DIR = ROOT / "benchmark" / "results" / "arena"
DEFAULT_BASELINE = ROOT / "benchmark" / "results" / "mori2_full" / "latest.json"

ARENA_METHOD_ORDER = (
    "mori",
    "manual_predefined",
    "surface_graph_search",
    "workflow_orchestration",
    "llm_tool_selection",
    "llm_assisted_planning",
    "coding_agent",
)

ARENA_METHOD_INFO: dict[str, dict[str, Any]] = {
    "mori": METHOD_INFO["mori"],
    "manual_predefined": METHOD_INFO["manual_predefined"],
    "surface_graph_search": METHOD_INFO["surface_graph_search"],
    "workflow_orchestration": METHOD_INFO["workflow_orchestration"],
    "llm_tool_selection": METHOD_INFO["llm_tool_selection"],
    "llm_assisted_planning": {
        "name": "LLM-assisted planning",
        "kind": "baseline",
        "short": "LLM suggests operator hints; deterministic typed planner still searches and binds",
        "description": (
            "An LLM reads the typed goal contract and operator catalogue and returns operator hints plus a short "
            "hypothesis. The hints only bias deterministic typed best-first search ordering; the planner still binds "
            "complete plans and the same isolated ProofLab validates every candidate. LLM output never certifies anything."
        ),
        "boundary": "LLM is an advisory heuristic only; validation is identical to MORI. Provider/model is configurable.",
    },
    "coding_agent": METHOD_INFO["coding_agent"],
}

CONTEXT_SUITES = ("visible", "development", "public")
HIDDEN_SUITES = ("holdout", "heldout", "adversarial")


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _wilson(k: int, n: int, z: float = 1.96) -> list[float] | None:
    if n <= 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _mean(values: Sequence[float]) -> float | None:
    vals = [float(v) for v in values if v is not None]
    return round(sum(vals) / len(vals), 3) if vals else None


def _median(values: Sequence[float]) -> float | None:
    vals = [float(v) for v in values if v is not None]
    return round(statistics.median(vals), 3) if vals else None


def _p95(values: Sequence[float]) -> float | None:
    vals = sorted(float(v) for v in values if v is not None)
    if not vals:
        return None
    idx = min(len(vals) - 1, int(math.ceil(0.95 * len(vals))) - 1)
    return round(vals[idx], 3)


class LLMAdapter:
    """Adapter exposing the OllamaClient-like interface over ``LLMClient``."""

    def __init__(
        self,
        *,
        provider: str | None = None,
        model: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        timeout_s: float = 60.0,
        max_tokens: int = 1200,
    ) -> None:
        self.client = LLMClient(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout_s=timeout_s,
            max_tokens=max_tokens,
            temperature=0.0,
        )
        self.model = str(self.client.model or "unconfigured")
        self.provider = str(self.client.provider or "unconfigured")
        self.num_ctx = 4096
        self.calls = self.client.calls

    @property
    def total_cost_usd(self) -> float:
        return round(sum(float(c.get("estimated_cost_usd") or 0.0) for c in self.client.calls), 6)

    @property
    def total_tokens(self) -> int:
        return int(sum(int(c.get("total_tokens") or 0) for c in self.client.calls))

    def availability(self) -> dict[str, Any]:
        avail = self.client.availability()
        return {
            "available": bool(avail.get("available")),
            "reason": avail.get("reason"),
            "provider": self.provider,
            "model": self.model,
            "base_url_configured": avail.get("base_url_configured"),
            "api_key_present": avail.get("api_key_present"),
            "models": avail.get("models"),
        }

    def generate(
        self,
        prompt: str,
        *,
        system: str | None = None,
        json_format: bool | dict[str, Any] = False,
        num_predict: int = 320,
        seed: int = 0,
        temperature: float = 0.0,
        tag: str = "",
    ) -> SimpleNamespace:
        gen = self.client.complete(
            prompt,
            system=system,
            json_mode=bool(json_format),
            max_tokens=int(num_predict),
            temperature=float(temperature),
            tag=tag,
        )
        return SimpleNamespace(
            ok=gen.ok,
            text=gen.text or "",
            wall_ms=gen.wall_ms,
            model=gen.model,
            error=gen.error,
            eval_count=gen.completion_tokens,
            prompt_eval_count=gen.prompt_tokens,
            done_reason=gen.finish_reason,
        )


def run_llm_assisted_planning(goal_id: str, lab: ProofLab, client: Any, registry: Any = REGISTRY) -> dict[str, Any]:
    """LLM hints bias deterministic typed planner; same ProofLab validates."""
    goal = resolve_goal(goal_id)
    cases = goal.cases()
    row = _empty_row("llm_assisted_planning", goal, cases)
    row["details"]["model"] = getattr(client, "model", None)
    row["details"]["provider"] = getattr(client, "provider", "unknown")
    avail = client.availability()
    if not avail.get("available"):
        row["available"] = False
        reason = str(avail.get("reason"))
        row["notes"] = f"LLM-assisted planning unavailable: {reason}"
        row["details"]["unavailable_reason"] = reason
        return row
    prompt_lines = [
        "You are assisting a deterministic typed planner. You may only suggest operator keys from the catalogue.",
        "",
        "OPERATOR CATALOGUE (operator keys only matter):",
        _catalog_block(registry),
        "",
        f"GOAL: {goal.title}",
        f"GOAL ID: {goal.id}",
        f"REQUEST: {getattr(goal, 'question', '')}",
        "",
        "Return JSON only: {\"hypothesis\": \"one short sentence\", \"operators\": [\"op_key\", ...]}",
    ]
    t0 = time.perf_counter()
    gen = client.generate(
        "\n".join(prompt_lines),
        system="You suggest planning hints. You never certify correctness; deterministic validation is separate.",
        json_format=True,
        num_predict=420,
        seed=0,
        tag=f"llm_assisted_planning:{goal_id}",
    )
    llm_wall = round((time.perf_counter() - t0) * 1000.0, 3)
    row["llm_ms"] = round(float(getattr(gen, "wall_ms", llm_wall) or llm_wall), 3)
    tokens = int(getattr(gen, "eval_count", 0) or 0) + int(getattr(gen, "prompt_eval_count", 0) or 0)
    row["llm_tokens"] = tokens if gen.ok else None
    row["details"]["generation"] = {
        "ok": bool(gen.ok),
        "wall_ms": getattr(gen, "wall_ms", None),
        "model": getattr(gen, "model", None),
        "error": getattr(gen, "error", None),
        "completion_tokens": getattr(gen, "eval_count", None),
        "prompt_tokens": getattr(gen, "prompt_eval_count", None),
    }
    row["details"]["raw_text"] = (getattr(gen, "text", "") or "")[:4000]
    if not gen.ok:
        row["available"] = False
        row["notes"] = f"LLM-assisted planning unavailable: generation failed: {gen.error}"
        row["details"]["unavailable_reason"] = str(gen.error)
        return row
    obj, parse_err = parse_json_object(getattr(gen, "text", ""))
    if obj is None:
        row["available"] = True
        row["notes"] = f"LLM returned no parseable hint object; planner fell back to default ordering ({parse_err})."
        hints: list[str] = []
        hypothesis = None
    else:
        raw_ops = obj.get("operators") or obj.get("suggested_operators") or obj.get("operator_hints") or []
        hints = [str(x).strip() for x in raw_ops if isinstance(x, str)] if isinstance(raw_ops, list) else []
        hypothesis = str(obj.get("hypothesis") or "")[:400] or None
    valid_ops = {op.key for op in registry.operators(include_latent=True)}
    applied = [op for op in hints if op in valid_ops][:12]
    rejected_hints = [op for op in hints if op not in valid_ops][:12]
    priorities = {op: round(1.0 - 0.08 * i, 4) for i, op in enumerate(applied)}
    row["details"].update(
        {
            "hypothesis": hypothesis,
            "suggested_operators": hints[:12],
            "applied_operator_priorities": priorities,
            "rejected_unknown_hints": rejected_hints,
            "parse_error": parse_err,
        }
    )
    t_search = time.perf_counter()
    result = planner_discover(
        registry,
        goal.inputs,
        goal.outputs,
        include_latent=True,
        max_candidates=4,
        max_expansions=2400,
        operator_priority=priorities or None,
        diagnostics_extra={"llm_assisted_planning": True, "goal_id": goal_id},
    )
    search_ms = round((time.perf_counter() - t_search) * 1000.0, 3)
    row["search_ms"] = round((row["llm_ms"] or 0.0) + search_ms, 3)
    row["states_expanded"] = int(result.stats.states_expanded)
    row["candidates_proposed"] = len(result.candidates)
    row["valid_plans"] = len(result.candidates)
    row["details"]["search"] = {
        "states_expanded": result.stats.states_expanded,
        "states_generated": result.stats.states_generated,
        "states_pruned": result.stats.states_pruned,
        "planner_ms": search_ms,
        "adi": (result.diagnostics or {}).get("adi"),
    }
    if not result.candidates:
        row["total_ms"] = round((row["llm_ms"] or 0.0) + search_ms, 3)
        row["notes"] = "LLM hints produced no typed candidate; deterministic planner found none."
        row["details"]["rejection_reason"] = "no_typed_candidate"
        return row
    evals = lab.evaluate_many(list(result.candidates))
    best = _best_eval(evals)
    row["verified_plans"] = sum(1 for e in evals if e.verified)
    if best is not None:
        _apply_eval_to_row(row, goal, lab, best)
        row["total_ms"] = round((row["llm_ms"] or 0.0) + search_ms + sum(e.wall_ms for e in evals), 3)
        row["execution_ms"] = round(sum(e.wall_ms for e in evals), 3)
        row["details"]["sequence"] = list(best.sequence)
        row["details"]["all_candidates"] = [
            {
                "sequence": list(e.sequence),
                "verified": e.verified,
                "passed": e.agg.get("passed_count", 0),
                "total": e.agg.get("total", 0),
                "first_failure": e.first_failure,
            }
            for e in evals
        ]
        row["notes"] = "LLM hints only biased planner ordering; validation was deterministic."
    return row


def _suite_rates(rows: Sequence[Mapping[str, Any]], suites: Sequence[str]) -> dict[str, Any]:
    passed = total = 0
    for r in rows:
        if not r.get("available"):
            continue
        for suite, values in (r.get("suites") or {}).items():
            if suite in suites:
                passed += int(values.get("passed", 0) or 0)
                total += int(values.get("total", 0) or 0)
    return {
        "passed": passed,
        "total": total,
        "rate": round(passed / total, 4) if total else None,
        "wilson_95_ci": _wilson(passed, total) if total else None,
    }


def _aggregate_method(method: str, rows: list[dict[str, Any]], trials: int) -> dict[str, Any]:
    info = ARENA_METHOD_INFO.get(method, METHOD_INFO.get(method, {"name": method, "kind": "baseline", "short": "", "description": "", "boundary": ""}))
    method_rows = [r for r in rows if r["method"] == method]
    available_rows = [r for r in method_rows if r.get("available")]
    n = len(available_rows)
    goal_ids = sorted({r["goal_id"] for r in method_rows})
    verified_rows = [r for r in available_rows if r.get("verified")]
    certified_rows = [r for r in available_rows if r.get("certified")]
    latent_rows = [r for r in certified_rows if r.get("classification") == "latent"]
    composed_rows = [r for r in certified_rows if r.get("classification") == "composed"]

    # Unique goals solved / certified in at least one trial.
    goals_solved = sorted({r["goal_id"] for r in verified_rows})
    goals_certified = sorted({r["goal_id"] for r in certified_rows})
    goals_latent = sorted({r["goal_id"] for r in latent_rows})
    # Reproducibility across repeated trials.
    by_goal: dict[str, list[dict[str, Any]]] = {}
    for r in available_rows:
        by_goal.setdefault(r["goal_id"], []).append(r)
    reproducible_goals = 0
    repeated_goals = 0
    trial_diffs: list[str] = []
    for gid, grows in by_goal.items():
        if len(grows) < 2:
            continue
        repeated_goals += 1
        sigs = {
            (
                bool(r.get("verified")),
                r.get("classification"),
                int(r.get("tests_passed") or 0),
                int(r.get("tests_total") or 0),
                tuple((r.get("details") or {}).get("verified_sequence") or (r.get("details") or {}).get("sequence") or ()),
            )
            for r in grows
        }
        if len(sigs) == 1:
            reproducible_goals += 1
        else:
            trial_diffs.append(gid)

    tests_passed = sum(int(r.get("tests_passed") or 0) for r in available_rows)
    tests_total = sum(int(r.get("tests_total") or 0) for r in available_rows)
    proposed = sum(int(r.get("candidates_proposed") or 0) for r in available_rows)
    invalid = sum(int(r.get("invalid_plans") or 0) for r in available_rows)
    valid = sum(int(r.get("valid_plans") or 0) for r in available_rows)
    visible_only = sum(1 for r in available_rows if r.get("visible_only_success"))
    context = _suite_rates(available_rows, CONTEXT_SUITES)
    hidden = _suite_rates(available_rows, HIDDEN_SUITES)
    adversarial = _suite_rates(available_rows, ("adversarial",))
    gap = (
        round(context["rate"] - hidden["rate"], 4)
        if context["rate"] is not None and hidden["rate"] is not None
        else None
    )
    total_ms = [float(r.get("total_ms") or 0.0) for r in available_rows]
    search_ms = [float(r["search_ms"]) for r in available_rows if r.get("search_ms") is not None]
    states = [int(r["states_expanded"]) for r in available_rows if r.get("states_expanded") is not None]
    tokens = sum(int(r.get("llm_tokens") or 0) for r in available_rows if r.get("llm_tokens") is not None)
    has_tokens = any(r.get("llm_tokens") is not None for r in available_rows)
    cost = sum(float(r.get("estimated_cost_usd") or 0.0) for r in available_rows)
    has_cost = any(r.get("estimated_cost_usd") is not None for r in available_rows)
    failures: dict[str, int] = {}
    for r in method_rows:
        if not r.get("available"):
            failures["unavailable"] = failures.get("unavailable", 0) + 1
        elif not r.get("verified"):
            if r.get("visible_only_success"):
                failures["visible_only_generalisation_failure"] = failures.get("visible_only_generalisation_failure", 0) + 1
            elif (r.get("details") or {}).get("unavailable_reason"):
                failures["generation_or_provider_failure"] = failures.get("generation_or_provider_failure", 0) + 1
            elif (r.get("details") or {}).get("rejection_reason"):
                failures["no_typed_candidate"] = failures.get("no_typed_candidate", 0) + 1
            elif int(r.get("invalid_plans") or 0) > 0:
                failures["invalid_plan"] = failures.get("invalid_plan", 0) + 1
            else:
                failures["validation_failed"] = failures.get("validation_failed", 0) + 1
    agg: dict[str, Any] = {
        "method": method,
        "name": info.get("name", method),
        "kind": info.get("kind"),
        "short": info.get("short"),
        "description": info.get("description"),
        "boundary": info.get("boundary"),
        "available": n > 0,
        "unavailable_reason": None if n > 0 else next((r.get("notes") for r in method_rows if r.get("notes")), "not run"),
        "trials": trials,
        "goals_total": len(goal_ids),
        "goal_trials_total": len(method_rows),
        "goal_trials_available": n,
        "goal_trials_verified": len(verified_rows),
        "completion_rate": round(len(verified_rows) / n, 4) if n else None,
        "completion_wilson_95_ci": _wilson(len(verified_rows), n),
        "goals_solved_unique": len(goals_solved),
        "goals_solved_ids": goals_solved,
        "tests_passed": tests_passed,
        "tests_total": tests_total,
        "correctness_rate": round(tests_passed / tests_total, 4) if tests_total else 0.0,
        "correctness_wilson_95_ci": _wilson(tests_passed, tests_total) if tests_total else None,
        "candidates_proposed": proposed,
        "valid_plans": valid,
        "invalid_plans": invalid,
        "invalid_plan_rate": round(invalid / proposed, 4) if proposed else None,
        "false_positive_visible_only": visible_only,
        "false_positive_rate": round(visible_only / n, 4) if n else None,
        "search_states_mean": _mean(states),
        "search_ms_mean": _mean(search_ms),
        "latency_total_ms_mean": _mean(total_ms),
        "latency_total_ms_median": _median(total_ms),
        "latency_total_ms_p95": _p95(total_ms),
        "llm_tokens_total": tokens if has_tokens else None,
        "estimated_cost_usd_total": round(cost, 6) if has_cost else None,
        "reproducibility": {
            "goals_with_repeated_trials": repeated_goals,
            "goals_reproducible_across_trials": reproducible_goals,
            "rate": round(reproducible_goals / repeated_goals, 4) if repeated_goals else None,
            "goals_with_trial_differences": trial_diffs,
            "note": "Compares verified status, classification, test counts and selected plan across repeated trials of the same goal.",
        },
        "generalisation": {
            "context_suites": context,
            "hidden_suites": hidden,
            "adversarial_suite": adversarial,
            "visible_only_false_positives": visible_only,
            "context_minus_hidden_pass_rate": gap,
        },
        "certified_emergence": {
            "certified_goal_trials": len(certified_rows),
            "certified_goals_unique": len(goals_certified),
            "latent_goal_trials": len(latent_rows),
            "latent_goals_unique": len(goals_latent),
            "composed_goal_trials": len(composed_rows),
            "certified_emergence_rate": round(len(latent_rows) / len(goal_ids), 4) if goal_ids else None,
            "note": "Emergence is relative to the declared component library and only MORI issues necessity certificates.",
        },
        "failure_analysis": {
            "counts": failures,
            "failed_goal_trials": len(method_rows) - len(verified_rows),
            "sample_counterexamples": [
                {"goal_id": r["goal_id"], "trial": r.get("trial"), "failures": list(r.get("failures") or [])[:2]}
                for r in method_rows
                if not r.get("verified") and r.get("failures")
            ][:12],
        },
    }
    if method == "mori":
        covers = [(r.get("details") or {}).get("cover") or {} for r in available_rows]
        agg["validator_mutants_tested"] = sum(int(c.get("validator_mutants_tested") or 0) for c in covers)
        agg["validator_mutants_rejected"] = sum(int(c.get("validator_mutants_rejected") or 0) for c in covers)
        agg["validator_detection_rate"] = (
            round(agg["validator_mutants_rejected"] / agg["validator_mutants_tested"], 4)
            if agg["validator_mutants_tested"]
            else None
        )
        agg["certified_latent_unique"] = len(goals_latent)
    return agg


def _per_domain(rows: Sequence[Mapping[str, Any]], method_ids: Sequence[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    domains: dict[str, str] = {}
    for gid in sorted({r["goal_id"] for r in rows}):
        try:
            domains[gid] = domain_for_goal(resolve_goal(gid))
        except Exception:  # noqa: BLE001
            domains[gid] = "unknown"
    for method in method_ids:
        per: dict[str, Any] = {}
        for domain in sorted(set(domains.values())):
            d_rows = [r for r in rows if r["method"] == method and domains.get(r["goal_id"]) == domain and r.get("available")]
            d_all = [r for r in rows if r["method"] == method and domains.get(r["goal_id"]) == domain]
            if not d_all:
                continue
            verified = sum(1 for r in d_rows if r.get("verified"))
            tp = sum(int(r.get("tests_passed") or 0) for r in d_rows)
            tt = sum(int(r.get("tests_total") or 0) for r in d_rows)
            per[domain] = {
                "goal_trials": len(d_all),
                "available": len(d_rows),
                "verified": verified,
                "completion_rate": round(verified / len(d_rows), 4) if d_rows else None,
                "tests_passed": tp,
                "tests_total": tt,
                "correctness_rate": round(tp / tt, 4) if tt else None,
            }
        out[method] = per
    return out


def compare_to_baseline(
    rows: Sequence[Mapping[str, Any]],
    baseline_path: str | os.PathLike[str] | None = DEFAULT_BASELINE,
) -> dict[str, Any]:
    """Compare first-trial arena rows against a stored benchmark result on overlapping goal/method pairs."""
    if not baseline_path:
        return {"available": False, "reason": "no baseline path configured"}
    path = Path(baseline_path)
    if not path.exists():
        return {"available": False, "reason": f"baseline file not found: {path}"}
    try:
        baseline = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "reason": f"baseline unreadable: {type(exc).__name__}"}
    base_rows = {
        (str(r.get("goal_id")), str(r.get("method"))): r
        for r in baseline.get("rows") or []
        if isinstance(r, Mapping)
    }
    comparisons: dict[str, Any] = {}
    first_rows = [r for r in rows if r.get("trial") == 1]
    for method in sorted({r["method"] for r in first_rows}):
        m_rows = [r for r in first_rows if r["method"] == method]
        matched = 0
        regressions: list[dict[str, Any]] = []
        improvements: list[dict[str, Any]] = []
        unchanged = 0
        for r in m_rows:
            key = (r["goal_id"], method)
            b = base_rows.get(key)
            if not b:
                continue
            matched += 1
            b_verified = bool(b.get("verified"))
            a_verified = bool(r.get("verified"))
            if b_verified and not a_verified:
                regressions.append(
                    {
                        "goal_id": r["goal_id"],
                        "baseline_verified": b_verified,
                        "arena_verified": a_verified,
                        "baseline_tests": f"{b.get('tests_passed')}/{b.get('tests_total')}",
                        "arena_tests": f"{r.get('tests_passed')}/{r.get('tests_total')}",
                        "baseline_classification": b.get("classification"),
                        "arena_classification": r.get("classification"),
                    }
                )
            elif a_verified and not b_verified:
                improvements.append({"goal_id": r["goal_id"], "baseline_tests": f"{b.get('tests_passed')}/{b.get('tests_total')}", "arena_tests": f"{r.get('tests_passed')}/{r.get('tests_total')}"})
            else:
                unchanged += 1
        comparisons[method] = {
            "matched_goal_trials": matched,
            "regressions": regressions,
            "regression_count": len(regressions),
            "improvements": improvements,
            "improvement_count": len(improvements),
            "unchanged": unchanged,
            "has_regressions": bool(regressions),
        }
    total_regressions = sum(v["regression_count"] for v in comparisons.values())
    return {
        "available": True,
        "baseline_path": str(path),
        "baseline_schema": baseline.get("schema"),
        "baseline_generated_at": baseline.get("generated_at"),
        "baseline_mori_version": baseline.get("mori_version"),
        "baseline_scope": {"goals": len(baseline.get("goals") or []), "rows": len(baseline.get("rows") or [])},
        "matched_by_method": comparisons,
        "total_regressions": total_regressions,
        "regressions_reported_honestly": True,
        "scope_note": "Comparison covers only overlapping (goal_id, method) rows present in both the arena run and the baseline file.",
    }


def _write_report(path: Path, data: Mapping[str, Any]) -> None:
    lines: list[str] = []
    lines.append("# MORI 3.0 Benchmark Arena Report")
    lines.append("")
    lines.append(f"- Generated: {data['generated_at']} · MORI {data['mori_version']}")
    lines.append(f"- Trials per goal: {data['configuration']['trials']} · Goals: {len(data['goals'])}")
    lines.append(f"- LLM provider requested: {data['configuration'].get('llm_provider') or 'auto'} (configured: {data['environment']['llm'].get('configured_provider')}, model: {data['environment']['llm']['model']}, available: {data['environment']['llm']['available']})")
    lines.append("")
    lines.append("## Aggregate")
    lines.append("")
    lines.append("| Method | Available | Completion (95% CI) | Correctness (95% CI) | Invalid plan rate | Visible-only FP | Reproducibility | Certified latent goals | Mean latency ms | Tokens | Est. cost USD |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for a in data["aggregate"]:
        def pct(v: Any) -> str:
            return "—" if v is None else f"{100 * float(v):.1f}%"
        comp = f"{a['goal_trials_verified']}/{a['goal_trials_available']} ({pct(a['completion_rate'])})" if a["available"] else "UNAVAILABLE"
        ci = a.get("completion_wilson_95_ci")
        ci_txt = f" CI [{ci[0]:.3f}, {ci[1]:.3f}]" if ci and a["available"] else ""
        corr = f"{a['tests_passed']}/{a['tests_total']}" if a["available"] else "—"
        inv = pct(a.get("invalid_plan_rate")) if a["available"] else "—"
        fp = str(a.get("false_positive_visible_only")) if a["available"] else "—"
        rep = pct((a.get("reproducibility") or {}).get("rate")) if a["available"] else "—"
        lat = str(a.get("latency_total_ms_mean") or "—") if a["available"] else "—"
        tok = str(a.get("llm_tokens_total")) if a.get("llm_tokens_total") is not None else "—"
        cost = f"{a['estimated_cost_usd_total']:.6f}" if a.get("estimated_cost_usd_total") is not None else "—"
        lines.append(
            f"| {a['name']} | {'yes' if a['available'] else 'no'} | {comp}{ci_txt} | {corr} | {inv} | {fp} | {rep} | {a.get('certified_latent_unique', '—')} | {lat} | {tok} | {cost} |"
        )
    lines.append("")
    lines.append("Unavailable methods/rows are reported with their real reason; no results are fabricated. LLM provider errors are recorded per row.")
    lines.append("")
    lines.append("## Per-domain breakdown")
    lines.append("")
    for method, domains in data["per_domain"].items():
        lines.append(f"### {method}")
        lines.append("")
        lines.append("| Domain | Available | Verified | Completion | Correctness |")
        lines.append("|---|---|---|---|---|")
        for domain, vals in domains.items():
            comp = "—" if vals["completion_rate"] is None else f"{100 * vals['completion_rate']:.1f}%"
            corr = "—" if vals["correctness_rate"] is None else f"{100 * vals['correctness_rate']:.1f}%"
            lines.append(f"| {domain} | {vals['available']}/{vals['goal_trials']} | {vals['verified']} | {comp} | {corr} |")
        lines.append("")
    lines.append("## Failure analysis")
    lines.append("")
    for a in data["aggregate"]:
        lines.append(f"- **{a['name']}**: {a['failure_analysis']['counts']} (failed goal-trials: {a['failure_analysis']['failed_goal_trials']})")
    lines.append("")
    bc = data.get("baseline_comparison") or {}
    lines.append("## Baseline comparison")
    lines.append("")
    if bc.get("available"):
        lines.append(f"- Baseline: `{bc.get('baseline_path')}` ({bc.get('baseline_schema')}, {bc.get('baseline_generated_at')})")
        lines.append(f"- Total regressions vs baseline on overlapping rows: **{bc.get('total_regressions')}**")
        for method, c in (bc.get("matched_by_method") or {}).items():
            lines.append(f"- {method}: matched={c['matched_goal_trials']}, regressions={c['regression_count']}, improvements={c['improvement_count']}")
    else:
        lines.append(f"- Baseline comparison unavailable: {bc.get('reason')}")
    lines.append("")
    lines.append("## Honest limitations")
    lines.append("")
    for item in data.get("limitations") or []:
        lines.append(f"- {item}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def run_arena(
    *,
    goals: Sequence[str] | None = None,
    methods: Sequence[str] | None = None,
    trials: int = 1,
    provider: str | None = None,
    model: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    output_dir: str | os.PathLike[str] | None = None,
    baseline_path: str | os.PathLike[str] | None = DEFAULT_BASELINE,
    notes: str = "",
    skip_llm: bool = False,
    include_extended: bool = False,
    log: Any = print,
) -> dict[str, Any]:
    out_dir = Path(output_dir) if output_dir is not None else DEFAULT_OUT_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    raw_dir = out_dir / "raw" / f"arena_{stamp}"
    raw_dir.mkdir(parents=True, exist_ok=True)
    trials = max(1, int(trials))
    selected_goals = list(goals) if goals else (list(resolve_goal_order()) if include_extended else list(GOAL_ORDER))
    selected_methods = [m for m in (methods or ARENA_METHOD_ORDER)]
    unknown = [m for m in selected_methods if m not in ARENA_METHOD_INFO]
    if unknown:
        raise ValueError(f"unknown arena method(s): {', '.join(unknown)}")
    adapter = LLMAdapter(provider=provider, model=model, api_key=api_key, base_url=base_url)
    llm_avail = adapter.availability()
    env = {
        "mori_version": __version__,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
        "registry_components": len(REGISTRY),
        "registry_operators": len(REGISTRY.operators(include_latent=True)),
        "llm": {
            "requested_provider": provider or "auto",
            "configured_provider": adapter.provider,
            "model": adapter.model,
            "available": llm_avail["available"],
            "reason": llm_avail["reason"],
            "api_key_present": llm_avail.get("api_key_present"),
            "base_url_configured": llm_avail.get("base_url_configured"),
            "note": "Secrets are never exported; only presence flags are reported.",
        },
        "isolation": {
            "mori_and_planner_baselines": "fresh isolated subprocess (mori.executor worker); declarative plans only",
            "coding_agent": "restricted baseline subprocess with sockets/writes denied and rlimits",
            "container_isolation": "unavailable in this environment (no Docker claim)",
        },
    }
    rows: list[dict[str, Any]] = []
    raw_files: list[dict[str, Any]] = []
    raw_cache_rows: list[dict[str, Any]] = []
    started = time.perf_counter()
    for gid in selected_goals:
        goal = resolve_goal(gid)
        log(f"\n=== ARENA goal {gid} — {goal.title} ===")
        for trial in range(1, trials + 1):
            for method in selected_methods:
                t0 = time.perf_counter()
                row: dict[str, Any]
                if method == "mori":
                    row, raw = run_mori(gid)
                    raw_dir_file = raw_dir / f"mori__{gid}__t{trial}.json"
                    raw_dir_file.write_text(json.dumps(sanitize_json(raw), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
                    raw_files.append({"method": method, "goal_id": gid, "trial": trial, "file": str(raw_dir_file.relative_to(out_dir))})
                elif method == "manual_predefined":
                    row = run_manual(gid, ProofLab(goal, REGISTRY))
                elif method == "surface_graph_search":
                    row = run_surface_search(gid, ProofLab(goal, REGISTRY))
                elif method == "workflow_orchestration":
                    row = run_workflow(gid, ProofLab(goal, REGISTRY))
                elif method == "llm_tool_selection":
                    if skip_llm:
                        row = _empty_row(method, goal, goal.cases(), available=False)
                        row["notes"] = "skipped by configuration"
                        row["details"]["unavailable_reason"] = "skipped"
                    else:
                        before_calls = len(adapter.calls)
                        row = run_llm_tool_selection(gid, ProofLab(goal, REGISTRY), adapter)
                        if row.get("available"):
                            row["estimated_cost_usd"] = round(
                                sum(float(c.get("estimated_cost_usd") or 0.0) for c in adapter.calls[before_calls:]), 6
                            )
                elif method == "llm_assisted_planning":
                    if skip_llm:
                        row = _empty_row(method, goal, goal.cases(), available=False)
                        row["notes"] = "skipped by configuration"
                        row["details"]["unavailable_reason"] = "skipped"
                    else:
                        before_calls = len(adapter.calls)
                        row = run_llm_assisted_planning(gid, ProofLab(goal, REGISTRY), adapter)
                        if row.get("available"):
                            row["estimated_cost_usd"] = round(
                                sum(float(c.get("estimated_cost_usd") or 0.0) for c in adapter.calls[before_calls:]), 6
                            )
                elif method == "coding_agent":
                    if skip_llm:
                        row = _empty_row(method, goal, goal.cases(), available=False)
                        row["notes"] = "skipped by configuration"
                        row["details"]["unavailable_reason"] = "skipped"
                    else:
                        before_calls = len(adapter.calls)
                        row = run_coding_agent(gid, adapter)
                        if row.get("available"):
                            row["estimated_cost_usd"] = round(
                                sum(float(c.get("estimated_cost_usd") or 0.0) for c in adapter.calls[before_calls:]), 6
                            )
                else:  # pragma: no cover - guarded above
                    raise ValueError(method)
                row["trial"] = trial
                row["wall_ms_arena"] = round((time.perf_counter() - t0) * 1000.0, 1)
                row.setdefault("estimated_cost_usd", 0.0 if row.get("available") and method in ("mori", "manual_predefined", "surface_graph_search", "workflow_orchestration") else None)
                rows.append(row)
                if method not in ("mori",):
                    f = raw_dir / f"{method}__{gid}__t{trial}.json"
                    f.write_text(json.dumps(sanitize_json(row), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
                    raw_files.append({"method": method, "goal_id": gid, "trial": trial, "file": str(f.relative_to(out_dir))})
                raw_cache_rows.append({k: v for k, v in row.items() if k != "details"})
                if row.get("available"):
                    log(
                        f"  t{trial} {method:<24} verified={bool(row.get('verified'))!s:<5} passed={row['tests_passed']}/{row['tests_total']} "
                        f"class={row.get('classification')} total={row.get('total_ms')}ms"
                    )
                else:
                    log(f"  t{trial} {method:<24} UNAVAILABLE — {row.get('notes')}")
    elapsed = round(time.perf_counter() - started, 2)
    aggregates = [_aggregate_method(m, rows, trials) for m in selected_methods]
    per_domain = _per_domain(rows, selected_methods)
    comparison = compare_to_baseline(rows, baseline_path)
    data: dict[str, Any] = {
        "schema": ARENA_SCHEMA,
        "generated_at": _now_iso(),
        "runner_wall_s": elapsed,
        "notes": notes,
        "mori_version": __version__,
        "configuration": {
            "goals": selected_goals,
            "methods": selected_methods,
            "trials": trials,
            "llm_provider": provider or "auto",
            "llm_model": model,
            "skip_llm": skip_llm,
            "baseline_path": str(baseline_path) if baseline_path else None,
            "same_validators_for_all_methods": True,
            "same_cases_for_all_methods": True,
            "repeated_trials": trials,
        },
        "goals": [
            {
                "id": gid,
                "title": resolve_goal(gid).title,
                "domain": domain_for_goal(resolve_goal(gid)),
                "cases_total": len(resolve_goal(gid).cases()),
            }
            for gid in selected_goals
        ],
        "environment": env,
        "methods": [{"id": m, **ARENA_METHOD_INFO[m]} for m in selected_methods],
        "aggregate": aggregates,
        "per_domain": per_domain,
        "rows": [_light_row(r) for r in rows],
        "raw_files": raw_files,
        "raw_logs_directory": str(raw_dir),
        "baseline_comparison": comparison,
        "methodology": {
            "schema": ARENA_SCHEMA,
            "metrics": {
                "completion_rate": "verified goal-trials / available goal-trials, with Wilson 95% CI",
                "correctness_rate": "passed tests / total tests across available goal-trials (best verified or best rejected candidate per trial)",
                "invalid_plan_rate": "proposals that failed to bind into an executable typed plan / proposals",
                "false_positive_visible_only": "goal-trials where every exposed context suite passed but a hidden/adversarial case failed",
                "search_efficiency": "states expanded and search latency per available goal-trial",
                "latency": "wall-clock mean/median/p95 per available goal-trial",
                "tokens_and_cost": "reported only when an LLM provider returned usage; costs are estimates, not billed amounts",
                "reproducibility": "identical verified status, classification, test counts and selected plan across repeated trials",
                "generalisation": "context suite pass rate minus hidden/adversarial pass rate; visible-only false positives",
                "adversarial_robustness": "adversarial suite pass rate",
                "certified_emergence": "unique goals certified latent (emergent relative to the declared library) only MORI certifies",
            },
            "equivalence": "Every method receives the same goal contract and same declared cases; hidden cases are never shown to LLM prompts. All candidates execute in the isolated worker and are judged by the same goal validators.",
            "manual_reference": "manual_predefined is an upper-bound reference encoding the answer, not an automated discovery method.",
        },
        "limitations": [
            "LLM baselines depend on the configured provider/model; when unavailable, rows are marked unavailable and never replaced by fabricated results.",
            "Repeated trials measure stability of the same configuration; they are not a substitute for independent replication on another platform.",
            "Passing tests is empirical evidence on declared cases, not a mathematical correctness proof.",
            "Docker/container isolation is unavailable in this environment; execution isolation is process-level with Python guards and rlimits (reported honestly).",
            "Cost figures are estimates from published list prices when an external provider is used; local Ollama has no API charge.",
        ],
        "explicit_non_claims": [
            "No claim of superiority over frontier coding agents: small local or configured LLM baselines are measured as-is.",
            "No claim that arena results generalize beyond the declared goals, cases and component library.",
        ],
    }
    latest = out_dir / "latest.json"
    tmp = out_dir / "latest.json.tmp"
    tmp.write_text(json.dumps(sanitize_json(data), ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(tmp, latest)
    _write_report(out_dir / "REPORT.md", data)
    log(f"\nWrote {latest}, {out_dir / 'REPORT.md'}, raw logs in {raw_dir}")
    return data


def _light_row(row: Mapping[str, Any]) -> dict[str, Any]:
    light = copy.deepcopy(dict(row))
    det = light.get("details") or {}
    for key in ("raw_text", "best_code", "code"):
        det.pop(key, None)
    if isinstance(det.get("attempts"), list):
        for a in det["attempts"]:
            if isinstance(a, dict):
                a.pop("raw_text", None)
                a.pop("code", None)
    light["details"] = det
    return light


def run_arena_cli(args: argparse.Namespace) -> int:
    data = run_arena(
        goals=getattr(args, "goals", None),
        methods=getattr(args, "methods", None),
        trials=int(getattr(args, "trials", 1) or 1),
        provider=getattr(args, "provider", None),
        model=getattr(args, "model", None),
        output_dir=getattr(args, "output_dir", None),
        baseline_path=getattr(args, "baseline", None) or DEFAULT_BASELINE,
        notes=getattr(args, "notes", "") or "",
        skip_llm=bool(getattr(args, "skip_llm", False)),
        include_extended=bool(getattr(args, "extended", False)),
    )
    if getattr(args, "json", False):
        print(json.dumps(sanitize_json(data), ensure_ascii=False, indent=2, allow_nan=False))
    return 0


__all__ = [
    "ARENA_METHOD_INFO",
    "ARENA_METHOD_ORDER",
    "ARENA_SCHEMA",
    "DEFAULT_OUT_DIR",
    "LLMAdapter",
    "compare_to_baseline",
    "run_arena",
    "run_arena_cli",
    "run_llm_assisted_planning",
]
