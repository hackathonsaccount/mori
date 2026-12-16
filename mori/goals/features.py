"""Goal family: most informative feature panel under an integer acquisition budget."""

from __future__ import annotations

import copy
import csv
import io
import math
from typing import Any

from .. import vocab as v
from ..planner import GoalPort
from .base import CaseCheck, Goal, TestCase, check


# ---------------------------------------------------------------------------
# Independent parsing and exact oracle (recursive enumeration, no shared code)
# ---------------------------------------------------------------------------


def parse_feature_csv(text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    items = []
    for row in reader:
        items.append(
            {
                "feature": str(row["feature"]).strip(),
                "info_gain": int(str(row["info_gain"]).strip()),
                "cost_usd": int(str(row["cost_usd"]).strip()),
            }
        )
    return items


def brute_force_optimum(items: list[dict[str, Any]], budget: int) -> tuple[int, list[str], int]:
    """Independent exact enumeration. Returns (best gain, one optimal set, its cost)."""
    n = len(items)
    best = {"gain": -1, "cost": 0, "ids": []}

    def rec(i: int, cost: int, gain: int, chosen: list[str]) -> None:
        if cost > budget:
            return
        if i == n:
            # Prefer higher gain, then lower cost; deterministic id order.
            if gain > best["gain"] or (gain == best["gain"] and cost < best["cost"]):
                best.update({"gain": gain, "cost": cost, "ids": list(chosen)})
            return
        rec(i + 1, cost, gain, chosen)
        it = items[i]
        chosen.append(it["feature"])
        rec(i + 1, cost + it["cost_usd"], gain + it["info_gain"], chosen)
        chosen.pop()

    rec(0, 0, 0, [])
    return best["gain"], best["ids"], best["cost"]


def greedy_density_reference(items: list[dict[str, Any]], budget: int) -> tuple[int, list[str]]:
    ordered = sorted(items, key=lambda it: (-(it["info_gain"] / it["cost_usd"]), -it["info_gain"], it["feature"]))
    spent = 0
    gain = 0
    ids: list[str] = []
    for it in ordered:
        if spent + it["cost_usd"] <= budget:
            spent += it["cost_usd"]
            gain += it["info_gain"]
            ids.append(it["feature"])
    return gain, ids


def _fmt_csv(items: list[dict[str, Any]]) -> str:
    lines = ["feature,info_gain,cost_usd"]
    for it in items:
        lines.append(f"{it['feature']},{it['info_gain']},{it['cost_usd']}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------

# Each scenario: id, suite, title, seed, n_items, budget_frac, gain range, cost range, note
SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "visible-1",
        "suite": "visible",
        "title": "Churn panel, $60 budget",
        "seed": 211,
        "n": 14,
        "budget_frac": 0.42,
        "gain": (4, 38),
        "cost": (3, 18),
        "notes": "Density greedy takes one attractive mid-cost feature and leaves a budget remainder too small for the complementary pair that maximises gain.",
    },
    {
        "id": "visible-2",
        "suite": "visible",
        "title": "Credit-risk signals, $75 budget",
        "seed": 223,
        "n": 16,
        "budget_frac": 0.36,
        "gain": (5, 45),
        "cost": (4, 22),
    },
    {
        "id": "visible-3",
        "suite": "visible",
        "title": "Support-ticket features, $45 budget",
        "seed": 227,
        "n": 12,
        "budget_frac": 0.45,
        "gain": (3, 30),
        "cost": (2, 14),
    },
    {
        "id": "holdout-1",
        "suite": "holdout",
        "title": "Retail basket features, $80 budget",
        "seed": 241,
        "n": 17,
        "budget_frac": 0.38,
        "gain": (4, 42),
        "cost": (3, 19),
    },
    {
        "id": "holdout-2",
        "suite": "holdout",
        "title": "Fraud signals, $55 budget",
        "seed": 251,
        "n": 15,
        "budget_frac": 0.40,
        "gain": (6, 36),
        "cost": (4, 21),
    },
    {
        "id": "holdout-3",
        "suite": "holdout",
        "title": "Clinical readouts, $95 budget, 18 candidates",
        "seed": 263,
        "n": 18,
        "budget_frac": 0.33,
        "gain": (5, 50),
        "cost": (5, 26),
    },
    {
        "id": "holdout-4",
        "suite": "holdout",
        "title": "Pricing elasticity features, $64 budget",
        "seed": 269,
        "n": 13,
        "budget_frac": 0.44,
        "gain": (4, 34),
        "cost": (3, 16),
    },
    {
        "id": "adversarial-1",
        "suite": "adversarial",
        "title": "Density decoy: one high-ratio item blocks two complements",
        "seed": 281,
        "n": 10,
        "budget_frac": 0.50,
        "gain": (6, 40),
        "cost": (5, 20),
        "trap": "single_decoy",
        "notes": "A single very high gain-per-dollar item consumes more than half the budget; two slightly less dense items together beat it strictly.",
    },
    {
        "id": "adversarial-2",
        "suite": "adversarial",
        "title": "Budget parity trap with many small items",
        "seed": 293,
        "n": 16,
        "budget_frac": 0.47,
        "gain": (3, 28),
        "cost": (2, 12),
        "trap": "remainder_waste",
        "notes": "Greedy leaves an unusable remainder at every step; the optimum packs exact cost into the budget.",
    },
    {
        "id": "adversarial-3",
        "suite": "adversarial",
        "title": "Identical-ratio ties broken against greedy",
        "seed": 307,
        "n": 18,
        "budget_frac": 0.39,
        "gain": (4, 48),
        "cost": (4, 24),
        "trap": "tie_break",
    },
]


