"""Core contract language for MORI.

Everything in the discovery engine is built on three small ideas:

* ``Type`` — a first-order type term with optional arguments (``Table<LoadRow>``).
  Type *patterns* may contain variables (``Table<T>``) that are unified against
  ground artifact types during planning.
* ``Port`` — a typed input or output with *qualities*: machine-checkable facts
  such as ``uniform_grid`` or ``layered_acyclic``. Qualities let the planner
  distinguish data compatibility from semantic/operational compatibility.
* ``ComponentSpec`` + ``LatentRole`` — the surface contract advertised by a
  component and any additional competences the same implementation can perform
  under a different abstraction.

Nothing here executes user input; function references are registered in-process
by trusted library modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterable, Mapping


class MoriError(Exception):
    """Base error for MORI."""


class PlanningError(MoriError):
    pass


class PreconditionError(MoriError):
    """A runtime precondition declared in a component contract was violated."""


class ComponentExecutionError(MoriError):
    """A registered component failed while executing a plan node."""


# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Type:
    name: str
    args: tuple["Type", ...] = ()
    is_var: bool = False

    def __str__(self) -> str:
        if self.args:
            return f"{self.name}<{', '.join(str(a) for a in self.args)}>"
        return self.name

    def variables(self) -> set[str]:
        if self.is_var:
            return {self.name}
        out: set[str] = set()
        for a in self.args:
            out |= a.variables()
        return out

    def substitute(self, env: Mapping[str, "Type"]) -> "Type":
        if self.is_var:
            return env.get(self.name, self)
        if not self.args:
            return self
        return Type(self.name, tuple(a.substitute(env) for a in self.args))

    def rename_vars(self, suffix: str) -> "Type":
        if self.is_var:
            return Type(self.name, (), True).with_suffix(suffix)
        if not self.args:
            return self
        return Type(self.name, tuple(a.rename_vars(suffix) for a in self.args))

    def with_suffix(self, suffix: str) -> "Type":
        # Only ever called on variables.
        return Type(f"{self.name}@{suffix}", (), True)


def T(name: str, *args: Type) -> Type:
    """Ground (or pattern) type constructor."""
    return Type(name, tuple(args))


def V(name: str) -> Type:
    """Type variable."""
    return Type(name, (), True)


def unify(pattern: Type, ground: Type, env: dict[str, Type]) -> dict[str, Type] | None:
    """Unify ``pattern`` (may contain variables) against ``ground``.

    Returns a new/updated environment, or ``None``. Variables are only bound to
    ground terms. Existing bindings must match exactly.
    """
    if pattern.is_var:
        prev = env.get(pattern.name)
        if prev is None:
            new = dict(env)
            new[pattern.name] = ground
            return new
        return env if prev == ground else None
    if ground.is_var:
        return None
    if pattern.name != ground.name or len(pattern.args) != len(ground.args):
        return None
    cur = dict(env)
    for pa, ga in zip(pattern.args, ground.args):
        nxt = unify(pa, ga, cur)
        if nxt is None:
            return None
        cur = nxt
    return cur


def pattern_matches(pattern: Type, ground: Type) -> dict[str, Type] | None:
    return unify(pattern.rename_vars("m"), ground, {})


# ---------------------------------------------------------------------------
# Ports and component contracts
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Port:
    name: str
    type: Type
    description: str = ""
    role: str = ""
    requires: tuple[str, ...] = ()
    provides: tuple[str, ...] = ()


@dataclass(frozen=True)
class LatentRole:
    """An additional competence of an existing implementation.

    The surface contract describes what a component is *sold as*. A latent role
    describes what the same code can do when another problem is mapped onto its
    abstract functional form (e.g. Viterbi is a layered-graph path optimiser).
    """

    id: str
    name: str
    summary: str
    inputs: tuple[Port, ...]
    outputs: tuple[Port, ...]
    effects: tuple[str, ...]
    rationale: str
    guarantee: str
    input_contract: str
    output_contract: str
    assumptions: tuple[str, ...] = ()
    contribution: str = ""
    callable: Callable[..., Any] | None = None


@dataclass
class ComponentSpec:
    id: str
    name: str
    family: str
    stage: str  # ingest | shape | infer | verify | report
    summary: str
    inputs: tuple[Port, ...]
    outputs: tuple[Port, ...]
    effects: tuple[str, ...]
    contribution: str
    preconditions: tuple[str, ...] = ()
    postconditions: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    side_effects: tuple[str, ...] = ("none — pure computation on supplied values",)
    cost_units: float = 1.0
    latency_ms: float = 1.0
    reliability: float = 0.99
    permissions: tuple[str, ...] = ("read supplied inputs only",)
    failure_modes: tuple[str, ...] = ()
    verification: tuple[str, ...] = ()
    determinism: str = "deterministic"
    pure: bool = True
    params: dict[str, Any] = field(default_factory=dict)
    latent_roles: tuple[LatentRole, ...] = ()
    callable: Callable[..., Any] | None = None
    tags: tuple[str, ...] = ()

    def surface_ports(self) -> tuple[tuple[Port, ...], tuple[Port, ...]]:
        return self.inputs, self.outputs


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Operator:
    """A bindable operator: either a surface contract or a latent role."""

    key: str
    component_id: str
    component_name: str
    mode: str  # "surface" or latent role id
    is_latent: bool
    title: str
    summary: str
    inputs: tuple[Port, ...]
    outputs: tuple[Port, ...]
    effects: tuple[str, ...]
    contribution: str
    assumptions: tuple[str, ...]
    params: dict[str, Any]
    cost_units: float
    latency_ms: float
    stage: str
    family: str
    guarantee: str = "declared contract"
    rationale: str = ""
    callable: Callable[..., Any] | None = None


class Registry:
    def __init__(self) -> None:
        self._components: dict[str, ComponentSpec] = {}
        self._order: list[str] = []

    def register(self, spec: ComponentSpec) -> ComponentSpec:
        if spec.id in self._components:
            raise ValueError(f"Duplicate component id: {spec.id}")
        if spec.callable is None:
            raise ValueError(f"Component {spec.id} has no callable")
        for role in spec.latent_roles:
            if role.callable is None:
                object.__setattr__(role, "callable", role.callable)
        self._components[spec.id] = spec
        self._order.append(spec.id)
        return spec

    def get(self, component_id: str) -> ComponentSpec:
        try:
            return self._components[component_id]
        except KeyError as exc:
            raise KeyError(f"Unknown component: {component_id}") from exc

    def all(self) -> list[ComponentSpec]:
        return [self._components[cid] for cid in self._order]

    def operators(self, include_latent: bool = True) -> list[Operator]:
        ops: list[Operator] = []
        for comp in self.all():
            ops.append(surface_operator(comp))
            if include_latent:
                for role in comp.latent_roles:
                    ops.append(latent_operator(comp, role))
        return ops

    def operator(self, key: str) -> Operator:
        for op in self.operators(include_latent=True):
            if op.key == key:
                return op
        raise KeyError(f"Unknown operator: {key}")

    def __len__(self) -> int:
        return len(self._order)


def surface_operator(comp: ComponentSpec) -> Operator:
    return Operator(
        key=comp.id,
        component_id=comp.id,
        component_name=comp.name,
        mode="surface",
        is_latent=False,
        title=comp.name,
        summary=comp.summary,
        inputs=comp.inputs,
        outputs=comp.outputs,
        effects=comp.effects,
        contribution=comp.contribution,
        assumptions=comp.constraints,
        params=dict(comp.params),
        cost_units=comp.cost_units,
        latency_ms=comp.latency_ms,
        stage=comp.stage,
        family=comp.family,
        callable=comp.callable,
    )


def latent_operator(comp: ComponentSpec, role: LatentRole) -> Operator:
    return Operator(
        key=f"{comp.id}#{role.id}",
        component_id=comp.id,
        component_name=comp.name,
        mode=role.id,
        is_latent=True,
        title=f"{comp.name} · as {role.name}",
        summary=role.summary,
        inputs=role.inputs,
        outputs=role.outputs,
        effects=role.effects,
        contribution=role.contribution or role.summary,
        assumptions=role.assumptions,
        params={},
        cost_units=comp.cost_units,
        latency_ms=comp.latency_ms,
        stage=comp.stage,
        family=comp.family,
        guarantee=role.guarantee,
        rationale=role.rationale,
        callable=role.callable,
    )


# The registry is populated by importing ``mori.components``.
REGISTRY = Registry()
