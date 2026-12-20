"""Baseline methods measured in the MORI benchmark.

Every baseline is executed for real on the same goals and the same hidden
visible/holdout/adversarial cases. Nothing here invents success:

* ``manual_predefined`` is a hand-authored valid plan per goal and is reported
  as an upper-bound reference that encodes the answer (not a discovery method).
* ``surface_graph_search`` runs MORI's own planner with latent roles disabled.
* ``workflow_orchestration`` greedily chains advertised tools by keyword and
  type overlap.
* ``llm_tool_selection`` asks a local Ollama model (default ``qwen3.5:4b``) to
  select an operator sequence from the full catalogue, then binds and validates
  it. It is a small local model, never a frontier model.
* ``coding_agent`` asks the same local model for a standalone ``solve(inputs)``
  Python function and executes it in a restricted subprocess.
"""

from __future__ import annotations

import copy
import json
import re
import time
from typing import Any

from .. import components as _components  # noqa: F401
from ..adversary import PlanEvaluation, ProofLab, plan_digest
from ..core import REGISTRY, Registry, Type, unify
from ..goals import GOALS, GOAL_ORDER, Goal, resolve_goal
from ..goals.base import (
    CaseCheck,
    TestCase,
    aggregate_checks,
    check,
    suite_counts,
    ordered_suite_names,
    CONTEXT_SUITES,
)
from ..pipeline import run_discovery
from ..planner import discover
from .binding import BindResult, bind_op_to_pool, bind_sequence, goal_contract_lines, goal_outputs_bindable, operator_catalog_lines, pool_from_goal
from .code_exec import run_code_cases
from .llm import Generation, OllamaClient

METHOD_ORDER = (
    "mori",
    "manual_predefined",
    "surface_graph_search",
    "llm_tool_selection",
    "workflow_orchestration",
    "coding_agent",
)

METHOD_INFO: dict[str, dict[str, Any]] = {
    "mori": {
        "name": "MORI",
        "kind": "proposed",
        "short": "Latent-aware typed planner + isolated validation + necessity certificate",
        "description": (
            "Best-first typed search over surface and latent operator contracts, binding candidate DAGs and validating "
            "every candidate in a fresh isolated worker; surface-only closure, singleton check, validator mutation audit, "
            "fresh-worker replay and leave-one-out ablation produce a necessity certificate."
        ),
        "boundary": "Uses the declared contracts and latent roles; never sees expected test outputs during planning or execution.",
    },
    "manual_predefined": {
        "name": "Manual composition",
        "kind": "reference",
        "short": "Hand-authored valid plan per goal",
        "description": (
            "A human expert who already knows the answer writes the valid plan by hand for each goal. It is validated on "
            "the same cases. Search time is zero because no search happens."
        ),
        "boundary": "Upper-bound reference that encodes the answer; it is not an automated discovery method and has no certificate.",
    },
    "surface_graph_search": {
        "name": "Surface graph search",
        "kind": "baseline",
        "short": "MORI planner with latent affordances disabled",
        "description": (
            "The same typed best-first planner restricted to advertised surface contracts. Any plans it finds are executed "
            "and validated in the same isolated worker with the same validators."
        ),
        "boundary": "Cannot use latent roles; for goals whose solution needs one, it can only propose advertised shortcuts.",
    },
    "llm_tool_selection": {
        "name": "LLM tool selection",
        "kind": "baseline",
        "short": "Local Ollama qwen3.5:4b selects an operator sequence from the full catalogue",
        "description": (
            "A local Ollama model (qwen3.5:4b by default) receives the goal types and the full 55-operator catalogue "
            "(including latent roles) and returns a JSON operator sequence in three attempts. Each sequence is wired into a plan "
            "by a deterministic typed binder, then validated on all cases."
        ),
        "boundary": (
            "Small local model, not a frontier model. It only selects operator keys; a separate deterministic binder handles "
            "wiring and the same validators judge the result."
        ),
    },
    "workflow_orchestration": {
        "name": "Workflow orchestration",
        "kind": "baseline",
        "short": "Greedy keyword/type chaining of advertised tools",
        "description": (
            "Scores advertised tools (latent roles hidden) by text overlap with the goal request and type overlap with the "
            "required outputs, greedily chains type-compatible tools, binds the chain into a plan and validates it."
        ),
        "boundary": "Semantic tool matching with greedy type chaining; no backtracking, no latent roles, no proof search.",
    },
    "coding_agent": {
        "name": "Coding agent",
        "kind": "baseline",
        "short": "Local Ollama qwen3.5:4b writes a standalone solve(inputs) function",
        "description": (
            "A local Ollama model receives a precise input/output specification per goal and writes standalone Python "
            "(`solve(inputs) -> dict`) in up to two attempts (up to 2400 generated tokens each, stopping early if an attempt "
            "verifies). Each attempt runs in a restricted subprocess (network disabled, writes denied, CPU and wall-clock "
            "limits) and is judged with the same goal validators on all cases."
        ),
        "boundary": (
            "Small local model asked to re-implement the algorithm from a specification, not to compose the library. Single-shot "
            "code generation with no REPL or test feedback; not a full agentic IDE. Generated code runs only inside the "
            "restricted baseline worker, never in MORI's engine."
        ),
    },
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "its", "are", "was", "were", "has", "have", "had",
    "not", "but", "all", "any", "can", "will", "should", "must", "use", "using", "used", "you", "your", "our", "their",
    "per", "than", "then", "when", "where", "which", "what", "how", "who", "whom", "why", "also", "each", "every",
    "more", "most", "less", "least", "other", "over", "under", "between", "within", "without", "about", "above",
    "below", "after", "before", "during", "while", "one", "two", "three", "out", "off", "on", "in", "to", "of", "by",
    "as", "at", "is", "be", "or", "an", "a", "it", "if", "do", "does", "made", "make", "given", "returns", "return",
    "input", "inputs", "output", "outputs", "result", "results", "value", "values", "list", "dict", "float", "int",
    "str", "bool", "true", "false", "none", "object", "items", "item", "data", "goal", "required", "raw", "text",
}


def _matches(pattern: Type, ground: Type) -> bool:
    try:
        return unify(pattern, ground, {}) is not None
    except Exception:  # noqa: BLE001
        return str(pattern) == str(ground)


def _tokens(text: str) -> set[str]:
    out: set[str] = set()
    for raw in re.findall(r"[a-zA-Z][a-zA-Z0-9_+#.-]*", text.lower()):
        tok = raw.strip("._-#")
        if len(tok) < 3 or tok in STOPWORDS:
            continue
        out.add(tok)
        if tok.endswith("s") and len(tok) > 4:
            out.add(tok[:-1])
    return out