def _random_items(rng: Any, n: int, gain_rng: tuple[int, int], cost_rng: tuple[int, int], prefix: str = "f") -> list[dict[str, Any]]:
    items = []
    used: set[tuple[int, int]] = set()
    for i in range(n):
        while True:
            g = int(rng.integers(gain_rng[0], gain_rng[1] + 1))
            c = int(rng.integers(cost_rng[0], cost_rng[1] + 1))
            if (g, c) not in used:
                used.add((g, c))
                break
        items.append({"feature": f"{prefix}_{i + 1:02d}", "info_gain": g, "cost_usd": c})
    return items


def _decoy_items(rng: Any, target_n: int) -> list[dict[str, Any]]:
    """Structured instance: decoy (cost 11, gain 22) blocks complements (cost 6, gain 11) x2."""
    items = [
        {"feature": "decoy_signal", "info_gain": 22, "cost_usd": 11},
        {"feature": "complement_a", "info_gain": 11, "cost_usd": 6},
        {"feature": "complement_b", "info_gain": 11, "cost_usd": 6},
    ]
    rng_local = rng
    filler_n = max(0, target_n - 3)
    fillers = _random_items(rng_local, filler_n, (1, 9), (6, 18), prefix="aux")
    for it in fillers:
        # Make fillers strictly less dense than complements, and too large to combine well.
        if it["cost_usd"] < 6:
            it["cost_usd"] = 6 + (it["cost_usd"] % 7)
        it["info_gain"] = min(it["info_gain"], int(it["cost_usd"] * 1.6))
        if it["info_gain"] < 2:
            it["info_gain"] = 2
    return items + fillers


