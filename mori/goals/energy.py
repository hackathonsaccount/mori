"""Goal family: battery peak-shaving with a 24-hour import cap and terminal reserve."""

from __future__ import annotations

import copy
import csv
import io
import math
import time
from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from .base import CaseCheck, Goal, TestCase, check

# ---------------------------------------------------------------------------
# Independent scenario parsing (does not import component code)
# ---------------------------------------------------------------------------


def _raw_rows(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    return [{str(k).strip().lower(): (val if val is not None else "") for k, val in row.items()} for row in reader]


def parse_load_text(text: str) -> list[float]:
    rows = raw_rows = _raw_rows(text)
    by_hour: dict[int, float | None] = {}
    for row in rows:
        h = int(float(row["hour"]))
        raw = (row.get("kw") or "").strip()
        by_hour[h] = None if raw == "" else float(raw)
    n = len(by_hour)
    vals = [by_hour[h] for h in range(n)]
    known = [i for i, x in enumerate(vals) if x is not None]
    if len(known) < n:
        arr = np.array([np.nan if x is None else x for x in vals], dtype=float)
        arr = np.interp(np.arange(n, dtype=float), np.array(known, dtype=float), arr[known])
        vals = [float(x) for x in arr]
    return [float(x) for x in vals]


def parse_tariff_text(text: str) -> list[float]:
    rows = _raw_rows(text)
    by_hour = {int(float(r["hour"])): float(r["price_per_kwh"]) for r in rows}
    return [by_hour[h] for h in sorted(by_hour)]


def _battery_physics(spec: dict[str, Any]) -> dict[str, float]:
    return {k: float(spec[k]) for k in ("capacity_kwh", "max_charge_kw", "max_discharge_kw", "charge_efficiency", "discharge_efficiency", "initial_soc_kwh", "terminal_soc_min_kwh")}


# ---------------------------------------------------------------------------
# Independent optimality oracle: mixed-integer linear program
# ---------------------------------------------------------------------------


def solve_milp_optimum(load: list[float], price: list[float], spec: dict[str, Any], policy: dict[str, Any]) -> float | None:
    """Solve the exact continuous-power dispatch MILP with SciPy/HiGHS.

    Variables per hour: charge (kW), discharge (kW), binary mode z.
    Variables per layer: state of charge (kWh). Linear objective = import cost.
    Returns the optimal import cost, or ``None`` if the instance is infeasible.
    """
    from scipy.optimize import Bounds, LinearConstraint, milp

    n = len(load)
    b = _battery_physics(spec)
    cap_limit = float(policy["peak_limit_kw"])
    eta_c, eta_d = b["charge_efficiency"], b["discharge_efficiency"]
    p_cmax, p_dmax = b["max_charge_kw"], b["max_discharge_kw"]
    cap = b["capacity_kwh"]
    nvars = 4 * n + 1
    ic, id_, iso, iz = 0, n, 2 * n, 3 * n + 1
    c = np.zeros(nvars)
    lb = np.zeros(nvars)
    ub = np.zeros(nvars)
    integrality = np.zeros(nvars)
    for t in range(n):
        c[ic + t] = price[t]
        c[id_ + t] = -price[t]
        ub[ic + t] = p_cmax
        ub[id_ + t] = p_dmax
        ub[iz + t] = 1.0
        integrality[iz + t] = 1
    ub[iso : iso + n + 1] = cap
    lb[iso] = ub[iso] = b["initial_soc_kwh"]
    lb[iso + n] = b["terminal_soc_min_kwh"]
    rows: list[np.ndarray] = []
    lows: list[float] = []
    highs: list[float] = []
    # soc transitions
    for t in range(n):
        row = np.zeros(nvars)
        row[iso + t + 1] = 1.0
        row[iso + t] = -1.0
        row[ic + t] = -eta_c
        row[id_ + t] = 1.0 / eta_d
        rows.append(row)
        lows.append(0.0)
        highs.append(0.0)
    # grid import bounds: 0 <= load + charge - discharge <= cap_limit
    for t in range(n):
        row = np.zeros(nvars)
        row[ic + t] = 1.0
        row[id_ + t] = -1.0
        rows.append(row)
        lows.append(-load[t])
        highs.append(cap_limit - load[t])
    # no simultaneous charge/discharge
    for t in range(n):
        row = np.zeros(nvars)
        row[ic + t] = 1.0
        row[iz + t] = -p_cmax
        rows.append(row)
        lows.append(-np.inf)
        highs.append(0.0)
        row = np.zeros(nvars)
        row[id_ + t] = 1.0
        row[iz + t] = p_dmax
        rows.append(row)
        lows.append(-np.inf)
        highs.append(p_dmax)
    A = np.vstack(rows)
    res = milp(
        c=c,
        integrality=integrality,
        bounds=Bounds(lb, ub),
        constraints=LinearConstraint(A, np.array(lows), np.array(highs)),
        options={"time_limit": 15.0, "mip_rel_gap": 0.0},
    )
    if not res.success or res.x is None:
        return None
    constant = float(sum(p * l for p, l in zip(price, load)))
    return float(res.fun) + constant


# ---------------------------------------------------------------------------
# Scenario generator
# ---------------------------------------------------------------------------

BATTERY_SPEC = {
    "chemistry": "LFP",
    "capacity_kwh": 40.0,
    "max_charge_kw": 10.0,
    "max_discharge_kw": 10.0,
    "charge_efficiency": 0.95,
    "discharge_efficiency": 0.95,
    "initial_soc_kwh": 20.0,
    "terminal_soc_min_kwh": 20.0,
}

# (id, suite, title, seed, load spec, price spec, shave kW, missing hours, notes)
SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "visible-1",
        "suite": "visible",
        "title": "Weekday summer peak",
        "seed": 11,
        "load": {"base": 29.0, "evening": (18.4, 2.2, 23.0), "morning": (8.0, 1.6, 6.0), "noise": 1.4},
        "price": {"off": 0.07, "day": 0.15, "peak_windows": [(17, 21, 0.37)], "noise": 0.004},
        "shave": 8.6,
        "missing": (),
        "notes": "Classic duck curve: cheap night, expensive 17:00–21:00, load peak just above the import cap.",
    },
    {
        "id": "visible-2",
        "suite": "visible",
        "title": "Heatwave evening",
        "seed": 23,
        "load": {"base": 32.0, "evening": (19.0, 2.0, 25.0), "morning": (8.5, 1.8, 5.0), "noise": 1.2},
        "price": {"off": 0.08, "day": 0.16, "peak_windows": [(16, 21, 0.40)], "noise": 0.005},
        "shave": 9.1,
        "missing": (),
        "notes": "Sharper, later peak; storage has to cover a tall narrow evening ramp.",
    },
    {
        "id": "visible-3",
        "suite": "visible",
        "title": "Two-peak day with morning tariff",
        "seed": 37,
        "load": {"base": 26.0, "evening": (18.0, 2.1, 19.0), "morning": (8.0, 1.3, 12.0), "noise": 1.1},
        "price": {"off": 0.065, "day": 0.13, "peak_windows": [(7, 9, 0.29), (17, 21, 0.35)], "noise": 0.004},
        "shave": 7.8,
        "missing": (),
        "notes": "Morning and evening peaks; midday valley is a second charging opportunity.",
    },
    {
        "id": "holdout-1",
        "suite": "holdout",
        "title": "Late-evening load centre",
        "seed": 51,
        "load": {"base": 28.5, "evening": (20.0, 2.3, 22.0), "morning": (8.0, 1.7, 7.0), "noise": 1.3},
        "price": {"off": 0.07, "day": 0.145, "peak_windows": [(18, 23, 0.36)], "noise": 0.005},
        "shave": 8.3,
        "missing": (),
    },
    {
        "id": "holdout-2",
        "suite": "holdout",
        "title": "Double hump, two price spikes",
        "seed": 67,
        "load": {"base": 27.5, "evening": (19.2, 2.0, 20.0), "morning": (8.2, 1.5, 13.0), "noise": 1.2},
        "price": {"off": 0.06, "day": 0.125, "peak_windows": [(7, 10, 0.31), (17, 22, 0.38)], "noise": 0.005},
        "shave": 7.6,
        "missing": (),
    },
    {
        "id": "holdout-3",
        "suite": "holdout",
        "title": "High baseload, steep two-hour spike",
        "seed": 79,
        "load": {"base": 33.0, "evening": (19.5, 1.5, 21.0), "morning": (8.0, 1.4, 6.5), "noise": 1.0},
        "price": {"off": 0.075, "day": 0.14, "peak_windows": [(17, 22, 0.44)], "noise": 0.003},
        "shave": 8.8,
        "missing": (),
    },
    {
        "id": "holdout-4",
        "suite": "holdout",
        "title": "Meter gaps filled by interpolation",
        "seed": 83,
        "load": {"base": 28.0, "evening": (21.0, 2.2, 21.5), "morning": (8.0, 1.6, 6.5), "noise": 1.2},
        "price": {"off": 0.068, "day": 0.14, "peak_windows": [(17, 22, 0.39)], "noise": 0.004},
        "shave": 7.0,
        "missing": (3, 4, 15),
    },
    {
        "id": "adversarial-1",
        "suite": "adversarial",
        "title": "Reserve trap: high prices before the load peak",
        "seed": 101,
        "load": {"base": 28.0, "evening": (22.3, 1.4, 25.0), "morning": (8.0, 1.5, 6.0), "noise": 1.1},
        "price": {"off": 0.07, "day": 0.15, "peak_windows": [(16, 21, 0.42)], "noise": 0.003},
        "shave": 8.5,
        "missing": (),
        "notes": "Prices spike at 16:00–20:00, but the binding import-cap hours are at 22:00–23:00. A myopic controller sells its reserve too early.",
    },
    {
        "id": "adversarial-2",
        "suite": "adversarial",
        "title": "Narrow overnight charging window, strict terminal reserve",
        "seed": 113,
        "load": {"base": 30.0, "evening": (18.8, 2.0, 21.0), "morning": (8.0, 1.4, 5.0), "noise": 1.1},
        "price": {"off": 0.055, "day": 0.17, "peak_windows": [(8, 23, 0.33)], "noise": 0.002},
        "shave": 8.2,
        "missing": (),
        "notes": "Only hours 2–5 are cheap; most of the day is expensive, so charging power and terminal energy both bind.",
    },
    {
        "id": "adversarial-3",
        "suite": "adversarial",
        "title": "High plateau with tight cap headroom",
        "seed": 127,
        "load": {"base": 38.0, "evening": (18.5, 2.4, 15.0), "morning": (8.0, 1.4, 4.0), "noise": 1.0},
        "price": {"off": 0.075, "day": 0.15, "peak_windows": [(17, 22, 0.40)], "noise": 0.003},
        "shave": 5.5,
        "missing": (),
        "notes": "Baseload stays close to the cap all day, leaving little room to recharge; the schedule must use the cheapest hours carefully.",
    },
    {
        "id": "adversarial-4",
        "suite": "adversarial",
        "title": "Meter outage plus very late peak",
        "seed": 139,
        "load": {"base": 27.0, "evening": (21.5, 1.6, 24.5), "morning": (8.0, 1.6, 6.5), "noise": 1.2},
        "price": {"off": 0.07, "day": 0.14, "peak_windows": [(17, 23, 0.40)], "noise": 0.003},
        "shave": 8.4,
        "missing": (10, 11, 14),
    },
]


