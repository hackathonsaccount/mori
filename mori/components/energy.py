"""Energy pack: peak-shaving battery planning components."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ..core import REGISTRY, ComponentSpec, Port, PreconditionError
from ..vocab import (
    BATTERY,
    BATTERY_SPEC,
    CONTROL_PROBLEM_BATTERY,
    LOAD_PROFILE,
    OBJECTIVE_LATTICE_BATTERY,
    OPTIMAL_PATH_BATTERY,
    RAW_BATTERY_SPEC,
    RAW_LOAD,
    RAW_SITE_POLICY,
    RAW_TARIFF,
    SCHEDULE_BATTERY,
    SCHEDULE_CERT_BATTERY,
    SIMULATION_BATTERY,
    SITE_POLICY,
    TABLE_LOAD,
    TABLE_TARIFF,
    TARIFF_SCHEDULE,
)
from ._util import ensure_dict, ensure_number, require

EPS = 1e-7


# ---------------------------------------------------------------------------
# Ingestion / normalisation
# ---------------------------------------------------------------------------


def _find_col(columns: list[str], candidates: tuple[str, ...], label: str) -> str:
    lookup = {str(c).strip().lower(): c for c in columns}
    for cand in candidates:
        if cand in lookup:
            return lookup[cand]
    raise PreconditionError(f"missing required column {label} (accepted: {', '.join(candidates)})")


def load_profile_normalizer(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "load table")
    columns = list(table.get("columns") or [])
    rows = list(table.get("rows") or [])
    hour_col = _find_col(columns, ("hour", "timestamp", "hour_index"), "hour")
    kw_col = _find_col(columns, ("kw", "load_kw", "load", "demand_kw"), "kw")
    require(len(rows) > 0, "load table is empty")
    by_hour: dict[int, Any] = {}
    for row in rows:
        raw_h = row.get(hour_col)
        if isinstance(raw_h, str):
            try:
                raw_h = float(raw_h)
            except ValueError as exc:
                raise PreconditionError(f"load hour {raw_h!r} is not numeric") from exc
        require(isinstance(raw_h, (int, float)) and float(raw_h).is_integer(), "load hour must be an integer")
        h = int(raw_h)
        require(h not in by_hour, f"duplicate load hour {h}")
        val = row.get(kw_col)
        if val is not None:
            val = ensure_number(val, f"load kw at hour {h}")
            require(val >= 0, f"load at hour {h} is negative")
        by_hour[h] = val
    expected = int(params.get("expected_hours", 24))
    require(len(by_hour) == expected, f"load profile needs {expected} hourly rows, got {len(by_hour)}")
    require(set(by_hour) == set(range(expected)), f"load hours must cover 0..{expected - 1}")
    hours = list(range(expected))
    vals = [by_hour[h] for h in hours]
    known = [i for i, v in enumerate(vals) if v is not None]
    require(len(known) >= 2, "at least two non-missing load readings are required")
    imputed: list[int] = []
    if len(known) < expected:
        arr = np.array([np.nan if v is None else float(v) for v in vals], dtype=float)
        x = np.arange(expected, dtype=float)
        arr = np.interp(x, np.array(known, dtype=float), arr[known])
        for i in range(expected):
            if vals[i] is None:
                imputed.append(i)
                vals[i] = float(arr[i])
    else:
        vals = [float(v) for v in vals]
    profile = {
        "hours": hours,
        "kw": [round(float(v), 6) for v in vals],
        "n": expected,
        "imputed_hours": imputed,
        "peak_kw": max(vals),
        "mean_kw": sum(vals) / expected,
    }
    return {"profile": profile}


REGISTRY.register(
    ComponentSpec(
        id="load_profile_normalizer",
        name="Load Profile Normalizer",
        family="Energy",
        stage="shape",
        summary="Validate 24 hourly load readings, order them by hour and linearly fill missing values.",
        inputs=(Port("table", TABLE_LOAD, "Table<LoadRow> with hour/timestamp and kw/load columns"),),
        outputs=(
            Port(
                "profile",
                LOAD_PROFILE,
                "Hourly load profile with interpolation record",
                provides=("regular_hourly_profile", "gap_free", "nonnegative_load"),
            ),
        ),
        effects=("clean_load_profile",),
        contribution="turns raw meter rows into a complete, ordered 24-hour load profile",
        preconditions=("rows cover hours 0..23 exactly once", "at least two non-null readings"),
        postconditions=("24 numeric hourly values", "missing entries are linearly interpolated",),
        constraints=("24-hour horizon", "linear interpolation of gaps", "loads non-negative"),
        side_effects=("none",),
        cost_units=1.1,
        latency_ms=0.7,
        reliability=0.997,
        failure_modes=("missing hours", "negative load", "non-numeric readings"),
        verification=("gap-imputation and ordering tests",),
        callable=load_profile_normalizer,
        params={"expected_hours": 24},
        tags=("energy", "clean"),
    )
)


def tariff_normalizer(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "tariff table")
    columns = list(table.get("columns") or [])
    rows = list(table.get("rows") or [])
    hour_col = _find_col(columns, ("hour", "hour_index"), "hour")
    price_col = _find_col(columns, ("price_per_kwh", "price", "rate"), "price_per_kwh")
    expected = int(params.get("expected_hours", 24))
    require(len(rows) == expected, f"tariff needs {expected} rows, got {len(rows)}")
    by_hour: dict[int, float] = {}
    for row in rows:
        raw_h = row.get(hour_col)
        if isinstance(raw_h, str):
            try:
                raw_h = float(raw_h)
            except ValueError as exc:
                raise PreconditionError(f"tariff hour {raw_h!r} is not numeric") from exc
        require(isinstance(raw_h, (int, float)) and float(raw_h).is_integer(), "tariff hour must be an integer")
        h = int(raw_h)
        require(h not in by_hour, f"duplicate tariff hour {h}")
        price = ensure_number(row.get(price_col), f"price at hour {h}")
        require(math.isfinite(price), "price must be finite")
        by_hour[h] = price
    require(set(by_hour) == set(range(expected)), f"tariff hours must cover 0..{expected - 1}")
    prices = [float(by_hour[h]) for h in range(expected)]
    schedule = {
        "hours": list(range(expected)),
        "price_per_kwh": prices,
        "n": expected,
        "min_price": min(prices),
        "max_price": max(prices),
    }
    return {"schedule": schedule}


REGISTRY.register(
    ComponentSpec(
        id="tariff_normalizer",
        name="Tariff Normalizer",
        family="Energy",
        stage="shape",
        summary="Turn hourly price rows into a complete price schedule; negative prices are preserved.",
        inputs=(Port("table", TABLE_TARIFF, "Table<TariffRow> with hour and price columns"),),
        outputs=(
            Port(
                "schedule",
                TARIFF_SCHEDULE,
                "Hourly price schedule",
                provides=("complete_tariff",),
            ),
        ),
        effects=("clean_tariff",),
        contribution="assembles a complete hourly electricity price schedule",
        preconditions=("rows cover hours 0..23 exactly once", "finite numeric prices"),
        postconditions=("24 prices in hour order",),
        constraints=("energy price in currency per kWh", "negative prices allowed"),
        cost_units=0.8,
        latency_ms=0.4,
        failure_modes=("missing/duplicate hours", "non-numeric price"),
        verification=("hour-order and negative-price tests",),
        callable=tariff_normalizer,
        params={"expected_hours": 24},
        tags=("energy", "shape"),
    )
)


def battery_spec_loader(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    raw = ensure_dict(inputs["spec"], "battery spec")
    needed = (
        "capacity_kwh",
        "max_charge_kw",
        "max_discharge_kw",
        "charge_efficiency",
        "discharge_efficiency",
        "initial_soc_kwh",
        "terminal_soc_min_kwh",
    )
    for key in needed:
        require(key in raw, f"battery spec missing {key}")
    spec = {k: ensure_number(raw[k], f"battery spec {k}") for k in needed}
    require(spec["capacity_kwh"] > 0, "battery capacity must be positive")
    require(spec["max_charge_kw"] > 0 and spec["max_discharge_kw"] > 0, "power limits must be positive")
    require(0 < spec["charge_efficiency"] <= 1, "charge efficiency must be in (0, 1]")
    require(0 < spec["discharge_efficiency"] <= 1, "discharge efficiency must be in (0, 1]")
    require(0 <= spec["initial_soc_kwh"] <= spec["capacity_kwh"], "initial SoC outside battery bounds")
    require(0 <= spec["terminal_soc_min_kwh"] <= spec["capacity_kwh"], "terminal SoC minimum outside bounds")
    spec["chemistry"] = raw.get("chemistry", "Li-ion")
    spec["power_balance"] = "grid_kw = load_kw + charge_kw - discharge_kw"
    return {"spec": spec}


REGISTRY.register(
    ComponentSpec(
        id="battery_spec_loader",
        name="Battery Spec Loader",
        family="Energy",
        stage="ingest",
        summary="Validate battery capacity, power limits, asymmetric efficiencies and state-of-charge bounds.",
        inputs=(Port("spec", RAW_BATTERY_SPEC, "RawJSON<BatterySpecRaw> with physical battery parameters"),),
        outputs=(
            Port(
                "spec",
                BATTERY_SPEC,
                "Validated battery model parameters",
                provides=("battery_physics", "bounded_state"),
            ),
        ),
        effects=("validated_battery_model",),
        contribution="establishes the physical storage model and its energy bounds",
        preconditions=("positive capacity and power limits", "efficiencies in (0, 1]", "SoC bounds valid"),
        postconditions=("all physical parameters numeric and bounded",),
        constraints=("no degradation, no temperature dynamics, constant efficiencies",),
        cost_units=0.6,
        latency_ms=0.3,
        failure_modes=("missing field", "SoC bounds outside capacity", "efficiency above 1"),
        verification=("boundary tests for invalid parameters",),
        callable=battery_spec_loader,
        tags=("energy", "ingest"),
    )
)


def site_policy_loader(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    raw = ensure_dict(inputs["policy"], "site policy")
    horizon = raw.get("horizon_hours", 24)
    require(isinstance(horizon, int) and horizon == 24, "this goal contract supports a 24-hour horizon")
    cap = ensure_number(raw.get("peak_limit_kw"), "peak_limit_kw")
    step = ensure_number(raw.get("soc_step_kwh", 0.5), "soc_step_kwh")
    tol = ensure_number(raw.get("optimality_tolerance_pct", 0.5), "optimality_tolerance_pct")
    require(cap > 0, "peak limit must be positive")
    require(0.25 <= step <= 2.0, "soc_step_kwh must be in [0.25, 2.0]")
    require(0 <= tol <= 5, "optimality tolerance must be in [0, 5] percent")
    policy = {
        "horizon_hours": 24,
        "peak_limit_kw": cap,
        "soc_step_kwh": step,
        "optimality_tolerance_pct": tol,
        "objective": "min_cost_no_export",
    }
    return {"policy": policy}


REGISTRY.register(
    ComponentSpec(
        id="site_policy_loader",
        name="Site Policy Loader",
        family="Energy",
        stage="ingest",
        summary="Load the site import cap, horizon, state-grid resolution and optimality tolerance.",
        inputs=(Port("policy", RAW_SITE_POLICY, "RawJSON<SitePolicyRaw>"),),
        outputs=(
            Port(
                "policy",
                SITE_POLICY,
                "Validated operating policy",
                provides=("operating_constraints",),
            ),
        ),
        effects=("validated_site_policy",),
        contribution="fixes the peak-import limit and admissible optimality tolerance",
        preconditions=("positive peak limit", "24-hour horizon", "0.25 <= SoC step <= 2.0"),
        postconditions=("policy numeric bounds validated",),
        constraints=("firm grid import cap", "no export to grid"),
        cost_units=0.5,
        latency_ms=0.3,
        failure_modes=("unsupported horizon", "negative peak cap"),
        verification=("boundary tests",),
        callable=site_policy_loader,
        tags=("energy", "ingest"),
    )
)


# ---------------------------------------------------------------------------
# Control model -> lattice -> schedule
# ---------------------------------------------------------------------------


def battery_control_model(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    load = ensure_dict(inputs["load"], "load profile")
    tariff = ensure_dict(inputs["tariff"], "tariff schedule")
    battery = ensure_dict(inputs["battery"], "battery spec")
    policy = ensure_dict(inputs["policy"], "site policy")
    T = int(policy["horizon_hours"])
    require(len(load.get("kw", [])) == T and len(tariff.get("price_per_kwh", [])) == T, "load and tariff must match the horizon")
    cap = float(battery["capacity_kwh"])
    step = float(policy["soc_step_kwh"])
    n_states = int(round(cap / step))
    require(abs(n_states * step - cap) <= 1e-6, "battery capacity must be a multiple of soc_step_kwh")
    soc_levels = [round(i * step, 6) for i in range(n_states + 1)]
    init_idx = int(round(float(battery["initial_soc_kwh"]) / step))
    term_idx = int(math.ceil((float(battery["terminal_soc_min_kwh"]) - 1e-9) / step))
    require(abs(soc_levels[init_idx] - float(battery["initial_soc_kwh"])) <= 1e-6, "initial SoC must align to the state grid")
    require(0 <= term_idx <= n_states, "terminal SoC must align to the state grid")
    problem = {
        "kind": "finite_horizon_control",
        "title": "battery peak-shaving dispatch",
        "horizon": T,
        "soc_levels": soc_levels,
        "soc_step_kwh": step,
        "start_index": init_idx,
        "terminal_indices": list(range(term_idx, n_states + 1)),
        "load_kw": [float(x) for x in load["kw"]],
        "price_per_kwh": [float(x) for x in tariff["price_per_kwh"]],
        "battery": dict(battery),
        "policy": dict(policy),
        "feasibility_rules": [
            "0 <= soc <= capacity at every layer",
            "grid_kw = load_kw + charge_kw - discharge_kw",
            "0 <= grid_kw <= peak_limit_kw",
            "0 <= charge_kw <= max_charge_kw, 0 <= discharge_kw <= max_discharge_kw",
            "terminal SoC >= terminal_soc_min_kwh",
        ],
    }
    return {"problem": problem}


REGISTRY.register(
    ComponentSpec(
        id="battery_control_model",
        name="Battery Control Model",
        family="Energy",
        stage="shape",
        summary="Assemble the finite-horizon battery dispatch model: SoC state grid, terminal set and feasibility rules.",
        inputs=(
            Port("load", LOAD_PROFILE, "Normalised hourly load profile"),
            Port("tariff", TARIFF_SCHEDULE, "Hourly import prices"),
            Port("battery", BATTERY_SPEC, "Validated battery parameters"),
            Port("policy", SITE_POLICY, "Validated site policy"),
        ),
        outputs=(
            Port(
                "problem",
                CONTROL_PROBLEM_BATTERY,
                "ControlProblem<Battery>: states, starts, terminals, stage data and feasibility rules",
                provides=("finite_horizon_control", "finite_state", "additive_stage_cost", "terminal_constraint"),
            ),
        ),
        effects=("finite_horizon_battery_control_problem",),
        contribution="assembles battery physics, prices and the import cap into one finite-horizon control problem",
        preconditions=("horizon matches load and tariff", "capacity and SoC parameters align to the state grid"),
        postconditions=("state grid and start/terminal sets are explicit", "all feasibility rules are recorded"),
        constraints=("linear charging/discharging efficiencies", "no export", "no simultaneous charge and discharge", "deterministic stage cost = price × grid import"),
        cost_units=1.5,
        latency_ms=0.8,
        failure_modes=("misaligned state grid", "horizon mismatch"),
        verification=("asserted feasibility rules replayed independently by simulate_battery",),
        callable=battery_control_model,
        tags=("energy", "modelling"),
    )
)


def compile_objective_lattice(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    problem = ensure_dict(inputs["problem"], "control problem")
    require(problem.get("kind") == "finite_horizon_control", "unsupported control problem kind")
    T = int(problem["horizon"])
    soc_levels = [float(x) for x in problem["soc_levels"]]
    step = float(problem["soc_step_kwh"])
    n = len(soc_levels)
    load = [float(x) for x in problem["load_kw"]]
    price = [float(x) for x in problem["price_per_kwh"]]
    battery = problem["battery"]
    cap_limit = float(problem["policy"]["peak_limit_kw"])
    eta_c = float(battery["charge_efficiency"])
    eta_d = float(battery["discharge_efficiency"])
    p_cmax = float(battery["max_charge_kw"])
    p_dmax = float(battery["max_discharge_kw"])
    cap = float(battery["capacity_kwh"])

    max_up = int(math.floor((p_cmax * eta_c) / step + 1e-9))
    max_down = int(math.floor((p_dmax / eta_d) / step + 1e-9))
    node_ids = [[f"soc_{i:03d}" for i in range(n)] for _ in range(T + 1)]
    edges: list[dict[str, Any]] = []
    for t in range(T):
        ld, pr = load[t], price[t]
        layer_edges: list[dict[str, Any]] = []
        for i in range(n):
            for di in range(-max_down, max_up + 1):
                j = i + di
                if not (0 <= j < n):
                    continue
                delta_e = (j - i) * step
                if delta_e > 1e-12:
                    charge = delta_e / eta_c
                    if charge > p_cmax + 1e-9:
                        continue
                    grid = ld + charge
                    if grid > cap_limit + 1e-9:
                        continue
                elif delta_e < -1e-12:
                    discharge = (-delta_e) * eta_d
                    if discharge > p_dmax + 1e-9:
                        continue
                    grid = ld - discharge
                    if grid < -1e-9 or grid > cap_limit + 1e-9:
                        continue
                else:
                    grid = ld
                    if grid < -1e-9 or grid > cap_limit + 1e-9:
                        continue
                layer_edges.append(
                    {
                        "layer": t,
                        "from": i,
                        "to": j,
                        "cost": round(pr * grid, 9),
                    }
                )
        edges.extend(layer_edges)
    lattice = {
        "layer_count": T + 1,
        "node_ids": node_ids,
        "starts": [{"state": int(problem["start_index"]), "cost": 0.0}],
        "finals": [{"state": int(i), "cost": 0.0} for i in problem["terminal_indices"]],
        "edges": edges,
        "meta": {
            "horizon": T,
            "soc_step_kwh": step,
            "state_count": n,
            "edge_count": len(edges),
            "objective": "minimize import cost",
            "terminal_rule": "final SoC in terminal_indices",
            "capacity_kwh": cap,
        },
    }
    return {"lattice": lattice}


REGISTRY.register(
    ComponentSpec(
        id="compile_objective_lattice",
        name="Objective Lattice Compiler",
        family="Energy",
        stage="shape",
        summary="Compile the finite-horizon control model into a layered acyclic graph whose edge costs are hourly import costs.",
        inputs=(
            Port(
                "problem",
                CONTROL_PROBLEM_BATTERY,
                "ControlProblem<Battery> assembled by battery_control_model",
                requires=("finite_horizon_control", "finite_state", "additive_stage_cost"),
            ),
        ),
        outputs=(
            Port(
                "lattice",
                OBJECTIVE_LATTICE_BATTERY,
                "ObjectiveLattice<Battery>: one node layer per time step, feasible transitions as weighted edges",
                provides=("layered_acyclic", "additive_cost"),
            ),
        ),
        effects=("layered_objective_graph",),
        contribution="compiles every feasible hour-by-hour battery transition into a weighted edge of a layered graph",
        preconditions=("supported finite-horizon control problem", "positive state step"),
        postconditions=("edges only connect consecutive layers", "infeasible transitions are omitted", "edge cost = price × grid import"),
        constraints=("additive transition costs", "layered acyclic structure", "discrete SoC grid"),
        cost_units=1.8,
        latency_ms=6.0,
        reliability=0.999,
        failure_modes=("discretisation error larger than tolerance", "infeasible scenario yields no start-terminal path"),
        verification=("realized schedules are replayed by an independent simulator and compared with a MILP oracle",),
        callable=compile_objective_lattice,
        tags=("energy", "compile"),
    )
)


def realize_battery_schedule(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    path = ensure_dict(inputs["path"], "optimal path")
    problem = ensure_dict(inputs["problem"], "control problem")
    T = int(problem["horizon"])
    soc_levels = [float(x) for x in problem["soc_levels"]]
    step = float(problem["soc_step_kwh"])
    battery = problem["battery"]
    eta_c, eta_d = float(battery["charge_efficiency"]), float(battery["discharge_efficiency"])
    idx = path.get("layer_indices")
    require(isinstance(idx, list) and len(idx) == T + 1, "optimal path must contain one state index per layer")
    setpoints: list[dict[str, Any]] = []
    expected_cost = 0.0
    for t in range(T):
        i, j = int(idx[t]), int(idx[t + 1])
        require(0 <= i < len(soc_levels) and 0 <= j < len(soc_levels), "path state index out of range")
        e0, e1 = soc_levels[i], soc_levels[j]
        delta_e = e1 - e0
        if delta_e > 1e-12:
            charge, discharge = delta_e / eta_c, 0.0
        elif delta_e < -1e-12:
            charge, discharge = 0.0, (-delta_e) * eta_d
        else:
            charge, discharge = 0.0, 0.0
        grid = problem["load_kw"][t] + charge - discharge
        expected_cost += problem["price_per_kwh"][t] * grid
        setpoints.append(
            {
                "hour": t,
                "soc_start_kwh": round(e0, 6),
                "soc_end_kwh": round(e1, 6),
                "charge_kw": round(charge, 6),
                "discharge_kw": round(discharge, 6),
            }
        )
    require(
        abs(expected_cost - float(path.get("total_cost", expected_cost))) <= 1e-4 * max(1.0, abs(expected_cost)),
        "path cost disagrees with the realized schedule",
    )
    return {
        "schedule": {
            "setpoints": setpoints,
            "horizon": T,
            "declared_cost": float(path.get("total_cost", expected_cost)),
            "state_step_kwh": step,
            "created_by": "optimal path realization",
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="realize_battery_schedule",
        name="Schedule Realizer",
        family="Energy",
        stage="report",
        summary="Convert an optimal state path plus control model into hourly charge/discharge setpoints.",
        inputs=(
            Port("path", OPTIMAL_PATH_BATTERY, "Optimal state-index path"),
            Port("problem", CONTROL_PROBLEM_BATTERY, "Control model that defines states and physics"),
        ),
        outputs=(
            Port(
                "schedule",
                SCHEDULE_BATTERY,
                "Schedule<Battery>: 24 hourly setpoints with charge/discharge power and SoC trace",
                provides=("executable_schedule",),
            ),
        ),
        effects=("executable_battery_schedule",),
        contribution="realises the abstract state path as concrete hourly battery charge and discharge setpoints",
        preconditions=("path length equals horizon + 1", "state indices lie on the model grid"),
        postconditions=("each setpoint maps to the path transition", "declared setpoint cost equals path total cost"),
        constraints=("no simultaneous charge/discharge", "energy changes follow the state grid"),
        cost_units=0.9,
        latency_ms=0.5,
        failure_modes=("truncated path", "inconsistent path cost"),
        verification=("independent physical replay by simulate_battery",),
        callable=realize_battery_schedule,
        tags=("energy", "realize"),
    )
)


def simulate_battery(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    schedule = ensure_dict(inputs["schedule"], "schedule")
    problem = ensure_dict(inputs["problem"], "control problem")
    T = int(problem["horizon"])
    setpoints = schedule.get("setpoints")
    require(isinstance(setpoints, list) and len(setpoints) == T, "schedule must contain one setpoint per hour")
    bat = problem["battery"]
    cap = float(bat["capacity_kwh"])
    eta_c, eta_d = float(bat["charge_efficiency"]), float(bat["discharge_efficiency"])
    p_cmax, p_dmax = float(bat["max_charge_kw"]), float(bat["max_discharge_kw"])
    soc = float(bat["initial_soc_kwh"])
    terminal_min = float(bat["terminal_soc_min_kwh"])
    cap_limit = float(problem["policy"]["peak_limit_kw"])
    load, price = problem["load_kw"], problem["price_per_kwh"]
    violations: list[str] = []
    soc_trace = [soc]
    grid_trace: list[float] = []
    cost = 0.0
    for t, sp in enumerate(setpoints):
        sp = ensure_dict(sp, "setpoint")
        require(int(sp.get("hour", -1)) == t, f"setpoint {t} has mismatched hour field")
        c = ensure_number(sp.get("charge_kw"), f"charge_kw at hour {t}")
        d = ensure_number(sp.get("discharge_kw"), f"discharge_kw at hour {t}")
        if c < -EPS or d < -EPS:
            violations.append(f"hour {t}: negative power")
            c, d = max(0.0, c), max(0.0, d)
        if c > p_cmax + 1e-4:
            violations.append(f"hour {t}: charge {c:.3f} kW exceeds max {p_cmax} kW")
        if d > p_dmax + 1e-4:
            violations.append(f"hour {t}: discharge {d:.3f} kW exceeds max {p_dmax} kW")
        if c > 1e-4 and d > 1e-4:
            violations.append(f"hour {t}: simultaneous charge and discharge")
        next_soc = soc + c * eta_c - d / eta_d
        grid = load[t] + c - d
        if grid < -1e-4:
            violations.append(f"hour {t}: grid export {-grid:.3f} kW is not allowed")
        if grid > cap_limit + 1e-4:
            violations.append(f"hour {t}: grid import {grid:.3f} kW exceeds cap {cap_limit} kW")
        if next_soc < -1e-4:
            violations.append(f"hour {t}: state of charge {next_soc:.3f} kWh below 0")
        if next_soc > cap + 1e-4:
            violations.append(f"hour {t}: state of charge {next_soc:.3f} kWh above capacity {cap}")
        soc = next_soc
        soc_trace.append(soc)
        grid_trace.append(grid)
        cost += price[t] * grid
    if soc_trace[-1] < terminal_min - 1e-4:
        violations.append(f"terminal SoC {soc_trace[-1]:.3f} kWh below required {terminal_min} kWh")
    baseline_cost = sum(p * l for p, l in zip(price, load))
    baseline_peak = max(load)
    feasible = len(violations) == 0
    return {
        "simulation": {
            "feasible": feasible,
            "violations": violations,
            "horizon": T,
            "grid_kw": [round(x, 6) for x in grid_trace],
            "soc_kwh": [round(x, 6) for x in soc_trace],
            "cost": round(cost, 6),
            "peak_grid_kw": max(grid_trace) if grid_trace else 0.0,
            "baseline_cost": round(baseline_cost, 6),
            "baseline_peak_kw": baseline_peak,
            "cost_saving": round(baseline_cost - cost, 6),
            "cost_saving_pct": round(100.0 * (baseline_cost - cost) / baseline_cost, 4) if baseline_cost else 0.0,
            "peak_limit_kw": cap_limit,
            "terminal_soc_kwh": round(soc_trace[-1], 6),
            "terminal_soc_min_kwh": terminal_min,
            "energy_served": True,
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="simulate_battery",
        name="Battery Replay Simulator",
        family="Energy",
        stage="verify",
        summary="Replay hourly setpoints against battery physics, import cap, export ban and terminal SoC; report all violations.",
        inputs=(
            Port("schedule", SCHEDULE_BATTERY, "Schedule<Battery> to replay"),
            Port("problem", CONTROL_PROBLEM_BATTERY, "Control model holding load, prices, physics and policy"),
        ),
        outputs=(
            Port(
                "simulation",
                SIMULATION_BATTERY,
                "SimulationResult<Battery>: feasible flag, violations, grid/SoC traces, cost and peak",
                provides=("physical_replay", "traces"),
            ),
        ),
        effects=("physical_replay",),
        contribution="replays the schedule against the physical constraints and computes grid cost and peak import",
        preconditions=("one setpoint per hour", "numeric power fields"),
        postconditions=("all violations are enumerated", "energy balance is recomputed from setpoints"),
        constraints=("independent of the planner's cost model", "does not check global optimality"),
        cost_units=1.3,
        latency_ms=0.7,
        reliability=0.998,
        failure_modes=("malformed schedule", "violations reported rather than hidden"),
        verification=("unit tests with deliberately infeasible schedules",),
        callable=simulate_battery,
        tags=("energy", "verify", "simulation"),
    )
)


def certify_battery_schedule(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    sim = ensure_dict(inputs["simulation"], "simulation result")
    if not sim.get("feasible"):
        violations = sim.get("violations") or ["unspecified violation"]
        raise PreconditionError("schedule failed physical replay: " + "; ".join(violations[:4]))
    cert = {
        "feasible": True,
        "horizon": sim["horizon"],
        "cost": sim["cost"],
        "peak_grid_kw": sim["peak_grid_kw"],
        "peak_limit_kw": sim["peak_limit_kw"],
        "terminal_soc_kwh": sim["terminal_soc_kwh"],
        "terminal_soc_min_kwh": sim["terminal_soc_min_kwh"],
        "checks": [
            "per-hour power limits",
            "no simultaneous charge and discharge",
            "grid import between 0 and peak limit",
            "state of charge within [0, capacity] at every layer",
            "terminal state of charge at or above minimum",
        ],
        "limitations": ["certifies physical feasibility and replay cost only; optimality is checked externally"],
    }
    return {"certificate": cert}


REGISTRY.register(
    ComponentSpec(
        id="certify_battery_schedule",
        name="Schedule Certifier",
        family="Energy",
        stage="verify",
        summary="Issue a feasibility certificate only when the replay simulator reports zero violations.",
        inputs=(Port("simulation", SIMULATION_BATTERY, "Physical replay result"),),
        outputs=(
            Port(
                "certificate",
                SCHEDULE_CERT_BATTERY,
                "ScheduleCertificate<Battery>: feasibility facts and explicitly stated limits",
                provides=("feasibility_certificate",),
            ),
        ),
        effects=("feasibility_certificate",),
        contribution="refuses infeasible schedules and issues a bounded feasibility certificate for valid ones",
        preconditions=("simulation feasible flag is true",),
        postconditions=("certificate exists only for zero-violation replays",),
        constraints=("does not certify optimality or real battery health",),
        cost_units=0.6,
        latency_ms=0.2,
        failure_modes=("raises on infeasible schedule",),
        verification=("counterexample tests: cap violation, SoC violation and terminal violation are refused",),
        callable=certify_battery_schedule,
        tags=("energy", "certify"),
    )
)


# ---------------------------------------------------------------------------
# Heuristic alternative (fails proof lab on some scenarios)
# ---------------------------------------------------------------------------


def greedy_threshold_controller(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    load = ensure_dict(inputs["load"], "load profile")
    tariff = ensure_dict(inputs["tariff"], "tariff schedule")
    battery = ensure_dict(inputs["battery"], "battery spec")
    policy = ensure_dict(inputs["policy"], "site policy")
    T = int(policy["horizon_hours"])
    kw = [float(x) for x in load["kw"]]
    price = [float(x) for x in tariff["price_per_kwh"]]
    cap_limit = float(policy["peak_limit_kw"])
    cap = float(battery["capacity_kwh"])
    eta_c, eta_d = float(battery["charge_efficiency"]), float(battery["discharge_efficiency"])
    p_cmax, p_dmax = float(battery["max_charge_kw"]), float(battery["max_discharge_kw"])
    soc = float(battery["initial_soc_kwh"])
    terminal_min = float(battery["terminal_soc_min_kwh"])
    lo_q, hi_q = float(np.quantile(price, 0.25)), float(np.quantile(price, 0.75))
    setpoints: list[dict[str, Any]] = []
    for h in range(T):
        l, p = kw[h], price[h]
        need = max(0.0, l - cap_limit)
        charge = 0.0
        discharge = 0.0
        if need > 0:
            discharge = min(p_dmax, need, max(0.0, soc * eta_d))
        elif p >= hi_q and soc > terminal_min + 0.5:
            discharge = min(p_dmax, 3.5, l, max(0.0, (soc - terminal_min - 0.25) * eta_d))
        elif p <= lo_q and soc < cap - 0.5:
            charge = min(p_cmax, 4.0, max(0.0, (cap - soc) / eta_c), max(0.0, cap_limit - l))
        next_soc = soc + charge * eta_c - discharge / eta_d
        # keep only physically safe moves; a naive controller simply skips otherwise
        if next_soc < -1e-9 or next_soc > cap + 1e-9:
            charge = discharge = 0.0
            next_soc = soc
        setpoints.append(
            {
                "hour": h,
                "soc_start_kwh": round(soc, 6),
                "soc_end_kwh": round(next_soc, 6),
                "charge_kw": round(charge, 6),
                "discharge_kw": round(discharge, 6),
            }
        )
        soc = next_soc
    return {
        "schedule": {
            "setpoints": setpoints,
            "horizon": T,
            "declared_cost": None,
            "state_step_kwh": None,
            "created_by": "greedy price-threshold and cap-correction heuristic",
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="greedy_threshold_controller",
        name="Greedy Threshold Controller",
        family="Energy",
        stage="infer",
        summary="Discharge only to correct cap breaches or at high prices, and charge at low prices up to the cap.",
        inputs=(
            Port("load", LOAD_PROFILE, "Hourly load profile"),
            Port("tariff", TARIFF_SCHEDULE, "Hourly prices"),
            Port("battery", BATTERY_SPEC, "Battery parameters"),
            Port("policy", SITE_POLICY, "Site policy including import cap"),
        ),
        outputs=(
            Port(
                "schedule",
                SCHEDULE_BATTERY,
                "Heuristic battery schedule (feasibility not guaranteed)",
                provides=("executable_schedule", "heuristic"),
            ),
        ),
        effects=("executable_battery_schedule",),
        contribution="applies a myopic price-threshold and cap-correction rule without look-ahead",
        preconditions=("same inputs as the control model",),
        postconditions=("schedule has one setpoint per hour",),
        constraints=("no optimisation or feasibility guarantee", "myopic decision rule"),
        cost_units=0.9,
        latency_ms=0.3,
        reliability=0.88,
        failure_modes=("terminal SoC shortfall", "cost far above optimum", "missed cap after battery depletion"),
        verification=("always replayed by simulate_battery; expected to fail holdout scenarios",),
        callable=greedy_threshold_controller,
        tags=("energy", "heuristic"),
    )
)
