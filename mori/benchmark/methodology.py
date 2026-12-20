"""Benchmark methodology metadata derived from real goal contracts and cases.

Nothing in this module estimates or fabricates measurements. It records the
declared taxonomy, split provenance and coverage that can be recomputed from the
actual deterministic case sets, plus explicit unavailability metadata for
resources that were not available when MORI 2.0 was evaluated.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from ..goals import GOALS, GOAL_ORDER

DOMAINS: dict[str, dict[str, str]] = {
    "data_and_text": {
        "title": "Data & text",
        "description": "Deterministic tabular shaping, text normalisation and similarity primitives.",
    },
    "statistics": {
        "title": "Statistics",
        "description": "Regression, correlation, resampling and distribution summaries.",
    },
    "signals": {
        "title": "Signals & unsupervised learning",
        "description": "Spectral peaks, smoothing, standardisation, projection and clustering.",
    },
    "optimization": {
        "title": "Optimisation & control",
        "description": "Discrete allocation, scheduling, shortest paths and battery peak-shaving control.",
    },
    "features": {
        "title": "Feature acquisition",
        "description": "Budgeted feature catalogues, selection problems and selection certificates.",
    },
    "sensors": {
        "title": "Sensor diagnosis",
        "description": "Irregular sensor resampling, detrending, lag scans and surrogate coupling tests.",
    },
    "graphs": {
        "title": "Graphs & equivalence",
        "description": "Weighted shortest paths and undirected connected components over typed nodes.",
    },
    "audit": {
        "title": "Audit & duplicate payments",
        "description": "Policy parsing, ledger normalisation, duplicate scoring and report composition.",
    },
}

CORE_GOAL_DOMAINS: dict[str, str] = {
    "energy": "optimization",
    "features": "features",
    "sensors": "sensors",
    "audit": "audit",
}

# Split provenance for both suites used by the original and extended contracts.
SUITE_PROVENANCE: dict[str, dict[str, Any]] = {
    "visible": {"split": "public", "exposed_context": True, "origin": "core legacy visible split"},
    "development": {"split": "development", "exposed_context": True, "origin": "deterministic development generator scenarios"},
    "public": {"split": "public", "exposed_context": True, "origin": "deterministic public generator scenarios"},
    "holdout": {"split": "heldout", "exposed_context": False, "origin": "core legacy held-out split"},
    "heldout": {"split": "heldout", "exposed_context": False, "origin": "deterministic held-out generator scenarios"},
    "adversarial": {"split": "adversarial", "exposed_context": False, "origin": "deterministic adversarial generator scenarios"},
}

SPLIT_ORDER = ("development", "public", "heldout", "adversarial")

UNAVAILABLE_MEASUREMENTS: dict[str, dict[str, Any]] = {
    "frontier_llm_baselines": {
        "status": "unavailable",
        "reason": "No frontier-model API credentials or network access were configured; only the local Ollama baseline path exists.",
    },
    "docker_isolation": {
        "status": "unavailable",
        "reason": "Docker daemon was not available in the evaluation environment; process-level sandbox isolation is the verified boundary.",
    },
    "coding_agent_extended_goals": {
        "status": "unavailable",
        "reason": "Code-generation specifications are authored only for the four core goals; extended-goal coding-agent rows stay unavailable rather than being fabricated.",
    },
}


def domain_for_goal(goal: Any) -> str:
    explicit = getattr(goal, "domain", None)
    if explicit in DOMAINS:
        return str(explicit)
    gid = getattr(goal, "id", str(goal))
    if gid in CORE_GOAL_DOMAINS:
        return CORE_GOAL_DOMAINS[gid]
    if gid in GOALS:
        return CORE_GOAL_DOMAINS.get(gid, "optimization")
    return "data_and_text"


def goal_metadata(goal: Any) -> dict[str, Any]:
    return {
        "goal_id": getattr(goal, "id", ""),
        "domain": domain_for_goal(goal),
        "domain_title": DOMAINS.get(domain_for_goal(goal), {}).get("title", domain_for_goal(goal)),
        "provenance": getattr(goal, "provenance", {"origin": "core", "generator": "deterministic"}),
        "manual_plan_role": "upper_bound_reference",
        "validator": "independent_reference_oracle",
    }


def suite_provenance(suite: str) -> dict[str, Any]:
    return dict(SUITE_PROVENANCE.get(suite, {"split": suite, "exposed_context": False, "origin": "declared suite"}))


def summarize_cases(cases: Iterable[Any]) -> dict[str, Any]:
    items = list(cases)
    suite_counts = Counter(str(c.suite) for c in items)
    split_counts: Counter[str] = Counter()
    for suite, count in suite_counts.items():
        split_counts[suite_provenance(suite)["split"]] += count
    return {
        "cases_total": len(items),
        "suite_counts": dict(suite_counts),
        "split_counts": {s: int(split_counts.get(s, 0)) for s in SPLIT_ORDER if split_counts.get(s)},
        "suite_provenance": {s: suite_provenance(s) for s in suite_counts},
        "exposed_context_cases": sum(int(n) for s, n in suite_counts.items() if suite_provenance(s)["exposed_context"]),
        "hidden_cases": sum(int(n) for s, n in suite_counts.items() if not suite_provenance(s)["exposed_context"]),
    }


def coverage_manifest(goal_ids: Iterable[str] | None = None) -> dict[str, Any]:
    """Recompute all counts from real goal case sets. No hand-entered totals."""
    from ..goals import resolve_goal, resolve_goal_order

    ids = list(goal_ids) if goal_ids is not None else list(resolve_goal_order())
    goals = [resolve_goal(gid) for gid in ids]
    all_cases = [c for g in goals for c in g.cases()]
    by_domain: dict[str, dict[str, int]] = {}
    for domain in DOMAINS:
        dgoals = [g for g in goals if domain_for_goal(g) == domain]
        dcases = [c for g in dgoals for c in g.cases()]
        by_domain[domain] = {
            "goals": len(dgoals),
            "cases": len(dcases),
            "development": sum(1 for c in dcases if suite_provenance(c.suite)["split"] == "development"),
            "public": sum(1 for c in dcases if suite_provenance(c.suite)["split"] == "public"),
            "heldout": sum(1 for c in dcases if suite_provenance(c.suite)["split"] == "heldout"),
            "adversarial": sum(1 for c in dcases if suite_provenance(c.suite)["split"] == "adversarial"),
        }
    return {
        "schema": "mori.methodology.v1",
        "goal_ids": ids,
        "goals_total": len(goals),
        "core_goals_total": sum(1 for gid in ids if gid in GOAL_ORDER or gid in GOALS),
        "extended_goals_total": sum(1 for gid in ids if gid not in GOALS),
        "cases_total": len(all_cases),
        "domains": {k: dict(v) for k, v in DOMAINS.items()},
        "by_domain": by_domain,
        "case_summary": summarize_cases(all_cases),
        "goal_metadata": [goal_metadata(g) for g in goals],
        "split_provenance_schema": SPLIT_ORDER,
        "manual_composition_role": "upper bound reference / oracle plan; not a discovery method",
        "unavailable_measurements": dict(UNAVAILABLE_MEASUREMENTS),
        "honesty_rules": [
            "Every count is derived from deterministic generators; no inflated case or goal counts.",
            "Unavailable baselines and isolation backends are reported unavailable, not estimated.",
            "Extended goal outputs are validated by independent reference oracles, not by the planner.",
        ],
    }


__all__ = [
    "DOMAINS",
    "CORE_GOAL_DOMAINS",
    "SUITE_PROVENANCE",
    "SPLIT_ORDER",
    "UNAVAILABLE_MEASUREMENTS",
    "domain_for_goal",
    "goal_metadata",
    "suite_provenance",
    "summarize_cases",
    "coverage_manifest",
]