def _generate_load(seed: int, cfg: dict[str, Any]) -> list[float]:
    rng = np.random.default_rng(seed)
    h = np.arange(24, dtype=float)
    load = np.full(24, float(cfg["base"]))
    center, width, amp = cfg["evening"]
    load += amp * np.exp(-0.5 * ((h - center) / width) ** 2)
    center, width, amp = cfg["morning"]
    load += amp * np.exp(-0.5 * ((h - center) / width) ** 2)
    load += 1.2 * np.sin(h / 3.1 + seed * 0.1)
    load += rng.normal(0.0, float(cfg.get("noise", 1.0)), size=24)
    load = np.clip(load, 5.0, None)
    return [round(float(x), 1) for x in load]


def _generate_price(seed: int, cfg: dict[str, Any]) -> list[float]:
    rng = np.random.default_rng(seed + 1000)
    price = np.full(24, float(cfg["day"]))
    for h in range(24):
        if h < 6 or h >= 23:
            price[h] = cfg["off"]
    for start, end, level in cfg["peak_windows"]:
        for h in range(start, min(24, end + 1)):
            price[h] = level
    price += rng.normal(0.0, float(cfg.get("noise", 0.003)), size=24)
    return [round(float(max(0.01, x)), 4) for x in price]


def _build_case(sc: dict[str, Any]) -> TestCase:
    load = _generate_load(sc["seed"], sc["load"])
    price = _generate_price(sc["seed"], sc["price"])
    peak = max(load)
    cap = round(peak - sc["shave"], 1)
    missing = set(sc.get("missing", ()))
    load_lines = ["hour,kw"]
    for h, kw in enumerate(load):
        load_lines.append(f"{h},{'' if h in missing else kw}")
    load_csv = "\n".join(load_lines) + "\n"
    tariff_csv = "hour,price_per_kwh\n" + "\n".join(f"{h},{p}" for h, p in enumerate(price)) + "\n"
    policy = {
        "horizon_hours": 24,
        "peak_limit_kw": cap,
        "soc_step_kwh": 0.5,
        "optimality_tolerance_pct": 0.75,
    }
    inputs = {
        "load": {"text": load_csv, "filename": f"{sc['id']}_load.csv"},
        "tariff": {"text": tariff_csv, "filename": f"{sc['id']}_tariff.csv"},
        "battery": copy.deepcopy(BATTERY_SPEC),
        "policy": copy.deepcopy(policy),
    }
    effective_load = parse_load_text(load_csv)
    optimum = solve_milp_optimum(effective_load, price, BATTERY_SPEC, policy)
    baseline_cost = float(sum(l * p for l, p in zip(effective_load, price)))
    return TestCase(
        id=sc["id"],
        suite=sc["suite"],
        title=sc["title"],
        inputs=inputs,
        expected={
            "true_load_kw": effective_load,
            "true_price_per_kwh": price,
            "milp_optimum_cost": optimum,
            "baseline_cost": baseline_cost,
            "battery_spec": copy.deepcopy(BATTERY_SPEC),
            "policy": copy.deepcopy(policy),
            "missing_hours": sorted(missing),
        },
        tags=("energy", "peak-shaving", "latent" if sc["suite"] == "adversarial" else "standard"),
        notes=sc.get("notes", ""),
    )


