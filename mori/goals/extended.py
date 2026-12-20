"""Registry of the 44 extended MORI 2.0 benchmark goals.

The original four core goals stay in :mod:`mori.goals` and are not modified here.
This module collects the declarative extended goal specs from the domain
modules and exposes a stable order used by the runner, API and methodology
manifest. Importing this module does not execute any discovery: goals build
their deterministic cases lazily on first access.
"""

from __future__ import annotations

from .base import Goal
from .extended_audit import SPECS as AUDIT_SPECS
from .extended_data_stats import SPECS as DATA_STATS_SPECS
from .extended_features import SPECS as FEATURE_SPECS
from .extended_graphs import SPECS as GRAPH_SPECS
from .extended_optimization import (
    SPECS as OPTIMIZATION_SPECS,
    ExtendedEnergyGoal,
)
from .extended_sensors import SPECS as SENSOR_SPECS
from .extended_signals import SPECS as SIGNAL_SPECS

# Domain order mirrors mori.benchmark.methodology.DOMAINS.
_EXTENDED_SPECS = (
    *DATA_STATS_SPECS,
    *SIGNAL_SPECS,
    *OPTIMIZATION_SPECS,
    *FEATURE_SPECS,
    *SENSOR_SPECS,
    *GRAPH_SPECS,
    *AUDIT_SPECS,
)

EXTENDED_GOALS: dict[str, Goal] = {spec.id: spec.build() for spec in _EXTENDED_SPECS}
EXTENDED_GOALS["energy_extended"] = ExtendedEnergyGoal()

# Keep the extended energy goal inside the optimisation block rather than at the
# end so domain grouping stays contiguous in reports.
_ordered_ids = [spec.id for spec in _EXTENDED_SPECS]
if "energy_extended" in EXTENDED_GOALS:
    energy_index = _ordered_ids.index("interval_scheduler") + 1 if "interval_scheduler" in _ordered_ids else len(_ordered_ids)
    _ordered_ids.insert(energy_index, "energy_extended")
EXTENDED_ORDER: tuple[str, ...] = tuple(_ordered_ids)


def get_extended_goal(goal_id: str) -> Goal:
    try:
        return EXTENDED_GOALS[goal_id]
    except KeyError as exc:
        raise KeyError(f"Unknown goal: {goal_id}") from exc


__all__ = ["EXTENDED_GOALS", "EXTENDED_ORDER", "get_extended_goal"]
