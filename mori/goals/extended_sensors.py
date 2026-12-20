"""Extended benchmark goals: two-channel sensor diagnosis."""

from __future__ import annotations

import csv
import io
import math
from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from .extended_base import GoalSpec, plan_of

DOMAIN = "sensors"

DT = 1.0
MAX_GAP = 8.0
MAX_LAG = 10


# ---------------------------------------------------------------------------
# Independent reference oracles
# ---------------------------------------------------------------------------


def parse_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    raw = inputs["raw"]
    text = raw.get("text")
    reader = csv.DictReader(io.StringIO(text))
    fields = [f.strip() for f in (reader.fieldnames or [])]
    lookup = {f.lower(): f for f in fields}
    col_a = lookup.get("sensor_a") or lookup.get("a") or lookup.get("channel_a")
    col_b = lookup.get("sensor_b") or lookup.get("b") or lookup.get("channel_b")
    points: list[tuple[float, float | None, float | None]] = []
    for raw_row in reader:
        row = {str(k).strip(): val for k, val in raw_row.items() if k is not None}
        if not any((val or "").strip() for val in row.values()):
            continue
        ts = float(str(row[lookup["timestamp"]]).strip())

        def parse_channel(key: str) -> float | None:
            val = str(row.get(key, "") or "").strip()
            if val == "" or val.lower() in ("na", "n/a", "nan", "null"):
                return None
            try:
                return float(val)
            except ValueError:
                return None

        a, b = parse_channel(col_a), parse_channel(col_b)
        if a is not None and not math.isfinite(a):
            a = None
        if b is not None and not math.isfinite(b):
            b = None
        points.append((ts, a, b))
    points.sort(key=lambda p: p[0])
    timestamps = [p[0] for p in points]
    return {
        "log": {
            "timestamps": timestamps,
            "sensor_a": [p[1] for p in points],
            "sensor_b": [p[2] for p in points],
            "n_raw": len(points),
            "columns": [col_a, col_b],
        }
    }


def resample_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    log = inputs["log"]
    t = np.asarray(log.get("timestamps"), dtype=float)
    dt, max_gap_s = DT, MAX_GAP
    t0 = float(math.floor(t[0] / dt) * dt)
    n = int(math.floor((t[-1] - t0) / dt + 1e-9)) + 1
    grid = t0 + dt * np.arange(n)
    out: dict[str, Any] = {"dt": dt, "t0": t0, "n": n, "n_raw": int(t.size)}
    interpolated = 0
    for key in ("sensor_a", "sensor_b"):
        vals = log[key]
        known_idx = [i for i, val in enumerate(vals) if val is not None]
        tk = t[known_idx]
        vk = np.asarray([float(vals[i]) for i in known_idx], dtype=float)
        resampled = np.interp(grid, tk, vk)
        out[key] = resampled.tolist()
        missing_raw = int(
            np.sum(
                [
                    1
                    for i in range(int(math.floor((t[-1] - t0) / dt)) + 1)
                    if not np.any(np.isclose(t, t0 + i * dt, atol=1e-6))
                ]
            )
        )
        interpolated += missing_raw
    aligned = {
        **out,
        "interpolated_samples": interpolated,
        "max_gap_s": max_gap_s,
        "regular_grid": True,
    }
    return {"aligned": aligned}


def detrend_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    data = inputs["aligned"]
    n = int(data["n"])
    x = np.arange(n, dtype=float)
    out: dict[str, Any] = {"dt": float(data["dt"]), "t0": float(data["t0"]), "n": n}
    trends: dict[str, float] = {}
    for key in ("sensor_a", "sensor_b"):
        y = np.asarray(data[key], dtype=float)
        slope, intercept = np.polyfit(x, y, 1)
        out[key] = (y - (slope * x + intercept)).tolist()
        trends[f"{key}_slope_per_sample"] = float(slope)
        trends[f"{key}_intercept"] = float(intercept)
    return {"detrended": {**out, "trends": trends}}


def zscore_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    data = inputs["detrended"]
    n = int(data["n"])
    out: dict[str, Any] = {"dt": float(data["dt"]), "t0": float(data["t0"]), "n": n}
    for key in ("sensor_a", "sensor_b"):
        y = np.asarray(data[key], dtype=float)
        std = float(y.std())
        out[key] = ((y - y.mean()) / std).tolist()
        out[f"{key}_std"] = std
    return {"normalized": {**out, "normalized": True}}


