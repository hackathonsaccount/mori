"""Capability discovery engine.

A best-first search over *bindings of typed operators* (surface + latent) to
available artifacts. The planner never executes a component and never looks at
input data: it reasons over types, qualities, latent roles and cost priors.
Correctness claims are deferred to the proof lab.
"""

from __future__ import annotations

import heapq
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from .core import Operator, Port, Registry, Type, unify


@dataclass(frozen=True)
class GoalPort:
    key: str
    type: Type
    qualities: tuple[str, ...] = ()


@dataclass(frozen=True)
class ArtifactRef:
    ref: str  # "input:load" or "n3:profile"
    type: Type
    qualities: frozenset[str]
    sig: tuple[Any, ...]


@dataclass(frozen=True)
class PlanNode:
    id: str
    component_id: str
    mode: str
    op_key: str
    inputs: tuple[tuple[str, str], ...]  # port -> source ref
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "component_id": self.component_id,
            "mode": self.mode,
            "op_key": self.op_key,
            "inputs": dict(self.inputs),
            "params": self.params,
        }


@dataclass(frozen=True)
class Plan:
    nodes: tuple[PlanNode, ...]
    outputs: dict[str, str]  # required output key -> source ref

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": [n.to_dict() for n in self.nodes],
            "outputs": dict(self.outputs),
        }

    def op_keys(self) -> list[str]:
        return [n.op_key for n in self.nodes]

    def signature(self) -> str:
        parts = []
        for n in self.nodes:
            ins = ",".join(f"{p}={r}" for p, r in sorted(n.inputs))
            parts.append(f"{n.op_key}({ins})")
        outs = ",".join(f"{k}={v}" for k, v in sorted(self.outputs.items()))
        return "|".join(parts) + f"=>{outs}"


@dataclass(frozen=True)
class PlannedCandidate:
    plan: Plan
    cost_units: float
    latency_estimate_ms: float
    node_count: int
    latent_ops: tuple[str, ...]
    pre_score: float
    sequence: tuple[str, ...]


@dataclass
class SearchStats:
    operators_indexed: int = 0
    operators_available: int = 0
    states_generated: int = 0
    states_expanded: int = 0
    states_pruned: int = 0
    candidates_found: int = 0
    exhausted: bool = False
    elapsed_ms: float = 0.0
    latent_operators_available: int = 0
    surface_operators_available: int = 0
    # Additive diagnostics (do not affect search order or existing fields).
    prune_reasons: dict[str, int] = field(default_factory=dict)
    unique_recipes: int = 0
    unique_sequences: int = 0
    bindings_attempted: int = 0
    operator_state_checks: int = 0
    operator_state_checks_without_bindings: int = 0


@dataclass
class SearchResult:
    candidates: list[PlannedCandidate]
    stats: SearchStats
    literal_steps_explored: int = 0
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class _SearchState:
    artifacts: tuple[ArtifactRef, ...]
    nodes: tuple[PlanNode, ...]
    cost: float


def _backward_distances(operators: Sequence[Operator], goal_bases: set[str]) -> tuple[set[str], dict[str, int]]:
    """Base-type relevance closure and optimistic distance-to-goal estimate."""
    useful: set[str] = set(goal_bases)
    changed = True
    while changed:
        changed = False
        for op in operators:
            if any(out.type.name in useful for out in op.outputs):
                for inp in op.inputs:
                    if inp.type.name not in useful:
                        useful.add(inp.type.name)
                        changed = True
    dist: dict[str, int] = {b: 0 for b in goal_bases}
    # Bellman-Ford style relaxation on base types; small graph.
    for _ in range(12):
        changed = False
        for op in operators:
            out_bases = [o.type.name for o in op.outputs]
            best_out = min((dist.get(b, 10**6) for b in out_bases), default=10**6)
            if best_out >= 10**6:
                continue
            cand = best_out + 1
            for inp in op.inputs:
                if cand < dist.get(inp.type.name, 10**6):
                    dist[inp.type.name] = cand
                    changed = True
        if not changed:
            break
    return useful, dist