def _operator_text(op: Any, comp: Any) -> str:
    ins = " ".join(f"{p.name} {p.type}" for p in op.inputs)
    outs = " ".join(f"{p.name} {p.type}" for p in op.outputs)
    return " ".join(
        [
            op.key,
            comp.name,
            comp.family,
            op.summary,
            op.contribution,
            comp.summary,
            ins,
            outs,
            " ".join(comp.tags),
        ]
    )


# ---------------------------------------------------------------------------
# Row helpers
# ---------------------------------------------------------------------------


def _empty_row(method: str, goal: Goal, cases: list[TestCase], *, available: bool = True) -> dict[str, Any]:
    counts = suite_counts(cases)
    return {
        "method": method,
        "goal_id": goal.id,
        "goal_title": goal.title,
        "goal_short_title": goal.short_title,
        "goal_family": goal.family,
        "available": available,
        "verified": False,
        "visible_only_success": False,
        "classification": None,
        "certified": False,
        "candidates_proposed": 0,
        "valid_plans": 0,
        "invalid_plans": 0,
        "verified_plans": 0,
        "tests_passed": 0,
        "tests_total": len(cases),
        "pass_rate": 0.0,
        "suite_counts": counts,
        "suites": {s: {"passed": 0, "total": n} for s, n in counts.items()},
        "search_ms": None,
        "execution_ms": None,
        "total_ms": 0.0,
        "states_expanded": None,
        "llm_ms": None,
        "llm_tokens": None,
        "peak_rss_bytes": None,
        "uses_latent": False,
        "failures": [],
        "notes": "",
        "details": {},
    }


def _suite_breakdown(
    checks: list[dict[str, Any]] | list[CaseCheck],
    suites: tuple[str, ...] | None = None,
) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    if suites is None:
        names: list[str] = []
        for c in checks:
            name = c["suite"] if isinstance(c, dict) else c.suite
            if name not in names:
                names.append(name)
        suites = tuple(ordered_suite_names([{"suite": n} for n in names]))
    for suite in suites:
        items = [c for c in checks if (c["suite"] if isinstance(c, dict) else c.suite) == suite]
        if not items:
            continue
        passed = sum(1 for c in items if (c["passed"] if isinstance(c, dict) else c.passed))
        out[suite] = {"passed": passed, "total": len(items)}
    return out


def _eval_checks(goal: Goal, ev: PlanEvaluation) -> list[dict[str, Any]]:
    return [
        {
            "case_id": c.case_id,
            "suite": c.suite,
            "passed": c.passed,
            "checks": [dict(x) for x in c.checks],
            "counterexamples": list(c.counterexamples),
        }
        for c in ev.checks
    ]


def _context_only_success(suites: dict[str, Any]) -> bool:
    """True if every exposed context suite passed but the whole plan is not verified."""
    context = [suites[s] for s in ("visible", "development", "public") if s in suites]
    if not context:
        return False
    total = sum(int(c.get("total", 0) or 0) for c in context)
    passed = sum(int(c.get("passed", 0) or 0) for c in context)
    return bool(total > 0 and passed == total)


def _apply_eval_to_row(row: dict[str, Any], goal: Goal, lab: ProofLab, ev: PlanEvaluation) -> None:
    checks = _eval_checks(goal, ev)
    suites = _suite_breakdown(checks)
    row["verified"] = bool(ev.verified)
    row["verified_plans"] = 1 if ev.verified else 0
    row["tests_passed"] = int(ev.agg.get("passed_count", 0))
    row["tests_total"] = int(ev.agg.get("total", len(lab.cases)))
    row["pass_rate"] = round(row["tests_passed"] / max(1, row["tests_total"]), 4)
    row["suites"] = suites
    row["visible_only_success"] = bool(not ev.verified and _context_only_success(suites))
    row["peak_rss_bytes"] = ev.worker_meta.get("peak_rss_bytes")
    row["uses_latent"] = bool(ev.latent_ops)
    cex: list[str] = []
    if ev.first_failure:
        cex.extend(ev.first_failure.get("counterexamples") or [])
    row["failures"] = cex[:6]
    row["details"]["cases"] = checks
    row["details"]["sequence"] = list(ev.sequence)
    row["details"]["node_count"] = ev.node_count
    row["details"]["latent_ops"] = list(ev.latent_ops)
    row["details"]["sandbox_ok"] = bool(ev.worker_meta.get("sandbox_ok"))


def _best_eval(evals: list[PlanEvaluation]) -> PlanEvaluation | None:
    if not evals:
        return None
    return sorted(evals, key=lambda e: (0 if e.verified else 1, -int(e.agg.get("passed_count", 0)), e.node_count, e.digest))[0]


# ---------------------------------------------------------------------------
# MORI
# ---------------------------------------------------------------------------


