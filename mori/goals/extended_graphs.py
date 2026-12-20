"""Extended benchmark goals: weighted shortest paths and connected components."""

from __future__ import annotations

import heapq
from typing import Any

import numpy as np

from .. import vocab as v
from ..core import T
from ..planner import GoalPort
from .extended_base import GoalSpec, plan_of

DOMAIN = "graphs"


# ---------------------------------------------------------------------------
# Independent reference oracles
# ---------------------------------------------------------------------------


def dijkstra_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    graph = inputs["graph"]
    nodes = [str(n) for n in graph.get("nodes") or []]
    start, goal = graph.get("start"), graph.get("goal")
    adj: dict[str, list[tuple[str, float]]] = {n: [] for n in nodes}
    for e in graph.get("edges") or []:
        u, w = str(e.get("from")), str(e.get("to"))
        weight = float(e.get("weight"))
        adj[u].append((w, weight))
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
        for wnode, weight in adj[u]:
            nd = d + weight
            if nd < dist[wnode]:
                dist[wnode] = nd
                prev[wnode] = u
                heapq.heappush(heap, (nd, wnode))
    path = [goal]
    while path[-1] != start:
        p = prev[path[-1]]
        path.append(p)  # type: ignore[arg-type]
    path.reverse()
    return {"path": {"path": path, "cost": dist[goal]}}


def union_find_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    graph = inputs["graph"]
    nodes = list(graph.get("nodes") or [])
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
        union(str(edge[0]), str(edge[1]))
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


# ---------------------------------------------------------------------------
# Generators (parameterised by typed node vocabulary)
# ---------------------------------------------------------------------------


def _make_dijkstra_generator(nodes_pool: list[str]):
    def gen(suite: str, variant: int, seed: int) -> dict[str, Any]:
        rng = np.random.default_rng(seed)
        nodes = list(nodes_pool)
        start = nodes[int(rng.integers(0, 2))]
        goal = nodes[-1 - (variant % 2)]
        if start == goal:
            goal = nodes[-1]
        edges = []
        # Ensure a reachable backbone from start to goal.
        backbone = [start] + [n for n in nodes if n not in (start, goal)][: 2 + (variant % 2)] + [goal]
        for a, b in zip(backbone, backbone[1:]):
            w = round(float(rng.uniform(0.5, 9.0)), 2)
            edges.append({"from": a, "to": b, "weight": w})
        # Add extra directed edges, some as shortcuts or traps.
        for _ in range(4 + (variant % 3) + (2 if suite == "adversarial" else 0)):
            u, w_node = nodes[int(rng.integers(0, len(nodes)))], nodes[int(rng.integers(0, len(nodes)))]
            weight = round(float(rng.uniform(0.0 if suite == "adversarial" else 0.2, 8.0)), 2)
            edges.append({"from": u, "to": w_node, "weight": weight})
        if suite == "adversarial":
            # Equal-cost alternative and zero-weight edge exercise deterministic tie-break.
            if len(backbone) >= 3:
                edges.append({"from": backbone[0], "to": backbone[2], "weight": 0.0})
            edges.append({"from": start, "to": nodes[1], "weight": 1.0})
            edges.append({"from": nodes[1], "to": goal, "weight": 2.0})
            edges.append({"from": start, "to": nodes[2 % len(nodes)], "weight": 1.0})
            edges.append({"from": nodes[2 % len(nodes)], "to": goal, "weight": 2.0})
        graph = {"nodes": nodes, "edges": edges, "start": start, "goal": goal}
        return {
            "inputs": {"graph": graph},
            "title": f"Shortest path over {nodes_pool[0]} nodes ({suite} #{variant + 1})",
            "notes": "Non-negative directed weights; unreachable detours may be present but a start-goal path exists.",
        }

    return gen


