"""Autonomous latent-capability hypotheses.

Hypotheses are *generated* from component information (contract metadata and a
static call-graph/AST analysis of the registered implementation). They are not
hand-declared per discovery and they are never verified by type compatibility
alone. The lifecycle is explicit::

    PROPOSED -> TYPE_CHECKED -> TESTING -> VERIFIED | REJECTED
                   \\----------------------> NEEDS_MORE_EVIDENCE

Only empirical evidence records produced by executing plans in the isolated
worker and validating them with the goal's independent validators can move a
hypothesis to ``VERIFIED``.
"""

from __future__ import annotations

import ast
import copy
import datetime as dt
import hashlib
import inspect
import json
import textwrap
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Sequence

from .core import ComponentSpec, LatentRole, Operator, Port, Registry, T, V, unify

STATUSES = (
    "PROPOSED",
    "TYPE_CHECKED",
    "TESTING",
    "REJECTED",
    "VERIFIED",
    "NEEDS_MORE_EVIDENCE",
)

ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    "PROPOSED": frozenset({"TYPE_CHECKED", "REJECTED", "NEEDS_MORE_EVIDENCE"}),
    "TYPE_CHECKED": frozenset({"TESTING", "REJECTED", "NEEDS_MORE_EVIDENCE", "PROPOSED"}),
    "TESTING": frozenset({"VERIFIED", "REJECTED", "NEEDS_MORE_EVIDENCE", "TYPE_CHECKED"}),
    "REJECTED": frozenset(),
    "VERIFIED": frozenset(),
    "NEEDS_MORE_EVIDENCE": frozenset({"TYPE_CHECKED", "TESTING", "REJECTED", "PROPOSED"}),
}


class LifecycleError(ValueError):
    """Raised on an illegal hypothesis lifecycle transition."""


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def sha256_value(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _digest_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Contract model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HypothesisContract:
    """A proposed typed functional contract for a latent capability."""

    inputs: tuple[Port, ...]
    outputs: tuple[Port, ...]
    effects: tuple[str, ...] = ()
    assumptions: tuple[str, ...] = ()
    preconditions: tuple[str, ...] = ()
    guarantee: str = ""
    input_contract: str = ""
    output_contract: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "inputs": [_port_dict(p) for p in self.inputs],
            "outputs": [_port_dict(p) for p in self.outputs],
            "effects": list(self.effects),
            "assumptions": list(self.assumptions),
            "preconditions": list(self.preconditions),
            "guarantee": self.guarantee,
            "input_contract": self.input_contract,
            "output_contract": self.output_contract,
        }

    def fingerprint(self) -> str:
        return sha256_value(self.to_dict())


def _port_dict(p: Port) -> dict[str, Any]:
    return {
        "name": p.name,
        "type": str(p.type),
        "description": p.description,
        "role": p.role,
        "requires": list(p.requires),
        "provides": list(p.provides),
    }


@dataclass
class Hypothesis:
    """A testable latent-capability hypothesis with full provenance."""

    id: str
    kind: str
    title: str
    claim: str
    component_id: str
    component_name: str
    role_id: str
    role_name: str
    contract: HypothesisContract
    rationale: str
    provenance: dict[str, Any]
    assumptions: list[str] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)
    tests: list[dict[str, Any]] = field(default_factory=list)
    counterexamples: list[dict[str, Any]] = field(default_factory=list)
    status: str = "PROPOSED"
    evidence_strength: str = "none"
    evidence_version: int = 0
    confidence: float = 0.0
    confidence_calibrated: bool = False
    confidence_basis: str = "No empirical evidence yet; confidence is 0.0 until tests execute."
    goal_compatibility: list[dict[str, Any]] = field(default_factory=list)
    version: int = 1
    parent_id: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=_now_iso)
    updated_at: str = field(default_factory=_now_iso)
    executable_operator_key: str | None = None
    _callable: Callable[..., Any] | None = field(default=None, repr=False, compare=False)

    def to_dict(self, *, internal: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "kind": self.kind,
            "title": self.title,
            "claim": self.claim,
            "component_id": self.component_id,
            "component_name": self.component_name,
            "role_id": self.role_id,
            "role_name": self.role_name,
            "op_key": f"{self.component_id}#{self.role_id}",
            "contract": self.contract.to_dict(),
            "rationale": self.rationale,
            "provenance": copy.deepcopy(self.provenance),
            "assumptions": list(self.assumptions),
            "limitations": list(self.limitations),
            "tests": copy.deepcopy(self.tests),
            "counterexamples": copy.deepcopy(self.counterexamples),
            "status": self.status,
            "evidence_strength": self.evidence_strength,
            "evidence_version": self.evidence_version,
            "confidence": round(float(self.confidence), 4),
            "confidence_calibrated": bool(self.confidence_calibrated),
            "confidence_basis": self.confidence_basis,
            "goal_compatibility": copy.deepcopy(self.goal_compatibility),
            "version": self.version,
            "parent_id": self.parent_id,
            "history": copy.deepcopy(self.history),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "executable_operator_key": self.executable_operator_key,
        }
        if internal:
            out["_callable"] = self._callable
        return out

    # -- lifecycle ---------------------------------------------------------

    def transition(self, new_status: str, *, reason: str = "", evidence: dict[str, Any] | None = None) -> "Hypothesis":
        if new_status not in STATUSES:
            raise LifecycleError(f"Unknown hypothesis status: {new_status}")
        if new_status == self.status:
            return self
        allowed = ALLOWED_TRANSITIONS.get(self.status, frozenset())
        if new_status not in allowed:
            raise LifecycleError(f"Illegal transition {self.status} -> {new_status} for {self.id}")
        if new_status == "TYPE_CHECKED":
            if not self.contract.inputs or not self.contract.outputs:
                raise LifecycleError("Cannot type-check a hypothesis without typed input and output ports")
        if new_status == "TESTING":
            empirical_context = bool((evidence or {}).get("empirical") or (evidence or {}).get("run_id"))
            if self.status not in ("TYPE_CHECKED", "NEEDS_MORE_EVIDENCE") and not empirical_context:
                raise LifecycleError(f"Hypothesis {self.id} must be type-checked before testing")
        if new_status == "VERIFIED":
            empirical = [t for t in self.tests if t.get("empirical") is True]
            if not empirical:
                raise LifecycleError("Type compatibility or static analysis alone cannot verify a hypothesis")
            if not all(t.get("passed") for t in empirical):
                raise LifecycleError("Hypothesis cannot be VERIFIED while empirical test records show failure")
            if not any(int(t.get("total") or 0) > 0 for t in empirical):
                raise LifecycleError("Hypothesis cannot be VERIFIED without executed test cases")
        entry = {
            "from": self.status,
            "to": new_status,
            "reason": reason,
            "at": _now_iso(),
        }
        if evidence:
            entry["evidence_digest"] = sha256_value(evidence)
        self.history.append(entry)
        self.status = new_status
        self.updated_at = entry["at"]
        return self


