"""Search diagnostics, diversity metrics and execution observability.

Pure reporting helpers: nothing here mutates planner candidate ordering, plan
execution, validation or certificates. All metrics are derived from the actual
search result / worker metadata that were really produced.

Security boundary for observability: execution facts include limits, guards,
timing, output hashes (never output values), memory and worker identity. Hidden
inputs and hidden expected values are never included.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter
from typing import Any, Iterable, Sequence

from .core import Registry

SEARCH_SCHEMA = "mori.observability.search.v1"
EXECUTION_SCHEMA = "mori.observability.execution.v1"
RUN_SCHEMA = "mori.observability.v1"

SAFE_SANDBOX_KEYS = (
    "sandbox_ok",
    "wall_ms",
    "wall_ms_parent",
    "peak_rss_bytes",
    "limits",
    "guards",
    "python",
    "pid",
    "returncode",
    "stdout_bytes",
    "error",
)
SAFE_META_KEYS = {"error"}


def _plan_dict(candidate: Any) -> dict[str, Any]:
    plan = getattr(candidate, "plan", candidate)
    if hasattr(plan, "to_dict"):
        return plan.to_dict()
    if isinstance(plan, dict):
        return plan
    return {}


def _sequence(candidate: Any, plan: dict[str, Any]) -> list[str]:
    seq = getattr(candidate, "sequence", None)
    if seq is not None:
        return [str(s) for s in seq]
    return [str(n.get("op_key", "")) for n in plan.get("nodes") or [] if isinstance(n, dict)]


def _plan_digest(plan: dict[str, Any]) -> str:
    canonical = json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _candidate_plan(candidate: Any) -> dict[str, Any]:
    if isinstance(candidate, dict) and isinstance(candidate.get("plan"), dict):
        return candidate["plan"]
    return _plan_dict(candidate)


def _candidate_sequence(candidate: Any, plan: dict[str, Any]) -> list[str]:
    if isinstance(candidate, dict) and isinstance(candidate.get("sequence"), list):
        return [str(s) for s in candidate["sequence"]]
    return _sequence(candidate, plan)


def _type_transitions_for_plan(
    plan: dict[str, Any],
    registry: Registry,
    goal_inputs: Sequence[Any] | None,
) -> list[str]:
    types: dict[str, str] = {}
    for gp in goal_inputs or []:
        key = getattr(gp, "key", None)
        typ = getattr(gp, "type", None)
        if key is not None and typ is not None:
            types[f"input:{key}"] = str(typ)
    transitions: set[str] = set()
    for node in plan.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        try:
            op = registry.operator(str(node.get("op_key") or ""))
        except Exception:  # noqa: BLE001 - unknown operator is not a diagnostic crash
            continue
        node_inputs = node.get("inputs") if isinstance(node.get("inputs"), dict) else {}
        for port in op.inputs:
            src = node_inputs.get(port.name)
            src_type = types.get(str(src)) if src is not None else None
            if src_type is not None:
                transitions.add(f"{src_type} -> {port.type}")
        node_id = str(node.get("id") or "")
        for outp in op.outputs:
            produced = outp.type
            try:
                produced = produced.substitute({})
            except Exception:  # noqa: BLE001
                pass
            if node_id:
                types[f"{node_id}:{outp.name}"] = str(produced)
    return sorted(transitions)


def build_search_diagnostics(
    search_result: Any,
    registry: Registry,
    *,
    goal_inputs: Sequence[Any] | None = None,
    goal_outputs: Sequence[Any] | None = None,
) -> dict[str, Any]:
    """Deterministic branch, diversity and type-graph diagnostics for a search.

    Reads the existing SearchResult; does not alter candidate ordering or any
    planner state.
    """
    stats = getattr(search_result, "stats", search_result)
    candidates = list(getattr(search_result, "candidates", []) or [])
    literal_steps = int(getattr(search_result, "literal_steps_explored", 0) or 0)

    sequences: list[tuple[str, ...]] = []
    recipes: list[tuple[str, ...]] = []
    operator_usage: Counter[str] = Counter()
    component_usage: Counter[str] = Counter()
    surface_used: set[str] = set()
    latent_used: set[str] = set()
    node_counts: list[int] = []
    type_transition_sets: list[set[str]] = []
    recipe_to_candidates: dict[str, int] = {}
    sequence_to_candidates: dict[str, int] = {}

    for cand in candidates:
        plan = _candidate_plan(cand)
        seq = tuple(_candidate_sequence(cand, plan))
        sequences.append(seq)
        recipe = tuple(sorted(seq))
        recipes.append(recipe)
        recipe_key = "|".join(recipe)
        sequence_key = "|".join(seq)
        recipe_to_candidates[recipe_key] = recipe_to_candidates.get(recipe_key, 0) + 1
        sequence_to_candidates[sequence_key] = sequence_to_candidates.get(sequence_key, 0) + 1
        node_counts.append(len(plan.get("nodes") or []))
        for op_key in seq:
            operator_usage[op_key] += 1
            if "#" in op_key:
                latent_used.add(op_key)
                component_id = op_key.split("#", 1)[0]
            else:
                surface_used.add(op_key)
                component_id = op_key
            component_usage[component_id] += 1
        type_transition_sets.append(set(_type_transitions_for_plan(plan, registry, goal_inputs)))

    # Surface operators actually exposed as surface operators in plans even if
    # op_key happens to contain '#'? Component ids never contain '#'; this
    # split matches the rest of MORI's latent-operator convention.
    unique_sequences = len(set(sequences))
    unique_recipes = len(set(recipes))
    n_candidates = len(candidates)
    latent_candidates = sum(1 for seq in sequences if any("#" in op for op in seq))

    transition_candidate_counts: Counter[str] = Counter()
    for tset in type_transition_sets:
        for transition in tset:
            transition_candidate_counts[transition] += 1
    reused_transitions = sorted(t for t, c in transition_candidate_counts.items() if c >= 2)
    unique_transitions = sorted(transition_candidate_counts)

    prune_reasons_raw = getattr(stats, "prune_reasons", None)
    prune_reasons = {str(k): int(v) for k, v in sorted((prune_reasons_raw or {}).items()) if int(v)}
    states_expanded = int(getattr(stats, "states_expanded", 0) or 0)
    states_generated = int(getattr(stats, "states_generated", 0) or 0)
    surface_available = int(getattr(stats, "surface_operators_available", 0) or 0)
    latent_available = int(getattr(stats, "latent_operators_available", 0) or 0)

    return {
        "schema": SEARCH_SCHEMA,
        "branch": {
            "states_generated": states_generated,
            "states_expanded": states_expanded,
            "states_pruned": int(getattr(stats, "states_pruned", 0) or 0),
            "prune_reasons": prune_reasons,
            "total_branch_rejections": int(sum(prune_reasons.values())),
            "literal_steps_explored": literal_steps,
            "exhausted": bool(getattr(stats, "exhausted", False)),
            "branching_factor": round(states_generated / max(1, states_expanded), 4),
            "candidates_found": n_candidates,
        },
        "diversity": {
            "candidates": n_candidates,
            "unique_sequences": unique_sequences,
            "unique_recipes": unique_recipes,
            "unique_sequence_ratio": round(unique_sequences / n_candidates, 4) if n_candidates else 0.0,
            "unique_recipe_ratio": round(unique_recipes / n_candidates, 4) if n_candidates else 0.0,
            "latent_candidates": latent_candidates,
            "latent_candidate_fraction": round(latent_candidates / n_candidates, 4) if n_candidates else 0.0,
            "surface_operators_used": sorted(surface_used),
            "latent_operators_used": sorted(latent_used),
            "surface_operator_coverage": round(len(surface_used) / surface_available, 4) if surface_available else 0.0,
            "latent_operator_coverage": round(len(latent_used) / latent_available, 4) if latent_available else 0.0,
            "surface_operators_available": surface_available,
            "latent_operators_available": latent_available,
            "nodes_per_candidate": sorted(node_counts),
            "mean_nodes": round(sum(node_counts) / len(node_counts), 3) if node_counts else 0.0,
            "operator_usage": dict(sorted(operator_usage.items())),
            "component_usage": dict(sorted(component_usage.items())),
            "sequence_candidates": dict(sorted(sequence_to_candidates.items())),
            "recipe_candidates": dict(sorted(recipe_to_candidates.items())),
        },
        "type_graph": {
            "goal_input_types": {
                str(getattr(gp, "key", i)): str(getattr(gp, "type", ""))
                for i, gp in enumerate(goal_inputs or [])
            },
            "goal_output_types": {
                str(getattr(gp, "key", i)): str(getattr(gp, "type", ""))
                for i, gp in enumerate(goal_outputs or [])
            },
            "operators_indexed": int(getattr(stats, "operators_indexed", 0) or 0),
            "operators_available": int(getattr(stats, "operators_available", 0) or 0),
            "operators_used": len(operator_usage),
            "components_used": len(component_usage),
            "transitions_observed": dict(sorted(transition_candidate_counts.items())),
            "unique_type_transitions": len(unique_transitions),
            "reused_type_transitions": len(reused_transitions),
            "reused_type_transition_list": reused_transitions,
            "type_graph_reuse_ratio": round(len(reused_transitions) / len(unique_transitions), 4) if unique_transitions else 0.0,
        },
    }


def sanitize_sandbox_meta(meta: Any) -> dict[str, Any]:
    """Whitelist public sandbox metadata; never forwards stderr tails or payloads."""
    if not isinstance(meta, dict):
        return {}
    out: dict[str, Any] = {}
    for key in SAFE_SANDBOX_KEYS:
        if key not in meta or meta.get(key) is None:
            continue
        value = meta.get(key)
        if key in SAFE_META_KEYS:
            out[key] = str(value)[:200]
        elif key in ("limits", "guards"):
            out[key] = copy.deepcopy(value)
        elif isinstance(value, (bool, int, float, str)):
            out[key] = value
    return out


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _safe_timing(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return round(float(value), 4)


def build_execution_observability(
    evals: Iterable[Any],
    *,
    sandbox_description: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate sandbox/execution facts from real PlanEvaluation objects.

    Includes limits, guards, wall/CPU timing, node timing sums, peak RSS,
    worker process identity and output hashes. Excludes inputs, expected
    values, raw outputs and stderr tails.
    """
    eval_list = list(evals)
    plans: list[dict[str, Any]] = []
    all_limits: dict[str, Any] = {}
    guards: set[str] = set()
    pids: set[int] = set()
    pythons: set[str] = set()
    peak_rss: list[int] = []
    output_hash_count = 0
    total_cases = 0
    executed_cases = 0
    sandbox_ok_all = True
    any_sandbox = False
    worker_walls: list[float] = []
    errors: list[str] = []

    for ev in eval_list:
        meta = _field(ev, "worker_meta", {}) or {}
        clean_meta = sanitize_sandbox_meta(meta)
        if clean_meta:
            any_sandbox = True
        if clean_meta.get("sandbox_ok") is False:
            sandbox_ok_all = False
        if "sandbox_ok" in clean_meta and clean_meta.get("sandbox_ok") is not True:
            sandbox_ok_all = False
        if isinstance(clean_meta.get("limits"), dict):
            all_limits.update(clean_meta["limits"])
        for g in clean_meta.get("guards") or []:
            guards.add(str(g))
        if isinstance(clean_meta.get("pid"), int):
            pids.add(clean_meta["pid"])
        if clean_meta.get("python"):
            pythons.add(str(clean_meta["python"]))
        if isinstance(clean_meta.get("peak_rss_bytes"), (int, float)) and not isinstance(clean_meta.get("peak_rss_bytes"), bool):
            peak_rss.append(int(clean_meta["peak_rss_bytes"]))
        if isinstance(clean_meta.get("wall_ms"), (int, float)):
            worker_walls.append(float(clean_meta["wall_ms"]))
        if clean_meta.get("error"):
            errors.append(str(clean_meta["error"])[:200])

        case_results = list(_field(ev, "case_results", []) or [])
        total_cases += len(case_results)
        output_hashes: list[dict[str, Any]] = []
        case_timings: dict[str, float] = {}
        node_timing_sums: Counter[str] = Counter()
        for idx, raw in enumerate(case_results):
            if not isinstance(raw, dict):
                continue
            case_id = str(raw.get("case_id") or f"case-{idx + 1}")
            if raw.get("ok"):
                executed_cases += 1
            ms = _safe_timing(raw.get("wall_ms"))
            if ms is not None:
                case_timings[case_id] = ms
            hashes = raw.get("output_hashes")
            if isinstance(hashes, dict) and hashes:
                output_hash_count += len(hashes)
                output_hashes.append(
                    {
                        "case_id": case_id,
                        "hashes": {str(k): str(v) for k, v in sorted(hashes.items())},
                    }
                )
            node_timings = raw.get("node_timings_ms")
            if isinstance(node_timings, dict):
                for node_id, val in node_timings.items():
                    t = _safe_timing(val)
                    if t is not None:
                        node_timing_sums[str(node_id)] += t

        plan = _field(ev, "plan", {}) or {}
        digest = _field(ev, "digest") or _plan_digest(plan if isinstance(plan, dict) else {})
        wall_ms = _safe_timing(_field(ev, "wall_ms"))
        plans.append(
            {
                "digest": digest,
                "sequence": list(_field(ev, "sequence", []) or []),
                "node_count": int(_field(ev, "node_count", len((plan or {}).get("nodes") or []) if isinstance(plan, dict) else 0) or 0),
                "verified": bool(_field(ev, "verified", False)),
                "wall_ms": wall_ms,
                "cases_total": len(case_results),
                "cases_executed": sum(1 for r in case_results if isinstance(r, dict) and r.get("ok")),
                "case_timings_ms": dict(sorted(case_timings.items())),
                "node_timing_totals_ms": {k: round(v, 4) for k, v in sorted(node_timing_sums.items())},
                "output_hashes": output_hashes,
                "output_hash_count": sum(len(item["hashes"]) for item in output_hashes),
                "sandbox": clean_meta,
            }
        )

    plan_walls = [p["wall_ms"] for p in plans if isinstance(p.get("wall_ms"), (int, float))]
    case_timing_values = [v for p in plans for v in p.get("case_timings_ms", {}).values()]
    return {
        "schema": EXECUTION_SCHEMA,
        "contains_inputs": False,
        "contains_expected_values": False,
        "contains_raw_outputs": False,
        "plans_evaluated": len(plans),
        "cases_total": total_cases,
        "cases_executed": executed_cases,
        "sandbox_ok": bool(sandbox_ok_all) if any_sandbox else None,
        "workers_observed": len(pids),
        "worker_pids": sorted(pids),
        "worker_python": sorted(pythons),
        "peak_rss_bytes": max(peak_rss) if peak_rss else None,
        "limits": dict(sorted(all_limits.items())),
        "guards": sorted(guards),
        "worker_wall_ms": round(max(worker_walls), 3) if worker_walls else None,
        "plan_walls_ms": {
            "count": len(plan_walls),
            "sum": round(sum(plan_walls), 3) if plan_walls else 0.0,
            "max": round(max(plan_walls), 3) if plan_walls else None,
        },
        "case_wall_ms": {
            "count": len(case_timing_values),
            "sum": round(sum(case_timing_values), 3) if case_timing_values else 0.0,
            "max": round(max(case_timing_values), 3) if case_timing_values else None,
        },
        "output_hashes_total": output_hash_count,
        "sandbox_description": copy.deepcopy(sandbox_description) if isinstance(sandbox_description, dict) else None,
        "errors": errors,
        "plans": plans,
    }


def build_run_observability(
    search_result: Any,
    evals: Iterable[Any],
    registry: Registry,
    goal: Any,
    *,
    sandbox_description: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Combined observability block attached additively to discovery runs."""
    return {
        "schema": RUN_SCHEMA,
        "goal_id": getattr(goal, "id", None),
        "search": build_search_diagnostics(
            search_result,
            registry,
            goal_inputs=getattr(goal, "inputs", None),
            goal_outputs=getattr(goal, "outputs", None),
        ),
        "execution": build_execution_observability(evals, sandbox_description=sandbox_description),
    }


__all__ = [
    "EXECUTION_SCHEMA",
    "RUN_SCHEMA",
    "SEARCH_SCHEMA",
    "build_execution_observability",
    "build_run_observability",
    "build_search_diagnostics",
    "sanitize_sandbox_meta",
]