def _find_instance(sc: dict[str, Any]) -> dict[str, Any]:
    trap = sc.get("trap")
    for attempt in range(400):
        rng = __import__("numpy").random.default_rng((sc["seed"] + attempt * 7919) % (2**32))
        n = int(sc["n"])
        if trap == "single_decoy":
            items = _decoy_items(rng, n)
            budget = 17  # decoy fits alone (11) and blocks 6+6=12 pair? 17 >= 11+6 => greedy takes decoy then complement_a => 33 vs 22? adjust budget
            # Budget 16: decoy 11 leaves 5 (cannot take complement of cost 6) => greedy 22; optimum complements 6+6 = 12 cost, gain 22.
            # Make it strict: decoy gain 21 vs complements 11 each => optimum 22 > 21.
            items[0]["info_gain"] = 21
            budget = 16
        elif trap == "remainder_waste":
            items = _random_items(rng, n, sc["gain"], sc["cost"], prefix="sig")
            total_cost = sum(it["cost_usd"] for it in items)
            budget = max(10, int(total_cost * float(sc["budget_frac"])))
        else:
            items = _random_items(rng, n, sc["gain"], sc["cost"], prefix="sig")
            total_cost = sum(it["cost_usd"] for it in items)
            budget = max(10, int(round(total_cost * float(sc["budget_frac"]))))
        opt_gain, opt_ids, opt_cost = brute_force_optimum(items, budget)
        g_gain, g_ids = greedy_density_reference(items, budget)
        gap = opt_gain - g_gain
        if trap == "single_decoy":
            if gap < 1:
                continue
            # enforce that the greedy set differs and that budget is as intended
            return {"items": items, "budget": budget, "opt_gain": opt_gain, "opt_ids": opt_ids, "opt_cost": opt_cost, "greedy_gain": g_gain, "greedy_ids": g_ids}
        rel_gap = gap / max(1, opt_gain)
        min_gap = 2 if len(items) < 14 else 3
        if gap >= min_gap and rel_gap >= 0.035:
            # Avoid instances where every item is selected or greedy equals optimum trivially.
            if len(opt_ids) >= len(items):
                continue
            return {"items": items, "budget": budget, "opt_gain": opt_gain, "opt_ids": opt_ids, "opt_cost": opt_cost, "greedy_gain": g_gain, "greedy_ids": g_ids}
    raise RuntimeError(f"could not construct feature instance for {sc['id']}")


def _build_case(sc: dict[str, Any]) -> TestCase:
    inst = _find_instance(sc)
    items = inst["items"]
    budget = inst["budget"]
    raw_csv = _fmt_csv(items)
    policy = {"budget_usd": int(budget), "max_single_feature_share_pct": 100}
    inputs = {
        "features": {"text": raw_csv, "filename": f"{sc['id']}_features.csv"},
        "policy": policy,
    }
    return TestCase(
        id=sc["id"],
        suite=sc["suite"],
        title=sc["title"],
        inputs=inputs,
        expected={
            "items": items,
            "budget_usd": budget,
            "optimum_gain": inst["opt_gain"],
            "optimum_ids": inst["opt_ids"],
            "optimum_cost_usd": inst["opt_cost"],
            "greedy_gain": inst["greedy_gain"],
            "greedy_ids": inst["greedy_ids"],
            "trap": sc.get("trap"),
        },
        tags=("features", "budget", "knapsack"),
        notes=sc.get("notes", ""),
    )


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


