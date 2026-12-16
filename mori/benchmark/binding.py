"""Shared baseline helpers: operator catalogue rendering and sequence→plan binding.

The LLM and workflow baselines produce an *ordered operator sequence*, not a
hand-built plan. This module turns that sequence into a real executable plan by
wiring typed artifacts (or refuses with a concrete binding error). A sequence
that cannot be wired into a type-correct DAG is an honest baseline failure.

Type inference follows the same rule as the planner: an operator input with a
type variable (e.g. ``RawCSV<R>``) unifies against the ground artifact type
(``RawCSV<LoadRow>``) and the resulting substitution is applied to that
operator's outputs (``Table<R>`` becomes ``Table<LoadRow>``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import components as _components  # noqa: F401
from ..core import REGISTRY, Registry, Type, unify
from ..goals import Goal
from ..planner import Plan, PlanNode, prune_plan


def operator_catalog_lines(registry: Registry = REGISTRY, *, include_latent: bool = True) -> list[str]:
    """One compact line per operator, used in LLM prompts."""
    lines: list[str] = []
    for op in registry.operators(include_latent=include_latent):
        ins = ", ".join(f"{p.name}:{p.type}" for p in op.inputs)
        outs = ", ".join(f"{p.name}:{p.type}" for p in op.outputs)
        tag = " [LATENT]" if op.is_latent else ""
        lines.append(f"- {op.key}{tag}: ({ins}) -> ({outs}) — {op.summary}")
    return lines


def goal_contract_lines(goal: Goal) -> list[str]:
    lines = [
        f"Goal: {goal.title} — {goal.question}",
        "Inputs: " + ", ".join(f"{p.key}:{p.type}" for p in goal.inputs),
        "Required outputs: " + ", ".join(f"{p.key}:{p.type}" for p in goal.outputs),
    ]
    return lines


def _merge_env(base: dict[str, Type], extra: dict[str, Type]) -> dict[str, Type] | None:
    merged = dict(base)
    for k, v in extra.items():
        if k in merged and merged[k] != v:
            return None
        merged[k] = v
    return merged


def bind_op_to_pool(op: Any, pool: list[dict[str, Any]]) -> tuple[list[tuple[str, str]], set[str], list[dict[str, Any]]] | None:
    """Bind one operator's input ports to the most recent compatible artifacts.

    Returns ``(input_pairs, consumed_refs, produced_artifacts)`` or ``None`` if
    any input port cannot be satisfied with type and quality constraints.
    Produced artifacts carry the output type after applying the inferred
    substitution environment.
    """
    used: set[str] = set()
    pairs: list[tuple[str, str]] = []
    env: dict[str, Type] = {}
    for port in op.inputs:
        cands: list[tuple[dict[str, Any], dict[str, Type]]] = []
        for a in pool:
            if a["ref"] in used:
                continue
            try:
                e = unify(port.type, a["type"], {})
            except Exception:  # noqa: BLE001
                e = None
            if e is None:
                continue
            merged = _merge_env(env, e)
            if merged is None:
                continue
            cands.append((a, merged))
        if not cands:
            return None
        req = set(port.requires)
        qualified = [x for x in cands if req.issubset(x[0]["provides"])] if req else cands
        if not qualified:
            return None
        a, merged = qualified[-1]
        used.add(a["ref"])
        pairs.append((port.name, a["ref"]))
        env = merged
    produced: list[dict[str, Any]] = []
    for port in op.outputs:
        try:
            t = port.type.substitute(env) if env else port.type
        except Exception:  # noqa: BLE001
            t = port.type
        produced.append({"name": port.name, "type": t, "provides": frozenset(port.provides)})
    return pairs, used, produced


def pool_from_goal(goal: Goal, registry: Registry = REGISTRY) -> list[dict[str, Any]]:
    return [
        {"ref": f"input:{gp.key}", "type": gp.type, "provides": frozenset(gp.qualities)}
        for gp in goal.inputs
    ]


def goal_outputs_bindable(goal: Goal, pool: list[dict[str, Any]]) -> bool:
    refs: set[str] = set()
    for gp in goal.outputs:
        found = False
        for a in pool:
            if a["ref"] in refs:
                continue
            try:
                if unify(gp.type, a["type"], {}) is None:
                    continue
            except Exception:  # noqa: BLE001
                continue
            refs.add(a["ref"])
            found = True
            break
        if not found:
            return False
    return True


@dataclass
class BindResult:
    ok: bool
    plan: dict[str, Any] | None = None
    error: str | None = None
    sequence: list[str] = field(default_factory=list)
    node_count: int = 0
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "plan": self.plan,
            "error": self.error,
            "sequence": self.sequence,
            "node_count": self.node_count,
            "notes": self.notes,
        }


def _op_binding_choices(op: Any, pool: list[dict[str, Any]], *, limit: int = 4000) -> list[tuple[list[tuple[str, str]], list[dict[str, Any]]]]:
    """All type/quality-valid ways to bind one operator's ports to the pool.

    Candidates are ordered most-recently-produced first, so the first successful
    complete binding prefers the latest intermediates (matching dataflow style).
    """
    results: list[tuple[list[tuple[str, str]], list[dict[str, Any]]]] = []
    ports = list(op.inputs)

    def rec(port_idx: int, used: set[str], env: dict[str, Type], pairs: list[tuple[str, str]]) -> None:
        if len(results) >= limit:
            return
        if port_idx == len(ports):
            produced: list[dict[str, Any]] = []
            for port in op.outputs:
                try:
                    t = port.type.substitute(env) if env else port.type
                except Exception:  # noqa: BLE001
                    t = port.type
                produced.append({"name": port.name, "type": t, "provides": frozenset(port.provides)})
            results.append((list(pairs), produced))
            return
        port = ports[port_idx]
        req = set(port.requires)
        for a in reversed(pool):
            if a["ref"] in used:
                continue
            if req and not req.issubset(a["provides"]):
                continue
            try:
                e = unify(port.type, a["type"], {})
            except Exception:  # noqa: BLE001
                e = None
            if e is None:
                continue
            merged = _merge_env(env, e)
            if merged is None:
                continue
            used.add(a["ref"])
            pairs.append((port.name, a["ref"]))
            rec(port_idx + 1, used, merged, pairs)
            pairs.pop()
            used.remove(a["ref"])

    rec(0, set(), {}, [])
    return results


def _output_binding(goal: Goal, pool: list[dict[str, Any]]) -> dict[str, str] | None:
    used: set[str] = set()
    chosen: dict[str, str] = {}
    for gp in goal.outputs:
        found = None
        for a in reversed(pool):
            if a["ref"] in used:
                continue
            try:
                if unify(gp.type, a["type"], {}) is not None:
                    found = a
                    break
            except Exception:  # noqa: BLE001
                continue
        if found is None:
            return None
        used.add(found["ref"])
        chosen[gp.key] = found["ref"]
    return chosen


def bind_sequence(goal: Goal, sequence: list[str] | tuple[str, ...], registry: Registry = REGISTRY) -> BindResult:
    """Deterministically wire an ordered operator sequence into a plan DAG.

    For every operator input the binder picks a compatible artifact (type
    unification + required qualities), trying the most recently produced
    artifact first and backtracking when a later step or a required goal output
    cannot be satisfied. Artifacts stay available for fan-out, so the result is
    a real DAG. If no assignment works, the binding fails with a concrete error.
    """
    seq = [str(s).strip() for s in sequence if str(s).strip()]
    if not seq:
        return BindResult(ok=False, error="empty sequence")
    if len(seq) > 40:
        return BindResult(ok=False, sequence=seq, error="sequence longer than 40 operators")
    ops: list[Any] = []
    for idx, key in enumerate(seq):
        try:
            ops.append(registry.operator(key))
        except KeyError:
            return BindResult(ok=False, sequence=seq, error=f"step {idx + 1}: unknown operator {key!r}")

    initial_pool: list[dict[str, Any]] = []
    for gp in goal.inputs:
        initial_pool.append(
            {
                "ref": f"input:{gp.key}",
                "type": gp.type,
                "provides": frozenset(gp.qualities),
                "label": f"input {gp.key}:{gp.type}",
            }
        )
    notes: list[str] = [f"step {i + 1} uses latent role {op.key}" for i, op in enumerate(ops) if op.is_latent]
    budget = {"attempts": 0}
    deepest: dict[str, Any] = {"idx": -1, "error": "no complete binding found"}

    def record_failure(idx: int, key: str, msg: str) -> None:
        if idx >= deepest["idx"]:
            deepest["idx"] = idx
            deepest["error"] = f"step {idx + 1} ({key}): {msg}"

    def choices(op: Any, pool: list[dict[str, Any]], idx: int) -> list[tuple[list[tuple[str, str]], list[dict[str, Any]]]]:
        ch = _op_binding_choices(op, pool)
        if not ch:
            record_failure(idx, op.key, _diagnose_bind_failure(op, pool))
        return ch

    def rec(idx: int, pool: list[dict[str, Any]], nodes: list[PlanNode]) -> Plan | None:
        if idx == len(ops):
            outputs = _output_binding(goal, pool)
            if outputs is None:
                have = ", ".join(sorted({str(a["type"]) for a in pool}))
                record_failure(len(ops) - 1, ops[-1].key, f"required goal outputs cannot all be produced (artifacts: {have})")
                return None
            return prune_plan(Plan(nodes=tuple(nodes), outputs=outputs))
        if budget["attempts"] > 20000:
            return None
        op = ops[idx]
        for pairs, produced in choices(op, pool, idx):
            budget["attempts"] += 1
            if budget["attempts"] > 20000:
                deepest["idx"] = max(deepest["idx"], idx)
                deepest["error"] = "binding search exceeded its attempt limit"
                return None
            node_id = f"n{idx}"
            node = PlanNode(
                id=node_id,
                component_id=op.component_id,
                mode=op.mode,
                op_key=op.key,
                inputs=tuple(pairs),
                params={},
            )
            new_pool = pool + [
                {"ref": f"{node_id}:{p['name']}", "type": p["type"], "provides": p["provides"]} for p in produced
            ]
            res = rec(idx + 1, new_pool, nodes + [node])
            if res is not None:
                return res
        return None

    plan = rec(0, initial_pool, [])
    if plan is None:
        return BindResult(ok=False, sequence=seq, error=deepest["error"], notes=notes)
    return BindResult(
        ok=True,
        plan=plan.to_dict(),
        sequence=[n.op_key for n in plan.nodes],
        node_count=len(plan.nodes),
        notes=notes,
    )


def _diagnose_bind_failure(op: Any, pool: list[dict[str, Any]]) -> str:
    used: set[str] = set()
    env: dict[str, Type] = {}
    for port in op.inputs:
        cands: list[tuple[dict[str, Any], dict[str, Type]]] = []
        for a in pool:
            if a["ref"] in used:
                continue
            try:
                e = unify(port.type, a["type"], {})
            except Exception:  # noqa: BLE001
                e = None
            if e is None:
                continue
            merged = _merge_env(env, e)
            if merged is not None:
                cands.append((a, merged))
        req = set(port.requires)
        qualified = [x for x in cands if req.issubset(x[0]["provides"])] if req else cands
        if not cands:
            have = ", ".join(sorted({str(a["type"]) for a in pool if a["ref"] not in used}))
            return f"input port '{port.name}' needs {port.type}; no unused artifact matches (available: {have or 'none'})"
        if req and not qualified:
            return f"input port '{port.name}' requires qualities {sorted(req)} not provided by matching artifacts"
        a, merged = qualified[-1]
        used.add(a["ref"])
        env = merged
    return "operator could not be bound"
