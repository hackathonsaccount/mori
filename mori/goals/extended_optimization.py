"""Extended benchmark goals: optimisation, scheduling and control."""

from __future__ import annotations

import bisect
import copy
import math
from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from . import energy as _energy
from .energy import EnergyGoal, _build_case
from .extended_base import GoalSpec, digest_value, plan_of

DOMAIN = "optimization"


# ---------------------------------------------------------------------------
# Independent reference oracles
# ---------------------------------------------------------------------------


def knapsack_ref(items: list[dict[str, Any]], capacity: int) -> dict[str, Any]:
    """Independent 0/1 knapsack DP with the documented deterministic tie-break."""
    dp: list[tuple[int, int, tuple[str, ...]] | None] = [None] * (capacity + 1)
    dp[0] = (0, 0, ())
    for it in items:
        w, val = it["weight"], it["value"]
        if w > capacity:
            continue
        for c in range(capacity, w - 1, -1):
            prev = dp[c - w]
            if prev is None:
                continue
            cand = (prev[0] + val, prev[1] - w, prev[2] + (it["id"],))
            cur = dp[c]
            if cur is None or cand > cur:
                dp[c] = cand
    best = None
    for c in range(capacity + 1):
        cur = dp[c]
        if cur is None:
            continue
        if best is None or cur > best:
            best = cur
    if best is None:
        return {"selected_ids": [], "total_value": 0, "total_weight": 0}
    return {"selected_ids": list(best[2]), "total_value": best[0], "total_weight": -best[1]}


def cargo_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    manifest = inputs["manifest"]
    container = inputs["container"]
    capacity = int(container["max_weight_kg"])
    raw_items = list(manifest.get("items") or [])
    by_id = {str(it["id"]): dict(it) for it in raw_items}
    solver_items = [
        {"id": str(it["id"]), "weight": int(it["weight_kg"]), "value": int(it["value_usd"])}
        for it in raw_items
    ]
    sol = knapsack_ref(solver_items, capacity)
    return {
        "plan": {
            "selected": [by_id[i] for i in sol["selected_ids"]],
            "selected_ids": sol["selected_ids"],
            "total_weight_kg": sol["total_weight"],
            "total_value_usd": sol["total_value"],
            "capacity_kg": capacity,
        }
    }


def latent_selection_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    problem = inputs["problem"]
    capacity = int(problem["capacity"])
    solver_items = [
        {"id": str(it["id"]), "weight": int(it["weight"]), "value": int(it["value"])}
        for it in (problem.get("items") or [])
    ]
    sol = knapsack_ref(solver_items, capacity)
    return {
        "selection": {
            "selected_ids": sol["selected_ids"],
            "total_value": sol["total_value"],
            "total_weight": sol["total_weight"],
            "capacity": capacity,
            "objective": problem.get("objective", "maximize_value"),
        }
    }


def _solve_lattice(lattice: dict[str, Any]) -> dict[str, Any]:
    layer_count = int(lattice["layer_count"])
    node_ids = lattice["node_ids"]
    inf = math.inf
    costs = [[inf] * len(layer) for layer in node_ids]
    back: list[list[int | None]] = [[None] * len(layer) for layer in node_ids]
    for st in lattice.get("starts") or []:
        i, c = int(st["state"]), float(st["cost"])
        if c < costs[0][i]:
            costs[0][i] = c
    for t in range(layer_count - 1):
        for e in lattice.get("edges") or []:
            if int(e["layer"]) != t:
                continue
            u, w = int(e["from"]), int(e["to"])
            if math.isinf(costs[t][u]):
                continue
            cand = costs[t][u] + float(e["cost"])
            if cand < costs[t + 1][w]:
                costs[t + 1][w] = cand
                back[t + 1][w] = u
    best_cost = inf
    best_state: int | None = None
    for fin in lattice.get("finals") or []:
        j = int(fin["state"])
        if math.isinf(costs[-1][j]):
            continue
        total = costs[-1][j] + float(fin.get("cost", 0.0))
        if total < best_cost:
            best_cost = total
            best_state = j
    path_indices = [0] * layer_count
    cur = best_state
    for t in range(layer_count - 1, -1, -1):
        path_indices[t] = cur  # type: ignore[assignment]
        cur = back[t][cur]  # type: ignore[index]
    return {
        "node_ids": [node_ids[t][path_indices[t]] for t in range(layer_count)],
        "layer_indices": path_indices,
        "total_cost": float(best_cost),
    }


