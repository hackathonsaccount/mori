"""Reference implementations shared by advertised and latent component modes.

Keeping the core loops here makes the "latent" claim concrete: Viterbi's surface
HMM decoder and its latent scheduler role call the *same* layered dynamic
program; the cargo planner and the budgeted feature selector call the *same*
0/1 knapsack solver.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

from .core import PreconditionError


# ---------------------------------------------------------------------------
# 0/1 knapsack (exact)
# ---------------------------------------------------------------------------


def knapsack_exact(
    items: list[dict[str, Any]], capacity: int
) -> dict[str, Any]:
    """Exact 0/1 knapsack with deterministic tie-breaking.

    Each item needs ``id`` (str), ``weight`` (non-negative int) and ``value``
    (non-negative int). Returns the selected ids, total value and total weight.
    """
    if not isinstance(capacity, int) or capacity < 0:
        raise PreconditionError("knapsack capacity must be a non-negative integer")
    n = len(items)
    if n > 120:
        raise PreconditionError("knapsack instance too large for exact DP (max 120 items)")
    for it in items:
        if not isinstance(it.get("id"), str):
            raise PreconditionError("every knapsack item needs a string id")
        if not isinstance(it.get("weight"), int) or it["weight"] < 0:
            raise PreconditionError(f"item {it.get('id')} has non-integer weight")
        if not isinstance(it.get("value"), int):
            raise PreconditionError(f"item {it.get('id')} has non-integer value")

    # dp[c] = (value, -weight, ids_tuple)
    dp: list[tuple[int, int, tuple[str, ...]] | None] = [None] * (capacity + 1)
    dp[0] = (0, 0, ())
    for idx, it in enumerate(items):
        w, v = it["weight"], it["value"]
        if w > capacity:
            continue
        for c in range(capacity, w - 1, -1):
            prev = dp[c - w]
            if prev is None:
                continue
            cand = (prev[0] + v, prev[1] - w, prev[2] + (it["id"],))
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
    return {
        "selected_ids": list(best[2]),
        "total_value": best[0],
        "total_weight": -best[1],
    }


# ---------------------------------------------------------------------------
# Layered Viterbi / layered min-cost path
# ---------------------------------------------------------------------------


def layered_viterbi(lattice: dict[str, Any]) -> dict[str, Any]:
    """Exact minimum-cost path through a layered acyclic graph.

    Lattice schema::

        {
          "layer_count": int,                    # layers 0..layer_count-1
          "node_ids": [[str, ...], ...],        # ids per layer
          "starts": [{"state": int, "cost": float}],
          "finals": [{"state": int, "cost": float}],
          "edges": [{"layer": int, "from": int, "to": int, "cost": float}]
        }

    ``edges[*].layer`` is the source layer; edges always go from layer ``t`` to
    ``t + 1``. The recurrence is Viterbi's max-sum recurrence in min-sum form.
    """
    layer_count = int(lattice.get("layer_count", 0))
    node_ids = lattice.get("node_ids") or []
    if layer_count < 2 or len(node_ids) != layer_count:
        raise PreconditionError("lattice needs at least two layers and matching node_ids")
    for layer in node_ids:
        if not isinstance(layer, list):
            raise PreconditionError("each lattice layer must be a list of node ids")
    inf = math.inf
    costs: list[list[float]] = [[inf] * len(layer) for layer in node_ids]
    back: list[list[int | None]] = [[None] * len(layer) for layer in node_ids]

    for st in lattice.get("starts") or []:
        i = int(st["state"])
        if not (0 <= i < len(node_ids[0])):
            raise PreconditionError("start state out of range")
        c = float(st["cost"])
        if c < costs[0][i]:
            costs[0][i] = c

    edges_by_layer: dict[int, list[dict[str, Any]]] = {}
    for e in lattice.get("edges") or []:
        t = int(e["layer"])
        if not (0 <= t < layer_count - 1):
            raise PreconditionError(f"edge layer {t} out of range")
        edges_by_layer.setdefault(t, []).append(e)

    for t in range(layer_count - 1):
        for e in edges_by_layer.get(t, []):
            u, v = int(e["from"]), int(e["to"])
            if not (0 <= u < len(node_ids[t]) and 0 <= v < len(node_ids[t + 1])):
                raise PreconditionError("edge endpoint out of range")
            if math.isinf(costs[t][u]):
                continue
            cand = costs[t][u] + float(e["cost"])
            if cand < costs[t + 1][v]:
                costs[t + 1][v] = cand
                back[t + 1][v] = u

    best_cost = inf
    best_state: int | None = None
    finals = lattice.get("finals") or []
    for fin in finals:
        j = int(fin["state"])
        if not (0 <= j < len(node_ids[-1])):
            raise PreconditionError("final state out of range")
        if math.isinf(costs[-1][j]):
            continue
        total = costs[-1][j] + float(fin.get("cost", 0.0))
        if total < best_cost:
            best_cost = total
            best_state = j
    if best_state is None or math.isinf(best_cost):
        raise PreconditionError("lattice has no feasible start-to-terminal path")

    path_indices = [0] * layer_count
    cur: int | None = best_state
    for t in range(layer_count - 1, -1, -1):
        if cur is None:
            raise PreconditionError("broken backpointer chain")
        path_indices[t] = cur
        cur = back[t][cur]
    return {
        "node_ids": [node_ids[t][path_indices[t]] for t in range(layer_count)],
        "layer_indices": path_indices,
        "total_cost": float(best_cost),
    }


def viterbi_hmm(
    observations: dict[str, Any], parameters: dict[str, Any]
) -> dict[str, Any]:
    """Classic HMM Viterbi decoding, implemented *through* layered_viterbi."""
    states: list[str] = list(parameters["states"])
    start = [float(x) for x in parameters["start_logprob"]]
    trans = [[float(x) for x in row] for row in parameters["transition_logprob"]]
    emit = [[float(x) for x in row] for row in parameters["emission_logprob"]]
    obs = [int(x) for x in observations["symbols"]]
    if len(states) != len(start) or len(trans) != len(states):
        raise PreconditionError("HMM parameters are inconsistent")
    if not obs:
        raise PreconditionError("HMM observation sequence is empty")
    layer_count = len(obs) + 1
    node_ids = [["<start>"]] + [list(states) for _ in obs]
    edges: list[dict[str, Any]] = []
    first = obs[0]
    for j in range(len(states)):
        edges.append({"layer": 0, "from": 0, "to": j, "cost": -(start[j] + emit[first][j])})
    for t in range(1, len(obs)):
        sym = obs[t]
        for i in range(len(states)):
            for j in range(len(states)):
                edges.append(
                    {"layer": t, "from": i, "to": j, "cost": -(trans[i][j] + emit[sym][j])}
                )
    lattice = {
        "layer_count": layer_count,
        "node_ids": node_ids,
        "starts": [{"state": 0, "cost": 0.0}],
        "finals": [{"state": j, "cost": 0.0} for j in range(len(states))],
        "edges": edges,
    }
    solved = layered_viterbi(lattice)
    decoded = solved["node_ids"][1:]
    return {
        "states": decoded,
        "log_probability": -solved["total_cost"],
    }


# ---------------------------------------------------------------------------
# Text similarity
# ---------------------------------------------------------------------------


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def normalized_levenshtein(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    m = max(len(a), len(b))
    if m == 0:
        return 1.0
    return 1.0 - levenshtein(a, b) / m


def safe_div(a: float, b: float, default: float = 0.0) -> float:
    return a / b if b not in (0, 0.0) else default