def _corr_at_lag(a: np.ndarray, b: np.ndarray, lag: int) -> float:
    n = a.size
    if abs(lag) >= n - 2:
        return 0.0
    if lag >= 0:
        x, y = a[: n - lag], b[lag:]
    else:
        x, y = a[-lag:], b[: n + lag]
    if x.size < 3:
        return 0.0
    xc = x - x.mean()
    yc = y - y.mean()
    denom = float(np.sqrt(np.dot(xc, xc) * np.dot(yc, yc)))
    if denom <= 1e-15:
        return 0.0
    return float(np.dot(xc, yc) / denom)


def _scan(a: np.ndarray, b: np.ndarray, max_lag: int) -> tuple[list[int], list[float], int, float]:
    lags = list(range(-max_lag, max_lag + 1))
    corrs = [_corr_at_lag(a, b, lag) for lag in lags]
    best_idx = int(np.argmax([abs(c) for c in corrs]))
    return lags, corrs, lags[best_idx], corrs[best_idx]


def scan_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    data = inputs["normalized"]
    a = np.asarray(data["sensor_a"], dtype=float)
    b = np.asarray(data["sensor_b"], dtype=float)
    n = int(data["n"])
    lags, corrs, best_lag, signed_best = _scan(a, b, MAX_LAG)
    return {
        "scan": {
            "lags": lags,
            "correlations": corrs,
            "best_lag": int(best_lag),
            "best_corr": float(signed_best),
            "max_abs_corr": float(abs(signed_best)),
            "max_lag_steps": MAX_LAG,
            "n": n,
            "dt": float(data["dt"]),
        }
    }