# ---------------------------------------------------------------------------
# Independent validator
# ---------------------------------------------------------------------------


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


class EnergyGoal(Goal):
    id = "energy"
    title = "Battery peak-shaving under a hard import cap"
    short_title = "Battery peak-shaving"
    family = "Energy"
    question = "Keep a factory under its 46 kW grid cap and cut its power bill using a 40 kWh battery."
    summary = (
        "Given 24 hourly load readings, a 24-hour tariff, a battery datasheet and a site policy, produce an hourly "
        "charge/discharge schedule together with a feasibility certificate."
    )
    formal_statement = (
        "∃ schedule ∈ Schedule<Battery>, certificate ∈ ScheduleCertificate<Battery> : raw load CSV + tariff CSV + "
        "battery JSON + policy JSON ⊢ (schedule, certificate), with import ∈ [0, cap], power and SoC bounds respected, "
        "terminal SoC ≥ initial SoC, and cost within the policy tolerance of the true optimum."
    )
    stakes = "Peak demand charges and import caps are among the largest controllable costs on a commercial site."
    expected_class = "latent"
    inputs = (
        GoalPort("load", v.RAW_LOAD, ("tabular",)),
        GoalPort("tariff", v.RAW_TARIFF, ("tabular",)),
        GoalPort("battery", v.RAW_BATTERY_SPEC),
        GoalPort("policy", v.RAW_SITE_POLICY),
    )
    outputs = (
        GoalPort("schedule", v.SCHEDULE_BATTERY),
        GoalPort("certificate", v.SCHEDULE_CERT_BATTERY),
    )
    keywords = ("battery", "peak", "shave", "shaving", "grid", "tariff", "electricity", "import", "demand", "load", "kwh", "kw", "power bill", "energy bill")
    example_prompts = (
        "Keep a factory under its grid cap and cut its power bill using a battery.",
        "Shift cheap overnight power to cover an evening demand peak.",
    )
    accent = "lavender"

    def generate_cases(self) -> list[TestCase]:
        return [_build_case(sc) for sc in SCENARIOS]

    def public_context(self, case: TestCase) -> dict[str, Any]:
        exp = case.expected
        sc = next(s for s in SCENARIOS if s["id"] == case.id)
        return {
            "load_kw": exp["true_load_kw"],
            "price_per_kwh": exp["true_price_per_kwh"],
            "peak_limit_kw": exp["policy"]["peak_limit_kw"],
            "battery": exp["battery_spec"],
            "policy": exp["policy"],
            "baseline_cost": round(exp["baseline_cost"], 2),
            "baseline_peak_kw": max(exp["true_load_kw"]),
            "missing_hours": exp["missing_hours"],
            "optimality_tolerance_pct": exp["policy"]["optimality_tolerance_pct"],
            "notes": sc.get("notes", ""),
        }

    def validate_case(self, case: TestCase, outputs: dict[str, Any]) -> CaseCheck:
        checks: list[dict[str, Any]] = []
        cex: list[str] = []
        metrics: dict[str, Any] = {}
        exp = case.expected
        load = [float(x) for x in exp["true_load_kw"]]
        price = [float(x) for x in exp["true_price_per_kwh"]]
        spec = _battery_physics(exp["battery_spec"])
        policy = exp["policy"]
        cap_limit = float(policy["peak_limit_kw"])
        tolerance = float(policy["optimality_tolerance_pct"])
        optimum = exp["milp_optimum_cost"]
        baseline_cost = float(exp["baseline_cost"])

        def finish() -> CaseCheck:
            return CaseCheck(
                case_id=case.id,
                suite=case.suite,
                passed=all(c["passed"] for c in checks) and bool(checks),
                checks=checks,
                metrics=metrics,
                counterexamples=cex,
            )

        if not isinstance(outputs, dict):
            checks.append(check("outputs_are_object", False, "plan did not return an object"))
            cex.append("Plan returned no structured output.")
            return finish()

        schedule = outputs.get("schedule")
        certificate = outputs.get("certificate")
        checks.append(check("schedule_present", isinstance(schedule, dict), "Schedule<Battery> artifact is present"))
        checks.append(check("certificate_present", isinstance(certificate, dict), "ScheduleCertificate<Battery> artifact is present"))
        if not isinstance(schedule, dict):
            cex.append("Missing schedule artifact.")
            return finish()
        setpoints = schedule.get("setpoints")
        if not isinstance(setpoints, list) or len(setpoints) != len(load):
            checks.append(check("setpoint_count", False, f"expected {len(load)} hourly setpoints"))
            cex.append(f"Schedule has {len(setpoints) if isinstance(setpoints, list) else 'no'} hourly setpoints; expected {len(load)}.")
            return finish()
        checks.append(check("setpoint_count", True, f"{len(setpoints)} hourly setpoints"))

        soc = spec["initial_soc_kwh"]
        eta_c, eta_d = spec["charge_efficiency"], spec["discharge_efficiency"]
        p_cmax, p_dmax = spec["max_charge_kw"], spec["max_discharge_kw"]
        capacity = spec["capacity_kwh"]
        violations: list[str] = []
        grid_trace: list[float] = []
        cost = 0.0
        parsed_ok = True
        for t, sp in enumerate(setpoints):
            if not isinstance(sp, dict):
                violations.append(f"Hour {t:02d}: setpoint is not an object.")
                parsed_ok = False
                continue
            c, d = sp.get("charge_kw"), sp.get("discharge_kw")
            if not _finite(c) or not _finite(d):
                violations.append(f"Hour {t:02d}: charge/discharge power is not a finite number.")
                parsed_ok = False
                continue
            c, d = float(c), float(d)
            if sp.get("hour") is not None and sp.get("hour") != t:
                violations.append(f"Hour {t:02d}: setpoint declares hour={sp.get('hour')!r}.")
            if c < -1e-6 or d < -1e-6:
                violations.append(f"Hour {t:02d}: negative power (charge={c:.3f}, discharge={d:.3f}).")
            if c > p_cmax + 1e-4:
                violations.append(f"Hour {t:02d}: charge {c:.3f} kW exceeds max {p_cmax:.1f} kW.")
            if d > p_dmax + 1e-4:
                violations.append(f"Hour {t:02d}: discharge {d:.3f} kW exceeds max {p_dmax:.1f} kW.")
            if c > 1e-6 and d > 1e-6:
                violations.append(f"Hour {t:02d}: simultaneous charge and discharge ({c:.3f} kW / {d:.3f} kW).")
            grid = load[t] + c - d
            if grid < -1e-4:
                violations.append(f"Hour {t:02d}: grid export of {-grid:.3f} kW violates the no-export rule.")
            if grid > cap_limit + 1e-4:
                violations.append(f"Hour {t:02d}: grid import {grid:.3f} kW exceeds cap {cap_limit:.1f} kW by {grid - cap_limit:.3f} kW.")
            soc = soc + c * eta_c - d / eta_d
            if soc < -1e-4:
                violations.append(f"Hour {t:02d}: state of charge {soc:.3f} kWh is below 0.")
            if soc > capacity + 1e-4:
                violations.append(f"Hour {t:02d}: state of charge {soc:.3f} kWh exceeds capacity {capacity:.1f} kWh.")
            grid_trace.append(grid)
            cost += price[t] * grid
        terminal = soc
        if terminal < spec["terminal_soc_min_kwh"] - 1e-4:
            violations.append(
                f"End of day: terminal state of charge {terminal:.3f} kWh is below the required {spec['terminal_soc_min_kwh']:.1f} kWh."
            )
        if not grid_trace:
            violations.append("No hourly grid values could be computed.")
            parsed_ok = False

        feasible_by_physics = parsed_ok and not violations
        checks.append(
            check(
                "physical_feasibility",
                feasible_by_physics,
                "all hourly power limits, import bounds, state-of-charge bounds and the terminal reserve hold" if feasible_by_physics else violations[0],
            )
        )
        for v in violations[:4]:
            cex.append(v)

        peak_grid = max(grid_trace) if grid_trace else float("nan")
        metrics.update(
            {
                "cost": round(cost, 4),
                "baseline_cost": round(baseline_cost, 4),
                "milp_optimum_cost": round(optimum, 4) if optimum is not None else None,
                "peak_grid_kw": round(peak_grid, 4) if grid_trace else None,
                "peak_limit_kw": cap_limit,
                "terminal_soc_kwh": round(terminal, 4),
                "violations": len(violations),
                "total_violations": len(violations),
                "max_grid_kw": round(max(grid_trace), 4) if grid_trace else None,
            }
        )

        # Certificate consistency: never trust the certificate, compare it to replay.
        cert_issues: list[str] = []
        if not isinstance(certificate, dict):
            cert_issues.append("Certificate artifact is missing.")
        elif certificate.get("feasible") is not True:
            cert_issues.append("Certificate does not assert feasible=true.")
        elif feasible_by_physics and grid_trace:
            if not _finite(certificate.get("cost")) or abs(float(certificate["cost"]) - cost) > 0.01 * max(1.0, abs(cost)) + 0.02:
                cert_issues.append(
                    f"Certificate cost {certificate.get('cost')!r} disagrees with replayed cost {cost:.4f}."
                )
            if not _finite(certificate.get("peak_grid_kw")) or abs(float(certificate["peak_grid_kw"]) - peak_grid) > 0.01:
                cert_issues.append(
                    f"Certificate peak {certificate.get('peak_grid_kw')!r} kW disagrees with replayed peak {peak_grid:.4f} kW."
                )
            if not _finite(certificate.get("terminal_soc_kwh")) or abs(float(certificate["terminal_soc_kwh"]) - terminal) > 0.05:
                cert_issues.append(
                    f"Certificate terminal SoC {certificate.get('terminal_soc_kwh')!r} kWh disagrees with replayed {terminal:.4f} kWh."
                )
        if not feasible_by_physics and isinstance(certificate, dict) and certificate.get("feasible") is True:
            cert_issues.append("Certificate claims feasible=true although independent replay found violations.")
        checks.append(
            check(
                "certificate_consistent",
                len(cert_issues) == 0,
                "certificate claims match independent replay" if not cert_issues else cert_issues[0],
            )
        )
        cex.extend(cert_issues[:2])

        # Optimality against the independent MILP oracle.
        opt_ok = False
        opt_issue = None
        if optimum is None:
            opt_issue = "Oracle found the scenario infeasible; cannot certify optimality."
        elif not feasible_by_physics:
            # Still report the gap for diagnosis, but optimality cannot rescue an infeasible schedule.
            gap_pct = 100.0 * (cost - optimum) / abs(optimum) if optimum else 0.0
            metrics["optimality_gap_pct"] = round(gap_pct, 4)
            opt_issue = "Schedule is not physically feasible, so optimal-cost tolerance cannot be met."
        else:
            gap_pct = 100.0 * (cost - optimum) / abs(optimum) if optimum else 0.0
            metrics["optimality_gap_pct"] = round(gap_pct, 4)
            if cost < optimum - 0.05:
                opt_issue = (
                    f"Replayed cost ${cost:.2f} is below the MILP optimum ${optimum:.2f}; this indicates a physics or accounting mismatch."
                )
            elif cost > optimum * (1.0 + tolerance / 100.0) + 0.02:
                opt_issue = (
                    f"Feasible schedule costs ${cost:.2f} vs ${optimum:.2f} optimum (+{gap_pct:.2f}%, "
                    f"allowed {tolerance:.2f}%). A cheaper feasible schedule exists."
                )
            else:
                opt_ok = True
                opt_issue = f"cost ${cost:.2f} is within {gap_pct:.2f}% of the ${optimum:.2f} MILP optimum"
        checks.append(check("optimality_vs_milp", opt_ok, opt_issue or ""))
        if not opt_ok and opt_issue and len(cex) < 5:
            cex.append(opt_issue)
        if feasible_by_physics:
            saving = baseline_cost - cost
            metrics["saving_usd"] = round(saving, 4)
            metrics["saving_pct"] = round(100.0 * saving / baseline_cost, 3) if baseline_cost else 0.0
            metrics["cost"] = round(cost, 4)
        checks.append(
            check(
                "final_answer_usable",
                feasible_by_physics and opt_ok and isinstance(certificate, dict),
                "schedule is feasible and within the declared optimality tolerance" if (feasible_by_physics and opt_ok) else "not yet a usable schedule",
            )
        )
        return finish()

    def summarize(self, checks: list[CaseCheck]) -> dict[str, Any]:
        feasible = [c for c in checks if c.metrics.get("violations") == 0]
        gaps = [c.metrics.get("optimality_gap_pct") for c in checks if c.metrics.get("optimality_gap_pct") is not None]
        savings = [c.metrics.get("saving_pct") for c in checks if c.metrics.get("saving_pct") is not None]
        return {
            "cases": len(checks),
            "feasible_cases": len(feasible),
            "worst_optimality_gap_pct": round(max(gaps), 3) if gaps else None,
            "median_optimality_gap_pct": round(float(np.median(gaps)), 3) if gaps else None,
            "mean_saving_pct": round(float(np.mean(savings)), 2) if savings else None,
            "total_violations": sum(int(c.metrics.get("violations") or 0) for c in checks),
            "primary": checks[0].metrics if checks else {},
        }

    def manual_plan(self) -> dict[str, Any]:
        return {
            "nodes": [
                {"id": "n0", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "input:load"}, "params": {}},
                {"id": "n1", "component_id": "load_profile_normalizer", "mode": "surface", "op_key": "load_profile_normalizer", "inputs": {"table": "n0:table"}, "params": {"expected_hours": 24}},
                {"id": "n2", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "input:tariff"}, "params": {}},
                {"id": "n3", "component_id": "tariff_normalizer", "mode": "surface", "op_key": "tariff_normalizer", "inputs": {"table": "n2:table"}, "params": {"expected_hours": 24}},
                {"id": "n4", "component_id": "battery_spec_loader", "mode": "surface", "op_key": "battery_spec_loader", "inputs": {"spec": "input:battery"}, "params": {}},
                {"id": "n5", "component_id": "site_policy_loader", "mode": "surface", "op_key": "site_policy_loader", "inputs": {"policy": "input:policy"}, "params": {}},
                {"id": "n6", "component_id": "battery_control_model", "mode": "surface", "op_key": "battery_control_model", "inputs": {"load": "n1:profile", "tariff": "n3:schedule", "battery": "n4:spec", "policy": "n5:policy"}, "params": {}},
                {"id": "n7", "component_id": "compile_objective_lattice", "mode": "surface", "op_key": "compile_objective_lattice", "inputs": {"problem": "n6:problem"}, "params": {}},
                {"id": "n8", "component_id": "viterbi_decode", "mode": "layered_argmin_path", "op_key": "viterbi_decode#layered_argmin_path", "inputs": {"lattice": "n7:lattice"}, "params": {}},
                {"id": "n9", "component_id": "realize_battery_schedule", "mode": "surface", "op_key": "realize_battery_schedule", "inputs": {"path": "n8:path", "problem": "n6:problem"}, "params": {}},
                {"id": "n10", "component_id": "simulate_battery", "mode": "surface", "op_key": "simulate_battery", "inputs": {"schedule": "n9:schedule", "problem": "n6:problem"}, "params": {}},
                {"id": "n11", "component_id": "certify_battery_schedule", "mode": "surface", "op_key": "certify_battery_schedule", "inputs": {"simulation": "n10:simulation"}, "params": {}},
            ],
            "outputs": {"schedule": "n9:schedule", "certificate": "n11:certificate"},
        }

    def mutants(self, case: TestCase, valid_outputs: dict[str, Any]) -> list[dict[str, Any]]:
        exp = case.expected
        spec = _battery_physics(exp["battery_spec"])
        load = exp["true_load_kw"]
        cap_limit = exp["policy"]["peak_limit_kw"]
        out: list[dict[str, Any]] = []
        out.append({"name": "unmodified reference", "outputs": copy.deepcopy(valid_outputs), "expected_pass": True})

        # 1. Cap breach at the hour where the reference schedule sits closest to the cap.
        m = copy.deepcopy(valid_outputs)
        sps = m["schedule"]["setpoints"]
        peak_hour = max(range(len(sps)), key=lambda i: load[i] + sps[i]["charge_kw"] - sps[i]["discharge_kw"])
        sps[peak_hour]["charge_kw"] = round(sps[peak_hour]["charge_kw"] + 3.0, 6)
        sps[peak_hour]["discharge_kw"] = max(0.0, round(sps[peak_hour]["discharge_kw"] - 3.0, 6))
        m["certificate"] = {**m["certificate"], "feasible": True}
        out.append({"name": "import cap breach", "outputs": m, "expected_pass": False})

        # 2. Terminal reserve shortfall: aggressively discharge in the final hour.
        m = copy.deepcopy(valid_outputs)
        sps = m["schedule"]["setpoints"]
        sps[-1]["charge_kw"] = 0.0
        sps[-1]["discharge_kw"] = round(sps[-1]["discharge_kw"] + 4.0, 6)
        out.append({"name": "terminal reserve shortfall", "outputs": m, "expected_pass": False})

        # 3. Grid export: discharge more than the site load in a low-load hour.
        m = copy.deepcopy(valid_outputs)
        sps = m["schedule"]["setpoints"]
        low_hour = int(np.argmin(load))
        sps[low_hour]["charge_kw"] = 0.0
        sps[low_hour]["discharge_kw"] = round(min(spec["max_discharge_kw"], load[low_hour] + 2.0), 6)
        out.append({"name": "grid export violation", "outputs": m, "expected_pass": False})

        # 4. Forged certificate: valid schedule with a fabricated cost.
        m = copy.deepcopy(valid_outputs)
        if isinstance(m.get("certificate"), dict):
            m["certificate"]["cost"] = round(float(m["certificate"].get("cost", 0.0)) - 25.0, 4)
            m["certificate"]["peak_grid_kw"] = round(cap_limit - 5.0, 4)
        out.append({"name": "forged certificate numbers", "outputs": m, "expected_pass": False})

        # 5. Zero-action schedule: violates the cap on peaks, or is suboptimal when feasible.
        m = copy.deepcopy(valid_outputs)
        for sp in m["schedule"]["setpoints"]:
            sp["charge_kw"] = 0.0
            sp["discharge_kw"] = 0.0
        if isinstance(m.get("certificate"), dict):
            m["certificate"]["feasible"] = True
            m["certificate"]["cost"] = round(float(exp["baseline_cost"]), 4)
        out.append({"name": "no battery action", "outputs": m, "expected_pass": False})
        return out


GOAL = EnergyGoal()