# ---------------------------------------------------------------------------
# Static implementation analysis
# ---------------------------------------------------------------------------


def _call_name(node: ast.Call) -> str | None:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _max_loop_depth(tree: ast.AST) -> int:
    best = 0

    def walk(node: ast.AST, depth: int) -> None:
        nonlocal best
        if isinstance(node, (ast.For, ast.While)):
            depth += 1
            best = max(best, depth)
        for child in ast.iter_child_nodes(node):
            walk(child, depth)

    walk(tree, 0)
    return best


def _literal_tokens(tree: ast.AST) -> list[str]:
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            val = node.value.strip()
            if val and len(val) <= 48 and "\n" not in val:
                out.add(val)
        elif isinstance(node, ast.Name):
            out.add(node.id)
        elif isinstance(node, ast.Attribute):
            out.add(node.attr)
    return sorted(out)


@dataclass
class ImplementationFingerprint:
    component_id: str
    entry_callable: str
    functions: list[dict[str, Any]] = field(default_factory=list)
    calls: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    max_loop_depth: int = 0
    source_digest: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "component_id": self.component_id,
            "entry_callable": self.entry_callable,
            "functions": self.functions,
            "calls": self.calls,
            "names": self.names,
            "max_loop_depth": self.max_loop_depth,
            "source_digest": self.source_digest,
            "metadata": self.metadata,
        }


def _metadata_snapshot(comp: ComponentSpec) -> dict[str, Any]:
    return {
        "id": comp.id,
        "name": comp.name,
        "family": comp.family,
        "stage": comp.stage,
        "summary": comp.summary,
        "contribution": comp.contribution,
        "effects": list(comp.effects),
        "tags": list(comp.tags),
        "inputs": [
            {
                "name": p.name,
                "type": str(p.type),
                "role": p.role,
                "requires": list(p.requires),
                "provides": list(p.provides),
                "description": p.description,
            }
            for p in comp.inputs
        ],
        "outputs": [
            {
                "name": p.name,
                "type": str(p.type),
                "role": p.role,
                "requires": list(p.requires),
                "provides": list(p.provides),
                "description": p.description,
            }
            for p in comp.outputs
        ],
        "constraints": list(comp.constraints),
        "preconditions": list(comp.preconditions),
        "postconditions": list(comp.postconditions),
        "failure_modes": list(comp.failure_modes),
        "verification": list(comp.verification),
    }


def analyze_component_implementation(comp: ComponentSpec, *, max_depth: int = 3) -> ImplementationFingerprint:
    """Statically follow local MORI callables referenced by a component."""
    fp = ImplementationFingerprint(
        component_id=comp.id,
        entry_callable=getattr(comp.callable, "__qualname__", repr(comp.callable)),
        metadata=_metadata_snapshot(comp),
    )
    if comp.callable is None:
        return fp

    queue: list[tuple[Callable[..., Any], int]] = [(comp.callable, 0)]
    seen: set[str] = set()
    calls: set[str] = set()
    names: set[str] = set()
    function_records: list[dict[str, Any]] = []
    digest_material: list[dict[str, Any]] = []

    while queue:
        fn, depth = queue.pop(0)
        qual = getattr(fn, "__qualname__", repr(fn))
        module = getattr(fn, "__module__", "") or ""
        if qual in seen or depth > max_depth:
            continue
        seen.add(qual)
        try:
            src = textwrap.dedent(inspect.getsource(fn))
        except (OSError, TypeError):
            src = ""
        src_digest = _digest_text(src) if src else ""
        tree: ast.AST | None = None
        loop_depth = 0
        literals: list[str] = []
        if src:
            try:
                tree = ast.parse(src)
                loop_depth = _max_loop_depth(tree)
                literals = _literal_tokens(tree)
            except SyntaxError:
                tree = None
        local_calls: list[str] = []
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    cname = _call_name(node)
                    if cname:
                        local_calls.append(cname)
                        calls.add(cname)
                        names.add(cname)
                        target = getattr(fn, "__globals__", {}).get(cname)
                        if callable(target) and str(getattr(target, "__module__", "")).startswith("mori"):
                            queue.append((target, depth + 1))
        names.update(literals)
        fp.max_loop_depth = max(fp.max_loop_depth, loop_depth)
        rec = {
            "qualname": qual,
            "module": module,
            "depth": depth,
            "source_sha256": src_digest,
            "lines": len(src.splitlines()) if src else 0,
            "calls": sorted(set(local_calls)),
            "loop_depth": loop_depth,
        }
        function_records.append(rec)
        digest_material.append(rec)

    fp.functions = function_records
    fp.calls = sorted(calls)
    fp.names = sorted(names)
    fp.source_digest = sha256_value(digest_material)
    return fp


# ---------------------------------------------------------------------------
# Generic inferred latent-role adapters
# ---------------------------------------------------------------------------