def _bindings_for_operator(
    op: Operator,
    state: _SearchState,
    max_bindings: int = 28,
) -> list[tuple[dict[str, ArtifactRef], dict[str, Type]]]:
    """Find artifact bindings for every input port with shared type unification."""
    ports = list(op.inputs)
    # Rarest input types first reduces backtracking.
    order = sorted(
        range(len(ports)),
        key=lambda i: (sum(1 for a in state.artifacts if a.type.name == ports[i].type.name), i),
    )
    results: list[tuple[dict[str, ArtifactRef], dict[str, Type]]] = []

    def rec(k: int, env: dict[str, Type], chosen: dict[str, ArtifactRef]) -> None:
        if len(results) >= max_bindings:
            return
        if k == len(ports):
            results.append((dict(chosen), dict(env)))
            return
        port = ports[order[k]]
        for art in state.artifacts:
            if not set(port.requires).issubset(art.qualities):
                continue
            new_env = unify(port.type, art.type, env)
            if new_env is None:
                continue
            chosen[port.name] = art
            rec(k + 1, new_env, chosen)
            chosen.pop(port.name, None)
            if len(results) >= max_bindings:
                return

    rec(0, {}, {})
    # Prefer newest artifacts first (their producers are closer to the frontier),
    # then canonical ref order for determinism.
    results.sort(key=lambda b: tuple(b[0][p.name].ref for p in ports))
    return results


def _apply_operator(
    op: Operator,
    state: _SearchState,
    chosen: dict[str, ArtifactRef],
    env: dict[str, Type],
    node_index: int,
    needed_qualities: frozenset[str] = frozenset(),
    prune_reasons: dict[str, int] | None = None,
) -> _SearchState | None:
    def _prune(reason: str) -> None:
        if prune_reasons is not None:
            prune_reasons[reason] = prune_reasons.get(reason, 0) + 1

    out_types: list[Type] = []
    for outp in op.outputs:
        t = outp.type.substitute(env)
        if t.variables():
            _prune("unbound_type_variable")
            return None
        out_types.append(t)
    input_sigs = tuple((p.name, chosen[p.name].sig) for p in op.inputs)
    existing_sigs = {a.sig for a in state.artifacts}
    existing_caps = {(a.type, a.qualities & needed_qualities) for a in state.artifacts}
    additions: list[tuple[ArtifactRef, frozenset[str]]] = []
    for outp, t in zip(op.outputs, out_types):
        sig = ("op", op.key, input_sigs, outp.name)
        # Structural artifact deduplication: re-running the same operator on the
        # same semantic inputs can never add a new capability, it only adds cost.
        if sig in existing_sigs:
            _prune("duplicate_artifact_signature")
            return None
        useful_q = frozenset(outp.provides) & needed_qualities
        additions.append(
            (
                ArtifactRef(
                    ref=f"n{node_index}:{outp.name}",
                    type=t,
                    qualities=frozenset(outp.provides),
                    sig=sig,
                ),
                useful_q,
            )
        )
    # Capability dominance: if every output's type and goal-relevant qualities
    # are already present in the state, this operator adds no new capability
    # under the declared contracts (e.g. sorting a table when no downstream
    # precondition asks for a sorted table). Skip it to avoid junk plans.
    if all((a.type, q) in existing_caps for a, q in additions):
        _prune("capability_dominance")
        return None
    node_id = f"n{len(state.nodes)}"
    inputs = tuple((p.name, chosen[p.name].ref) for p in op.inputs)
    node = PlanNode(
        id=node_id,
        component_id=op.component_id,
        mode=op.mode,
        op_key=op.key,
        inputs=inputs,
        params=dict(op.params),
    )
    new_artifacts = list(state.artifacts) + [a for a, _ in additions]
    return _SearchState(
        artifacts=tuple(new_artifacts),
        nodes=state.nodes + (node,),
        cost=state.cost + op.cost_units,
    )