def lattice_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    return {"path": _solve_lattice(inputs["lattice"])}


def viterbi_hmm_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    obs = [int(x) for x in inputs["observations"]["symbols"]]
    par = inputs["parameters"]
    states = list(par["states"])
    start = [float(x) for x in par["start_logprob"]]
    trans = [[float(x) for x in row] for row in par["transition_logprob"]]
    emit = [[float(x) for x in row] for row in par["emission_logprob"]]
    s = len(states)
    layer_count = len(obs) + 1
    node_ids = [["<start>"]] + [list(states) for _ in obs]
    edges: list[dict[str, Any]] = []
    first = obs[0]
    for j in range(s):
        edges.append({"layer": 0, "from": 0, "to": j, "cost": -(start[j] + emit[first][j])})
    for t in range(1, len(obs)):
        sym = obs[t]
        for i in range(s):
            for j in range(s):
                edges.append(
                    {"layer": t, "from": i, "to": j, "cost": -(trans[i][j] + emit[sym][j])}
                )
    lattice = {
        "layer_count": layer_count,
        "node_ids": node_ids,
        "starts": [{"state": 0, "cost": 0.0}],
        "finals": [{"state": j, "cost": 0.0} for j in range(s)],
        "edges": edges,
    }
    solved = _solve_lattice(lattice)
    return {
        "path": {
            "states": solved["node_ids"][1:],
            "log_probability": -solved["total_cost"],
        }
    }


def interval_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    raw = list(inputs["intervals"].get("intervals") or [])
    items = [
        {
            "id": str(it["id"]),
            "start": float(it["start"]),
            "end": float(it["end"]),
            "value": float(it["value"]),
        }
        for it in raw
    ]
    items.sort(key=lambda x: (x["end"], x["start"], x["id"]))
    n = len(items)
    ends = [it["end"] for it in items]
    p = [bisect.bisect_right(ends, it["start"], 0, i) - 1 for i, it in enumerate(items)]
    best = [0.0] * (n + 1)
    take = [False] * (n + 1)
    for i, it in enumerate(items, 1):
        with_it = it["value"] + best[p[i - 1] + 1]
        without = best[i - 1]
        if with_it > without + 1e-12:
            best[i] = with_it
            take[i] = True
        else:
            best[i] = without
    chosen: list[str] = []
    i = n
    while i > 0:
        if take[i]:
            chosen.append(items[i - 1]["id"])
            i = p[i - 1] + 1
        else:
            i -= 1
    chosen.reverse()
    return {"plan": {"selected_ids": chosen, "total_value": best[n]}}


# ---------------------------------------------------------------------------
# Deterministic generators
# ---------------------------------------------------------------------------