def run_mori(goal_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    goal = resolve_goal(goal_id)
    cases = goal.cases()
    t0 = time.perf_counter()
    run = run_discovery(goal_id)
    wall = round((time.perf_counter() - t0) * 1000.0, 2)
    row = _empty_row("mori", goal, cases)
    row["classification"] = run["classification"]
    row["requests"] = 1
    cert = run["certificate"]
    row["certified"] = bool(cert.get("all_passed"))
    row["verified_plans"] = sum(1 for c in (run.get("candidates") or []) if c.get("verified"))
    row["candidates_proposed"] = len(run["candidates"]) if run.get("candidates") else 0
    row["valid_plans"] = sum(1 for c in (run.get("candidates") or []) if c.get("wall_ms") is not None)
    proof = run.get("proof")
    primary = next((c for c in (run.get("candidates") or []) if c.get("verified")), None)
    if primary is not None:
        checks = [
            {
                "case_id": c["case_id"],
                "suite": c["suite"],
                "passed": c["passed"],
                "checks": c.get("checks", []),
                "counterexamples": c.get("counterexamples", []),
            }
            for c in (proof or {}).get("cases", [])
        ]
        suites = _suite_breakdown(checks)
        row["verified"] = True
        row["tests_passed"] = int(primary["passed"])
        row["tests_total"] = int(primary["total"])
        row["pass_rate"] = round(row["tests_passed"] / max(1, row["tests_total"]), 4)
        row["suites"] = suites
        row["uses_latent"] = bool((cert.get("verified_plan") or {}).get("uses_latent"))
        row["details"]["verified_sequence"] = primary["sequence"]
        row["details"]["cases"] = checks
    else:
        # Best rejected candidate.
        best = sorted(run.get("candidates") or [], key=lambda c: (-int(c.get("passed", 0)), c["digest"]))[0] if run.get("candidates") else None
        checks = [
            {
                "case_id": c["case_id"],
                "suite": c["suite"],
                "passed": c["passed"],
                "checks": c.get("checks", []),
                "counterexamples": c.get("counterexamples", []),
            }
            for c in (best["cases"] if best else [])
        ]
        suites = _suite_breakdown(checks) if checks else {s: {"passed": 0, "total": n} for s, n in suite_counts(cases).items()}
        if best:
            row["tests_passed"] = int(best["passed"])
            row["tests_total"] = int(best["total"])
            row["pass_rate"] = round(row["tests_passed"] / max(1, row["tests_total"]), 4)
            row["failures"] = list((best.get("first_failure") or {}).get("counterexamples") or [])[:6]
            row["details"]["cases"] = checks
            row["details"]["rejected_sequence"] = best["sequence"]
        row["suites"] = suites
    row["search_ms"] = round(float(run["search"]["elapsed_ms"]), 3) if run.get("search") else None
    row["states_expanded"] = run["search"]["states_expanded"] if run.get("search") else None
    # Wall-clock observed by the worker per evaluated candidate batch (includes worker startup).
    row["execution_ms"] = round(sum(float(c.get("wall_ms") or 0.0) for c in (run.get("candidates") or [])), 2)
    row["total_ms"] = round(float(run["timings"].get("total_ms", wall)), 2)
    worker_metas = [c.get("sandbox") or {} for c in (run.get("candidates") or [])]
    rss = [m.get("peak_rss_bytes") for m in worker_metas if m.get("peak_rss_bytes")]
    if rss:
        row["peak_rss_bytes"] = max(rss)
    row["notes"] = cert.get("claim", "")
    audit = run.get("validator_audit") or {}
    repro = run.get("reproducibility") or {}
    ablation = run.get("ablation") or {}
    row["details"].update(
        {
            "run_id": run["id"],
            "certificate": cert,
            "cover": {
                "singleton_verified": (run.get("singleton") or {}).get("verified"),
                "singleton_pass": (run.get("singleton") or {}).get("pass"),
                "surface_closure_verified": (run.get("surface_closure") or {}).get("verified"),
                "surface_closure_pass": (run.get("surface_closure") or {}).get("pass"),
                "ablation_all_essential": ablation.get("all_essential"),
                "ablation_essential": len(ablation.get("essential_components") or []),
                "ablation_tested": ablation.get("components_tested"),
                "reproducible": repro.get("reproducible"),
                "worker_pids": [repro.get("original_worker_pid"), repro.get("rerun_worker_pid")],
                "validator_mutants_tested": audit.get("mutants_tested"),
                "validator_mutants_rejected": audit.get("mutants_rejected"),
                "validator_detection_rate": audit.get("detection_rate"),
                "validator_controls": audit.get("clean_controls"),
                "validator_controls_passed": audit.get("clean_controls_passed"),
                "all_candidates": [
                    {
                        "label": c["label"],
                        "digest": c["digest"],
                        "verified": c["verified"],
                        "passed": c["passed"],
                        "total": c["total"],
                        "sequence": c["sequence"],
                        "uses_latent": c["uses_latent"],
                        "latent_ops": c["latent_ops"],
                        "pre_score": c["pre_score"],
                        "first_failure": c["first_failure"],
                    }
                    for c in (run.get("candidates") or [])
                ],
            },
            "search": run.get("search"),
            "timings": run.get("timings"),
            "singleton": run.get("singleton"),
            "surface_closure": run.get("surface_closure"),
            "ablation": run.get("ablation"),
            "reproducibility": run.get("reproducibility"),
            "validator_audit": run.get("validator_audit"),
            "sandbox": run.get("sandbox"),
            "environment": run.get("environment"),
            "stages": run.get("stages"),
        }
    )
    raw = {"row": row, "run": run}
    return row, raw


# ---------------------------------------------------------------------------
# Manual composition (reference)
# ---------------------------------------------------------------------------


def run_manual(goal_id: str, lab: ProofLab) -> dict[str, Any]:
    goal = resolve_goal(goal_id)
    cases = goal.cases()
    row = _empty_row("manual_predefined", goal, cases)
    t0 = time.perf_counter()
    plan = goal.manual_plan()
    author_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    ev = lab.evaluate_many([("manual", plan)])[0]
    row["candidates_proposed"] = 1
    row["valid_plans"] = 1
    row["invalid_plans"] = 0
    _apply_eval_to_row(row, goal, lab, ev)
    row["search_ms"] = 0.0
    row["execution_ms"] = round(ev.wall_ms, 2)
    row["total_ms"] = round(author_ms + ev.wall_ms, 2)
    row["notes"] = "Hand-authored plan encodes the answer. Upper bound, not discovery; planning time is 0 by definition."
    row["details"].update({"digest": ev.digest, "authoring_ms": author_ms, "is_reference": True})
    return row


# ---------------------------------------------------------------------------
# Surface graph search
# ---------------------------------------------------------------------------


def run_surface_search(goal_id: str, lab: ProofLab, registry: Registry = REGISTRY) -> dict[str, Any]:
    goal = resolve_goal(goal_id)
    cases = goal.cases()
    row = _empty_row("surface_graph_search", goal, cases)
    t0 = time.perf_counter()
    res = discover(registry, goal.inputs, goal.outputs, include_latent=False)
    search_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    row["search_ms"] = search_ms
    row["states_expanded"] = res.stats.states_expanded
    row["candidates_proposed"] = len(res.candidates)
    evals = lab.evaluate_many(list(res.candidates)) if res.candidates else []
    row["verified_plans"] = sum(1 for e in evals if e.verified)
    row["valid_plans"] = sum(1 for e in evals if all(r.get("ok") for r in e.case_results))
    row["invalid_plans"] = max(0, len(res.candidates) - row["valid_plans"])
    best = _best_eval(evals)
    if best is not None:
        _apply_eval_to_row(row, goal, lab, best)
        row["execution_ms"] = round(sum(lab.batch_walls_ms), 2) if lab.batch_walls_ms else None
    else:
        row["suites"] = {s: {"passed": 0, "total": n} for s, n in suite_counts(cases).items()}
        row["notes"] = "Surface-only search produced no type-valid plan."
    row["total_ms"] = round(search_ms + (row["execution_ms"] or 0.0), 2)
    row["details"].update(
        {
            "search": {
                "states_generated": res.stats.states_generated,
                "states_expanded": res.stats.states_expanded,
                "states_pruned": res.stats.states_pruned,
                "operators_available": res.stats.operators_available,
                "candidates_found": res.stats.candidates_found,
            },
            "proposed": [{"sequence": list(c.sequence), "node_count": c.node_count, "latent_ops": list(c.latent_ops), "cost_units": round(c.cost_units, 3)} for c in res.candidates],
            "all_candidates": [
                {
                    "label": e.label,
                    "digest": e.digest,
                    "verified": e.verified,
                    "passed": e.agg.get("passed_count", 0),
                    "total": e.agg.get("total", 0),
                    "sequence": list(e.sequence),
                    "uses_latent": bool(e.latent_ops),
                    "latent_ops": list(e.latent_ops),
                    "first_failure": e.first_failure,
                }
                for e in evals
            ],
        }
    )
    return row


# ---------------------------------------------------------------------------
# Workflow orchestration (heuristic semantic beam over advertised tools)
# ---------------------------------------------------------------------------


def _tcompat(a: Any, b: Any) -> bool:
    """Structural type compatibility treating type variables as wildcards."""
    if getattr(a, "is_var", False) or getattr(b, "is_var", False):
        return True
    if getattr(a, "name", None) != getattr(b, "name", None):
        return False
    if len(getattr(a, "args", ())) != len(getattr(b, "args", ())):
        return False
    return all(_tcompat(x, y) for x, y in zip(a.args, b.args))


def _norm_type(t: Any) -> str:
    if getattr(t, "is_var", False):
        return "_"
    args = getattr(t, "args", ())
    if not args:
        return str(t.name)
    return f"{t.name}<{','.join(_norm_type(a) for a in args)}>"


def _type_distance_table(goal: Goal, ops: list[Any]) -> list[tuple[Any, int]]:
    """Approximate number of advertised-tool hops from a type to the nearest goal output type."""
    goal_types = [gp.type for gp in goal.outputs]
    reps: dict[str, Any] = {}
    for gt in goal_types:
        reps[_norm_type(gt)] = gt
    for op in ops:
        for p in list(op.inputs) + list(op.outputs):
            reps.setdefault(_norm_type(p.type), p.type)
    keys = list(reps.keys())
    dist: dict[str, int] = {}
    for k, t in reps.items():
        dist[k] = 0 if any(_tcompat(t, gt) for gt in goal_types) else 99
    changed = True
    guard = 0
    while changed and guard < 200:
        changed = False
        guard += 1
        for op in ops:
            out_d = min((dist.get(_norm_type(p.type), 99) for p in op.outputs), default=99)
            if out_d >= 99:
                continue
            cand = 1 + out_d
            for inp in op.inputs:
                for k in keys:
                    if dist[k] <= cand:
                        continue
                    if _tcompat(reps[k], inp.type) or _tcompat(inp.type, reps[k]):
                        dist[k] = cand
                        changed = True
    return [(reps[k], dist[k]) for k in keys]


def _dist_lookup(t: Any, table: list[tuple[Any, int]]) -> int:
    best = 99
    for rep, d in table:
        if d < best and (_tcompat(t, rep) or _tcompat(rep, t)):
            best = d
    return best


def _workflow_beam(goal: Goal, registry: Registry = REGISTRY, beam_width: int = 8, max_depth: int = 12) -> tuple[list[str] | None, str | None, list[dict[str, Any]]]:
    goal_text = " ".join([goal.title, goal.short_title, goal.question, goal.family])
    goal_toks = _tokens(goal_text)
    ops = sorted(registry.operators(include_latent=False), key=lambda o: o.key)
    op_tokens: dict[str, set[str]] = {}
    for op in ops:
        comp = registry.get(op.component_id)
        op_tokens[op.key] = _tokens(_operator_text(op, comp))
    dist = _type_distance_table(goal, ops)
    relevance: dict[str, float] = {}
    for op in ops:
        overlap = len(op_tokens[op.key] & goal_toks)
        goal_hits = sum(1 for outp in op.outputs if any(_tcompat(outp.type, gp.type) for gp in goal.outputs))
        relevance[op.key] = 1.0 * overlap + 4.0 * goal_hits - 0.03 * op.cost_units

    def min_dist(pool: list[dict[str, Any]]) -> int:
        return min((_dist_lookup(a["type"], dist) for a in pool), default=99)

    beam: list[dict[str, Any]] = [{"seq": (), "pool": pool_from_goal(goal), "score": 0.0, "gain": 0, "trace": []}]
    completed: list[dict[str, Any]] = []
    for depth in range(max_depth):
        for state in beam:
            if goal_outputs_bindable(goal, state["pool"]):
                completed.append(state)
        if completed:
            completed.sort(key=lambda s: (-s["score"], len(s["seq"]), s["seq"]))
            best = completed[0]
            return list(best["seq"]), None, best["trace"]
        children: list[dict[str, Any]] = []
        for state in beam:
            used_ops = set(state["seq"])
            cur_min = min_dist(state["pool"])
            for op in ops:
                if op.key in used_ops:
                    continue
                bound = bind_op_to_pool(op, state["pool"])
                if bound is None:
                    continue
                pairs, used, produced = bound
                node_id = f"n{len(state['seq'])}"
                new_pool = list(state["pool"])
                for p in produced:
                    new_pool.append({"ref": f"{node_id}:{p['name']}", "type": p["type"], "provides": p["provides"]})
                new_min = min_dist(new_pool)
                type_gain = max(0, cur_min - new_min) if cur_min < 99 else 0
                progress_bonus = 0.15 * sum(1 for _, ref in pairs if not ref.startswith("input:"))
                add = relevance[op.key] + 0.6 * type_gain + progress_bonus
                trace_entry = {
                    "depth": depth + 1,
                    "operator": op.key,
                    "relevance": round(relevance[op.key], 3),
                    "type_gain": type_gain,
                    "delta_score": round(add, 3),
                }
                children.append(
                    {
                        "seq": state["seq"] + (op.key,),
                        "pool": new_pool,
                        "score": state["score"] + add,
                        "gain": state["gain"] + type_gain,
                        "trace": state["trace"] + [trace_entry],
                    }
                )
        if not children:
            return None, "no bindable advertised operator remains before all required outputs are produced", (beam[0]["trace"] if beam else [])
        children.sort(
            key=lambda s: (
                0 if goal_outputs_bindable(goal, s["pool"]) else 1,
                -s["gain"],
                -(s["score"] / max(1, len(s["seq"]))),
                -s["score"],
                s["seq"],
            )
        )
        beam = children[:beam_width]
    for state in beam:
        if goal_outputs_bindable(goal, state["pool"]):
            completed.append(state)
    if completed:
        completed.sort(key=lambda s: (-s["score"], len(s["seq"]), s["seq"]))
        return list(completed[0]["seq"]), None, completed[0]["trace"]
    return None, f"beam search reached depth {max_depth} without producing every required output", (beam[0]["trace"] if beam else [])


def run_workflow(goal_id: str, lab: ProofLab, registry: Registry = REGISTRY) -> dict[str, Any]:
    goal = resolve_goal(goal_id)
    cases = goal.cases()
    row = _empty_row("workflow_orchestration", goal, cases)
    t0 = time.perf_counter()
    seq, err, trace = _workflow_beam(goal, registry)
    gen_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    row["search_ms"] = gen_ms
    row["candidates_proposed"] = 1 if (seq or err is None) else 0
    row["details"]["trace"] = trace
    row["details"]["proposed_sequence"] = seq or []
    bind = bind_sequence(goal, seq, registry) if seq and err is None else BindResult(ok=False, error=err or "no chain produced", sequence=list(seq or []))
    if not bind.ok:
        row["invalid_plans"] = 1
        row["candidates_proposed"] = max(row["candidates_proposed"], 1)
        row["suites"] = {s: {"passed": 0, "total": n} for s, n in suite_counts(cases).items()}
        row["notes"] = f"Workflow chain could not be bound into a valid plan: {bind.error}"
        row["failures"] = [f"binding failed: {bind.error}"]
        row["total_ms"] = gen_ms
        row["details"]["bind_error"] = bind.error
        return row
    ev = lab.evaluate_many([("workflow", bind.plan)])[0]
    row["valid_plans"] = 1
    _apply_eval_to_row(row, goal, lab, ev)
    row["execution_ms"] = round(ev.wall_ms, 2)
    row["total_ms"] = round(gen_ms + ev.wall_ms, 2)
    row["details"]["binding"] = bind.to_dict()
    row["details"]["digest"] = ev.digest
    if not ev.verified:
        row["notes"] = "Advertised-only workflow chain was bound and executed, but failed validation."
    return row


# ---------------------------------------------------------------------------
# LLM tool selection (local Ollama)
# ---------------------------------------------------------------------------

TOOL_SYSTEM = (
    "You are a tool-selection baseline for a typed component library. You never write code. "
    "Given typed goal inputs, required typed outputs and a catalogue of typed operators, choose an ordered list of "
    "operator keys that wires the inputs into every required output.\n"
    "Rules:\n"
    "- Use only operator keys exactly as listed in the catalogue.\n"
    "- An operator may consume the goal inputs or outputs produced by earlier operators, and each input port must "
    "receive an artifact of the same type.\n"
    "- Do not include an operator whose output is never used.\n"
    "- Prefer the fewest operators that produce all required outputs.\n"
    "- Reply with JSON only, exactly of the form {\"operators\": [\"op_key_1\", \"op_key_2\", ...]}."
)

TOOL_SYSTEM_SHORT = (
    "Select an ordered operator sequence from the typed catalogue that transforms the goal inputs into every required "
    "output. Reply with JSON only: {\"operators\": [\"key\", ...]}. Use exact keys, match types, no unused operators."
)

JSON_SCHEMA_OPERATORS = {
    "type": "object",
    "properties": {
        "operators": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["operators"],
}


def _catalog_block(registry: Registry) -> str:
    return "\n".join(operator_catalog_lines(registry, include_latent=True))


def _parse_operators(text: str) -> tuple[list[str] | None, str | None]:
    raw = (text or "").strip()
    if not raw:
        return None, "empty response"
    cleaned = raw
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict) and isinstance(obj.get("operators"), list):
            seq = [str(x) for x in obj["operators"] if isinstance(x, (str, int, float))]
            return seq, None
        if isinstance(obj, list) and all(isinstance(x, str) for x in obj):
            return list(obj), None
        return None, "JSON did not contain an 'operators' list"
    except Exception:  # noqa: BLE001
        pass
    # Tolerate prose around a single JSON object.
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(cleaned[start : end + 1])
            if isinstance(obj, dict) and isinstance(obj.get("operators"), list):
                return [str(x) for x in obj["operators"]], None
        except Exception:  # noqa: BLE001
            pass
    m = re.search(r'"operators"\s*:\s*\[(.*?)\]', cleaned, flags=re.S)
    if m:
        seq = re.findall(r'"([^"]+)"', m.group(1))
        if seq:
            return seq, None
    return None, "could not parse any operator list from the response"


def _tool_prompt(goal: Goal, registry: Registry, variant: int) -> tuple[str, str, bool | dict[str, Any]]:
    # The catalogue comes first and the system prompt is identical across goals
    # and attempts, so the local runner can reuse its prompt-prefix cache. We do
    # not force a JSON grammar here: structured-output decoding stalled the MLX
    # runner on this machine, and the model already follows the JSON instruction
    # without it (parsing is tolerant and recorded per attempt).
    catalog = _catalog_block(registry)
    lines = [
        f"OPERATOR CATALOGUE ({len(registry.operators(include_latent=True))} operators, including any latent roles marked [LATENT])",
        catalog,
        "",
        "TYPED GOAL CONTRACT",
        *goal_contract_lines(goal),
        "",
    ]
    if variant == 0:
        lines.append("Select the ordered operator sequence that produces every required output. Return JSON only: {\"operators\": [...]}")
    elif variant == 1:
        lines.append(
            "Plan carefully: first decide which operator produces each required output, then which operators produce its inputs, "
            "working backward to the goal inputs. Then list all chosen operators in forward execution order. "
            "Return JSON only: {\"operators\": [...]}"
        )
    else:
        lines.append("Return the shortest valid sequence as JSON only: {\"operators\": [...]}")
    return TOOL_SYSTEM, "\n".join(lines), False


def run_llm_tool_selection(goal_id: str, lab: ProofLab, client: OllamaClient, registry: Registry = REGISTRY, *, attempts: int = 3) -> dict[str, Any]:
    goal = resolve_goal(goal_id)
    cases = goal.cases()
    row = _empty_row("llm_tool_selection", goal, cases)
    avail = client.availability()
    row["details"]["model"] = client.model
    row["details"]["num_ctx"] = client.num_ctx
    row["details"]["attempts"] = []
    if not avail["available"]:
        row["available"] = False
        row["notes"] = f"LLM baseline unavailable: {avail['reason']}"
        row["details"]["unavailable_reason"] = avail["reason"]
        return row

    attempt_records: list[dict[str, Any]] = []
    bound_plans: list[tuple[str, dict[str, Any]]] = []
    generations_ok = 0
    total_llm_ms = 0.0
    total_tokens = 0
    for variant in range(attempts):
        system, prompt, fmt = _tool_prompt(goal, registry, variant)
        gen: Generation = client.generate(
            prompt,
            system=system,
            json_format=fmt,
            num_predict=260,
            seed=0,
            tag=f"tool_selection:{goal_id}:attempt-{variant + 1}",
        )
        rec: dict[str, Any] = {
            "attempt": variant + 1,
            "strategy": ["direct", "backward-planning", "shortest-sequence-schema"][variant % 3],
            "generation": {
                "ok": gen.ok,
                "wall_ms": gen.wall_ms,
                "model": gen.model,
                "error": gen.error,
                "eval_count": gen.eval_count,
                "prompt_eval_count": gen.prompt_eval_count,
                "done_reason": gen.done_reason,
            },
            "raw_text": (gen.text or "")[:6000],
        }
        attempt_records.append(rec)
        if gen.ok:
            generations_ok += 1
            total_llm_ms += gen.wall_ms
            total_tokens += int(gen.eval_count or 0) + int(gen.prompt_eval_count or 0)
        if not gen.ok:
            rec["parse_error"] = f"generation failed: {gen.error}"
            continue
        seq, parse_err = _parse_operators(gen.text)
        if seq is None:
            rec["parse_error"] = parse_err
            continue
        rec["parsed_operators"] = seq
        bind = bind_sequence(goal, seq, registry)
        rec["binding"] = bind.to_dict()
        if not bind.ok:
            rec["bind_error"] = bind.error
            continue
        # De-duplicate bound plans across attempts by digest.
        digest = plan_digest(bind.plan)
        if all(plan_digest(p) != digest for _, p in bound_plans):
            bound_plans.append((f"attempt-{variant + 1}", bind.plan))
        rec["bound_sequence"] = bind.sequence

    row["llm_ms"] = round(total_llm_ms, 1) if generations_ok else None
    row["llm_tokens"] = total_tokens if generations_ok else None
    row["search_ms"] = row["llm_ms"]
    parsed_count = sum(1 for r in attempt_records if "parsed_operators" in r)
    row["candidates_proposed"] = parsed_count
    row["invalid_plans"] = sum(1 for r in attempt_records if "parsed_operators" in r and "bind_error" in r)
    if generations_ok == 0:
        errors = [r["generation"].get("error") for r in attempt_records if r["generation"].get("error")]
        row["available"] = False
        row["notes"] = f"LLM generation failed on every attempt: {errors[0] if errors else 'unknown error'}"
        row["details"]["attempts"] = attempt_records
        return row

    evals: list[PlanEvaluation] = []
    if bound_plans:
        evals = lab.evaluate_many(bound_plans)
        by_digest = {e.digest: e for e in evals}
        for rec in attempt_records:
            bind_info = rec.get("binding")
            if not isinstance(bind_info, dict) or not bind_info.get("ok"):
                continue
            ev = by_digest.get(plan_digest(bind_info["plan"]))
            if ev is not None:
                rec["validation"] = {
                    "verified": ev.verified,
                    "passed": ev.agg.get("passed_count", 0),
                    "total": ev.agg.get("total", 0),
                    "first_failure": ev.first_failure,
                }
    row["valid_plans"] = len(bound_plans)
    row["verified_plans"] = sum(1 for e in evals if e.verified)
    best = _best_eval(evals)
    if best is not None:
        _apply_eval_to_row(row, goal, lab, best)
        row["execution_ms"] = round(sum(lab.batch_walls_ms), 2) if lab.batch_walls_ms else None
        row["details"]["best_attempt_label"] = best.label
    else:
        row["suites"] = {s: {"passed": 0, "total": n} for s, n in suite_counts(cases).items()}
        row["notes"] = "No attempt produced a bindable type-correct plan."
    row["total_ms"] = round((row["llm_ms"] or 0.0) + (row["execution_ms"] or 0.0), 2)
    row["details"]["attempts"] = attempt_records
    row["details"]["bound_plans"] = [
        {
            "label": e.label,
            "environment": client.model,
            "verified": e.verified,
            "passed": e.agg.get("passed_count", 0),
            "total": e.agg.get("total", 0),
            "sequence": list(e.sequence),
            "latent_ops": list(e.latent_ops),
            "first_failure": e.first_failure,
        }
        for e in evals
    ]
    return row


# ---------------------------------------------------------------------------
# Coding agent (local Ollama writes standalone Python, runs isolated)
# ---------------------------------------------------------------------------

CODING_SYSTEM = (
    "You are a careful Python engineer. Write standalone Python 3 code, using only the standard library (math, itertools, "
    "collections, json, statistics, heapq, fractions, re, datetime). Do not use numpy, scipy or any network/file access. "
    "The code must define solve(inputs: dict) -> dict. Return only the Python code, no markdown fences and no explanation."
)

CODING_SPECS: dict[str, str] = {
    "energy": """SPEC — battery peak-shaving schedule
inputs = {
  "load": {"text": CSV text "hour,kw" with 24 rows (hour 0..23, floating kW)},
  "tariff": {"text": CSV text "hour,price_per_kwh" with 24 rows},
  "battery": {"chemistry": str, "capacity_kwh": float, "max_charge_kw": float, "max_discharge_kw": float,
              "charge_efficiency": float, "discharge_efficiency": float, "initial_soc_kwh": float, "terminal_soc_min_kwh": float},
  "policy": {"horizon_hours": 24, "peak_limit_kw": float, "soc_step_kwh": float, "optimality_tolerance_pct": float},
}
Physics for each hour t (1h steps): grid[t] = load[t] + charge_kw[t] - discharge_kw[t];
0 <= grid[t] <= peak_limit_kw (no export allowed); 0 <= charge_kw[t] <= max_charge_kw; 0 <= discharge_kw[t] <= max_discharge_kw;
charge_kw[t] and discharge_kw[t] must not both be positive; soc[0] = initial_soc_kwh;
soc[t+1] = soc[t] + charge_kw[t]*charge_efficiency - discharge_kw[t]/discharge_efficiency;
every soc[t+1] must lie on the soc_step_kwh grid (multiple of policy["soc_step_kwh"]) and satisfy 0 <= soc <= capacity_kwh;
final soc[24] >= terminal_soc_min_kwh. Cost = sum_t grid[t]*price[t]. The schedule must be physically feasible AND its cost must be
within optimality_tolerance_pct percent of the true minimum-cost MILP optimum (within $0.02).
Return {"schedule": {"setpoints": [24 x {"hour": t, "soc_start_kwh": soc[t], "soc_end_kwh": soc[t+1],
        "charge_kw": c, "discharge_kw": d}], "horizon": 24, "declared_cost": total_cost,
        "state_step_kwh": policy["soc_step_kwh"], "created_by": str},
        "certificate": {"feasible": True, "horizon": 24, "cost": total_cost, "peak_grid_kw": max(grid),
        "peak_limit_kw": policy["peak_limit_kw"], "terminal_soc_kwh": soc[24], "terminal_soc_min_kwh": terminal_soc_min_kwh,
        "checks": [str], "limitations": [str]}}.""",
    "features": """SPEC — optimal feature panel under a budget
inputs = {"features": {"text": CSV text "feature,info_gain,cost_usd" (info_gain and cost_usd are integers; one row per candidate feature)},
          "policy": {"budget_usd": int, "max_single_feature_share_pct": int}}
Choose a subset of distinct features with total cost_usd <= budget_usd that maximises total info_gain (an exact 0/1 knapsack optimum;
greedy by gain/cost ratio is NOT always optimal). Any subset achieving the exact maximum gain with cost <= budget is accepted.
Return {"feature_set": {"features": [{"id": name, "feature": name, "info_gain": gain, "cost_usd": cost} for each selected feature],
        "feature_names": [names], "total_gain": sum_gain, "total_cost_usd": sum_cost, "budget_usd": budget_usd, "method": str},
        "certificate": {"within_budget": True, "budget_usd": budget_usd, "total_cost_usd": sum_cost, "total_gain": sum_gain,
        "n_selected": count, "checks": [str], "limitations": [str]}}.""",
    "sensors": """SPEC — calibrated lagged coupling test between two sensor channels
inputs = {"raw": {"text": CSV text "timestamp,sensor_a,sensor_b" with irregular timestamps in seconds}}
Procedure: parse rows; linearly interpolate both channels onto a regular grid dt = 1.0 s from the first to the last timestamp (if consecutive samples
are more than 8.0 s apart, linearly bridge the gap instead of extrapolating); remove the best-fit linear trend from each channel and z-score each
(mean 0, unit standard deviation). Scan integer lags L in -10..10. At lag L, pair a[i] with b[i+L] over the overlapping indices and compute Pearson r
(for L >= 0 compare a[i] with b[i+L]; for L < 0 compare a[i-L] with b[i]); choose the lag with maximum |r|. Call that lag_samples (positive means b follows a).
Compute a circular-shift surrogate null: 249 permutations with numpy's default_rng(1729).integers(n//8, n - n//8, size=249); for each shift roll b
right by shift, rescan all 21 lags and keep the maximum |r|; p_value = (1 + count(null_max >= observed_max)) / 250.
Decision: coupled iff p_value <= 0.004 and observed_max >= 0.2.
Return {"report": {"decision": "coupled" or "not_coupled", "is_coupled": bool, "lag_samples": int or None,
        "lag_seconds": lag_samples * 1.0 or None, "signed_lag": int or None, "observed_corr": signed r at best lag,
        "max_abs_corr": abs(observed_corr), "p_value": p_value, "alpha": 0.004, "min_effect": 0.2, "confidence": 1.0 - p_value,
        "method": str, "evidence": {"null_q95": float, "null_mean": float, "permutations": 249}, "limitations": [str]}}.
If not coupled, set lag_samples, lag_seconds and signed_lag to None.""",
    "audit": """SPEC — duplicate vendor payment audit
inputs = {"ledger": {"text": CSV text "payment_id,date,vendor,invoice_no,amount,currency,status" (date YYYY-MM-DD)},
          "policy": {"window_days": int, "name_similarity_threshold": float, "amount_tolerance_pct": float,
                     "allow_missing_invoice_rule": bool, "currency": str}}
Normalise vendors: lowercase, replace punctuation with spaces, collapse whitespace. Normalise invoice numbers to uppercase alphanumerics; empty means missing (None).
Two payments are linked as duplicates iff ALL hold: same currency; abs(date_a - date_b) in days <= window_days; relative amount difference
abs(amt_a - amt_b)/max(amt_a, amt_b)*100 <= amount_tolerance_pct; normalized Levenshtein similarity of normalised vendor names
(1 - edit_distance/max(len_a, len_b)) >= name_similarity_threshold; and invoices satisfy (both present and equal) OR (at least one is missing AND
allow_missing_invoice_rule is true). If both invoices are present and different, the pair is NOT linked.
Suspect groups are the connected components (union-find over linked pairs) with 2 or more payments. In each group sort payments by (date, payment_id);
the first is retained. recoverable_amount = sum of amounts of all other members rounded to 2 decimals; total_amount = sum of all member amounts rounded to 2;
group vendor = normalised vendor of retained payment; total_recoverable = sum of group recoverable amounts (2 decimals); flagged_payment_ids = sorted union;
groups sorted by first payment id.
Return {"report": {"suspect_groups": [{"payment_ids": [ids sorted by date,id], "size": n, "vendor": normalised vendor,
        "retained_payment_id": id, "retained_date": date, "total_amount": float, "recoverable_amount": float,
        "members": [{"payment_id", "date", "vendor": raw vendor, "invoice_no": raw invoice, "amount": float, "status"}],
        "rationale": str}], "n_groups": n, "flagged_payment_ids": [ids], "total_recoverable": float, "currency": "USD",
        "method": str, "limitations": [str]}}.""",
}


def _extract_code(text: str) -> str:
    """Pull Python source out of a model response.

    Handles fenced blocks with or without a closing fence (a response cut off at
    the token limit often opens a fence and never closes it), and the common
    case where the model writes a prose preamble before an unfenced script.
    """
    raw = (text or "").strip()
    m = re.search(r"```(?:python|py)?[ \t]*\r?\n?(.*?)(?:```|\Z)", raw, flags=re.S)
    if m:
        return m.group(1).strip()
    # No fence: drop a short prose preamble that precedes the first code line.
    lines = raw.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"^(?:import\s+\w|from\s+\w[\w.]*\s+import\s|def\s+solve\s*\(|#!.*python)", line.strip()):
            return "\n".join(lines[i:]).strip()
    return raw