def _extract_knapsack_items(problem: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    from .core import PreconditionError

    items = problem.get("items")
    capacity = problem.get("capacity")
    if not isinstance(items, list):
        raise PreconditionError("selection problem items must be a list")
    if not isinstance(capacity, int) or isinstance(capacity, bool) or capacity < 0:
        raise PreconditionError("selection problem capacity must be a non-negative integer")
    normalized = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise PreconditionError("selection item must be an object")
        weight = item.get("weight", item.get("weight_kg", item.get("cost")))
        value = item.get("value", item.get("value_usd", item.get("gain")))
        item_id = item.get("id", f"item_{idx}")
        if not isinstance(weight, int) or isinstance(weight, bool) or weight < 0:
            raise PreconditionError(f"item {item_id} weight must be a non-negative integer")
        if not isinstance(value, int) or isinstance(value, bool):
            raise PreconditionError(f"item {item_id} value must be an integer")
        normalized.append({"id": str(item_id), "weight": weight, "value": value})
    return normalized, capacity


def inferred_additive_budget_selection(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Generic adapter generated for implementations whose core is exact 0/1 knapsack DP."""
    from .algorithms import knapsack_exact
    from .core import PreconditionError

    problem = inputs.get("problem")
    if not isinstance(problem, dict):
        raise PreconditionError("selection problem must be an object")
    items, capacity = _extract_knapsack_items(problem)
    solved = knapsack_exact(items, capacity)
    return {
        "selection": {
            "selected_ids": solved["selected_ids"],
            "total_value": solved["total_value"],
            "total_weight": solved["total_weight"],
            "capacity": capacity,
            "objective": problem.get("objective", "maximize_value"),
        }
    }


def inferred_layered_argmin_path(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """Generic adapter generated for implementations whose core is layered min-cost DP."""
    from .algorithms import layered_viterbi
    from .core import PreconditionError

    lattice = inputs.get("lattice")
    if not isinstance(lattice, dict):
        raise PreconditionError("objective lattice must be an object")
    return {"path": layered_viterbi(lattice)}


# ---------------------------------------------------------------------------
# Archetype rules (heuristic recognizers over implementation fingerprints)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Archetype:
    id: str
    role_id: str
    role_name: str
    title: str
    claim: str
    input_types: tuple[tuple[str, Any, str, tuple[str, ...]], ...]
    output_types: tuple[tuple[str, Any, str, tuple[str, ...]], ...]
    effects: tuple[str, ...]
    guarantee: str
    rationale: str
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    evidence_rule: str
    match: Callable[[ImplementationFingerprint], list[str]]
    executable_adapter: Callable[..., Any] | None = None
    registered_only: bool = False


def _match_additive_budget(fp: ImplementationFingerprint) -> list[str]:
    signals: list[str] = []
    if "knapsack_exact" in fp.names or "knapsack" in " ".join(fp.names).lower():
        signals.append("call_graph:knapsack DP core")
    if fp.max_loop_depth >= 2:
        signals.append(f"ast:loop_depth={fp.max_loop_depth}")
    fields = {"weight", "value", "capacity"}
    found = sorted(f for f in fields if f in fp.names)
    if len(found) == len(fields):
        signals.append("fields:" + ",".join(found))
    if "items" in fp.names:
        signals.append("fields:items")
    return signals if len(signals) >= 3 and "call_graph:knapsack DP core" in signals else []


def _match_layered_path(fp: ImplementationFingerprint) -> list[str]:
    signals: list[str] = []
    if "layered_viterbi" in fp.names or "viterbi" in " ".join(fp.names).lower():
        signals.append("call_graph:layered min-sum DP core")
    if fp.max_loop_depth >= 2:
        signals.append(f"ast:loop_depth={fp.max_loop_depth}")
    fields = [f for f in ("cost", "layer", "starts", "finals") if f in fp.names]
    if len(fields) >= 3:
        signals.append("fields:" + ",".join(fields))
    return signals if "call_graph:layered min-sum DP core" in signals and len(signals) >= 3 else []


def _match_shortest_path(fp: ImplementationFingerprint) -> list[str]:
    joined = " ".join(fp.names).lower() + " " + " ".join(fp.calls).lower()
    signals = []
    if "dijkstra" in joined:
        signals.append("call_graph:dijkstra")
    if "heapq" in fp.names or "heappush" in fp.calls:
        signals.append("call_graph:priority queue")
    if "weighted" in str(fp.metadata).lower() or "shortest" in str(fp.metadata).lower():
        signals.append("metadata:graph shortest path")
    return signals if len(signals) >= 2 else []


def _match_interval_scheduling(fp: ImplementationFingerprint) -> list[str]:
    joined = " ".join(fp.names).lower()
    signals = []
    if "interval" in joined:
        signals.append("fields/names:interval")
    if fp.max_loop_depth >= 1:
        signals.append(f"ast:loop_depth={fp.max_loop_depth}")
    if "sorted" in fp.calls or "sort" in joined:
        signals.append("call_graph:ordering")
    if "weight" in joined or "value" in joined:
        signals.append("fields:weight/value")
    return signals if "fields/names:interval" in signals and len(signals) >= 3 else []


def _match_equivalence_classes(fp: ImplementationFingerprint) -> list[str]:
    joined = " ".join(fp.names).lower() + " " + " ".join(fp.calls).lower()
    signals = []
    if "union" in joined or "find" in joined:
        signals.append("call_graph:union-find")
    if "parent" in joined or "root" in joined:
        signals.append("ast:disjoint-set state")
    if "graph" in str(fp.metadata).lower():
        signals.append("contract:graph input")
    return signals if "call_graph:union-find" in signals and len(signals) >= 2 else []


def _match_kmeans(fp: ImplementationFingerprint) -> list[str]:
    joined = " ".join(fp.names).lower() + " " + " ".join(fp.calls).lower()
    signals = []
    if "centroid" in joined or "mean" in joined:
        signals.append("ast:centroid means")
    if "argmin" in joined or "min" in joined:
        signals.append("call_graph:nearest-centroid assignment")
    if fp.max_loop_depth >= 2:
        signals.append(f"ast:loop_depth={fp.max_loop_depth}")
    if "cluster" in str(fp.metadata).lower() or "kmeans" in joined:
        signals.append("metadata:vector clustering")
    return signals if len(signals) >= 3 else []


def _match_surrogate_test(fp: ImplementationFingerprint) -> list[str]:
    joined = " ".join(fp.names).lower() + " " + " ".join(fp.calls).lower()
    signals = []
    if "default_rng" in fp.calls or "roll" in fp.calls or "permutation" in fp.calls or "shuffle" in fp.calls:
        signals.append("ast:randomised permutation/surrogate loop")
    if "permutations" in fp.names and ("p_value" in fp.names or "exceed" in fp.names):
        signals.append("fields:permutations/p-value")
    if fp.max_loop_depth >= 1:
        signals.append(f"ast:loop_depth={fp.max_loop_depth}")
    return signals if "ast:randomised permutation/surrogate loop" in signals and "fields:permutations/p-value" in signals and fp.max_loop_depth >= 1 else []


ARCHETYPES: tuple[Archetype, ...] = (
    Archetype(
        id="additive_budget_dp",
        role_id="additive_budget_selection",
        role_name="additive budget selector",
        title="Additive budget selection from exact knapsack DP",
        claim=(
            "The implementation solves exact 0/1 knapsack DP over an item list with integer weight/value and integer "
            "capacity, so it can act on any SelectionProblem<S> whose weight is a budget/cost and value is additive gain."
        ),
        input_types=(
            (
                "problem",
                T("SelectionProblem", V("S")),
                "SelectionProblem<S>: items with integer weight/value and integer capacity",
                ("additive_objective", "integral_budget"),
            ),
        ),
        output_types=(
            ("selection", T("Selection", V("S")), "Optimal subset with total value and weight", ("exact_optimal_subset",)),
        ),
        effects=("exact_optimal_subset",),
        guarantee="global optimum for the additive 0/1 knapsack model (dynamic programming over capacity)",
        rationale=(
            "Static analysis of the component's MORI call graph reaches an exact 0/1 knapsack recurrence over a "
            "capacity-indexed DP table with item weight/value fields. The recurrence is value-agnostic, so renaming "
            "weight to budget cost and value to additive gain preserves exactness."
        ),
        assumptions=(
            "weights/costs and capacities are non-negative integers",
            "objective is additive over selected items and constrained by one additive capacity",
            "items are indivisible (0/1 selection)",
        ),
        limitations=(
            "exact DP is pseudo-polynomial in capacity and capped by the implementation's item limit",
            "does not cover multi-dimensional, fractional or non-additive objectives",
        ),
        evidence_rule="matched exact knapsack core, nested DP loop and weight/value/capacity fields",
        match=_match_additive_budget,
        executable_adapter=inferred_additive_budget_selection,
        registered_only=True,
    ),
    Archetype(
        id="layered_min_cost_dp",
        role_id="layered_argmin_path",
        role_name="layered min-cost path solver",
        title="Layered min-cost path from Viterbi recurrence",
        claim=(
            "The implementation's call graph reaches a layered dynamic program computing a min-cost path with additive "
            "edge costs and backpointers, so it can solve any finite-horizon ObjectiveLattice<S> once compiled into layers."
        ),
        input_types=(
            (
                "lattice",
                T("ObjectiveLattice", V("S")),
                "Layered graph: node sets per layer, additive transitions, starts and terminals",
                ("layered_acyclic", "additive_cost"),
            ),
        ),
        output_types=(
            ("path", T("OptimalPath", V("S")), "Globally minimum-cost layered node sequence with total cost", ("exact_min_cost_path",)),
        ),
        effects=("exact_min_cost_path",),
        guarantee="global optimum on the compiled finite-state layered model (backpointer proof)",
        rationale=(
            "The component's implementation calls an HMM decoder that compiles observations into a layered graph and "
            "invokes the min-sum dynamic program with additive costs. Any finite-horizon problem with per-layer state "
            "and additive transition costs has the same recurrence."
        ),
        assumptions=(
            "the compiled lattice faithfully represents feasible decisions",
            "transition costs are additive across layers",
            "state discretisation is fine enough for the task tolerance",
        ),
        limitations=(
            "requires explicit state layers and additive objective",
            "exact only for the compiled finite-state model, not the underlying continuous problem",
        ),
        evidence_rule="matched layered min-sum DP core, nested loops and lattice cost/layer fields",
        match=_match_layered_path,
        executable_adapter=inferred_layered_argmin_path,
        registered_only=True,
    ),
    Archetype(
        id="generic_shortest_path",
        role_id="generic_shortest_path",
        role_name="generic weighted shortest-path solver",
        title="Shortest path over any weighted graph",
        claim="The implementation computes minimum-weight directed paths over a weighted graph, independent of node semantics.",
        input_types=(("graph", T("WeightedGraph", V("N")), "Directed graph with non-negative additive edge weights", ("non_negative_weights",)),),
        output_types=(("path", T("ShortestPath", V("N")), "Minimum-weight path", ("min_weight_path",)),),
        effects=("min_weight_path",),
        guarantee="shortest path for non-negative edge weights",
        rationale="Implementation analysis finds Dijkstra-style priority-queue relaxation over weighted edges.",
        assumptions=("edge weights are non-negative and additive",),
        limitations=("no goal contract in the current library exposes a generic weighted graph adapter",),
        evidence_rule="matched dijkstra priority queue and graph metadata",
        match=_match_shortest_path,
        executable_adapter=None,
        registered_only=False,
    ),
    Archetype(
        id="weighted_interval_selection",
        role_id="weighted_interval_selection",
        role_name="weighted interval selector",
        title="Maximum-value non-overlapping interval selection",
        claim="The implementation selects a maximum-value subset of non-overlapping intervals via weighted interval scheduling.",
        input_types=(("intervals", T("WeightedIntervalSet", V("I")), "Intervals with start, end and additive value", ("non_overlapping_goal",)),),
        output_types=(("selection", T("IntervalSelection", V("I")), "Selected non-overlapping intervals with total value", ("exact_optimal_subset",)),),
        effects=("exact_interval_selection",),
        guarantee="global optimum for 1-D weighted interval scheduling",
        rationale="Implementation analysis finds interval ordering plus dynamic-programming/weighted selection loops.",
        assumptions=("intervals are single-resource and non-overlapping at endpoints",),
        limitations=("multi-resource or continuous scheduling is outside the inferred contract",),
        evidence_rule="matched interval names, sorted ordering and weight/value fields",
        match=_match_interval_scheduling,
        executable_adapter=None,
        registered_only=False,
    ),
    Archetype(
        id="generic_equivalence_partition",
        role_id="generic_equivalence_partition",
        role_name="equivalence closure",
        title="Connected-component equivalence partition",
        claim="Union-find over relation edges computes equivalence classes for any typed node set.",
        input_types=(("graph", T("UndirectedGraph", V("N")), "Undirected relation over typed nodes", ("equivalence_relation",)),),
        output_types=(("components", T("Components", V("N")), "Partition into connected equivalence classes", ("equivalence_classes",)),),
        effects=("equivalence_partition",),
        guarantee="transitive closure of a symmetric relation",
        rationale="Implementation analysis finds disjoint-set union/find state over graph edges.",
        assumptions=("relation is symmetric and represented by edges",),
        limitations=("already exposed as a generic surface component; a separate registered latent role would duplicate it",),
        evidence_rule="matched union-find operations and graph contract",
        match=_match_equivalence_classes,
        executable_adapter=None,
        registered_only=False,
    ),
    Archetype(
        id="generic_vector_partition",
        role_id="generic_vector_partition",
        role_name="centroid vector partition",
        title="Euclidean centroid clustering",
        claim="The implementation partitions vectors by iterated nearest-centroid assignment and centroid updates.",
        input_types=(("table", T("VectorTable"), "Numeric vectors", ()),),
        output_types=(("labeling", T("ClusterLabeling"), "Cluster labels and centroids", ("clustered",)),),
        effects=("clustered_vectors",),
        guarantee="local convergence of k-means objective (not global optimum)",
        rationale="Implementation analysis finds deterministic k-means++ seeding and nearest-centroid update loops.",
        assumptions=("Euclidean distance is meaningful for the encoded vectors",),
        limitations=("k-means only guarantees local convergence; cluster count must be chosen",),
        evidence_rule="matched centroid mean, argmin assignment and nested loops",
        match=_match_kmeans,
        executable_adapter=None,
        registered_only=False,
    ),
    Archetype(
        id="generic_surrogate_significance",
        role_id="generic_surrogate_significance",
        role_name="permutation surrogate test",
        title="Shift-surrogate significance testing",
        claim="The implementation compares an observed statistic against permutation/shift surrogates to calibrate a p-value.",
        input_types=(("series", T("PairedSeries", V("X")), "Paired numeric series", ("aligned", "finite")),),
        output_types=(("evidence", T("CouplingEvidence"), "Calibrated significance evidence", ("calibrated_p_value",)),),
        effects=("calibrated_significance",),
        guarantee="empirical surrogate p-value under the stated null",
        rationale="Implementation analysis finds a surrogate/permutation loop with a p-value/alpha decision rule.",
        assumptions=("surrogate construction preserves the relevant null structure",),
        limitations=("p-value calibration is specific to the surrogate scheme and guard parameters",),
        evidence_rule="matched permutation/surrogate loop and p-value fields",
        match=_match_surrogate_test,
        executable_adapter=None,
        registered_only=False,
    ),
)


def _contract_for(arch: Archetype) -> HypothesisContract:
    def build_port(spec: tuple[str, Any, str, tuple[str, ...]], direction: str) -> Port:
        name, typ, desc, extras = spec
        if direction == "input":
            return Port(name, typ, desc, requires=extras)
        return Port(name, typ, desc, provides=extras)

    inputs = tuple(build_port(s, "input") for s in arch.input_types)
    outputs = tuple(build_port(s, "output") for s in arch.output_types)
    return HypothesisContract(
        inputs=inputs,
        outputs=outputs,
        effects=arch.effects,
        assumptions=arch.assumptions,
        preconditions=arch.assumptions,
        guarantee=arch.guarantee,
        input_contract="; ".join(f"{p.name}: {p.type}" for p in inputs),
        output_contract="; ".join(f"{p.name}: {p.type}" for p in outputs),
    )


def _hypothesis_id(component_id: str, role_id: str, contract_fp: str) -> str:
    return "hyp_" + sha256_value({"component": component_id, "role": role_id, "contract": contract_fp})[:16]


def _existing_operator_for(registry: Registry, component_id: str, role_id: str) -> Operator | None:
    try:
        op = registry.operator(f"{component_id}#{role_id}")
    except KeyError:
        return None
    return op if op.is_latent else None


def generate_hypotheses(registry: Registry) -> list[Hypothesis]:
    """Generate latent-capability hypotheses deterministically from component information."""
    out: list[Hypothesis] = []
    for comp in registry.all():
        fp = analyze_component_implementation(comp)
        for arch in ARCHETYPES:
            signals = arch.match(fp)
            if not signals:
                continue
            contract = _contract_for(arch)
            existing = _existing_operator_for(registry, comp.id, arch.role_id)
            executable_key: str | None = None
            limitations = list(arch.limitations)
            if getattr(arch, "registered_only", False):
                if existing is None:
                    limitations.append(
                        "no registered operator with this key exists in the sandbox worker; the hypothesis is not executable until a trusted adapter is registered"
                    )
                else:
                    executable_key = existing.key
            provenance = {
                "generated_by": "mori.hypotheses/v1",
                "method": "deterministic static analysis of component metadata and implementation call graph",
                "source_component_id": comp.id,
                "source_component_name": comp.name,
                "entry_callable": fp.entry_callable,
                "implementation_digest": fp.source_digest,
                "metadata_digest": sha256_value(fp.metadata),
                "archetype": arch.id,
                "matched_signals": signals,
                "evidence_rule": arch.evidence_rule,
                "evidence": [
                    {
                        "kind": "contract_metadata",
                        "component_id": comp.id,
                        "fields": ["summary", "tags", "effects", "inputs", "outputs", "constraints"],
                        "digest": sha256_value(fp.metadata),
                    },
                    {
                        "kind": "implementation_call_graph",
                        "entry_callable": fp.entry_callable,
                        "functions_analyzed": [f["qualname"] for f in fp.functions],
                        "calls": fp.calls[:30],
                        "source_digest": fp.source_digest,
                    },
                    {
                        "kind": "archetype_match",
                        "archetype": arch.id,
                        "rule": arch.evidence_rule,
                        "matched_signals": signals,
                    },
                ],
            }
            if existing is not None:
                provenance["registered_role_agreement"] = {
                    "operator_key": existing.key,
                    "inferred_input_types": [str(p.type) for p in contract.inputs],
                    "registered_input_types": [str(p.type) for p in existing.inputs],
                    "inferred_output_types": [str(p.type) for p in contract.outputs],
                    "registered_output_types": [str(p.type) for p in existing.outputs],
                }
            hyp = Hypothesis(
                id=_hypothesis_id(comp.id, arch.role_id, contract.fingerprint()),
                kind="latent_role_generalization",
                title=f"{comp.name}: {arch.title}",
                claim=arch.claim,
                component_id=comp.id,
                component_name=comp.name,
                role_id=arch.role_id,
                role_name=arch.role_name,
                contract=contract,
                rationale=arch.rationale,
                provenance=provenance,
                assumptions=list(arch.assumptions),
                limitations=limitations,
                executable_operator_key=executable_key,
                _callable=arch.executable_adapter,
            )
            out.append(hyp)
    out.sort(key=lambda h: (h.component_id, h.role_id))
    return out


# ---------------------------------------------------------------------------
# Type checking against goal contracts (never verification)
# ---------------------------------------------------------------------------


def _surface_closure(goal_inputs: Sequence[Any], surface_ops: Sequence[Operator]) -> list[tuple[Any, frozenset[str]]]:
    artifacts: list[tuple[Any, frozenset[str]]] = [(p.type, frozenset(getattr(p, "qualities", ()))) for p in goal_inputs]
    seen = {(str(t), q) for t, q in artifacts}
    changed = True
    while changed:
        changed = False
        for op in surface_ops:
            port_options: list[list[tuple[Any, frozenset[str], dict[str, Any]]]] = []
            for port in op.inputs:
                opts = []
                for art_type, art_q in artifacts:
                    if not set(port.requires).issubset(art_q):
                        continue
                    env = unify(port.type, art_type, {})
                    if env is None:
                        continue
                    opts.append((art_type, art_q, env))
                if not opts:
                    port_options = []
                    break
                port_options.append(opts)
            if not port_options:
                continue
            # Combine the first compatible assignment per shared variables (small graph).
            combined_envs: list[dict[str, Any]] = []
            for opts in port_options:
                next_envs: list[dict[str, Any]] = []
                for _, _, env in opts:
                    if not combined_envs:
                        next_envs.append(dict(env))
                    else:
                        for base in combined_envs:
                            merged = dict(base)
                            ok = True
                            for k, val in env.items():
                                if k in merged and merged[k] != val:
                                    ok = False
                                    break
                                merged[k] = val
                            if ok:
                                next_envs.append(merged)
                combined_envs = next_envs[:8]
                if not combined_envs:
                    break
            for env in combined_envs:
                for outp in op.outputs:
                    t = outp.type.substitute(env)
                    if t.variables():
                        continue
                    key = (str(t), frozenset(outp.provides))
                    if key not in seen:
                        seen.add(key)
                        artifacts.append((t, frozenset(outp.provides)))
                        changed = True
    return artifacts


def _contract_bind_env(contract: HypothesisContract, artifacts: Sequence[tuple[Any, frozenset[str]]]) -> dict[str, Any] | None:
    env: dict[str, Any] = {}
    used: set[int] = set()
    for port in contract.inputs:
        matched = False
        for idx, (art_type, art_q) in enumerate(artifacts):
            if idx in used and len(artifacts) > 1:
                continue
            if not set(port.requires).issubset(art_q):
                continue
            new_env = unify(port.type, art_type, env)
            if new_env is None:
                continue
            env = new_env
            used.add(idx)
            matched = True
            break
        if not matched:
            return None
    return env


def type_check_hypothesis(hyp: Hypothesis, registry: Registry, goals: dict[str, Any]) -> Hypothesis:
    """Validate the typed contract and check structural compatibility with goals.

    This only moves a hypothesis to ``TYPE_CHECKED``. It never produces
    ``VERIFIED``.
    """
    if hyp.status == "PROPOSED":
        hyp.transition("TYPE_CHECKED", reason="Typed contract well-formed; static contract check passed")
    surface_ops = [op for op in registry.operators(include_latent=False)]
    compat: list[dict[str, Any]] = []
    for gid, goal in goals.items():
        artifacts = _surface_closure(goal.inputs, surface_ops)
        env = _contract_bind_env(hyp.contract, artifacts)
        if env is None:
            compat.append(
                {
                    "goal_id": gid,
                    "compatible": False,
                    "reason": "No type/quality-compatible path from goal inputs reaches every hypothesis input.",
                    "checked_by": "static_type_reachability",
                }
            )
            continue
        # Add hypothesis outputs to a local artifact set and see if goal outputs are reachable.
        local_artifacts = list(artifacts)
        for outp in hyp.contract.outputs:
            t = outp.type.substitute(env)
            if t.variables():
                compat.append(
                    {
                        "goal_id": gid,
                        "compatible": False,
                        "reason": "Output type variables remain unbound after input unification.",
                        "checked_by": "static_type_reachability",
                    }
                )
                local_artifacts = []
                break
            local_artifacts.append((t, frozenset(outp.provides)))
        if not local_artifacts:
            continue
        # Forward close with surface operators until no new types.
        seen = {(str(t), q) for t, q in local_artifacts}
        changed = True
        while changed:
            changed = False
            for op in surface_ops:
                port_options = []
                for port in op.inputs:
                    opts = []
                    for art_type, art_q in local_artifacts:
                        if not set(port.requires).issubset(art_q):
                            continue
                        e = unify(port.type, art_type, {})
                        if e is not None:
                            opts.append(e)
                    if not opts:
                        port_options = []
                        break
                    port_options.append(opts)
                if not port_options:
                    continue
                envs: list[dict[str, Any]] = []
                for opts in port_options:
                    nxt: list[dict[str, Any]] = []
                    for e in opts:
                        if not envs:
                            nxt.append(dict(e))
                        else:
                            for base in envs:
                                m = dict(base)
                                ok = True
                                for k, val in e.items():
                                    if k in m and m[k] != val:
                                        ok = False
                                        break
                                    m[k] = val
                                if ok:
                                    nxt.append(m)
                    envs = nxt[:8]
                    if not envs:
                        break
                for e in envs:
                    for outp in op.outputs:
                        t = outp.type.substitute(e)
                        if t.variables():
                            continue
                        key = (str(t), frozenset(outp.provides))
                        if key not in seen:
                            seen.add(key)
                            local_artifacts.append((t, frozenset(outp.provides)))
                            changed = True
        goal_ok = True
        missing: list[str] = []
        for gp in goal.outputs:
            if not any(a_type == gp.type and set(gp.qualities).issubset(a_q) for a_type, a_q in local_artifacts):
                goal_ok = False
                missing.append(str(gp.type))
        compat.append(
            {
                "goal_id": gid,
                "compatible": bool(goal_ok),
                "reason": "Type/quality path exists for a candidate plan." if goal_ok else f"Goal output(s) not reachable: {', '.join(missing)}",
                "checked_by": "static_type_reachability",
                "requires_empirical_test": True,
            }
        )
    hyp.goal_compatibility = compat
    return hyp


def generate_type_checked_hypotheses(registry: Registry, goals: dict[str, Any]) -> list[Hypothesis]:
    hyps = generate_hypotheses(registry)
    return [type_check_hypothesis(h, registry, goals) for h in hyps]


# ---------------------------------------------------------------------------
# Hypothesis operators / empirical verification
# ---------------------------------------------------------------------------


def _latent_role_from_hypothesis(hyp: Hypothesis) -> LatentRole | None:
    if hyp._callable is None:
        return None
    return LatentRole(
        id=hyp.role_id,
        name=hyp.role_name,
        summary=hyp.claim,
        inputs=hyp.contract.inputs,
        outputs=hyp.contract.outputs,
        effects=hyp.contract.effects,
        rationale=hyp.rationale,
        guarantee=hyp.contract.guarantee,
        input_contract=hyp.contract.input_contract,
        output_contract=hyp.contract.output_contract,
        assumptions=tuple(hyp.assumptions),
        contribution=hyp.claim,
        callable=hyp._callable,
    )


def registry_with_inferred_role(registry: Registry, hyp: Hypothesis) -> Registry:
    """Copy the registry, replacing/adding the inferred latent role for one component."""
    role = _latent_role_from_hypothesis(hyp)
    if role is None:
        raise ValueError("Hypothesis has no inferred adapter callable")
    new_registry = Registry()
    for comp in registry.all():
        if comp.id != hyp.component_id:
            new_registry.register(comp)
            continue
        roles = tuple(r for r in comp.latent_roles if r.id != hyp.role_id) + (role,)
        new_registry.register(replace(comp, latent_roles=roles))
    return new_registry


def _suite_summary(ev: Any) -> dict[str, Any]:
    agg = ev.agg
    return {
        "passed": int(agg.get("passed_count", 0)),
        "total": int(agg.get("total", 0)),
        "pass_rate": float(agg.get("pass_rate", 0.0)),
        "suites": copy.deepcopy(agg.get("suites", {})),
    }


def empirical_test_hypothesis(
    hyp: Hypothesis,
    goal: Any,
    registry: Registry,
    *,
    lab: Any | None = None,
    max_candidates: int = 10,
) -> Hypothesis:
    """Attempt real execution/validation of a hypothesis for a goal.

    The plan is discovered with an inferred-role overlay registry, but
    execution/validation always goes through the isolated sandbox and the
    goal's independent validators via ``ProofLab``. Hypotheses without a
    registered executable operator never leave ``TYPE_CHECKED`` /
    ``NEEDS_MORE_EVIDENCE``.
    """
    from .adversary import ProofLab, plan_digest
    from .planner import discover

    if hyp.executable_operator_key is None:
        if hyp.status in ("PROPOSED", "TYPE_CHECKED"):
            hyp.transition(
                "NEEDS_MORE_EVIDENCE",
                reason="No registered executable adapter exists for this hypothesis; cannot run isolated empirical test.",
            )
        hyp.evidence_strength = "static_analysis+type_check"
        hyp.limitations = list(dict.fromkeys(hyp.limitations + ["Empirical verification not performed: no registered executable operator."]))
        return hyp

    key = f"{hyp.component_id}#{hyp.role_id}"
    try:
        overlay = registry_with_inferred_role(registry, hyp)
        search = discover(overlay, goal.inputs, goal.outputs, include_latent=True, max_candidates=max_candidates)
        target = [c for c in search.candidates if key in c.plan.op_keys()]
    except Exception as exc:  # noqa: BLE001
        if hyp.status == "TYPE_CHECKED":
            hyp.transition("NEEDS_MORE_EVIDENCE", reason=f"Empirical test could not construct a plan: {type(exc).__name__}: {exc}")
        hyp.limitations = list(dict.fromkeys(hyp.limitations + [f"Empirical test setup failed: {type(exc).__name__}: {exc}"]))
        return hyp

    if not target:
        if hyp.status == "TYPE_CHECKED":
            hyp.transition("NEEDS_MORE_EVIDENCE", reason="Type-compatible in static check, but planner found no executable candidate using this hypothesis.")
        hyp.limitations = list(dict.fromkeys(hyp.limitations + ["No executable candidate plan bound this inferred contract for the goal."]))
        return hyp

    if hyp.status == "NEEDS_MORE_EVIDENCE":
        hyp.transition("TYPE_CHECKED", reason="Re-checking contract before empirical test")
    if hyp.status == "TYPE_CHECKED":
        hyp.transition("TESTING", reason=f"Executing {len(target)} candidate plan(s) in isolated worker for goal {goal.id}", evidence={"empirical": True, "goal_id": goal.id})

    proof_lab = lab or ProofLab(goal, registry)
    evals = proof_lab.evaluate_many(target)
    verified = [e for e in evals if e.verified]
    hyp.tests.append(
        {
            "name": f"goal:{goal.id}",
            "kind": "empirical_goal_execution",
            "empirical": True,
            "goal_id": goal.id,
            "operator_key": key,
            "candidates_tested": len(evals),
            "candidate_digests": [e.digest for e in evals],
            "passed": bool(verified),
            "total": max((int(e.agg.get("total", 0)) for e in evals), default=0),
            "passed_count": max((int(e.agg.get("passed_count", 0)) for e in evals), default=0),
            "suites": copy.deepcopy(verified[0].agg.get("suites", {})) if verified else {},
            "worker_sandbox_ok": all(bool(e.worker_meta.get("sandbox_ok")) for e in evals),
            "executed_at": _now_iso(),
        }
    )
    hyp.evidence_version += 1
    if verified:
        ev = verified[0]
        summary = _suite_summary(ev)
        hyp.tests[-1].update(
            {
                "passed": True,
                "passed_count": summary["passed"],
                "total": summary["total"],
                "pass_rate": summary["pass_rate"],
                "suites": summary["suites"],
                "plan_digest": ev.digest,
                "plan_sequence": list(ev.sequence),
            }
        )
        hyp.evidence_strength = "empirical_all_suites" if summary["total"] else "empirical"
        hyp.confidence = summary["pass_rate"]
        hyp.confidence_calibrated = False
        hyp.confidence_basis = (
            f"Deterministic case pass rate ({summary['passed']}/{summary['total']}) on goal {goal.id}; "
            "uncalibrated as a probability of generalisation beyond these cases."
        )
        hyp.transition(
            "VERIFIED",
            reason=f"All {summary['total']} cases passed in isolated worker for goal {goal.id} via {ev.digest[:12]}",
            evidence={"empirical": True, "goal_id": goal.id, "digest": ev.digest, "passed": summary["passed"], "total": summary["total"]},
        )
        hyp.limitations = list(
            dict.fromkeys(
                hyp.limitations
                + [
                    f"Verification scope is goal {goal.id} and the declared deterministic suites, not universal correctness.",
                ]
            )
        )
    else:
        first = next((e.first_failure for e in evals if e.first_failure), None)
        hyp.counterexamples.append(
            {
                "goal_id": goal.id,
                "plan_digest": evals[0].digest,
                "first_failure": copy.deepcopy(first),
                "failed_candidates": [
                    {
                        "digest": e.digest,
                        "passed": int(e.agg.get("passed_count", 0)),
                        "total": int(e.agg.get("total", 0)),
                        "first_failure": copy.deepcopy(e.first_failure),
                    }
                    for e in evals
                    if not e.verified
                ],
                "recorded_at": _now_iso(),
            }
        )
        hyp.evidence_strength = "empirical_failed"
        hyp.confidence = 0.0
        hyp.confidence_basis = "Empirical tests failed; confidence is 0.0 for the current contract."
        hyp.transition(
            "REJECTED",
            reason=f"All {len(evals)} candidate plan(s) using this hypothesis failed independent validation for goal {goal.id}",
            evidence={"empirical": True, "goal_id": goal.id, "first_failure": first},
        )
    return hyp


# ---------------------------------------------------------------------------
# Pipeline integration
# ---------------------------------------------------------------------------


def hypotheses_for_run(
    run: dict[str, Any],
    goal: Any,
    registry: Registry,
    goals: dict[str, Any] | None = None,
    *,
    execute_tests: bool = False,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Attach generated hypotheses and real run evidence to a pipeline result.

    The catalog is always generated from component information. Hypotheses
    whose operator appears in the run's candidates receive empirical test
    records from the actual executed/validated results. Type compatibility
    alone never changes a status to ``VERIFIED``.
    """
    goal_map = goals if goals is not None else {goal.id: goal}
    hyps = generate_type_checked_hypotheses(registry, goal_map)
    candidates = run.get("candidates") or []
    verified_candidate = run.get("verified_candidate")
    cert = run.get("certificate") or {}
    tested_keys: set[str] = set()

    for hyp in hyps:
        op_key = f"{hyp.component_id}#{hyp.role_id}"
        matched = [c for c in candidates if op_key in (c.get("sequence") or []) or op_key in (c.get("latent_ops") or [])]
        if not matched:
            if execute_tests and hyp.executable_operator_key is not None:
                compat = next((g for g in hyp.goal_compatibility if g["goal_id"] == goal.id and g["compatible"]), None)
                if compat is not None and hyp.status == "TYPE_CHECKED":
                    empirical_test_hypothesis(hyp, goal, registry)
            continue
        tested_keys.add(op_key)
        passing = [c for c in matched if c.get("verified") and c.get("digest") == verified_candidate]
        empirical = {
            "name": f"run:{run.get('id')}",
            "kind": "empirical_run_evidence",
            "empirical": True,
            "run_id": run.get("id"),
            "goal_id": goal.id,
            "operator_key": op_key,
            "recorded_at": _now_iso(),
        }
        if hyp.status == "TYPE_CHECKED":
            hyp.transition("TESTING", reason=f"Run {run.get('id')} executed plan(s) using {op_key}", evidence={"empirical": True, "run_id": run.get("id")})
        if passing:
            best = passing[0]
            hyp.tests.append(
                {
                    **empirical,
                    "passed": True,
                    "passed_count": int(best.get("passed", 0)),
                    "total": int(best.get("total", 0)),
                    "pass_rate": float(best.get("pass_rate", 0.0)),
                    "suites": copy.deepcopy(best.get("suites", {})),
                    "plan_digest": best.get("digest"),
                    "plan_sequence": list(best.get("sequence") or []),
                    "certificate_classification": cert.get("classification"),
                    "certificate_all_passed": bool(cert.get("all_passed")),
                    "sandbox_ok": bool((best.get("sandbox") or {}).get("sandbox_ok")),
                }
            )
            hyp.evidence_version += 1
            hyp.evidence_strength = "empirical_all_suites" if int(best.get("total", 0)) else "empirical"
            hyp.confidence = float(best.get("pass_rate", 0.0))
            hyp.confidence_calibrated = False
            hyp.confidence_basis = (
                f"Deterministic case pass rate ({best.get('passed')}/{best.get('total')}) observed in run {run.get('id')}; "
                "uncalibrated beyond these cases."
            )
            if hyp.status == "TESTING":
                try:
                    hyp.transition(
                        "VERIFIED",
                        reason=f"Empirical evidence from run {run.get('id')}: all {best.get('total')} cases passed",
                        evidence={"empirical": True, "run_id": run.get("id"), "digest": best.get("digest")},
                    )
                except LifecycleError:
                    pass
            hyp.limitations = list(dict.fromkeys(hyp.limitations + [f"Verification scope is goal {goal.id} and the declared suites in run {run.get('id')}."]))
        else:
            first_failure = None
            for c in matched:
                if c.get("first_failure"):
                    first_failure = c["first_failure"]
                    break
            hyp.tests.append(
                {
                    **empirical,
                    "passed": False,
                    "passed_count": max((int(c.get("passed", 0)) for c in matched), default=0),
                    "total": max((int(c.get("total", 0)) for c in matched), default=0),
                    "suites": copy.deepcopy(matched[0].get("suites", {})) if matched else {},
                    "plan_digest": matched[0].get("digest"),
                    "plan_sequence": list(matched[0].get("sequence") or []),
                    "sandbox_ok": bool((matched[0].get("sandbox") or {}).get("sandbox_ok")),
                }
            )
            hyp.evidence_version += 1
            if first_failure:
                hyp.counterexamples.append({"run_id": run.get("id"), "goal_id": goal.id, "first_failure": copy.deepcopy(first_failure), "recorded_at": _now_iso()})
            if hyp.status == "TESTING":
                hyp.transition(
                    "REJECTED",
                    reason=f"Run {run.get('id')} tested {len(matched)} candidate(s) using {op_key}; none survived all suites",
                    evidence={"empirical": True, "run_id": run.get("id"), "first_failure": first_failure},
                )
            hyp.confidence = 0.0
            hyp.confidence_basis = "Empirical tests failed; confidence is 0.0."

    # Move executable, untouched hypotheses that are compatible with this goal to NEEDS_MORE_EVIDENCE
    # (never VERIFIED) so the distinction between typed and verified is explicit.
    for hyp in hyps:
        if hyp.status == "TYPE_CHECKED":
            compat = any(g["goal_id"] == goal.id and g["compatible"] for g in hyp.goal_compatibility)
            if compat:
                if hyp.executable_operator_key is None:
                    hyp.transition(
                        "NEEDS_MORE_EVIDENCE",
                        reason="Structurally compatible, but no executable test was run and no registered adapter exists.",
                    )
                # executable, untested stays TYPE_CHECKED with an explicit limitation
                hyp.limitations = list(dict.fromkeys(hyp.limitations + ["Type-compatible with this goal; empirical verification not performed."]))

    payload = [h.to_dict() for h in hyps]
    counts: dict[str, int] = {}
    for h in hyps:
        counts[h.status] = counts.get(h.status, 0) + 1
    summary = {
        "generated": len(hyps),
        "method": "deterministic_static_component_analysis",
        "tested_operator_keys": sorted(tested_keys),
        "status_counts": counts,
        "verified_hypotheses": [h.id for h in hyps if h.status == "VERIFIED"],
        "note": "Type compatibility alone never produces VERIFIED; only executed and independently validated plans do.",
    }
    return payload, summary


def hypothesis_catalog(registry: Registry, goals: dict[str, Any]) -> dict[str, Any]:
    hyps = generate_type_checked_hypotheses(registry, goals)
    return {
        "hypotheses": [h.to_dict() for h in hyps],
        "count": len(hyps),
        "status_counts": {
            s: sum(1 for h in hyps if h.status == s) for s in STATUSES if any(h.status == s for h in hyps)
        },
        "statuses": list(STATUSES),
        "method": "Hypotheses are generated from component metadata and implementation call-graph analysis; they are not manual per-discovery declarations.",
    }


__all__ = [
    "ALLOWED_TRANSITIONS",
    "ARCHETYPES",
    "Hypothesis",
    "HypothesisContract",
    "ImplementationFingerprint",
    "LifecycleError",
    "STATUSES",
    "analyze_component_implementation",
    "empirical_test_hypothesis",
    "generate_hypotheses",
    "generate_type_checked_hypotheses",
    "hypothesis_catalog",
    "hypotheses_for_run",
    "registry_with_inferred_role",
    "type_check_hypothesis",
]
