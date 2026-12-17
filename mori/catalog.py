"""Component catalogue, contract serialisation and type-compatibility graph."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from . import components as _components  # noqa: F401
from .core import REGISTRY, Registry, unify
from .pipeline import component_public, operator_public

FAMILY_ORDER = ("Energy", "Features", "Sensors", "Audit", "Stats", "Optimize", "Signal", "Data", "Text", "Graph")
STAGE_ORDER = ("ingest", "shape", "infer", "verify", "report")
STAGE_LABELS = {
    "ingest": "Ingest",
    "shape": "Shape",
    "infer": "Infer",
    "verify": "Verify",
    "report": "Report",
}


def _matches(to_type: Any, from_type: Any) -> bool:
    try:
        return unify(to_type, from_type, {}) is not None
    except Exception:  # noqa: BLE001
        return str(to_type) == str(from_type)


def compute_edges(registry: Registry = REGISTRY) -> list[dict[str, Any]]:
    """Type-compatible links between components, including latent-role ports."""
    comps = registry.all()
    edges: list[dict[str, Any]] = []
    for src in comps:
        src_ports: list[dict[str, Any]] = []
        for p in src.outputs:
            src_ports.append({"lane": "surface", "role_id": None, "port": p, "side": "output"})
        for role in src.latent_roles:
            for p in role.outputs:
                src_ports.append({"lane": "latent", "role_id": role.id, "port": p, "side": "output"})
        for dst in comps:
            if src.id == dst.id:
                continue
            dst_ports: list[dict[str, Any]] = []
            for p in dst.inputs:
                dst_ports.append({"lane": "surface", "role_id": None, "port": p, "side": "input"})
            for role in dst.latent_roles:
                for p in role.inputs:
                    dst_ports.append({"lane": "latent", "role_id": role.id, "port": p, "side": "input"})
            for sp in src_ports:
                for dp in dst_ports:
                    if not _matches(dp["port"].type, sp["port"].type):
                        continue
                    latent = sp["lane"] == "latent" or dp["lane"] == "latent"
                    requires = tuple(dp["port"].requires)
                    provides = tuple(sp["port"].provides)
                    if requires:
                        quality = "satisfied" if set(requires).issubset(set(provides)) else "unspecified"
                    else:
                        quality = "unspecified"
                    stage_order = {s: i for i, s in enumerate(STAGE_ORDER)}
                    semantic = (
                        "satisfied"
                        if requires and set(requires).issubset(set(provides))
                        else ("unconstrained" if not requires else "unspecified")
                    )
                    functional = (
                        "forward-stage"
                        if stage_order.get(src.stage, 99) <= stage_order.get(dst.stage, 99)
                        else "reverse-stage"
                    )
                    reliability = float(getattr(src, "reliability", 1.0) or 1.0) * float(getattr(dst, "reliability", 1.0) or 1.0)
                    combined_cost = round(float(getattr(src, "cost_units", 0) or 0) + float(getattr(dst, "cost_units", 0) or 0), 2)
                    combined_latency = round(float(getattr(src, "latency_ms", 0) or 0) + float(getattr(dst, "latency_ms", 0) or 0), 2)
                    edges.append(
                        {
                            "id": f"{src.id}->{dst.id}:{sp['port'].name}:{dp['port'].name}:{sp['lane']}:{dp['lane']}",
                            "source": src.id,
                            "target": dst.id,
                            "kind": "latent" if latent else "surface",
                            "from_lane": sp["lane"],
                            "to_lane": dp["lane"],
                            "from_role_id": sp["role_id"],
                            "to_role_id": dp["role_id"],
                            "from_port": sp["port"].name,
                            "to_port": dp["port"].name,
                            "type": str(dp["port"].type),
                            "quality": quality,
                            "requires": list(requires),
                            "provides": list(provides),
                            "compatibility": {
                                "dimensions": {
                                    "data": "type-unifies",
                                    "semantic": semantic,
                                    "functional": functional,
                                    "operational": f"combined cost {combined_cost}u · latency {combined_latency}ms · reliability {reliability:.3f}",
                                    "dependency": (
                                        "no declared preconditions"
                                        if not list(getattr(dst, "preconditions", []) or [])
                                        else f"check {len(list(dst.preconditions))} declared precondition(s) on target"
                                    ),
                                },
                                "combined_cost_units": combined_cost,
                                "combined_latency_ms": combined_latency,
                                "combined_reliability": round(reliability, 4),
                                "note": "Static contract comparison from declared metadata only; not execution evidence.",
                            },
                        }
                    )
    return edges


@lru_cache(maxsize=1)
def build_catalog() -> dict[str, Any]:
    comps = REGISTRY.all()
    components = [component_public(c) for c in comps]
    operators = [operator_public(op, REGISTRY) for op in REGISTRY.operators(include_latent=True)]
    edges = compute_edges(REGISTRY)
    family_counts: dict[str, int] = {}
    stage_counts: dict[str, int] = {}
    for c in comps:
        family_counts[c.family] = family_counts.get(c.family, 0) + 1
        stage_counts[c.stage] = stage_counts.get(c.stage, 0) + 1
    latent_roles = [
        {
            "component_id": c.id,
            "component_name": c.name,
            "family": c.family,
            "role": {
                "id": r.id,
                "name": r.name,
                "summary": r.summary,
                "guarantee": r.guarantee,
                "rationale": r.rationale,
                "assumptions": list(r.assumptions),
                "contribution": r.contribution,
            },
        }
        for c in comps
        for r in c.latent_roles
    ]
    latent_edges = [e for e in edges if e["kind"] == "latent"]
    surface_edges = [e for e in edges if e["kind"] == "surface"]
    return {
        "stats": {
            "components": len(comps),
            "operators": len(operators),
            "surface_operators": sum(1 for o in operators if not o["is_latent"]),
            "latent_roles": len(latent_roles),
            "latent_operators": sum(1 for o in operators if o["is_latent"]),
            "type_edges": len(edges),
            "surface_edges": len(surface_edges),
            "latent_edges": len(latent_edges),
            "families": family_counts,
            "stages": stage_counts,
        },
        "family_order": [f for f in FAMILY_ORDER if f in family_counts] + [f for f in family_counts if f not in FAMILY_ORDER],
        "stage_order": [s for s in STAGE_ORDER if s in stage_counts],
        "stage_labels": STAGE_LABELS,
        "components": components,
        "operators": operators,
        "edges": edges,
        "latent_roles": latent_roles,
    }


def component_detail(component_id: str) -> dict[str, Any] | None:
    catalog = build_catalog()
    comp = next((c for c in catalog["components"] if c["id"] == component_id), None)
    if comp is None:
        return None
    incoming = [e for e in catalog["edges"] if e["target"] == component_id]
    outgoing = [e for e in catalog["edges"] if e["source"] == component_id]
    return {"component": comp, "incoming": incoming, "outgoing": outgoing}