def coupling_evidence_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    data = inputs["normalized"]
    scan = inputs["scan"]
    a = np.asarray(data["sensor_a"], dtype=float)
    b = np.asarray(data["sensor_b"], dtype=float)
    n = int(data["n"])
    observed = float(scan["max_abs_corr"])
    permutations, seed = 249, 1729
    rng = np.random.default_rng(seed)
    guard = max(1, n // 8)
    lo, hi = guard, n - guard
    shifts = rng.integers(lo, hi, size=permutations)
    null_max = np.empty(permutations, dtype=float)
    for k, shift in enumerate(shifts):
        rolled = np.roll(b, int(shift))
        null_max[k] = max(abs(_corr_at_lag(a, rolled, lag)) for lag in range(-MAX_LAG, MAX_LAG + 1))
    exceed = int(np.sum(null_max >= observed - 1e-12))
    p_value = (1.0 + exceed) / (permutations + 1.0)
    return {
        "evidence": {
            "p_value": float(p_value),
            "observed_stat": float(observed),
            "observed_corr": float(scan["best_corr"]),
            "lag_samples": int(scan["best_lag"]),
            "dt": float(data["dt"]),
            "null_mean": float(null_max.mean()),
            "null_q95": float(np.quantile(null_max, 0.95)),
            "null_max": float(null_max.max()),
            "permutations": permutations,
            "seed": seed,
            "exceedances": exceed,
            "method": "circular-shift surrogate test (max-|r| over scanned lags)",
            "guard_samples": int(guard),
        }
    }


def report_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    ev = inputs["evidence"]
    scan = inputs["scan"]
    alpha, min_effect = 0.004, 0.2
    p = float(ev["p_value"])
    effect = float(ev["observed_stat"])
    coupled = (p <= alpha) and (effect >= min_effect)
    lag = int(ev["lag_samples"])
    dt = float(ev["dt"])
    report = {
        "decision": "coupled" if coupled else "not_coupled",
        "is_coupled": bool(coupled),
        "lag_samples": lag if coupled else None,
        "lag_seconds": lag * dt if coupled else None,
        "signed_lag": int(scan["best_lag"]) if coupled else None,
        "observed_corr": float(ev["observed_corr"]),
        "max_abs_corr": effect,
        "p_value": p,
        "alpha": alpha,
        "min_effect": min_effect,
        "confidence": 1.0 - p,
        "method": "surrogate-calibrated lagged cross-correlation",
        "evidence": {
            "null_q95": ev["null_q95"],
            "null_mean": ev["null_mean"],
            "permutations": ev["permutations"],
        },
        "limitations": [
            "detects linear lagged coupling within +/- max_lag_steps",
            "a non-coupled decision means no evidence at the chosen alpha, not proof of independence",
        ],
    }
    return {"report": report}


# ---- composite oracles for multi-stage goals ------------------------------


def resample_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    return resample_ref(parse_ref(inputs))


def detrend_zscore_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    aligned = resample_ref(parse_ref(inputs))
    detrended = detrend_ref(aligned)
    return zscore_ref(detrended)


def scan_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    norm = detrend_zscore_ref(inputs)
    return scan_ref(norm)


def coupling_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    norm = detrend_zscore_ref(inputs)
    scan = scan_ref(norm)
    evidence = coupling_evidence_ref({"normalized": norm["normalized"], "scan": scan["scan"]})
    report = report_ref({"evidence": evidence["evidence"], "scan": scan["scan"]})
    return {"evidence": evidence["evidence"], "report": report["report"]}


# ---------------------------------------------------------------------------
# Deterministic generators
# ---------------------------------------------------------------------------


def _sensor_raw(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 58 + 2 * (variant % 3) + (2 if suite == "adversarial" else 0)
    t = 0.2 + 0.1 * (variant % 4) + np.cumsum(1.0 + rng.uniform(-0.08, 0.08, size=n))
    t = np.round(t, 4)
    if len(set(t.tolist())) != n:
        t = np.round(np.arange(n, dtype=float) + 0.25 + 0.1 * (variant % 4), 4)

    # Smooth periodic base with mild drift and noise.
    period = 13.0 + 0.7 * (variant % 3)
    phase = rng.uniform(0.0, 2.0)
    a = 8.0 + 0.05 * t + 2.4 * np.sin(2 * np.pi * (t - phase) / period) + 0.5 * np.cos(2 * np.pi * t / 5.3)
    a = a + rng.normal(0.0, 0.3, size=n)

    mode = (variant + len(suite)) % 4
    if mode in (0, 1):
        lag = [2, 3][variant % 2]
        b_signal = np.interp(t - lag, t, a)  # shifted copy of channel A
        b = 1.2 * b_signal + 3.0 + rng.normal(0.0, 0.35, size=n)
    elif mode == 2:
        b = 6.0 - 0.03 * t + 2.0 * np.sin(2 * np.pi * (t + 1.7) / (period + 2.0))
        b = b + rng.normal(0.0, 0.6, size=n)
    else:
        b = 4.0 + 1.5 * np.sin(2 * np.pi * t / 19.0) + rng.normal(0.0, 1.2, size=n)

    a = np.round(a, 4)
    b = np.round(b, 4)

    missing_tokens = ["", "NA", "n/a", "nan", "null", "inf"]
    a_cells = [f"{x:.4f}" for x in a]
    b_cells = [f"{x:.4f}" for x in b]
    k_a = 2 + (variant % 3)
    k_b = 2 + ((variant + 1) % 3)
    positions_a = rng.choice(np.arange(2, n - 2), size=k_a, replace=False)
    positions_b = rng.choice(np.arange(2, n - 2), size=k_b, replace=False)
    for pos in positions_a:
        a_cells[int(pos)] = missing_tokens[int(rng.integers(0, len(missing_tokens)))]
    for pos in positions_b:
        b_cells[int(pos)] = missing_tokens[int(rng.integers(0, len(missing_tokens)))]

    alias = suite in ("heldout", "adversarial") and variant % 2 == 1
    if alias:
        header = ["timestamp", "channel_a", "channel_b"]
    else:
        header = ["timestamp", "sensor_a", "sensor_b"]

    order = list(range(n))
    if suite in ("heldout", "adversarial") and variant % 3 == 2:
        order = rng.permutation(n).tolist()
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    for idx in order:
        if suite == "adversarial" and idx == 3:
            writer.writerow(["", "", ""])
        writer.writerow([f"{t[idx]:.4f}", a_cells[idx], b_cells[idx]])
    text = buf.getvalue()
    return {
        "inputs": {"raw": {"text": text, "filename": f"{suite}_{variant}_sensor.csv"}},
        "title": f"Two-channel sensor log ({suite} #{variant + 1})",
        "notes": "Jittered timestamps, blank or sentinel missing cells and an occasional unsorted record are normalised before resampling.",
    }


# ---------------------------------------------------------------------------
# Goal specs
# ---------------------------------------------------------------------------


def _sensor_specs() -> list[GoalSpec]:
    common = dict(family="Sensors", domain=DOMAIN, accent="emerald")
    raw_in = (GoalPort("raw", v.RAW_SENSOR),)

    def parse_step() -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("sensor_log_parser", "surface", "sensor_log_parser", {"raw": "input:raw"}, {})

    def resample_step(src: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("sensor_resampler", "surface", "sensor_resampler", {"log": src}, {})

    def detrend_step(src: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("sensor_linear_detrend", "surface", "sensor_linear_detrend", {"aligned": src}, {})

    def zscore_step(src: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("sensor_zscore", "surface", "sensor_zscore", {"detrended": src}, {})

    def scan_step(src: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("cross_correlate_sensors", "surface", "cross_correlate_sensors", {"normalized": src}, {})

    return [
        GoalSpec(
            id="sensor_log_parse",
            title="Parse an irregular two-channel sensor log",
            short_title="Sensor log parsing",
            question="Parse this timestamped two-channel CSV into sorted series with missing samples preserved as nulls.",
            summary="Read timestamp, sensor_a and sensor_b (or accepted aliases), map blanks and sentinel tokens to null, drop blank rows and sort by strictly increasing timestamp.",
            formal_statement="∃ log ∈ SensorLog : RawCSV<SensorRow> ⊢ log, with sorted unique timestamps, parsed finite channel values and nulls preserved.",
            stakes="Out-of-order records and sentinel blanks silently corrupt every downstream lag and surrogate calculation unless parsed explicitly.",
            expected_class="composed",
            inputs=raw_in,
            outputs=(GoalPort("log", v.SENSOR_LOG, ("parsed_sensor_log",)),),
            keywords=("sensor", "parse", "timestamp", "missing", "log", "csv"),
            example_prompts=("Parse this irregular two-channel sensor log.",),
            plan=plan_of([parse_step()], {"log": "n0:log"}),
            generate=_sensor_raw,
            oracle=parse_ref,
            tags=("sensors", "ingest"),
            **common,
        ),
        GoalSpec(
            id="sensor_resample_align",
            title="Resample both sensor channels onto a uniform one-second grid",
            short_title="Sensor resampling",
            question="Align these jittered sensor channels onto a regular grid without hiding large gaps.",
            summary="Sort and parse the raw log, then linearly interpolate both channels onto a one-second grid anchored at floor(t0), rejecting gaps above eight seconds.",
            formal_statement="∃ aligned ∈ AlignedSensorLog : RawCSV<SensorRow> ⊢ aligned, with equal-length finite channels on a regular dt = 1.0 grid and no gap above 8 s.",
            stakes="Lag scans and correlations assume uniform sampling; unaligned timestamps create spurious lead-lag estimates.",
            expected_class="composed",
            inputs=raw_in,
            outputs=(GoalPort("aligned", v.ALIGNED_SENSOR, ("uniform_grid", "gap_free")),),
            keywords=("resample", "align", "uniform grid", "interpolate", "sensor", "gap"),
            example_prompts=("Resample both sensor channels onto a one-second grid.",),
            plan=plan_of(
                [parse_step(), resample_step("n0:log")],
                {"aligned": "n1:aligned"},
            ),
            generate=_sensor_raw,
            oracle=resample_goal_ref,
            tags=("sensors", "align"),
            **common,
        ),
        GoalSpec(
            id="sensor_detrend_zscore",
            title="Detrend and standardise both aligned sensor channels",
            short_title="Detrend and z-score channels",
            question="Remove linear drift from both channels and standardise them to unit variance.",
            summary="Parse, resample, remove an independent least-squares linear trend per channel, then z-score each residual channel with population standard deviation.",
            formal_statement="∃ normalized ∈ NormalizedSensorLog : RawCSV<SensorRow> ⊢ normalized, with per-channel zero linear slope, mean 0 and population std 1.",
            stakes="Raw drift inflates correlations; detrending and standardising isolate genuine coupling from slow shared trends.",
            expected_class="composed",
            inputs=raw_in,
            outputs=(GoalPort("normalized", v.NORMALIZED_SENSOR, ("normalized_channels",)),),
            keywords=("detrend", "zscore", "standardize", "sensor", "normalize", "drift"),
            example_prompts=("Detrend and normalise both sensor channels.",),
            plan=plan_of(
                [
                    parse_step(),
                    resample_step("n0:log"),
                    detrend_step("n1:aligned"),
                    zscore_step("n2:detrended"),
                ],
                {"normalized": "n3:normalized"},
            ),
            generate=_sensor_raw,
            oracle=detrend_zscore_ref,
            tags=("sensors", "normalize"),
            **common,
        ),
        GoalSpec(
            id="sensor_lag_scan",
            title="Scan lagged cross-correlations between normalised sensor channels",
            short_title="Sensor lag scan",
            question="At what lag do these two normalised channels correlate most strongly?",
            summary="Parse, align, detrend and normalise the channels, then compute Pearson correlation at every integer lag from -10 to +10 and report the largest absolute correlation.",
            formal_statement="∃ scan ∈ CorrelationScan : RawCSV<SensorRow> ⊢ scan, with lag coverage [-10, 10], peak lag attaining maximum |r| and signed peak correlation.",
            stakes="Lead-lag estimates locate the direction and delay of coupling between two noisy signals.",
            expected_class="composed",
            inputs=raw_in,
            outputs=(GoalPort("scan", v.CORRELATION_SCAN, ("lag_scan",)),),
            keywords=("cross correlation", "lag", "scan", "sensor", "lead", "delay"),
            example_prompts=("Scan lags between the normalised sensor channels.",),
            plan=plan_of(
                [
                    parse_step(),
                    resample_step("n0:log"),
                    detrend_step("n1:aligned"),
                    zscore_step("n2:detrended"),
                    scan_step("n3:normalized"),
                ],
                {"scan": "n4:scan"},
            ),
            generate=_sensor_raw,
            oracle=scan_goal_ref,
            tags=("sensors", "correlation"),
            **common,
        ),
        GoalSpec(
            id="sensor_coupling_evidence",
            title="Calibrate sensor coupling with a circular-shift surrogate test and report",
            short_title="Surrogate coupling report",
            question="Is the observed peak lagged correlation stronger than chance alignment of the same waveforms?",
            summary="Run the full preprocessing chain, compute the lag scan, calibrate the peak against 249 circular-shift surrogates and compose a bounded coupling decision report.",
            formal_statement="∃ evidence ∈ CouplingEvidence, report ∈ CouplingDiagnosis<Sensor> : RawCSV<SensorRow> ⊢ (evidence, report), with p = (1 + exceedances)/(B + 1) and decision coupled iff p <= 0.004 and max|r| >= 0.2.",
            stakes="Scanning many lags inflates peak correlation under independence; surrogate calibration prevents false coupling claims.",
            expected_class="composed",
            inputs=raw_in,
            outputs=(
                GoalPort("evidence", v.COUPLING_EVIDENCE, ("surrogate_p_value", "lag_evidence")),
                GoalPort("report", v.COUPLING_DIAGNOSIS, ("coupling_diagnosis",)),
            ),
            keywords=("coupling", "surrogate", "circular shift", "significance", "sensor", "lag"),
            example_prompts=("Test whether these sensor channels are genuinely coupled and report the lag.",),
            plan=plan_of(
                [
                    parse_step(),
                    resample_step("n0:log"),
                    detrend_step("n1:aligned"),
                    zscore_step("n2:detrended"),
                    scan_step("n3:normalized"),
                    (
                        "circular_shift_coupling_test",
                        "surface",
                        "circular_shift_coupling_test",
                        {"normalized": "n3:normalized", "scan": "n4:scan"},
                        {},
                    ),
                    (
                        "compose_coupling_report",
                        "surface",
                        "compose_coupling_report",
                        {"evidence": "n5:evidence", "scan": "n4:scan"},
                        {},
                    ),
                ],
                {"evidence": "n5:evidence", "report": "n6:report"},
            ),
            generate=_sensor_raw,
            oracle=coupling_goal_ref,
            tags=("sensors", "surrogate", "report"),
            **common,
        ),
    ]


SPECS: list[GoalSpec] = _sensor_specs()

__all__ = [
    "SPECS",
    "parse_ref",
    "resample_ref",
    "detrend_ref",
    "zscore_ref",
    "scan_ref",
    "coupling_evidence_ref",
    "report_ref",
]