def _make_union_find_generator(nodes_pool: list[str]):
    def gen(suite: str, variant: int, seed: int) -> dict[str, Any]:
        rng = np.random.default_rng(seed)
        nodes = list(nodes_pool)
        edges: list[list[str]] = []
        # Build 2-3 components with chains, cycles and duplicates.
        k = len(nodes)
        for i in range(1, max(2, k // 2)):
            edges.append([nodes[i - 1], nodes[i]])
        for _ in range(3 + (variant % 3) + (2 if suite == "adversarial" else 0)):
            u, w = nodes[int(rng.integers(0, k))], nodes[int(rng.integers(0, k))]
            edges.append([u, w])
        if suite == "adversarial":
            edges.append([nodes[-1], nodes[-2]])
            edges.append([nodes[-1], nodes[-1]])
            edges.append([nodes[0], nodes[1]])
        graph = {"nodes": nodes, "edges": edges}
        return {
            "inputs": {"graph": graph},
            "title": f"Connected components over {nodes_pool[0]} nodes ({suite} #{variant + 1})",
            "notes": "Undirected relation with chains, cycles, duplicate edges and isolated nodes.",
        }

    return gen


CITY_NODES = ["harbor", "midtown", "airport", "stadium", "university", "market", "station", "museum"]
STATION_NODES = ["central", "northgate", "riverside", "eastpark", "westend", "southbay", "docklands"]
TASK_NODES = ["intake", "triage", "draft", "review", "approve", "publish", "archive", "retire"]
ACCOUNT_NODES = ["acct_payroll", "acct_vendor", "acct_treasury", "acct_tax", "acct_escrow", "acct_ops", "acct_fx"]
ALIAS_NODES = ["alias_alpha", "alias_beta", "alias_gamma", "alias_delta", "alias_epsilon", "alias_zeta", "alias_eta"]


# ---------------------------------------------------------------------------
# Typed goal specs
# ---------------------------------------------------------------------------


def _dijkstra_spec(
    *,
    goal_id: str,
    node_type: str,
    title: str,
    short_title: str,
    question: str,
    summary: str,
    formal_statement: str,
    keywords: tuple[str, ...],
    prompts: tuple[str, ...],
    nodes_pool: list[str],
    accent: str,
) -> GoalSpec:
    node_t = T(node_type)
    return GoalSpec(
        id=goal_id,
        title=title,
        short_title=short_title,
        family="Graphs",
        domain=DOMAIN,
        accent=accent,
        question=question,
        summary=summary,
        formal_statement=formal_statement,
        stakes="Wrong paths or unstable tie-breaking propagate into routing, scheduling and dependency decisions.",
        expected_class="composed",
        inputs=(
            GoalPort(
                "graph",
                T("WeightedGraph", node_t),
                ("nonnegative_weights",),
            ),
        ),
        outputs=(GoalPort("path", T("ShortestPath", node_t), ("shortest_path",)),),
        keywords=keywords,
        example_prompts=prompts,
        plan=plan_of(
            [
                (
                    "dijkstra_shortest_path",
                    "surface",
                    "dijkstra_shortest_path",
                    {"graph": "input:graph"},
                    {},
                )
            ],
            {"path": "n0:path"},
        ),
        generate=_make_dijkstra_generator(nodes_pool),
        oracle=dijkstra_ref,
        tags=("graphs", "shortest-path", node_type.lower()),
        oracle_name="independent_dijkstra_oracle",
    )


def _union_spec(
    *,
    goal_id: str,
    node_type: str,
    title: str,
    short_title: str,
    question: str,
    summary: str,
    formal_statement: str,
    keywords: tuple[str, ...],
    prompts: tuple[str, ...],
    nodes_pool: list[str],
    accent: str,
) -> GoalSpec:
    node_t = T(node_type)
    return GoalSpec(
        id=goal_id,
        title=title,
        short_title=short_title,
        family="Graphs",
        domain=DOMAIN,
        accent=accent,
        question=question,
        summary=summary,
        formal_statement=formal_statement,
        stakes="Transitive closure errors split or merge entities incorrectly, changing every downstream group.",
        expected_class="composed",
        inputs=(GoalPort("graph", T("UndirectedGraph", node_t)),),
        outputs=(GoalPort("components", T("Components", node_t), ("relation_closure",)),),
        keywords=keywords,
        example_prompts=prompts,
        plan=plan_of(
            [
                (
                    "union_find_components",
                    "surface",
                    "union_find_components",
                    {"graph": "input:graph"},
                    {},
                )
            ],
            {"components": "n0:components"},
        ),
        generate=_make_union_find_generator(nodes_pool),
        oracle=union_find_ref,
        tags=("graphs", "components", node_type.lower()),
        oracle_name="independent_union_find_oracle",
    )


def _graph_specs() -> list[GoalSpec]:
    return [
        _dijkstra_spec(
            goal_id="dijkstra_city",
            node_type="City",
            title="Find the minimum-cost route between two city locations",
            short_title="Shortest route between cities",
            question="What is the least-cost route from the start city to the goal city on this weighted road network?",
            summary="Run Dijkstra on a directed graph of typed City nodes with non-negative edge weights and return the minimum-cost path and its total cost.",
            formal_statement="∃ path ∈ ShortestPath<City> : WeightedGraph<City> ⊢ path, connecting start to goal with minimum total non-negative weight.",
            keywords=("shortest path", "dijkstra", "route", "city", "road", "weighted graph", "navigation"),
            prompts=("Find the cheapest route between these cities.",),
            nodes_pool=CITY_NODES,
            accent="sky",
        ),
        _dijkstra_spec(
            goal_id="dijkstra_station",
            node_type="Station",
            title="Find the fastest rail itinerary between two stations",
            short_title="Shortest rail itinerary",
            question="Which sequence of stations minimises total travel cost from origin to destination?",
            summary="Run Dijkstra over typed Station nodes and non-negative link weights, returning the optimal station sequence and total cost.",
            formal_statement="∃ path ∈ ShortestPath<Station> : WeightedGraph<Station> ⊢ path, connecting origin to destination with minimum total link weight.",
            keywords=("shortest path", "dijkstra", "station", "rail", "transit", "itinerary", "route"),
            prompts=("Find the minimum-cost station sequence for this rail network.",),
            nodes_pool=STATION_NODES,
            accent="sky",
        ),
        _dijkstra_spec(
            goal_id="dijkstra_task",
            node_type="Task",
            title="Find the cheapest dependency path between two tasks",
            short_title="Shortest task dependency path",
            question="What is the minimum-cost dependency chain from the start task to the final task?",
            summary="Run Dijkstra over typed Task nodes in a directed weighted dependency graph, returning the minimum-cost task sequence and cost.",
            formal_statement="∃ path ∈ ShortestPath<Task> : WeightedGraph<Task> ⊢ path, connecting start task to goal task with minimum total weight.",
            keywords=("shortest path", "dijkstra", "task", "dependency", "workflow", "chain"),
            prompts=("Find the cheapest dependency chain between these tasks.",),
            nodes_pool=TASK_NODES,
            accent="sky",
        ),
        _union_spec(
            goal_id="union_find_account",
            node_type="Account",
            title="Partition ledger accounts into linked ownership components",
            short_title="Account equivalence groups",
            question="Which ledger accounts are connected through shared ownership or transfer links?",
            summary="Compute connected components of an undirected graph over typed Account nodes using union-find, preserving node order and edge list.",
            formal_statement="∃ components ∈ Components<Account> : UndirectedGraph<Account> ⊢ components, partitioning nodes into maximal connected groups.",
            keywords=("connected components", "union find", "account", "cluster", "equivalence", "ledger"),
            prompts=("Group these accounts into connected components.",),
            nodes_pool=ACCOUNT_NODES,
            accent="violet",
        ),
        _union_spec(
            goal_id="union_find_alias",
            node_type="Alias",
            title="Resolve alias clusters into connected identity components",
            short_title="Alias equivalence groups",
            question="Which alias records refer to the same connected identity cluster?",
            summary="Compute connected components of an undirected graph over typed Alias nodes via union-find, preserving node order and reporting all groups and edges.",
            formal_statement="∃ components ∈ Components<Alias> : UndirectedGraph<Alias> ⊢ components, partitioning aliases into maximal connected groups.",
            keywords=("connected components", "union find", "alias", "identity", "cluster", "entity resolution"),
            prompts=("Cluster these aliases into connected identity groups.",),
            nodes_pool=ALIAS_NODES,
            accent="violet",
        ),
    ]


SPECS: list[GoalSpec] = _graph_specs()

__all__ = ["SPECS", "dijkstra_ref", "union_find_ref"]