class FeaturesGoal(Goal):
    id = "features"
    title = "Most informative feature panel under an acquisition budget"
    short_title = "Feature panel under budget"
    family = "Features"
    question = "Spend a $60 data budget on the feature set with the highest possible information gain."
    summary = (
        "Given 10–18 candidate features (each with an information gain and an integer acquisition cost) and a hard "
        "budget, return the panel with maximum total information gain and a budget certificate."
    )
    formal_statement = (
        "∃ panel ∈ FeatureSet<Churn>, certificate ∈ SelectionCertificate<Churn> : feature CSV + budget JSON ⊢ "
        "(panel, certificate), with Σ cost ≤ budget, no duplicates, and Σ gain equal to the true maximum over all subsets."
    )
    stakes = "Every extra feature has a price; density heuristics leave budget on the table exactly when it matters."
    expected_class = "latent"
    inputs = (
        GoalPort("features", v.RAW_FEATURES, ("tabular",)),
        GoalPort("policy", v.RAW_BUDGET_POLICY),
    )
    outputs = (
        GoalPort("feature_set", v.FEATURE_SET),
        GoalPort("certificate", v.SELECTION_CERT),
    )
    keywords = ("feature", "features", "budget", "churn", "acquisition", "information gain", "select features", "panel", "column", "columns", "dataset cost")
    example_prompts = (
        "Choose the most informative features under a $60 budget.",
        "Which columns should we buy to maximise information gain without exceeding budget?",
    )
    accent = "sage"

    def generate_cases(self) -> list[TestCase]:
        return [_build_case(sc) for sc in SCENARIOS]

    def public_context(self, case: TestCase) -> dict[str, Any]:
        exp = case.expected
        return {
            "items": exp["items"],
            "budget_usd": exp["budget_usd"],
            "n_features": len(exp["items"]),
            "notes": case.notes,
            "policy": case.inputs["policy"],
        }

    def validate_case(self, case: TestCase, outputs: dict[str, Any]) -> CaseCheck:
        checks: list[dict[str, Any]] = []
        cex: list[str] = []
        metrics: dict[str, Any] = {}
        exp = case.expected
        items = exp["items"]
        budget = int(exp["budget_usd"])
        by_id = {it["feature"]: it for it in items}
        optimum_gain = int(exp["optimum_gain"])
        opt_ids = exp["optimum_ids"]

        def finish() -> CaseCheck:
            return CaseCheck(
                case_id=case.id,
                suite=case.suite,
                passed=bool(checks) and all(c["passed"] for c in checks),
                checks=checks,
                metrics=metrics,
                counterexamples=cex,
            )

        if not isinstance(outputs, dict):
            checks.append(check("outputs_are_object", False, "plan returned no structured output"))
            cex.append("Plan returned no structured output.")
            return finish()
        fs = outputs.get("feature_set")
        cert = outputs.get("certificate")
        checks.append(check("feature_set_present", isinstance(fs, dict), "FeatureSet artifact is present"))
        checks.append(check("certificate_present", isinstance(cert, dict), "SelectionCertificate artifact is present"))
        if not isinstance(fs, dict):
            cex.append("Missing feature_set artifact.")
            return finish()
        names = fs.get("feature_names")
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            # Fall back to rich feature objects if a different realisation omits names.
            feats = fs.get("features")
            if isinstance(feats, list) and all(isinstance(f, dict) and isinstance(f.get("feature"), str) for f in feats):
                names = [f["feature"] for f in feats]
            else:
                checks.append(check("feature_names_present", False, "feature_set does not list selected feature names"))
                cex.append("Feature panel has no readable list of selected feature names.")
                return finish()

        unknown = [n for n in names if n not in by_id]
        duplicates = sorted({n for n in names if names.count(n) > 1})
        known = [n for n in names if n in by_id]
        total_cost = sum(int(by_id[n]["cost_usd"]) for n in known)
        total_gain = sum(int(by_id[n]["info_gain"]) for n in known)
        within_budget = total_cost <= budget

        checks.append(check("known_features_only", len(unknown) == 0, "every selected feature exists in the catalogue" if not unknown else f"unknown features: {unknown[:4]}"))
        checks.append(check("no_duplicates", len(duplicates) == 0, "no feature is selected twice" if not duplicates else f"duplicate features: {duplicates[:4]}"))
        checks.append(check("within_budget", within_budget, f"total cost ${total_cost} ≤ budget ${budget}" if within_budget else f"total cost ${total_cost} exceeds budget ${budget} by ${total_cost - budget}"))
        if unknown:
            cex.append(f"Panel requests unknown feature(s): {', '.join(unknown[:4])}.")
        if duplicates:
            cex.append(f"Panel lists duplicate feature(s): {', '.join(duplicates[:4])}.")
        if not within_budget:
            cex.append(f"Panel costs ${total_cost}, over the ${budget} budget by ${total_cost - budget}.")

        # Self-reported totals must match an independent recomputation.
        reported_gain = fs.get("total_gain")
        reported_cost = fs.get("total_cost_usd")
        reported_budget = fs.get("budget_usd")
        total_issues: list[str] = []
        if reported_gain is not None and reported_gain != total_gain:
            total_issues.append(f"FeatureSet reports total_gain={reported_gain} but catalogue sum is {total_gain}.")
        if reported_cost is not None and reported_cost != total_cost:
            total_issues.append(f"FeatureSet reports total_cost_usd={reported_cost} but catalogue sum is {total_cost}.")
        if reported_budget is not None and reported_budget != budget:
            total_issues.append(f"FeatureSet reports budget_usd={reported_budget} but policy budget is {budget}.")
        checks.append(check("feature_set_totals_consistent", not total_issues, "feature_set totals match independent recomputation" if not total_issues else total_issues[0]))
        cex.extend(total_issues[:2])

        # Certificate consistency (never trusted as proof of optimality).
        cert_issues: list[str] = []
        if not isinstance(cert, dict):
            cert_issues.append("Certificate artifact is missing.")
        else:
            if cert.get("within_budget") is not True:
                cert_issues.append("Certificate does not assert within_budget=true.")
            if cert.get("total_cost_usd") != total_cost:
                cert_issues.append(f"Certificate cost {cert.get('total_cost_usd')!r} disagrees with recomputed ${total_cost}.")
            if cert.get("total_gain") != total_gain:
                cert_issues.append(f"Certificate gain {cert.get('total_gain')!r} disagrees with recomputed {total_gain}.")
            if cert.get("budget_usd") is not None and cert.get("budget_usd") != budget:
                cert_issues.append(f"Certificate budget {cert.get('budget_usd')!r} disagrees with policy ${budget}.")
            if cert.get("n_selected") is not None and cert.get("n_selected") != len(known):
                cert_issues.append(f"Certificate n_selected={cert.get('n_selected')!r} disagrees with {len(known)} features.")
            if cert.get("within_budget") is True and not within_budget:
                cert_issues.append("Certificate claims budget compliance although the panel is over budget.")
        checks.append(check("certificate_consistent", not cert_issues, "certificate claims match independent recomputation" if not cert_issues else cert_issues[0]))
        cex.extend(cert_issues[:2])

        optimal = total_gain == optimum_gain and within_budget and not unknown and not duplicates
        if not optimal and within_budget and not unknown and not duplicates:
            gap = optimum_gain - total_gain
            if gap > 0:
                cex.append(
                    f"Panel is feasible (cost ${total_cost}/${budget}) but gains {total_gain}; an available panel gains {optimum_gain} "
                    f"(+{gap} gain, e.g. {', '.join(opt_ids)} for ${exp['optimum_cost_usd']})."
                )
            else:
                cex.append(f"Panel gain {total_gain} exceeds the certified optimum {optimum_gain}; this indicates an accounting error.")
        checks.append(
            check(
                "optimal_information_gain",
                optimal,
                f"gain {total_gain} equals the exact maximum {optimum_gain}" if optimal else "panel does not achieve the exact maximum feasible gain",
            )
        )
        metrics = {
            "total_gain": total_gain,
            "optimum_gain": optimum_gain,
            "gain_gap": optimum_gain - total_gain,
            "total_cost_usd": total_cost,
            "budget_usd": budget,
            "n_selected": len(known),
            "selected_feature_names": list(known),
            "within_budget": within_budget,
        }
        if within_budget and known:
            metrics["budget_utilization_pct"] = round(100.0 * total_cost / budget, 2) if budget else 100.0
        return finish()

    def summarize(self, checks: list[CaseCheck]) -> dict[str, Any]:
        gaps = [c.metrics.get("gain_gap", 0) for c in checks]
        return {
            "cases": len(checks),
            "exact_optimal_cases": sum(1 for c in checks if c.passed),
            "mean_gain_gap": round(sum(gaps) / len(gaps), 3) if gaps else None,
            "worst_gain_gap": max(gaps) if gaps else None,
            "primary": checks[0].metrics if checks else {},
        }

    def manual_plan(self) -> dict[str, Any]:
        return {
            "nodes": [
                {"id": "n0", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "input:features"}, "params": {}},
                {"id": "n1", "component_id": "feature_catalog_builder", "mode": "surface", "op_key": "feature_catalog_builder", "inputs": {"table": "n0:table"}, "params": {}},
                {"id": "n2", "component_id": "budget_policy_loader", "mode": "surface", "op_key": "budget_policy_loader", "inputs": {"policy": "input:policy"}, "params": {}},
                {"id": "n3", "component_id": "selection_problem_builder", "mode": "surface", "op_key": "selection_problem_builder", "inputs": {"catalog": "n1:catalog", "policy": "n2:policy"}, "params": {}},
                {"id": "n4", "component_id": "knapsack_cargo_planner", "mode": "additive_budget_selection", "op_key": "knapsack_cargo_planner#additive_budget_selection", "inputs": {"problem": "n3:problem"}, "params": {}},
                {"id": "n5", "component_id": "realize_feature_selection", "mode": "surface", "op_key": "realize_feature_selection", "inputs": {"selection": "n4:selection", "catalog": "n1:catalog"}, "params": {}},
                {"id": "n6", "component_id": "evaluate_feature_selection", "mode": "surface", "op_key": "evaluate_feature_selection", "inputs": {"feature_set": "n5:feature_set", "catalog": "n1:catalog", "policy": "n2:policy"}, "params": {}},
            ],
            "outputs": {"feature_set": "n5:feature_set", "certificate": "n6:certificate"},
        }

    def mutants(self, case: TestCase, valid_outputs: dict[str, Any]) -> list[dict[str, Any]]:
        exp = case.expected
        items = exp["items"]
        budget = int(exp["budget_usd"])
        by_id = {it["feature"]: it for it in items}
        out: list[dict[str, Any]] = [{"name": "unmodified reference", "outputs": copy.deepcopy(valid_outputs), "expected_pass": True}]

        # 1. Suboptimal but feasible: greedy selection (or drop one feature if same).
        greedy_ids = list(exp["greedy_ids"])
        g_cost = sum(by_id[n]["cost_usd"] for n in greedy_ids)
        g_gain = sum(by_id[n]["info_gain"] for n in greedy_ids)
        m = copy.deepcopy(valid_outputs)
        m["feature_set"].update(
            {
                "feature_names": greedy_ids,
                "features": [dict(by_id[n]) for n in greedy_ids],
                "total_gain": g_gain,
                "total_cost_usd": g_cost,
                "budget_usd": budget,
            }
        )
        if isinstance(m.get("certificate"), dict):
            m["certificate"].update({"total_cost_usd": g_cost, "total_gain": g_gain, "n_selected": len(greedy_ids), "within_budget": True})
        out.append({"name": "feasible but suboptimal (greedy-density panel)", "outputs": m, "expected_pass": False})

        # 2. Over budget: add the most expensive unselected features until the budget is exceeded.
        m = copy.deepcopy(valid_outputs)
        chosen = list(m["feature_set"]["feature_names"])
        chosen_set = set(chosen)
        for it in sorted((it for it in items if it["feature"] not in chosen_set), key=lambda x: -x["cost_usd"]):
            chosen.append(it["feature"])
            if sum(by_id[n]["cost_usd"] for n in chosen) > budget:
                break
        c_cost = sum(by_id[n]["cost_usd"] for n in chosen)
        c_gain = sum(by_id[n]["info_gain"] for n in chosen)
        m["feature_set"].update({"feature_names": chosen, "features": [dict(by_id[n]) for n in chosen], "total_gain": c_gain, "total_cost_usd": c_cost, "budget_usd": budget})
        if isinstance(m.get("certificate"), dict):
            m["certificate"].update({"total_cost_usd": c_cost, "total_gain": c_gain, "n_selected": len(chosen), "within_budget": True})
        out.append({"name": "over-budget panel with lying certificate", "outputs": m, "expected_pass": False})

        # 3. Duplicate feature in the panel.
        m = copy.deepcopy(valid_outputs)
        names = list(m["feature_set"]["feature_names"])
        if names:
            dup = names + [names[0]]
            cost = sum(by_id[n]["cost_usd"] for n in dup)
            gain = sum(by_id[n]["info_gain"] for n in dup)
            m["feature_set"].update({"feature_names": dup, "total_gain": gain, "total_cost_usd": cost})
            out.append({"name": "duplicate feature entry", "outputs": m, "expected_pass": False})

        # 4. Forged totals: valid names, inflated self-reported gain.
        m = copy.deepcopy(valid_outputs)
        m["feature_set"]["total_gain"] = int(m["feature_set"].get("total_gain", 0)) + 7
        out.append({"name": "self-reported gain inflated by 7", "outputs": m, "expected_pass": False})

        # 5. Empty panel (feasible but misses all information).
        m = copy.deepcopy(valid_outputs)
        m["feature_set"].update({"feature_names": [], "features": [], "total_gain": 0, "total_cost_usd": 0, "budget_usd": budget})
        if isinstance(m.get("certificate"), dict):
            m["certificate"].update({"total_gain": 0, "total_cost_usd": 0, "n_selected": 0, "within_budget": True})
        out.append({"name": "empty panel", "outputs": m, "expected_pass": False})
        return out


GOAL = FeaturesGoal()