def prune_plan(plan: Plan) -> Plan:
    """Drop nodes that do not feed any required output, then renumber nodes."""
    by_id = {n.id: n for n in plan.nodes}
    needed_ids: set[str] = set()
    frontier = list(plan.outputs.values())
    while frontier:
        ref = frontier.pop()
        node_id = ref.split(":", 1)[0]
        if node_id in needed_ids or node_id not in by_id:
            continue
        needed_ids.add(node_id)
        frontier.extend(src for _, src in by_id[node_id].inputs)
    remap: dict[str, str] = {}
    new_nodes: list[PlanNode] = []
    for node in plan.nodes:
        if node.id not in needed_ids:
            continue
        new_id = f"n{len(new_nodes)}"
        remap[node.id] = new_id
        new_inputs = tuple(
            (port, remap[src.split(":", 1)[0]] + ":" + src.split(":", 1)[1] if src.split(":", 1)[0] in remap else src)
            for port, src in node.inputs
        )
        new_nodes.append(
            PlanNode(
                id=new_id,
                component_id=node.component_id,
                mode=node.mode,
                op_key=node.op_key,
                inputs=new_inputs,
                params=node.params,
            )
        )
    new_outputs = {
        key: (remap[ref.split(":", 1)[0]] + ":" + ref.split(":", 1)[1] if ref.split(":", 1)[0] in remap else ref)
        for key, ref in plan.outputs.items()
    }
    return Plan(nodes=tuple(new_nodes), outputs=new_outputs)


def _goal_bindings(state: _SearchState, outputs: Sequence[GoalPort]) -> dict[str, str] | None:
    binding: dict[str, str] = {}
    for gp in outputs:
        matches = [a for a in state.artifacts if a.type == gp.type and set(gp.qualities).issubset(a.qualities)]
        if not matches:
            return None
        # Prefer a newly produced artifact (last in tuple), deterministic.
        binding[gp.key] = matches[-1].ref
    return binding


