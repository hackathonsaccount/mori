"""Optimisation, graph and decoding components."""

from __future__ import annotations

import heapq
from typing import Any

from ..algorithms import knapsack_exact, layered_viterbi, viterbi_hmm
from ..core import REGISTRY, ComponentSpec, LatentRole, Port, T, V
from ..vocab import (
    CARGO_MANIFEST,
    CARGO_PLAN,
    CONTAINER_SPEC,
    HMM_OBS,
    HMM_PARAMS,
    HMM_PATH,
    INTERVAL_PLAN,
    INTERVAL_SET,
    OPTIMAL_PATH_BATTERY,
    SELECTION,
    SELECTION_PROBLEM,
    SHORTEST_PATH,
    UNDIRECTED_GRAPH,
    WEIGHTED_GRAPH,
)
from ._util import ensure_dict, ensure_number, require

# ---------------------------------------------------------------------------
# Viterbi: HMM decoder advertised; layered min-cost path latent
# ---------------------------------------------------------------------------


def viterbi_surface(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    obs = ensure_dict(inputs["observations"], "observations")
    par = ensure_dict(inputs["parameters"], "parameters")
    require("symbols" in obs, "observations need a symbols list")
    require("states" in par, "parameters need states")
    return {"path": viterbi_hmm(obs, par)}


def viterbi_latent(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    lattice = ensure_dict(inputs["lattice"], "objective lattice")
    solved = layered_viterbi(lattice)
    return {"path": solved}


VITERBI_LATENT = LatentRole(
    id="layered_argmin_path",
    name="layered min-cost path solver",
    summary=(
        "Solve any finite-horizon additive-cost decision problem whose states and "
        "transitions form a layered acyclic graph."
    ),
    inputs=(
        Port(
            "lattice",
            T("ObjectiveLattice", V("S")),
            "Layered graph: node sets per layer, feasible transitions with additive costs, starts and terminals",
            role="layered objective graph",
            requires=("layered_acyclic", "additive_cost"),
        ),
    ),
    outputs=(
        Port(
            "path",
            T("OptimalPath", V("S")),
            "Globally minimum-cost node sequence with total cost",
            role="optimal decision path",
            provides=("exact_min_cost_path",),
        ),
    ),
    effects=("exact_min_cost_path",),
    rationale=(
        "Viterbi's recurrence is dynamic programming over a layered DAG: cost[t+1][v] = "
        "min over incoming edges u→v of cost[t][u] + edge_cost. Any finite-horizon problem "
        "whose feasibility and objective decompose per layer has exactly this form, so the "
        "same decoder is an exact scheduler once the problem is compiled into layers."
    ),
    guarantee="global optimum on the compiled finite-state model (backpointer proof)",
    input_contract="ObjectiveLattice<S>: layers, node_ids, start costs, terminal costs, additive edges",
    output_contract="OptimalPath<S>: one node per layer, total cost",
    assumptions=(
        "the compiled lattice faithfully represents the feasible decisions",
        "costs are additive across transitions",
        "the state discretisation is fine enough for the goal tolerance",
    ),
    contribution="finds the globally optimal feasible decision path through the compiled objective lattice",
    callable=viterbi_latent,
)

REGISTRY.register(
    ComponentSpec(
        id="viterbi_decode",
        name="Viterbi Decoder",
        family="Optimize",
        stage="infer",
        summary="Decode the most likely hidden-state sequence of an HMM using Viterbi dynamic programming.",
        inputs=(
            Port("observations", HMM_OBS, "Observation sequence: {length, symbols}"),
            Port(
                "parameters",
                HMM_PARAMS,
                "HMM parameters: states, start/transition/emission log-probabilities",
            ),
        ),
        outputs=(
            Port(
                "path",
                HMM_PATH,
                "Most likely state sequence and its log-probability",
                provides=("decoded_state_sequence",),
            ),
        ),
        effects=("decoded_state_sequence",),
        contribution="decodes the most likely hidden-state path",
        preconditions=("observation symbols index valid emission columns", "finite log-probabilities"),
        postconditions=("output is a valid state path of the observation length",),
        constraints=("first-order Markov assumption", "additive log-likelihood"),
        cost_units=2.0,
        latency_ms=1.2,
        reliability=0.999,
        failure_modes=("empty observations", "inconsistent state dimensions"),
        verification=("brute-force enumeration tests on short sequences",),
        latent_roles=(VITERBI_LATENT,),
        callable=viterbi_surface,
        tags=("decode", "hmm", "dynamic-programming"),
    )
)


# ---------------------------------------------------------------------------
# Cargo knapsack advertised; additive budget selection latent
# ---------------------------------------------------------------------------


def cargo_knapsack_surface(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    manifest = ensure_dict(inputs["manifest"], "cargo manifest")
    container = ensure_dict(inputs["container"], "container spec")
    items = manifest.get("items") or []
    require(isinstance(items, list), "manifest.items must be a list")
    capacity = container.get("max_weight_kg")
    require(isinstance(capacity, int) and capacity >= 0, "container max_weight_kg must be a non-negative integer")
    solver_items = []
    by_id: dict[str, dict[str, Any]] = {}
    for it in items:
        item = ensure_dict(it, "cargo item")
        w, v = item.get("weight_kg"), item.get("value_usd")
        require(isinstance(w, int) and w >= 0, f"cargo item {item.get('id')} weight_kg must be a non-negative integer")
        require(isinstance(v, int), f"cargo item {item.get('id')} value_usd must be an integer")
        solver_items.append({"id": str(item["id"]), "weight": w, "value": v})
        by_id[str(item["id"])] = dict(item)
    sol = knapsack_exact(solver_items, capacity)
    return {
        "plan": {
            "selected": [by_id[i] for i in sol["selected_ids"]],
            "selected_ids": sol["selected_ids"],
            "total_weight_kg": sol["total_weight"],
            "total_value_usd": sol["total_value"],
            "capacity_kg": capacity,
        }
    }


def budget_selection_latent(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    problem = ensure_dict(inputs["problem"], "selection problem")
    items = problem.get("items") or []
    capacity = problem.get("capacity")
    require(isinstance(items, list), "selection problem items must be a list")
    require(isinstance(capacity, int) and capacity >= 0, "selection problem capacity must be a non-negative integer")
    solver_items = []
    for it in items:
        item = ensure_dict(it, "selection item")
        w, v = item.get("weight"), item.get("value")
        require(isinstance(w, int) and w >= 0, f"item {item.get('id')} weight must be a non-negative integer")
        require(isinstance(v, int), f"item {item.get('id')} value must be an integer")
        solver_items.append({"id": str(item["id"]), "weight": w, "value": v})
    sol = knapsack_exact(solver_items, capacity)
    return {
        "selection": {
            "selected_ids": sol["selected_ids"],
            "total_value": sol["total_value"],
            "total_weight": sol["total_weight"],
            "capacity": capacity,
            "objective": problem.get("objective", "maximize_value"),
        }
    }


KNAPSACK_LATENT = LatentRole(
    id="additive_budget_selection",
    name="additive budget selector",
    summary=(
        "Choose a subset of indivisible items that maximises additive value under a single "
        "additive capacity constraint."
    ),
    inputs=(
        Port(
            "problem",
            T("SelectionProblem", V("S")),
            "SelectionProblem<S>: items with integer weight and value, integer capacity",
            role="additive budget selection instance",
            requires=("additive_objective", "integral_budget"),
        ),
    ),
    outputs=(
        Port(
            "selection",
            T("Selection", V("S")),
            "Optimal subset with total value and total weight",
            role="optimal subset",
            provides=("exact_optimal_subset",),
        ),
    ),
    effects=("exact_optimal_subset",),
    rationale=(
        "The cargo planner's core is the 0/1 knapsack recurrence: best[c] = max(best[c], "
        "value_i + best[c - weight_i]). It never inspects what an item represents. Renaming "
        "cargo weight to measurement cost, cargo value to information gain and container "
        "capacity to a budget turns the same exact solver into a feature-panel optimiser."
    ),
    guarantee="global optimum for the additive 0/1 model (DP induction over capacity)",
    input_contract="SelectionProblem<S>: items[{id, weight:int, value:int}], capacity:int",
    output_contract="Selection<S>: selected_ids, total_value, total_weight",
    assumptions=(
        "weights and values are integers after unit scaling",
        "values and costs are additive across selected items",
        "no pairwise interaction terms are modelled in this instance",
    ),
    contribution="selects the globally optimal subset under the additive budget constraint",
    callable=budget_selection_latent,
)

REGISTRY.register(
    ComponentSpec(
        id="knapsack_cargo_planner",
        name="Cargo Load Planner",
        family="Optimize",
        stage="infer",
        summary="Maximise cargo value for a freight container under a single weight limit using exact 0/1 knapsack DP.",
        inputs=(
            Port("manifest", CARGO_MANIFEST, "Cargo manifest with items {id, name, weight_kg, value_usd}"),
            Port("container", CONTAINER_SPEC, "Container spec: {max_weight_kg: int}"),
        ),
        outputs=(
            Port(
                "plan",
                CARGO_PLAN,
                "Selected cargo items and totals",
                provides=("freight_load_plan",),
            ),
        ),
        effects=("freight_load_plan",),
        contribution="packs the highest-value freight load within the weight limit",
        preconditions=("integer weights and values", "non-negative capacity"),
        postconditions=("total weight <= capacity", "value is maximal among all feasible loads"),
        constraints=("single weight constraint", "0/1 items"),
        cost_units=2.2,
        latency_ms=2.0,
        reliability=0.999,
        failure_modes=("non-integer weights", "capacity above DP budget"),
        verification=("brute-force comparison on random small manifests",),
        latent_roles=(KNAPSACK_LATENT,),
        callable=cargo_knapsack_surface,
        tags=("packing", "knapsack", "logistics"),
    )
)


# ---------------------------------------------------------------------------
# Dijkstra shortest path (surface only)
# ---------------------------------------------------------------------------


def dijkstra_shortest_path(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    graph = ensure_dict(inputs["graph"], "weighted graph")
    nodes = [str(n) for n in graph.get("nodes") or []]
    start, goal = graph.get("start"), graph.get("goal")
    require(start in nodes and goal in nodes, "start and goal must be graph nodes")
    require(len(set(nodes)) == len(nodes), "graph nodes must be unique")
    adj: dict[str, list[tuple[str, float]]] = {n: [] for n in nodes}
    for e in graph.get("edges") or []:
        edge = ensure_dict(e, "edge")
        u, v = str(edge.get("from")), str(edge.get("to"))
        w = ensure_number(edge.get("weight"), "edge weight")
        require(u in adj and v in adj, "edge references an unknown node")
        require(w >= 0, "Dijkstra requires non-negative edge weights")
        adj[u].append((v, w))
    dist: dict[str, float] = {n: float("inf") for n in nodes}
    prev: dict[str, str | None] = {n: None for n in nodes}
    dist[start] = 0.0
    heap: list[tuple[float, str]] = [(0.0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if d > dist[u]:
            continue
        if u == goal:
            break
        for v, w in adj[u]:
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd, v))
    require(dist[goal] < float("inf"), "goal is unreachable from start")
    path = [goal]
    while path[-1] != start:
        p = prev[path[-1]]
        require(p is not None, "broken predecessor chain")
        path.append(p)
    path.reverse()
    return {"path": {"path": path, "cost": dist[goal]}}


REGISTRY.register(
    ComponentSpec(
        id="dijkstra_shortest_path",
        name="Dijkstra Shortest Path",
        family="Optimize",
        stage="infer",
        summary="Find a minimum-weight path in a directed graph with non-negative edge weights.",
        inputs=(
            Port(
                "graph",
                WEIGHTED_GRAPH,
                "WeightedGraph<N>: nodes, edges[{from,to,weight}], start, goal",
                requires=("nonnegative_weights",),
            ),
        ),
        outputs=(
            Port("path", SHORTEST_PATH, "Minimum-cost node path and its cost", provides=("shortest_path",)),
        ),
        effects=("shortest_path",),
        contribution="finds the least-cost path through a non-negative weighted graph",
        preconditions=("all edge weights are non-negative", "start and goal are present"),
        postconditions=("path connects start to goal with minimum total weight",),
        constraints=("edge weights must be non-negative", "one source-target query"),
        cost_units=1.6,
        latency_ms=1.5,
        reliability=0.998,
        failure_modes=("negative edges", "unreachable goal"),
        verification=("unit tests on disconnected and weighted graphs",),
        callable=dijkstra_shortest_path,
        tags=("graph", "shortest-path"),
    )
)


# ---------------------------------------------------------------------------
# Union-find connected components
# ---------------------------------------------------------------------------


def union_find_components(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    graph = ensure_dict(inputs["graph"], "undirected graph")
    nodes = list(graph.get("nodes") or [])
    require(all(isinstance(n, str) for n in nodes), "graph nodes must be strings")
    require(len(set(nodes)) == len(nodes), "graph nodes must be unique")
    parent = {n: n for n in nodes}
    rank = {n: 0 for n in nodes}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if rank[ra] < rank[rb]:
            ra, rb = rb, ra
        parent[rb] = ra
        if rank[ra] == rank[rb]:
            rank[ra] += 1

    for edge in graph.get("edges") or []:
        if not (isinstance(edge, (list, tuple)) and len(edge) >= 2):
            raise ValueError("edges must be [u, v] pairs")
        u, v = str(edge[0]), str(edge[1])
        require(u in parent and v in parent, "edge references an unknown node")
        union(u, v)
    groups_by_root: dict[str, list[str]] = {}
    for n in nodes:
        groups_by_root.setdefault(find(n), []).append(n)
    groups = sorted(groups_by_root.values(), key=lambda g: nodes.index(g[0]))
    return {
        "components": {
            "groups": groups,
            "n_components": len(groups),
            "n_nodes": len(nodes),
            "n_edges": len(graph.get("edges") or []),
            "edges": list(graph.get("edges") or []),
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="union_find_components",
        name="Union-Find Components",
        family="Graph",
        stage="infer",
        summary="Partition nodes into connected components of an undirected relation using union-find.",
        inputs=(
            Port(
                "graph",
                UNDIRECTED_GRAPH,
                "UndirectedGraph<N>: nodes and undirected edges [u, v]",
            ),
        ),
        outputs=(
            Port(
                "components",
                T("Components", V("N")),
                "Components<N>: groups of connected node ids",
                provides=("relation_closure",),
            ),
        ),
        effects=("relation_closure",),
        contribution="computes the transitive closure of pairwise links into disjoint groups",
        preconditions=("node ids are unique strings", "edge endpoints exist in nodes"),
        postconditions=("every node belongs to exactly one group", "linked nodes share a group"),
        constraints=("undirected edges", "union by rank with path compression"),
        cost_units=1.0,
        latency_ms=0.4,
        reliability=0.999,
        failure_modes=("unknown node in an edge", "duplicate node ids"),
        verification=("unit tests for chains, cycles and isolated nodes",),
        callable=union_find_components,
        tags=("graph", "clustering", "equivalence"),
    )
)


# ---------------------------------------------------------------------------
# Weighted interval scheduling
# ---------------------------------------------------------------------------


def interval_scheduler(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    spec = ensure_dict(inputs["intervals"], "interval set")
    raw = spec.get("intervals") or []
    require(isinstance(raw, list), "intervals must be a list")
    items = []
    for it in raw:
        item = ensure_dict(it, "interval")
        s, e, v = ensure_number(item.get("start"), "start"), ensure_number(item.get("end"), "end"), ensure_number(item.get("value"), "value")
        require(s < e, "interval start must be before end")
        items.append({"id": str(item["id"]), "start": s, "end": e, "value": v})
    items.sort(key=lambda x: (x["end"], x["start"], x["id"]))
    n = len(items)
    ends = [it["end"] for it in items]
    import bisect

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


REGISTRY.register(
    ComponentSpec(
        id="interval_scheduler",
        name="Interval Scheduler",
        family="Optimize",
        stage="infer",
        summary="Select non-overlapping intervals with maximum total value via weighted interval scheduling DP.",
        inputs=(Port("intervals", INTERVAL_SET, "IntervalSet: intervals[{id,start,end,value}]"),),
        outputs=(
            Port(
                "plan",
                INTERVAL_PLAN,
                "Selected non-overlapping interval ids and total value",
                provides=("optimal_interval_selection",),
            ),
        ),
        effects=("optimal_interval_selection",),
        contribution="selects the maximum-value compatible set of non-overlapping intervals",
        preconditions=("each interval has start < end", "numeric values"),
        postconditions=("selected intervals do not overlap", "total value is optimal",),
        constraints=("half-open compatibility: next start >= previous end",),
        cost_units=1.4,
        latency_ms=0.8,
        reliability=0.999,
        failure_modes=("invalid interval bounds",),
        verification=("brute-force comparison on small interval sets",),
        callable=interval_scheduler,
        tags=("scheduling", "intervals", "dynamic-programming"),
    )
)
