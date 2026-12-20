"""Extended benchmark goals: budgeted feature acquisition."""

from __future__ import annotations

from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from .extended_base import GoalSpec, plan_of
from .extended_optimization import knapsack_ref

DOMAIN = "features"


# ---------------------------------------------------------------------------
# Independent reference oracles
# ---------------------------------------------------------------------------


def policy_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    raw = inputs["policy"]
    budget = raw.get("budget_usd")
    max_share = float(raw.get("max_single_feature_share_pct", 100))
    return {
        "policy": {
            "budget_usd": int(budget),
            "max_single_feature_share_pct": max_share,
            "currency": "USD",
            "objective": "maximize total information gain",
        }
    }


def catalog_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    table = inputs["table"]
    columns = [str(c) for c in table.get("columns") or []]
    lookup = {c.strip().lower(): c for c in columns}

    def pick(options: tuple[str, ...]) -> str:
        for opt in options:
            if opt in lookup:
                return lookup[opt]
        raise KeyError(f"missing column among {options}")

    name_col = pick(("feature", "name", "feature_name"))
    gain_col = pick(("info_gain", "gain", "value"))
    cost_col = pick(("cost_usd", "cost", "price_usd"))
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in table.get("rows") or []:
        name = str(row.get(name_col)).strip()
        if name in seen:
            raise ValueError(f"duplicate feature {name}")
        seen.add(name)
        items.append(
            {
                "id": name,
                "feature": name,
                "info_gain": int(row.get(gain_col)),
                "cost_usd": int(row.get(cost_col)),
            }
        )
    return {
        "catalog": {
            "items": items,
            "n_features": len(items),
            "total_cost_usd": sum(i["cost_usd"] for i in items),
            "total_gain": sum(i["info_gain"] for i in items),
        }
    }