def _gen_cargo(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 5 + (variant % 3) + (2 if suite == "adversarial" else 0)
    names = ["pump", "valve", "sensor", "battery", "frame", "cable", "filter", "panel"]
    items = []
    for i in range(n):
        weight = int(rng.integers(2, 20))
        value = int(rng.integers(5, 70))
        if suite == "adversarial" and i < 2:
            weight, value = 5, 25
        items.append(
            {
                "id": f"c{i:02d}",
                "name": f"{names[(i + variant) % len(names)]}-{i}",
                "weight_kg": weight,
                "value_usd": value,
            }
        )
    capacity = int(max(8, round(sum(it["weight_kg"] for it in items) * (0.35 + 0.05 * (variant % 4)))))
    if suite == "adversarial":
        capacity = int(rng.integers(6, max(7, capacity + 1)))
    return {
        "inputs": {"manifest": {"items": items}, "container": {"max_weight_kg": capacity}},
        "title": f"Cargo load planning ({suite} #{variant + 1})",
        "notes": "Exact 0/1 knapsack over integer weights and values with deterministic tie-break.",
    }


def _gen_latent_selection(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 6 + (variant % 3) + (2 if suite == "adversarial" else 0)
    items = []
    for i in range(n):
        weight = int(rng.integers(1, 15))
        value = int(rng.integers(3, 50))
        if suite == "adversarial" and i < 2:
            weight, value = 4, 16
        items.append({"id": f"module_{i:02d}", "weight": weight, "value": value})
    capacity = int(max(5, round(sum(it["weight"] for it in items) * (0.3 + 0.06 * (variant % 4)))))
    labels = {it["id"]: {"weight": it["weight"], "value": it["value"]} for it in items}
    problem = {
        "kind": "additive_budget_selection",
        "title": "select budgeted test modules",
        "items": items,
        "capacity": capacity,
        "labels": labels,
        "objective": "maximize_value",
        "constraint": "total weight <= capacity",
    }
    return {
        "inputs": {"problem": problem},
        "title": f"Latent additive budget selection ({suite} #{variant + 1})",
        "notes": "The plan must map the latent additive-selection role of the cargo planner onto this problem.",
    }


def _log_rows(rng: np.random.Generator, shape: tuple[int, int]) -> list[list[float]]:
    raw = rng.normal(0.0, 1.2, size=shape)
    raw -= raw.max(axis=1, keepdims=True)
    probs = np.exp(raw)
    probs /= probs.sum(axis=1, keepdims=True)
    return np.log(probs).round(6).tolist()


def _gen_viterbi_hmm(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    state_sets = [
        ["sunny", "cloudy", "rainy"],
        ["calm", "breeze", "gust"],
        ["low", "mid", "high", "peak"],
    ]
    states = list(state_sets[variant % len(state_sets)])
    s = len(states)
    n_symbols = 3
    length = 5 + (variant % 3) + (2 if suite == "adversarial" else 0)
    start = _log_rows(rng, (1, s))[0]
    trans = _log_rows(rng, (s, s))
    emit = _log_rows(rng, (n_symbols, s))
    if suite == "adversarial":
        # Force exact and near ties in the emission table.
        for row in emit:
            row[1] = row[0]
            row[2] = round(row[0] - 0.01, 6)
    symbols = rng.integers(0, n_symbols, size=length).tolist()
    params = {
        "states": states,
        "start_logprob": start,
        "transition_logprob": trans,
        "emission_logprob": emit,
    }
    return {
        "inputs": {
            "observations": {"length": length, "symbols": symbols},
            "parameters": params,
        },
        "title": f"HMM state decoding ({suite} #{variant + 1})",
        "notes": "Exact Viterbi decoding of a small finite-state HMM with log-probability scores.",
    }


def _gen_lattice(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    layer_count = 3 + (variant % 3)
    if suite == "adversarial":
        layer_count = 4
    width = 3
    node_ids = [[f"t{t}_s{j}" for j in range(width)] for t in range(layer_count)]
    starts = [{"state": j, "cost": round(float(rng.uniform(0, 5)), 4)} for j in range(1 + variant % 2)]
    finals = [
        {"state": j, "cost": round(float(rng.uniform(0, 3)), 4)}
        for j in range(width - 1, width)
    ]
    edges = []
    for t in range(layer_count - 1):
        for i in range(width):
            for j in range(width):
                if suite != "adversarial" and (i + j + t) % 4 == 3:
                    continue
                cost = round(float(rng.uniform(-1.0 if suite == "adversarial" and t == 1 else 0.0, 9.0)), 3)
                edges.append({"layer": t, "from": i, "to": j, "cost": cost})
        if len(edges) < t + 1:
            edges.append({"layer": t, "from": 0, "to": 0, "cost": 1.0})
    if suite == "adversarial":
        edges.append({"layer": 1, "from": 0, "to": 0, "cost": edges[0]["cost"]})
    return {
        "inputs": {
            "lattice": {
                "layer_count": layer_count,
                "node_ids": node_ids,
                "starts": starts,
                "finals": finals,
                "edges": edges,
            }
        },
        "title": f"Layered min-cost path lattice ({suite} #{variant + 1})",
        "notes": "Compiled finite-horizon decision lattice; the latent Viterbi role solves the exact minimum-cost path.",
    }


def _gen_intervals(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 5 + (variant % 3) + (2 if suite == "adversarial" else 0)
    intervals = []
    for i in range(n):
        start = round(float(rng.uniform(0, 12)), 1)
        duration = round(float(rng.uniform(1.0, 4.0)), 1)
        value = round(float(rng.uniform(3.0, 25.0)), 2)
        if suite == "adversarial" and i < 2:
            start, duration, value = 1.0, 2.0, 7.5
        intervals.append(
            {
                "id": f"job{i:02d}",
                "start": start,
                "end": round(start + duration, 1),
                "value": value,
            }
        )
    if suite == "adversarial":
        intervals.append({"id": "job_neg", "start": 0.0, "end": 13.0, "value": -5.0})
    return {
        "inputs": {"intervals": {"intervals": intervals}},
        "title": f"Weighted interval scheduling ({suite} #{variant + 1})",
        "notes": "Half-open interval compatibility; maximum-value non-overlapping subset.",
    }


# ---------------------------------------------------------------------------
# Extended energy goal (new four-split scenarios, inherited validator)
# ---------------------------------------------------------------------------

EXTENDED_ENERGY_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "ext-dev-1",
        "suite": "development",
        "title": "Morning and evening peaks with midday charging",
        "seed": 211,
        "load": {"base": 27.0, "evening": (18.5, 2.1, 20.0), "morning": (8.0, 1.4, 11.0), "noise": 1.2},
        "price": {"off": 0.065, "day": 0.14, "peak_windows": [(7, 9, 0.30), (17, 21, 0.36)], "noise": 0.004},
        "shave": 7.9,
        "missing": (),
        "notes": "Development scenario: two peaks, cheap overnight and midday hours.",
    },
    {
        "id": "ext-dev-2",
        "suite": "development",
        "title": "Moderate evening ramp with short meter gap",
        "seed": 223,
        "load": {"base": 29.0, "evening": (19.0, 2.0, 21.0), "morning": (8.0, 1.5, 7.0), "noise": 1.1},
        "price": {"off": 0.07, "day": 0.145, "peak_windows": [(17, 21, 0.35)], "noise": 0.004},
        "shave": 8.1,
        "missing": (4, 5),
        "notes": "Development scenario: interpolation fills a two-hour meter gap.",
    },
    {
        "id": "ext-pub-1",
        "suite": "public",
        "title": "Late evening peak with high daytime prices",
        "seed": 227,
        "load": {"base": 28.0, "evening": (20.0, 2.2, 23.0), "morning": (8.0, 1.6, 6.0), "noise": 1.3},
        "price": {"off": 0.072, "day": 0.16, "peak_windows": [(17, 22, 0.38)], "noise": 0.005},
        "shave": 6.5,
        "missing": (),
        "notes": "Public scenario: late load centre with a late tariff spike.",
    },
    {
        "id": "ext-pub-2",
        "suite": "public",
        "title": "Twin tariff spikes, low baseload",
        "seed": 229,
        "load": {"base": 25.5, "evening": (18.2, 2.0, 19.5), "morning": (8.2, 1.4, 12.5), "noise": 1.2},
        "price": {"off": 0.06, "day": 0.13, "peak_windows": [(7, 10, 0.29), (17, 21, 0.37)], "noise": 0.004},
        "shave": 7.4,
        "missing": (),
        "notes": "Public scenario: two separate peaks and a long cheap midday valley.",
    },
    {
        "id": "ext-pub-3",
        "suite": "public",
        "title": "High baseload with narrow cap headroom",
        "seed": 233,
        "load": {"base": 34.0, "evening": (19.0, 1.8, 18.0), "morning": (8.0, 1.5, 5.5), "noise": 1.0},
        "price": {"off": 0.074, "day": 0.15, "peak_windows": [(17, 22, 0.41)], "noise": 0.003},
        "shave": 6.2,
        "missing": (),
        "notes": "Public scenario: baseload leaves limited room to recharge during expensive hours.",
    },
    {
        "id": "ext-hold-1",
        "suite": "heldout",
        "title": "Sharp evening spike and flat daytime tariff",
        "seed": 239,
        "load": {"base": 28.6, "evening": (19.5, 1.9, 22.5), "morning": (8.0, 1.6, 6.8), "noise": 1.2},
        "price": {"off": 0.069, "day": 0.142, "peak_windows": [(18, 22, 0.42)], "noise": 0.004},
        "shave": 8.7,
        "missing": (),
    },
    {
        "id": "ext-hold-2",
        "suite": "heldout",
        "title": "Early price spike and late load peak",
        "seed": 241,
        "load": {"base": 28.2, "evening": (21.0, 1.8, 23.5), "morning": (8.0, 1.5, 7.5), "noise": 1.1},
        "price": {"off": 0.07, "day": 0.15, "peak_windows": [(15, 19, 0.40)], "noise": 0.004},
        "shave": 8.3,
        "missing": (),
        "notes": "Held-out reserve trap: tariff spike precedes the binding import-cap hours.",
    },
    {
        "id": "ext-hold-3",
        "suite": "heldout",
        "title": "Interpolated outage across three afternoon hours",
        "seed": 251,
        "load": {"base": 29.4, "evening": (18.8, 2.1, 20.5), "morning": (8.0, 1.6, 6.0), "noise": 1.2},
        "price": {"off": 0.066, "day": 0.143, "peak_windows": [(17, 22, 0.38)], "noise": 0.005},
        "shave": 7.8,
        "missing": (3, 13, 14),
    },
    {
        "id": "ext-adv-1",
        "suite": "adversarial",
        "title": "Reserve trap with late cap binding",
        "seed": 263,
        "load": {"base": 27.8, "evening": (22.1, 1.5, 25.0), "morning": (8.0, 1.5, 6.0), "noise": 1.1},
        "price": {"off": 0.07, "day": 0.15, "peak_windows": [(16, 20, 0.44)], "noise": 0.003},
        "shave": 8.4,
        "missing": (),
        "notes": "Adversarial: prices spike before the import-cap binding hours; a myopic controller sells reserve too early.",
    },
    {
        "id": "ext-adv-2",
        "suite": "adversarial",
        "title": "Narrow cheap window with strict terminal reserve",
        "seed": 269,
        "load": {"base": 30.5, "evening": (18.6, 2.0, 21.5), "morning": (8.0, 1.4, 5.0), "noise": 1.1},
        "price": {"off": 0.055, "day": 0.17, "peak_windows": [(8, 23, 0.33)], "noise": 0.002},
        "shave": 8.2,
        "missing": (),
        "notes": "Adversarial: only a few early hours are cheap and the terminal reserve constraint binds.",
    },
]


class _EnergySpec:
    generator_name = "extended_energy_scenarios"
    oracle_name = "milp_optimum_and_physics_validator"


class ExtendedEnergyGoal(EnergyGoal):
    id = "energy_extended"
    title = "Battery peak-shaving under a hard import cap (extended split)"
    short_title = "Battery peak-shaving (extended)"
    question = "Schedule a 40 kWh battery under a hard import cap across new development, public, held-out and adversarial scenarios."
    summary = (
        "An independently generated, four-split extension of the battery peak-shaving goal: 24 hourly load readings, "
        "a tariff, a battery datasheet and a site policy must yield a feasible schedule and certificate within tolerance of the MILP optimum."
    )
    domain = DOMAIN
    family = "Energy"
    accent = "lavender"
    provenance = {
        "origin": "mori2_extended_generator",
        "generator": "extended_energy_scenarios",
        "oracle": "milp_optimum_and_physics_validator",
        "domain": DOMAIN,
        "spec_version": "mori2-benchmark-v1",
    }

    spec = _EnergySpec()

    def _finalize(self, case: Any) -> Any:
        digest_payload = {
            "milp_optimum_cost": case.expected.get("milp_optimum_cost"),
            "true_load_kw": case.expected.get("true_load_kw"),
            "true_price_per_kwh": case.expected.get("true_price_per_kwh"),
            "policy": case.expected.get("policy"),
        }
        case.expected.update(
            {
                "goal_id": self.id,
                "domain": self.domain,
                "oracle": "milp_optimum_and_physics_validator",
                "reference_digest": digest_value(digest_payload),
            }
        )
        case.tags = tuple(case.tags) + (self.domain,)
        return case

    def generate_cases(self) -> list:
        return [self._finalize(_build_case(copy.deepcopy(sc))) for sc in EXTENDED_ENERGY_SCENARIOS]

    def build_case(self, suite: str, variant: int, seed: int, *, case_id: str | None = None) -> Any:
        """Build a fresh deterministic perturbation scenario and recompute its MILP oracle."""
        rng = np.random.default_rng(seed)
        template = EXTENDED_ENERGY_SCENARIOS[variant % len(EXTENDED_ENERGY_SCENARIOS)]
        sc: dict[str, Any] = {
            "id": case_id or f"{self.id}-{suite}-{variant + 1:02d}",
            "suite": "heldout",
            "title": f"Extended energy perturbation probe ({variant + 1})",
            "seed": int(rng.integers(1, 2**31 - 1)),
            "load": copy.deepcopy(template["load"]),
            "price": copy.deepcopy(template["price"]),
            "shave": round(float(template["shave"]) * float(rng.uniform(0.72, 0.92)), 2),
            "missing": tuple(template["missing"]) if rng.random() < 0.35 else (),
            "notes": "Fresh deterministic perturbation scenario; MILP optimum recomputed.",
        }
        sc["load"]["base"] = round(float(sc["load"]["base"]) + float(rng.uniform(-1.8, 1.8)), 3)
        for key in ("evening", "morning"):
            mu, amp, center = sc["load"][key]
            sc["load"][key] = (
                round(float(mu) + float(rng.uniform(-2.0, 2.0)), 3),
                round(float(amp), 3),
                round(float(center) + float(rng.uniform(-0.6, 0.6)), 3),
            )
        sc["load"]["noise"] = round(float(sc["load"]["noise"]) * float(rng.uniform(0.8, 1.2)), 3)
        sc["price"]["off"] = round(float(sc["price"]["off"]) * float(rng.uniform(0.9, 1.1)), 4)
        sc["price"]["day"] = round(float(sc["price"]["day"]) * float(rng.uniform(0.9, 1.1)), 4)
        windows = []
        for start, end, extra in sc["price"]["peak_windows"]:
            shift = int(rng.integers(-1, 2))
            ns = max(0, min(21, int(start) + shift))
            ne = max(ns + 2, min(24, int(end) + shift))
            windows.append((ns, ne, round(float(extra) * float(rng.uniform(0.9, 1.1)), 3)))
        sc["price"]["peak_windows"] = windows
        case = self._finalize(_build_case(sc))
        for _ in range(12):
            if case.expected.get("milp_optimum_cost") is not None:
                break
            sc["shave"] = round(max(0.5, float(sc["shave"]) - 0.5), 2)
            case = self._finalize(_build_case(sc))
        return case

    def public_context(self, case: Any) -> dict[str, Any]:
        if case.suite not in ("visible", "development", "public"):
            return {}
        exp = case.expected
        sc = next(s for s in EXTENDED_ENERGY_SCENARIOS if s["id"] == case.id)
        return {
            "load_kw": exp["true_load_kw"],
            "price_per_kwh": exp["true_price_per_kwh"],
            "peak_limit_kw": exp["policy"]["peak_limit_kw"],
            "battery": exp["battery_spec"],
            "policy": exp["policy"],
            "baseline_cost": round(exp["baseline_cost"], 2),
            "baseline_peak_kw": max(exp["true_load_kw"]),
            "missing_hours": exp["missing_hours"],
            "optimality_tolerance_pct": exp["policy"]["optimality_tolerance_pct"],
            "notes": sc.get("notes", ""),
        }


class _EnergySpecFactory:
    """Adapter so the extended energy goal exposes the same factory interface."""

    @staticmethod
    def build() -> ExtendedEnergyGoal:
        return ExtendedEnergyGoal()


# ---------------------------------------------------------------------------
# Goal specs
# ---------------------------------------------------------------------------


def _optimization_specs() -> list[GoalSpec]:
    common = dict(family="Optimization", domain=DOMAIN, accent="amber")
    return [
        GoalSpec(
            id="cargo_knapsack",
            title="Plan a maximum-value freight load under a weight limit",
            short_title="Cargo load planning",
            question="Which cargo items maximise total value without exceeding the container weight limit?",
            summary="Solve the exact 0/1 knapsack over integer weights and values, returning the selected items, totals and capacity.",
            formal_statement="∃ plan ∈ CargoPlan : CargoManifest + ContainerSpec ⊢ plan, with total weight <= capacity and value globally maximal (deterministic tie-break).",
            stakes="Overweight containers are rejected and under-filled ones waste freight spend.",
            expected_class="composed",
            inputs=(GoalPort("manifest", v.CARGO_MANIFEST), GoalPort("container", v.CONTAINER_SPEC)),
            outputs=(GoalPort("plan", v.CARGO_PLAN, ("freight_load_plan",)),),
            keywords=("cargo", "knapsack", "freight", "container", "load", "capacity", "packing"),
            example_prompts=("Pack the most valuable cargo that fits in this container.",),
            plan=plan_of(
                [
                    (
                        "knapsack_cargo_planner",
                        "surface",
                        "knapsack_cargo_planner",
                        {"manifest": "input:manifest", "container": "input:container"},
                        {},
                    )
                ],
                {"plan": "n0:plan"},
            ),
            generate=_gen_cargo,
            oracle=cargo_ref,
            tags=("optimization", "knapsack"),
            **common,
        ),
        GoalSpec(
            id="cargo_latent_selection",
            title="Solve an additive budget selection problem via the latent knapsack role",
            short_title="Latent budget selection",
            question="Select the highest-value subset of indivisible items under integral capacity.",
            summary="Use the additive budget selection latent role (implemented by the cargo planner) on a generic SelectionProblem with integer weights, values and capacity.",
            formal_statement="∃ selection ∈ Selection<S> : SelectionProblem<S> ⊢ selection, with total weight <= capacity and value globally maximal (deterministic tie-break).",
            stakes="Many budgeted decisions share the additive 0/1 structure but never mention freight.",
            expected_class="latent",
            inputs=(
                GoalPort(
                    "problem",
                    v.T("SelectionProblem", v.T("Cargo")),
                    ("additive_objective", "integral_budget"),
                ),
            ),
            outputs=(GoalPort("selection", v.T("Selection", v.T("Cargo")), ("exact_optimal_subset",)),),
            keywords=("selection problem", "budget", "knapsack", "subset", "resource allocation"),
            example_prompts=("Choose the optimal subset of items for this budget.",),
            plan=plan_of(
                [
                    (
                        "knapsack_cargo_planner",
                        "additive_budget_selection",
                        "knapsack_cargo_planner#additive_budget_selection",
                        {"problem": "input:problem"},
                        {},
                    )
                ],
                {"selection": "n0:selection"},
            ),
            generate=_gen_latent_selection,
            oracle=latent_selection_ref,
            tags=("optimization", "latent", "knapsack"),
            **common,
        ),
        GoalSpec(
            id="viterbi_hmm",
            title="Decode the most likely hidden-state sequence of an HMM",
            short_title="Viterbi HMM decoding",
            question="What is the most likely hidden state sequence for these observations?",
            summary="Run Viterbi decoding over log-probabilities and return the optimal state path with its total log-probability.",
            formal_statement="∃ path ∈ HmmStatePath : HmmObservationSequence + HmmParameters ⊢ path, maximising joint log-probability over the hidden chain.",
            stakes="Sequence decoding underlies speech, bioinformatics and equipment-state diagnosis.",
            expected_class="composed",
            inputs=(GoalPort("observations", v.HMM_OBS), GoalPort("parameters", v.HMM_PARAMS)),
            outputs=(GoalPort("path", v.HMM_PATH, ("decoded_state_sequence",)),),
            keywords=("viterbi", "hmm", "decode", "hidden markov", "sequence", "states"),
            example_prompts=("Decode the most likely state sequence from these symbols.",),
            plan=plan_of(
                [
                    (
                        "viterbi_decode",
                        "surface",
                        "viterbi_decode",
                        {"observations": "input:observations", "parameters": "input:parameters"},
                        {},
                    )
                ],
                {"path": "n0:path"},
            ),
            generate=_gen_viterbi_hmm,
            oracle=viterbi_hmm_ref,
            tags=("optimization", "hidden-markov"),
            **common,
        ),
        GoalSpec(
            id="viterbi_latent",
            title="Solve a layered finite-horizon decision lattice via the latent Viterbi role",
            short_title="Latent layered path solver",
            question="Find the minimum-cost path through this compiled layered decision lattice.",
            summary="Use the layered min-cost path latent role of the Viterbi decoder on an ObjectiveLattice<S> with additive transition costs, starts and terminals.",
            formal_statement="∃ path ∈ OptimalPath<S> : ObjectiveLattice<S> ⊢ path, with minimum total cost over feasible start-to-terminal paths.",
            stakes="Finite-horizon scheduling and control problems reduce to layered shortest paths when compiled correctly.",
            expected_class="latent",
            inputs=(
                GoalPort(
                    "lattice",
                    v.T("ObjectiveLattice", v.T("Cargo")),
                    ("layered_acyclic", "additive_cost"),
                ),
            ),
            outputs=(GoalPort("path", v.T("OptimalPath", v.T("Cargo")), ("exact_min_cost_path",)),),
            keywords=("lattice", "layered path", "min cost", "dynamic programming", "viterbi"),
            example_prompts=("Find the cheapest decision path through this layered lattice.",),
            plan=plan_of(
                [
                    (
                        "viterbi_decode",
                        "layered_argmin_path",
                        "viterbi_decode#layered_argmin_path",
                        {"lattice": "input:lattice"},
                        {},
                    )
                ],
                {"path": "n0:path"},
            ),
            generate=_gen_lattice,
            oracle=lattice_ref,
            tags=("optimization", "latent", "dynamic-programming"),
            **common,
        ),
        GoalSpec(
            id="interval_scheduler",
            title="Select the maximum-value set of non-overlapping intervals",
            short_title="Weighted interval scheduling",
            question="Which compatible jobs maximise total value?",
            summary="Solve weighted interval scheduling by dynamic programming, using half-open compatibility and deterministic tie-breaking.",
            formal_statement="∃ plan ∈ IntervalPlan : IntervalSet ⊢ plan, with pairwise non-overlapping half-open intervals and maximal total value.",
            stakes="Booking, maintenance windows and crew allocation all depend on optimal interval selection.",
            expected_class="composed",
            inputs=(GoalPort("intervals", v.INTERVAL_SET),),
            outputs=(GoalPort("plan", v.INTERVAL_PLAN, ("optimal_interval_selection",)),),
            keywords=("interval", "scheduling", "jobs", "non-overlapping", "weighted"),
            example_prompts=("Pick the highest-value non-overlapping jobs.",),
            plan=plan_of(
                [
                    (
                        "interval_scheduler",
                        "surface",
                        "interval_scheduler",
                        {"intervals": "input:intervals"},
                        {},
                    )
                ],
                {"plan": "n0:plan"},
            ),
            generate=_gen_intervals,
            oracle=interval_ref,
            tags=("optimization", "scheduling"),
            **common,
        ),
    ]


SPECS: list[GoalSpec] = _optimization_specs()

__all__ = [
    "SPECS",
    "ExtendedEnergyGoal",
    "EXTENDED_ENERGY_SCENARIOS",
    "cargo_ref",
    "latent_selection_ref",
    "lattice_ref",
    "viterbi_hmm_ref",
    "interval_ref",
]