def discover(
    registry: Registry,
    inputs: Sequence[GoalPort],
    outputs: Sequence[GoalPort],
    *,
    include_latent: bool = True,
    excluded_ops: Iterable[str] = (),
    allowed_ops: Iterable[str] | None = None,
    max_expansions: int = 2400,
    max_candidates: int = 10,
    max_depth: int = 20,
    operator_priority: Mapping[str, float] | None = None,
    skip_sequences: Iterable[Sequence[str]] | None = None,
    diagnostics_extra: Mapping[str, Any] | None = None,
) -> SearchResult:
    """Search for candidate plans that bind the goal's required outputs.

    ``excluded_ops`` removes operator keys (surface component ids or
    ``component#latent_role`` keys). Excluding a surface component id excludes
    its latent roles too when they share the component.
    """
    started = time.perf_counter()
    excluded = set(excluded_ops)
    excluded_components = {e for e in excluded if "#" not in e}
    all_ops = registry.operators(include_latent=True)
    ops: list[Operator] = []
    for op in all_ops:
        if op.key in excluded or op.component_id in excluded_components:
            continue
        if not include_latent and op.is_latent:
            continue
        if allowed_ops is not None and op.key not in set(allowed_ops):
            continue
        ops.append(op)

    stats = SearchStats(
        operators_indexed=len(all_ops),
        operators_available=len(ops),
        latent_operators_available=sum(1 for o in ops if o.is_latent),
        surface_operators_available=sum(1 for o in ops if not o.is_latent),
    )

    initial_artifacts = tuple(
        ArtifactRef(
            ref=f"input:{i.key}",
            type=i.type,
            qualities=frozenset(i.qualities),
            sig=("input", i.key),
        )
        for i in inputs
    )
    initial = _SearchState(artifacts=initial_artifacts, nodes=(), cost=0.0)
    goal_bases = {g.type.name for g in outputs}
    relevant, dist = _backward_distances(ops, goal_bases)
    # Keep only operators whose outputs can possibly reach a goal type. This is
    # a sound relevance filter over the declared type graph (if an output type
    # is not in the backward closure, no chain of declared contracts can turn
    # it into a goal artifact).
    ops = [op for op in ops if any(o.type.name in relevant for o in op.outputs)]
    stats.operators_available = len(ops)
    stats.latent_operators_available = sum(1 for o in ops if o.is_latent)
    stats.surface_operators_available = sum(1 for o in ops if not o.is_latent)

    # Operator ordering is deterministic: cheaper, fewer inputs, surface before latent, key.
    # MORI 3.0 optional ADI priorities prepend a deterministic bias while
    # leaving default ordering untouched when no priorities are supplied.
    priority_map = {str(k): float(v) for k, v in (operator_priority or {}).items()}
    has_priority = bool(priority_map)

    def op_sort_key(op: Operator) -> tuple[Any, ...]:
        base = (op.cost_units, len(op.inputs), 1 if op.is_latent else 0, op.key)
        if has_priority:
            return (-priority_map.get(op.key, 0.0), *base)
        return base

    ops_sorted = sorted(ops, key=op_sort_key)
    skip_set = {tuple(str(x) for x in seq) for seq in (skip_sequences or ()) if seq}
    relaxed = [
        (
            tuple(p.type.name for p in op.inputs),
            tuple(o.type.name for o in op.outputs),
            op.cost_units,
        )
        for op in ops_sorted
    ]
    needed_qualities: set[str] = set()
    for gp in outputs:
        needed_qualities.update(gp.qualities)
    for op in ops_sorted:
        for p in op.inputs:
            needed_qualities.update(p.requires)
    needed_q = frozenset(needed_qualities)

    def make_candidate(plan: Plan, cost: float) -> PlannedCandidate:
        lat = tuple(n.op_key for n in plan.nodes if "#" in n.op_key)
        latency_est = sum(registry.operator(n.op_key).latency_ms for n in plan.nodes)
        pre = 100.0 - 2.2 * len(plan.nodes) - 1.2 * len(lat) - 0.05 * latency_est
        return PlannedCandidate(
            plan=plan,
            cost_units=round(cost, 4),
            latency_estimate_ms=round(latency_est, 3),
            node_count=len(plan.nodes),
            latent_ops=lat,
            pre_score=round(max(0.0, pre), 2),
            sequence=tuple(n.op_key for n in plan.nodes),
        )

    def recipe_of(plan: Plan) -> tuple[str, ...]:
        return tuple(sorted(n.op_key for n in plan.nodes))

    def heuristic(state: _SearchState) -> tuple[float, int, int]:
        reach: dict[str, float] = {}
        for a in state.artifacts:
            reach[a.type.name] = 0.0
        for _ in range(10):
            changed = False
            for in_names, out_names, c in relaxed:
                total = c
                ok = True
                for nm in in_names:
                    v = reach.get(nm)
                    if v is None:
                        ok = False
                        break
                    total += v
                if not ok:
                    continue
                for nm in out_names:
                    if total < reach.get(nm, 1e12):
                        reach[nm] = total
                        changed = True
            if not changed:
                break
        h = 0.0
        for gp in outputs:
            if any(a.type == gp.type and set(gp.qualities).issubset(a.qualities) for a in state.artifacts):
                continue
            c = reach.get(gp.type.name)
            if c is None:
                return (1e6 + state.cost, -len(state.nodes), len(state.nodes))
            h += c + 0.4
        return (state.cost + 0.65 * h, -len(state.nodes), len(state.nodes))

    heap: list[tuple[Any, int, _SearchState]] = []
    counter = 0
    h0 = heuristic(initial)
    heapq.heappush(heap, (h0, counter, initial))
    counter += 1
    visited: set[tuple[Any, ...]] = set()
    seen_recipes: set[tuple[str, ...]] = set()
    candidates: list[PlannedCandidate] = []
    stats.states_generated = 1
    literal_steps = 0

    prune_reasons = stats.prune_reasons

    def note_prune(reason: str) -> None:
        prune_reasons[reason] = prune_reasons.get(reason, 0) + 1

    skipped_historical = 0

    def record(plan: Plan, cost: float) -> bool:
        nonlocal skipped_historical
        plan = prune_plan(plan)
        cost = sum(registry.operator(n.op_key).cost_units for n in plan.nodes)
        seq = tuple(n.op_key for n in plan.nodes)
        if skip_set and seq in skip_set:
            note_prune("adi_historical_rejection")
            skipped_historical += 1
            return False
        recipe = recipe_of(plan)
        if recipe in seen_recipes:
            note_prune("duplicate_recipe")
            return False
        seen_recipes.add(recipe)
        candidates.append(make_candidate(plan, cost))
        stats.candidates_found = len(candidates)
        return True

    while heap and stats.states_expanded < max_expansions and len(candidates) < max_candidates:
        _, _, state = heapq.heappop(heap)
        state_sig = tuple(sorted(a.sig for a in state.artifacts if a.sig[0] != "input"))
        if state_sig in visited:
            stats.states_pruned += 1
            note_prune("visited_state")
            continue
        visited.add(state_sig)
        stats.states_expanded += 1

        if len(state.nodes) >= max_depth:
            note_prune("depth_limit")
            continue

        goal_binding = _goal_bindings(state, outputs)
        if goal_binding is not None:
            # A goal state is not expanded further: extra nodes cannot help a
            # minimal plan and would only add complexity.
            record(Plan(nodes=state.nodes, outputs=goal_binding), state.cost)
            continue

        for op in ops_sorted:
            stats.operator_state_checks += 1
            op_bindings = _bindings_for_operator(op, state)
            if not op_bindings:
                stats.operator_state_checks_without_bindings += 1
                note_prune("no_binding")
            for chosen, env in op_bindings:
                literal_steps += 1
                stats.bindings_attempted += 1
                nxt = _apply_operator(op, state, chosen, env, len(state.nodes), needed_q, prune_reasons)
                if nxt is None:
                    continue
                goal_binding = _goal_bindings(nxt, outputs)
                if goal_binding is not None:
                    record(Plan(nodes=nxt.nodes, outputs=goal_binding), nxt.cost)
                    if len(candidates) >= max_candidates:
                        break
                    continue
                sig = tuple(sorted(a.sig for a in nxt.artifacts if a.sig[0] != "input"))
                if sig in visited:
                    stats.states_pruned += 1
                    note_prune("visited_state")
                    continue
                stats.states_generated += 1
                heapq.heappush(heap, (heuristic(nxt), counter, nxt))
                counter += 1
            if len(candidates) >= max_candidates:
                break

    stats.exhausted = not heap
    stats.elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stats.unique_recipes = len(seen_recipes)
    stats.unique_sequences = len({tuple(c.sequence) for c in candidates})
    stats.prune_reasons = dict(sorted(prune_reasons.items()))
    candidates.sort(
        key=lambda c: (c.node_count, c.cost_units, c.latency_estimate_ms, c.plan.signature())
    )
    result = SearchResult(candidates=candidates, stats=stats, literal_steps_explored=literal_steps)
    # Additive diagnostics computed after sorting; candidate ordering is untouched.
    from .observability import build_search_diagnostics

    result.diagnostics = build_search_diagnostics(
        result,
        registry,
        goal_inputs=inputs,
        goal_outputs=outputs,
    )
    if has_priority or skip_set or diagnostics_extra:
        result.diagnostics["adi"] = {
            "priorities_applied": len(priority_map),
            "priority_keys": sorted(priority_map)[:24],
            "skip_sequences_configured": len(skip_set),
            "skipped_historical_candidates": skipped_historical,
            "extra": dict(diagnostics_extra or {}),
        }
    return result