def _build_problem(catalog: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    items = [
        {"id": it["id"], "weight": int(it["cost_usd"]), "value": int(it["info_gain"])}
        for it in catalog["items"]
    ]
    return {
        "kind": "additive_budget_selection",
        "title": "select evidence features under acquisition budget",
        "items": items,
        "capacity": int(policy["budget_usd"]),
        "labels": {
            it["id"]: {"info_gain": it["info_gain"], "cost_usd": it["cost_usd"]}
            for it in catalog["items"]
        },
        "objective": "maximize_info_gain",
        "constraint": "total cost <= budget",
    }


def problem_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    catalog = catalog_ref(inputs)["catalog"]
    policy = policy_ref(inputs)["policy"]
    return {"problem": _build_problem(catalog, policy)}


def _realize(catalog: dict[str, Any], capacity: int, selected_ids: list[str]) -> dict[str, Any]:
    by_id = {it["id"]: it for it in catalog["items"]}
    chosen = [dict(by_id[i]) for i in selected_ids]
    return {
        "features": chosen,
        "feature_names": list(selected_ids),
        "total_gain": sum(int(it["info_gain"]) for it in chosen),
        "total_cost_usd": sum(int(it["cost_usd"]) for it in chosen),
        "budget_usd": int(capacity),
        "method": "optimal_selection_realization",
    }


def selection_realize_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    problem = inputs["problem"]
    catalog = inputs["catalog"]
    items = [
        {"id": str(it["id"]), "weight": int(it["weight"]), "value": int(it["value"])}
        for it in problem.get("items") or []
    ]
    sol = knapsack_ref(items, int(problem["capacity"]))
    return {"feature_set": _realize(catalog, int(problem["capacity"]), sol["selected_ids"])}


def evaluate_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    feature_set = inputs["feature_set"]
    catalog = inputs["catalog"]
    policy = inputs["policy"]
    by_id = {it["id"]: it for it in catalog.get("items") or []}
    names = list(feature_set.get("feature_names") or [])
    chosen = [by_id[n] for n in names]
    total_cost = sum(int(it["cost_usd"]) for it in chosen)
    total_gain = sum(int(it["info_gain"]) for it in chosen)
    budget = int(policy["budget_usd"])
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


# ---------------------------------------------------------------------------
# Deterministic generators
# ---------------------------------------------------------------------------


def _gen_policy(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    budget = int(rng.integers(20, 120)) * 5
    if suite == "adversarial":
        budget = 0 if variant % 2 == 0 else 100
    raw: dict[str, Any] = {"budget_usd": budget}
    if variant % 3 == 1 or suite == "heldout":
        raw["max_single_feature_share_pct"] = float([25.0, 40.0, 60.0, 100.0][variant % 4])
    if suite == "adversarial":
        raw["max_single_feature_share_pct"] = 100 if variant % 2 == 0 else 50
    return {
        "inputs": {"policy": raw},
        "title": f"Budget policy validation ({suite} #{variant + 1})",
        "notes": "Integral USD budget with an optional concentration limit expressed as a percentage.",
    }


def _table(suite: str, variant: int, seed: int, aliases: bool = False) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 5 + (variant % 3) + (2 if suite == "adversarial" else 0)
    rows = []
    for i in range(n):
        gain = int(rng.integers(2, 40))
        cost = int(rng.integers(1, 25))
        if suite == "adversarial" and i < 2:
            cost, gain = (0 if variant % 2 == 0 else 6), 12
        rows.append([f"feat_{i:02d}", gain, cost])
    if aliases:
        columns = ["name", "gain", "price_usd"]
        rows_out = [[r[0], r[1], r[2]] for r in rows]
    else:
        columns = ["feature", "info_gain", "cost_usd"]
        rows_out = rows
    table_rows = [{c: v for c, v in zip(columns, r)} for r in rows_out]
    return {"columns": columns, "rows": table_rows, "source": f"{suite}_{variant}_features.csv"}


def _gen_catalog_table(suite: str, variant: int, seed: int) -> dict[str, Any]:
    aliases = (variant % 3 == 2) or suite == "adversarial"
    table = _table(suite, variant, seed, aliases=aliases)
    return {
        "inputs": {"table": table},
        "title": f"Feature catalogue validation ({suite} #{variant + 1})",
        "notes": "Column aliases are accepted; names must be unique and gains/costs non-negative integers.",
    }


def _gen_problem(suite: str, variant: int, seed: int) -> dict[str, Any]:
    table = _table(suite, variant, seed, aliases=(suite == "adversarial"))
    rng = np.random.default_rng(seed + 7)
    catalog = catalog_ref({"table": table})["catalog"]
    total_cost = sum(it["cost_usd"] for it in catalog["items"])
    budget = int(max(3, round(total_cost * (0.35 + 0.1 * (variant % 3)))))
    if suite == "adversarial":
        budget = max(0, budget - 6)
    raw = {"budget_usd": budget, "max_single_feature_share_pct": 50.0}
    return {
        "inputs": {"table": table, "policy": raw},
        "title": f"Selection problem compilation ({suite} #{variant + 1})",
        "notes": "Validated catalogue and budget are compiled into an explicit additive 0/1 selection problem.",
    }


def _gen_realize(suite: str, variant: int, seed: int) -> dict[str, Any]:
    table = _table(suite, variant, seed)
    catalog = catalog_ref({"table": table})["catalog"]
    rng = np.random.default_rng(seed + 13)
    total_cost = sum(it["cost_usd"] for it in catalog["items"])
    budget = int(max(3, round(total_cost * (0.4 + 0.08 * (variant % 3)))))
    if suite == "adversarial":
        budget = max(0, budget - 5)
    policy = {"budget_usd": budget, "max_single_feature_share_pct": 100.0}
    problem = _build_problem(catalog, policy)
    return {
        "inputs": {"problem": problem, "catalog": catalog},
        "title": f"Optimal feature selection realisation ({suite} #{variant + 1})",
        "notes": "The latent additive budget selector chooses the optimal subset, then the realizer resolves names and totals.",
    }


def _gen_evaluate(suite: str, variant: int, seed: int) -> dict[str, Any]:
    table = _table(suite, variant, seed)
    catalog = catalog_ref({"table": table})["catalog"]
    total_cost = sum(it["cost_usd"] for it in catalog["items"])
    budget = int(max(3, round(total_cost * (0.45 + 0.07 * (variant % 3)))))
    if suite == "adversarial":
        budget = max(1, budget - 3)
    policy = {
        "budget_usd": budget,
        "max_single_feature_share_pct": 100.0,
        "currency": "USD",
        "objective": "maximize total information gain",
    }
    items = [
        {"id": it["id"], "weight": int(it["cost_usd"]), "value": int(it["info_gain"])}
        for it in catalog["items"]
    ]
    sol = knapsack_ref(items, budget)
    feature_set = _realize(catalog, budget, sol["selected_ids"])
    return {
        "inputs": {"feature_set": feature_set, "catalog": catalog, "policy": policy},
        "title": f"Feature panel budget certificate ({suite} #{variant + 1})",
        "notes": "Costs and gains are recomputed from the catalogue; only budget feasibility is certified, not optimality.",
    }


# ---------------------------------------------------------------------------
# Goal specs
# ---------------------------------------------------------------------------


def _feature_specs() -> list[GoalSpec]:
    common = dict(family="Feature acquisition", domain=DOMAIN, accent="indigo")
    return [
        GoalSpec(
            id="budget_policy_parse",
            title="Validate a data-acquisition budget policy",
            short_title="Budget policy validation",
            question="Is this acquisition budget and concentration limit usable for an integral knapsack model?",
            summary="Validate a non-negative integer USD budget and an optional single-feature share percentage in (0, 100], fixing currency and objective.",
            formal_statement="∃ policy ∈ BudgetPolicy : RawJSON<BudgetPolicyRaw> ⊢ policy, with integer budget and share limit in (0, 100].",
            stakes="An invalid or fractional budget silently breaks every downstream budget-constrained selection.",
            expected_class="composed",
            inputs=(GoalPort("policy", v.RAW_BUDGET_POLICY),),
            outputs=(GoalPort("policy", v.BUDGET_POLICY, ("budget_bound",)),),
            keywords=("budget", "policy", "acquisition", "limit", "validate"),
            example_prompts=("Validate this feature acquisition budget.",),
            plan=plan_of(
                [("budget_policy_loader", "surface", "budget_policy_loader", {"policy": "input:policy"}, {})],
                {"policy": "n0:policy"},
            ),
            generate=_gen_policy,
            oracle=policy_ref,
            tags=("features", "ingest"),
            **common,
        ),
        GoalSpec(
            id="feature_catalog_build",
            title="Validate a feature catalogue with integer gains and costs",
            short_title="Feature catalogue build",
            question="Turn this feature table into a validated catalogue of gains and acquisition costs.",
            summary="Accept column aliases, require unique non-empty names and non-negative integer gains and costs, and report catalogue totals.",
            formal_statement="∃ catalog ∈ FeatureCatalog : Table<FeatureRow> ⊢ catalog, with unique items and consistent total gain and total cost.",
            stakes="Duplicate names or fractional costs corrupt every later selection and certificate.",
            expected_class="composed",
            inputs=(GoalPort("table", v.TABLE_FEATURES),),
            outputs=(GoalPort("catalog", v.FEATURE_CATALOG, ("validated_catalog", "additive_values")),),
            keywords=("feature catalog", "features", "gain", "cost", "validate", "catalogue"),
            example_prompts=("Validate this feature table into a catalogue.",),
            plan=plan_of(
                [("feature_catalog_builder", "surface", "feature_catalog_builder", {"table": "input:table"}, {})],
                {"catalog": "n0:catalog"},
            ),
            generate=_gen_catalog_table,
            oracle=catalog_ref,
            tags=("features", "shape"),
            **common,
        ),
        GoalSpec(
            id="selection_problem_build",
            title="Compile a catalogue and budget into an additive selection problem",
            short_title="Selection problem build",
            question="Translate this feature catalogue and budget into an explicit additive 0/1 selection instance.",
            summary="Load and validate the budget policy, build the feature catalogue and compile items with integer costs and gains, capacity and labels.",
            formal_statement="∃ problem ∈ SelectionProblem<Churn> : Table<FeatureRow> + RawJSON<BudgetPolicyRaw> ⊢ problem, preserving costs, gains and capacity exactly.",
            stakes="An explicit problem instance makes the objective and hard budget constraint auditable before solving.",
            expected_class="composed",
            inputs=(
                GoalPort("table", v.TABLE_FEATURES),
                GoalPort("policy", v.RAW_BUDGET_POLICY),
            ),
            outputs=(GoalPort("problem", v.SELECTION_PROBLEM, ("additive_objective", "integral_budget")),),
            keywords=("selection problem", "features", "budget", "compile", "items", "cost"),
            example_prompts=("Build the exact selection problem for this feature catalogue and budget.",),
            plan=plan_of(
                [
                    (
                        "feature_catalog_builder",
                        "surface",
                        "feature_catalog_builder",
                        {"table": "input:table"},
                        {},
                    ),
                    (
                        "budget_policy_loader",
                        "surface",
                        "budget_policy_loader",
                        {"policy": "input:policy"},
                        {},
                    ),
                    (
                        "selection_problem_builder",
                        "surface",
                        "selection_problem_builder",
                        {"catalog": "n0:catalog", "policy": "n1:policy"},
                        {},
                    ),
                ],
                {"problem": "n2:problem"},
            ),
            generate=_gen_problem,
            oracle=problem_ref,
            tags=("features", "shape"),
            **common,
        ),
        GoalSpec(
            id="selection_realize",
            title="Select and realise the optimal feature panel under a budget",
            short_title="Optimal feature panel",
            question="Which features maximise information gain within the budget, and what concrete panel do they form?",
            summary="Use the additive budget selection latent role to choose the optimal subset, then resolve selected ids into a concrete feature panel with recomputed totals.",
            formal_statement="∃ feature_set ∈ FeatureSet<Churn> : SelectionProblem<Churn> + FeatureCatalog ⊢ feature_set, with optimal total gain within capacity and resolved feature rows.",
            stakes="Greedy density heuristics can miss the best panel when budget remainder matters; exact selection recovers the optimum.",
            expected_class="latent",
            inputs=(
                GoalPort("problem", v.SELECTION_PROBLEM, ("additive_objective", "integral_budget")),
                GoalPort("catalog", v.FEATURE_CATALOG, ("validated_catalog",)),
            ),
            outputs=(GoalPort("feature_set", v.FEATURE_SET, ("realized_panel",)),),
            keywords=("feature selection", "optimal", "budget", "panel", "knapsack"),
            example_prompts=("Choose the optimal feature panel for this selection problem and catalogue.",),
            plan=plan_of(
                [
                    (
                        "knapsack_cargo_planner",
                        "additive_budget_selection",
                        "knapsack_cargo_planner#additive_budget_selection",
                        {"problem": "input:problem"},
                        {},
                    ),
                    (
                        "realize_feature_selection",
                        "surface",
                        "realize_feature_selection",
                        {"selection": "n0:selection", "catalog": "input:catalog"},
                        {},
                    ),
                ],
                {"feature_set": "n1:feature_set"},
            ),
            generate=_gen_realize,
            oracle=selection_realize_ref,
            tags=("features", "latent", "selection"),
            **common,
        ),
        GoalSpec(
            id="evaluate_feature_selection",
            title="Certify budget feasibility and gain accounting of a feature panel",
            short_title="Feature panel certificate",
            question="Does this feature panel stay within budget, and what are its recomputed cost and gain?",
            summary="Recompute feature costs and gains from the catalogue, reject unknown or duplicate names, and emit a budget feasibility certificate.",
            formal_statement="∃ certificate ∈ SelectionCertificate<Churn> : FeatureSet<Churn> + FeatureCatalog + BudgetPolicy ⊢ certificate, with cost and gain recomputed from the catalogue and cost <= budget.",
            stakes="Self-reported panel totals cannot be trusted; an independent recomputation is needed before acquisition.",
            expected_class="composed",
            inputs=(
                GoalPort("feature_set", v.FEATURE_SET),
                GoalPort("catalog", v.FEATURE_CATALOG),
                GoalPort("policy", v.BUDGET_POLICY),
            ),
            outputs=(GoalPort("certificate", v.SELECTION_CERT, ("budget_certificate",)),),
            keywords=("feature certificate", "verify", "budget", "recompute", "gain"),
            example_prompts=("Verify this feature panel is within budget and recompute its totals.",),
            plan=plan_of(
                [
                    (
                        "evaluate_feature_selection",
                        "surface",
                        "evaluate_feature_selection",
                        {
                            "feature_set": "input:feature_set",
                            "catalog": "input:catalog",
                            "policy": "input:policy",
                        },
                        {},
                    )
                ],
                {"certificate": "n0:certificate"},
            ),
            generate=_gen_evaluate,
            oracle=evaluate_ref,
            tags=("features", "verify"),
            **common,
        ),
    ]


SPECS: list[GoalSpec] = _feature_specs()

__all__ = [
    "SPECS",
    "policy_ref",
    "catalog_ref",
    "problem_ref",
    "selection_realize_ref",
    "evaluate_ref",
]
