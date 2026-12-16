"""Feature-acquisition pack: budgeted evidence panel selection."""

from __future__ import annotations

from typing import Any

from ..core import REGISTRY, ComponentSpec, Port, PreconditionError
from ..vocab import (
    BUDGET_POLICY,
    FEATURE_CATALOG,
    FEATURE_SET,
    RAW_BUDGET_POLICY,
    RAW_FEATURES,
    SELECTION,
    SELECTION_CERT,
    SELECTION_PROBLEM,
    TABLE_FEATURES,
)
from ._util import ensure_dict, ensure_number, require


def _columns(table: dict[str, Any]) -> list[str]:
    return [str(c) for c in table.get("columns") or []]


def _pick(columns: list[str], options: tuple[str, ...], label: str) -> str:
    lookup = {c.strip().lower(): c for c in columns}
    for opt in options:
        if opt in lookup:
            return lookup[opt]
    raise PreconditionError(f"missing required column {label} (accepted: {', '.join(options)})")


def budget_policy_loader(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    raw = ensure_dict(inputs["policy"], "budget policy")
    budget = raw.get("budget_usd")
    require(isinstance(budget, int) and not isinstance(budget, bool) and budget >= 0, "budget_usd must be a non-negative integer")
    max_share = raw.get("max_single_feature_share_pct", 100)
    max_share = ensure_number(max_share, "max_single_feature_share_pct")
    require(0 < max_share <= 100, "max_single_feature_share_pct must be in (0, 100]")
    return {
        "policy": {
            "budget_usd": int(budget),
            "max_single_feature_share_pct": max_share,
            "currency": "USD",
            "objective": "maximize total information gain",
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="budget_policy_loader",
        name="Budget Policy Loader",
        family="Features",
        stage="ingest",
        summary="Validate the integer data-acquisition budget and optional concentration limit.",
        inputs=(Port("policy", RAW_BUDGET_POLICY, "RawJSON<BudgetPolicyRaw>: {budget_usd:int}"),),
        outputs=(
            Port(
                "policy",
                BUDGET_POLICY,
                "Validated acquisition budget",
                provides=("budget_bound",),
            ),
        ),
        effects=("validated_budget",),
        contribution="fixes the hard acquisition budget",
        preconditions=("budget_usd is a non-negative integer", "concentration limit in (0, 100]"),
        postconditions=("budget is usable as an integral knapsack capacity",),
        constraints=("integer USD budget",),
        cost_units=0.4,
        latency_ms=0.2,
        failure_modes=("negative or fractional budget",),
        verification=("boundary tests",),
        callable=budget_policy_loader,
        tags=("features", "ingest"),
    )
)


def feature_catalog_builder(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "feature table")
    columns = _columns(table)
    rows = list(table.get("rows") or [])
    name_col = _pick(columns, ("feature", "name", "feature_name"), "feature")
    gain_col = _pick(columns, ("info_gain", "gain", "value"), "info_gain")
    cost_col = _pick(columns, ("cost_usd", "cost", "price_usd"), "cost_usd")
    require(len(rows) >= 1, "feature catalog is empty")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        name = row.get(name_col)
        require(isinstance(name, str) and name.strip() != "", "feature name must be a non-empty string")
        name = name.strip()
        require(name not in seen, f"duplicate feature {name!r}")
        seen.add(name)
        gain = row.get(gain_col)
        cost = row.get(cost_col)
        require(isinstance(gain, int) and not isinstance(gain, bool) and gain >= 0, f"feature {name}: info_gain must be a non-negative integer")
        require(isinstance(cost, int) and not isinstance(cost, bool) and cost >= 0, f"feature {name}: cost_usd must be a non-negative integer")
        items.append({"id": name, "feature": name, "info_gain": int(gain), "cost_usd": int(cost)})
    catalog = {
        "items": items,
        "n_features": len(items),
        "total_cost_usd": sum(i["cost_usd"] for i in items),
        "total_gain": sum(i["info_gain"] for i in items),
    }
    return {"catalog": catalog}


REGISTRY.register(
    ComponentSpec(
        id="feature_catalog_builder",
        name="Feature Catalog Builder",
        family="Features",
        stage="shape",
        summary="Validate feature names, non-negative integer information gains and integer USD acquisition costs.",
        inputs=(Port("table", TABLE_FEATURES, "Table<FeatureRow> with feature, info_gain and cost_usd columns"),),
        outputs=(
            Port(
                "catalog",
                FEATURE_CATALOG,
                "FeatureCatalog: unique items with gain and cost",
                provides=("validated_catalog", "additive_values"),
            ),
        ),
        effects=("clean_feature_catalog",),
        contribution="establishes a validated catalog of candidate features with additive gains and costs",
        preconditions=("unique non-empty feature names", "integer gains and costs >= 0"),
        postconditions=("catalog totals are consistent",),
        constraints=("no feature interactions are modelled", "gains and costs are additive"),
        cost_units=1.0,
        latency_ms=0.6,
        reliability=0.997,
        failure_modes=("duplicate feature", "fractional cost or gain", "negative cost"),
        verification=("schema and boundary tests",),
        callable=feature_catalog_builder,
        tags=("features", "shape"),
    )
)


def selection_problem_builder(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    catalog = ensure_dict(inputs["catalog"], "feature catalog")
    policy = ensure_dict(inputs["policy"], "budget policy")
    items = [
        {"id": it["id"], "weight": int(it["cost_usd"]), "value": int(it["info_gain"])}
        for it in catalog.get("items") or []
    ]
    require(len(items) > 0, "catalog has no items")
    problem = {
        "kind": "additive_budget_selection",
        "title": "select evidence features under acquisition budget",
        "items": items,
        "capacity": int(policy["budget_usd"]),
        "labels": {it["id"]: {"info_gain": it["info_gain"], "cost_usd": it["cost_usd"]} for it in catalog["items"]},
        "objective": "maximize_info_gain",
        "constraint": "total cost <= budget",
    }
    return {"problem": problem}


REGISTRY.register(
    ComponentSpec(
        id="selection_problem_builder",
        name="Selection Problem Builder",
        family="Features",
        stage="shape",
        summary="Translate the feature catalog and budget into an explicit additive 0/1 selection problem.",
        inputs=(
            Port("catalog", FEATURE_CATALOG, "Validated feature catalog"),
            Port("policy", BUDGET_POLICY, "Acquisition budget"),
        ),
        outputs=(
            Port(
                "problem",
                SELECTION_PROBLEM,
                "SelectionProblem<Churn>: items with integer weight and value, integer capacity",
                provides=("additive_objective", "integral_budget"),
            ),
        ),
        effects=("additive_selection_problem",),
        contribution="states the exact selection instance: gain per feature, cost per feature and hard budget",
        preconditions=("non-empty catalog", "integer costs and budget"),
        postconditions=("weights, values and capacity are integers",),
        constraints=("additive objective", "single budget constraint", "0/1 item selection"),
        cost_units=0.8,
        latency_ms=0.4,
        failure_modes=("non-integer inputs are rejected at catalog build time",),
        verification=("property test: costs and gains are preserved exactly",),
        callable=selection_problem_builder,
        tags=("features", "shape"),
    )
)


def greedy_density_selector(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    catalog = ensure_dict(inputs["catalog"], "feature catalog")
    policy = ensure_dict(inputs["policy"], "budget policy")
    budget = int(policy["budget_usd"])
    items = list(catalog.get("items") or [])

    def density(it: dict[str, Any]) -> tuple[float, int, str]:
        cost = it["cost_usd"]
        return ((float("inf") if cost == 0 else it["info_gain"] / cost), it["info_gain"], it["id"])

    ordered = sorted(items, key=density, reverse=True)
    spent = 0
    chosen: list[dict[str, Any]] = []
    for it in ordered:
        if spent + it["cost_usd"] <= budget:
            chosen.append(it)
            spent += it["cost_usd"]
    features = {
        "features": [dict(it) for it in chosen],
        "feature_names": [it["id"] for it in chosen],
        "total_gain": sum(it["info_gain"] for it in chosen),
        "total_cost_usd": spent,
        "budget_usd": budget,
        "method": "greedy_gain_density",
    }
    return {"feature_set": features}


REGISTRY.register(
    ComponentSpec(
        id="greedy_density_selector",
        name="Greedy Density Selector",
        family="Features",
        stage="infer",
        summary="Rank features by information gain per dollar and greedily add those that fit the remaining budget.",
        inputs=(
            Port("catalog", FEATURE_CATALOG, "Validated feature catalog"),
            Port("policy", BUDGET_POLICY, "Acquisition budget"),
        ),
        outputs=(
            Port(
                "feature_set",
                FEATURE_SET,
                "Greedy feature panel and its totals",
                provides=("heuristic_panel",),
            ),
        ),
        effects=("candidate_feature_panel",),
        contribution="builds a fast density-ordered feature panel without look-ahead for budget remainder",
        preconditions=("catalog and budget validated",),
        postconditions=("total cost never exceeds budget",),
        constraints=("greedy by gain/cost ratio", "suboptimal when budget remains unusable",),
        cost_units=0.8,
        latency_ms=0.3,
        reliability=0.92,
        failure_modes=("can miss the optimal panel", "approximation has no bound for 0/1 knapsack"),
        verification=("compared against the exact optimum in the proof lab",),
        callable=greedy_density_selector,
        tags=("features", "heuristic"),
    )
)


def realize_feature_selection(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    selection = ensure_dict(inputs["selection"], "selection")
    catalog = ensure_dict(inputs["catalog"], "feature catalog")
    by_id = {it["id"]: it for it in catalog.get("items") or []}
    ids = list(selection.get("selected_ids") or [])
    require(len(set(ids)) == len(ids), "selection contains duplicate ids")
    require(all(i in by_id for i in ids), "selection references an unknown feature id")
    chosen = [dict(by_id[i]) for i in ids]
    features = {
        "features": chosen,
        "feature_names": ids,
        "total_gain": sum(it["info_gain"] for it in chosen),
        "total_cost_usd": sum(it["cost_usd"] for it in chosen),
        "budget_usd": int(selection.get("capacity", 0)),
        "method": "optimal_selection_realization",
    }
    return {"feature_set": features}


REGISTRY.register(
    ComponentSpec(
        id="realize_feature_selection",
        name="Feature Panel Realizer",
        family="Features",
        stage="report",
        summary="Resolve selected item ids into a concrete feature panel with names, gains and costs.",
        inputs=(
            Port("selection", SELECTION, "Selection<Churn>: selected item ids and totals"),
            Port("catalog", FEATURE_CATALOG, "Catalog for id resolution"),
        ),
        outputs=(
            Port(
                "feature_set",
                FEATURE_SET,
                "Concrete feature panel",
                provides=("realized_panel",),
            ),
        ),
        effects=("concrete_feature_panel",),
        contribution="resolves abstract selections into the named features the user can acquire",
        preconditions=("unique ids that exist in the catalog",),
        postconditions=("totals are recomputed from catalog rows",),
        constraints=("no extra features are added",),
        cost_units=0.6,
        latency_ms=0.2,
        failure_modes=("unknown id", "duplicate id"),
        verification=("round-trip test against the selection problem",),
        callable=realize_feature_selection,
        tags=("features", "realize"),
    )
)


def evaluate_feature_selection(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    feature_set = ensure_dict(inputs["feature_set"], "feature set")
    catalog = ensure_dict(inputs["catalog"], "feature catalog")
    policy = ensure_dict(inputs["policy"], "budget policy")
    by_id = {it["id"]: it for it in catalog.get("items") or []}
    names = feature_set.get("feature_names")
    require(isinstance(names, list) and all(isinstance(n, str) for n in names), "feature panel has no valid feature_names")
    require(len(set(names)) == len(names), "feature panel contains duplicate features")
    require(all(n in by_id for n in names), "feature panel contains an unknown feature")
    chosen = [by_id[n] for n in names]
    total_cost = sum(int(it["cost_usd"]) for it in chosen)
    total_gain = sum(int(it["info_gain"]) for it in chosen)
    budget = int(policy["budget_usd"])
    if total_cost > budget:
        raise PreconditionError(f"feature panel costs ${total_cost}, above budget ${budget}")
    cert = {
        "within_budget": True,
        "budget_usd": budget,
        "total_cost_usd": total_cost,
        "total_gain": total_gain,
        "n_selected": len(chosen),
        "checks": [
            "every feature exists in the catalog",
            "no duplicate features",
            f"total cost ${total_cost} <= budget ${budget}",
            "gain recomputed from the catalog (not from model self-report)",
        ],
        "limitations": ["certifies budget feasibility and gain accounting, not optimality"],
    }
    return {"certificate": cert}


REGISTRY.register(
    ComponentSpec(
        id="evaluate_feature_selection",
        name="Feature Panel Evaluator",
        family="Features",
        stage="verify",
        summary="Recompute cost and information gain from the catalog and certify budget feasibility.",
        inputs=(
            Port("feature_set", FEATURE_SET, "Feature panel to evaluate"),
            Port("catalog", FEATURE_CATALOG, "Source catalog"),
            Port("policy", BUDGET_POLICY, "Budget policy"),
        ),
        outputs=(
            Port(
                "certificate",
                SELECTION_CERT,
                "SelectionCertificate<Churn>: recomputed totals and budget check",
                provides=("budget_certificate",),
            ),
        ),
        effects=("budget_certificate",),
        contribution="independently recomputes panel cost and gain and refuses over-budget panels",
        preconditions=("unique known features", "total cost <= budget"),
        postconditions=("certificate totals are derived from the catalog",),
        constraints=("does not certify global optimality",),
        cost_units=0.6,
        latency_ms=0.2,
        failure_modes=("raises when panel is over budget or invalid",),
        verification=("over-budget and duplicate-name counterexample tests",),
        callable=evaluate_feature_selection,
        tags=("features", "verify"),
    )
)