def _evaluate_code_attempt(goal: Goal, cases: list[TestCase], code: str, *, timeout_s: float = 30.0) -> dict[str, Any]:
    inputs = [{"case_id": c.id, "inputs": c.inputs} for c in cases]
    t0 = time.perf_counter()
    raws, meta, wall = run_code_cases(code, inputs, timeout_s=timeout_s, cpu_seconds=10)
    by_id = {r.get("case_id"): r for r in raws if isinstance(r, dict)}
    checks: list[CaseCheck] = []
    case_rows: list[dict[str, Any]] = []
    all_executed = True
    for c in cases:
        r = by_id.get(c.id) or {"ok": False, "error_type": "MissingResult", "error": "worker returned no result for this case"}
        if not r.get("ok"):
            all_executed = False
            msg = f"{r.get('error_type')}: {r.get('error')}"
            chk = CaseCheck(
                case_id=c.id,
                suite=c.suite,
                passed=False,
                checks=[check("executes", False, msg[:300])],
                metrics={},
                counterexamples=[f"{c.id} ({c.suite}): {msg[:240]}"],
            )
        else:
            try:
                chk = goal.validate_case(c, copy.deepcopy(r.get("outputs") or {}))
            except Exception as exc:  # noqa: BLE001
                all_executed = False
                chk = CaseCheck(
                    case_id=c.id,
                    suite=c.suite,
                    passed=False,
                    checks=[check("validator_can_read_output", False, f"{type(exc).__name__}: {exc}"[:300])],
                    metrics={},
                    counterexamples=[f"{c.id} ({c.suite}): output could not be validated: {type(exc).__name__}: {exc}"[:240]],
                )
        checks.append(chk)
        case_rows.append({"case_id": c.id, "suite": c.suite, "passed": chk.passed, "checks": chk.checks, "counterexamples": chk.counterexamples})
    agg = aggregate_checks(checks)
    verified = bool(agg["passed"]) and all_executed and len(checks) == len(cases)
    first_failure = None
    for chk in checks:
        if not chk.passed:
            first_failure = {"case_id": chk.case_id, "suite": chk.suite, "counterexamples": chk.counterexamples[:3]}
            break
    return {
        "verified": verified,
        "passed": int(agg.get("passed_count", 0)),
        "total": int(agg.get("total", len(cases))),
        "pass_rate": float(agg.get("pass_rate", 0.0)),
        "suites": {s: {"passed": v["passed"], "total": v["total"]} for s, v in (agg.get("suites") or {}).items()},
        "failures": (first_failure or {}).get("counterexamples", []),
        "cases": case_rows,
        "first_failure": first_failure,
        "meta": meta,
        "wall_ms": wall,
        "wall_s": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def run_coding_agent(goal_id: str, client: OllamaClient, *, attempts: int = 2, code_timeout_s: float = 30.0) -> dict[str, Any]:
    goal = resolve_goal(goal_id)
    cases = goal.cases()
    row = _empty_row("coding_agent", goal, cases)
    row["details"]["model"] = client.model
    row["details"]["num_ctx"] = client.num_ctx
    row["details"]["attempts"] = []
    if goal_id not in CODING_SPECS:
        row["available"] = False
        row["notes"] = (
            "Coding-agent baseline unavailable: no code-generation specification is defined for this extended goal; "
            "the row is intentionally left unevaluated rather than fabricated."
        )
        row["details"]["unavailable_reason"] = "no_coding_agent_spec_for_goal"
        return row
    avail = client.availability()
    if not avail["available"]:
        row["available"] = False
        row["notes"] = f"Coding-agent baseline unavailable: {avail['reason']}"
        row["details"]["unavailable_reason"] = avail["reason"]
        return row
    spec = CODING_SPECS[goal_id]
    prompts = [
        f"Write Python code that solves this specification exactly.\n\n{spec}",
        (
            "Write Python code that solves this specification exactly. Check every constraint, boundary condition and rounding rule in the "
            "specification before answering, and make the code work for arbitrary valid inputs of this schema.\n\n" + spec
        ),
    ]
    attempt_records: list[dict[str, Any]] = []
    evaluated: list[tuple[int, dict[str, Any], str]] = []
    generations_ok = 0
    total_llm_ms = 0.0
    total_tokens = 0
    for i in range(attempts):
        gen = client.generate(
            prompts[i % len(prompts)],
            system=CODING_SYSTEM,
            json_format=False,
            num_predict=2400,
            seed=0,
            tag=f"coding_agent:{goal_id}:attempt-{i + 1}",
        )
        rec: dict[str, Any] = {
            "attempt": i + 1,
            "truncated": gen.done_reason == "length",
            "generation": {
                "ok": gen.ok,
                "wall_ms": gen.wall_ms,
                "model": gen.model,
                "error": gen.error,
                "eval_count": gen.eval_count,
                "prompt_eval_count": gen.prompt_eval_count,
                "done_reason": gen.done_reason,
            },
        }
        if gen.ok:
            generations_ok += 1
            total_llm_ms += gen.wall_ms
            total_tokens += int(gen.eval_count or 0) + int(gen.prompt_eval_count or 0)
            code = _extract_code(gen.text)
            rec["raw_text"] = (gen.text or "")[:12000]
            rec["code"] = code[:12000]
            rec["code_chars"] = len(code)
            if not code.strip():
                rec["execution"] = {"verified": False, "passed": 0, "total": len(cases), "failures": ["model returned empty code"]}
            else:
                ev = _evaluate_code_attempt(goal, cases, code, timeout_s=code_timeout_s)
                rec["execution"] = {
                    "verified": ev["verified"],
                    "passed": ev["passed"],
                    "total": ev["total"],
                    "pass_rate": ev["pass_rate"],
                    "suites": ev["suites"],
                    "failures": ev["failures"],
                    "wall_ms": ev["wall_ms"],
                    "worker": ev["meta"],
                    "first_failure": ev["first_failure"],
                }
                evaluated.append((i, ev, code))
                # Store per-case checks (without hidden inputs) for the raw log.
                rec["execution"]["cases"] = [
                    {"case_id": c["case_id"], "suite": c["suite"], "passed": c["passed"], "checks": c["checks"], "counterexamples": c["counterexamples"]}
                    for c in ev["cases"]
                ]
        else:
            rec["generation_error"] = gen.error
        attempt_records.append(rec)
        # Best-of-two: an attempt that fully verifies needs no further generation.
        if (rec.get("execution") or {}).get("verified") is True:
            break

    row["llm_ms"] = round(total_llm_ms, 1) if generations_ok else None
    row["llm_tokens"] = total_tokens if generations_ok else None
    row["search_ms"] = row["llm_ms"]
    row["candidates_proposed"] = len(evaluated)
    row["invalid_plans"] = max(0, len(evaluated) - sum(1 for _, ev, _ in evaluated if all((c["checks"] and c["checks"][0]["name"] != "executes") for c in ev["cases"])))
    if generations_ok == 0:
        errors = [r["generation"].get("error") for r in attempt_records if r["generation"].get("error")]
        row["available"] = False
        row["notes"] = f"Coding-agent generation failed on every attempt: {errors[0] if errors else 'unknown error'}"
        row["details"]["attempts"] = attempt_records
        return row
    if not evaluated:
        row["suites"] = {s: {"passed": 0, "total": n} for s, n in suite_counts(cases).items()}
        row["notes"] = "Coding agent returned no executable code."
    else:
        best_i, best, best_code = sorted(evaluated, key=lambda x: (0 if x[1]["verified"] else 1, -x[1]["passed"], x[0]))[0]
        row["verified_plans"] = sum(1 for _, ev, _ in evaluated if ev["verified"])
        row["verified"] = bool(best["verified"])
        row["tests_passed"] = int(best["passed"])
        row["tests_total"] = int(best["total"])
        row["pass_rate"] = round(float(best["pass_rate"]), 4)
        row["suites"] = best["suites"]
        row["visible_only_success"] = bool(not best["verified"] and _context_only_success(best["suites"]))
        row["failures"] = best["failures"][:6]
        row["peak_rss_bytes"] = (best["meta"] or {}).get("peak_rss_bytes")
        row["execution_ms"] = round(best["wall_ms"], 2)
        row["details"]["best_attempt"] = best_i + 1
        row["details"]["cases"] = best["cases"]
        row["details"]["best_first_failure"] = best["first_failure"]
        row["details"]["best_code"] = best_code[:12000]
        if not best["verified"]:
            row["notes"] = "Generated code ran in the restricted worker but did not pass validation."
    row["total_ms"] = round((row["llm_ms"] or 0.0) + (row["execution_ms"] or 0.0), 2)
    row["details"]["attempts"] = attempt_records
    return row
