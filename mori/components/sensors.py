"""Sensor pack: coupling diagnosis between two noisy channels."""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ..core import REGISTRY, ComponentSpec, Port, PreconditionError
from ..vocab import (
    ALIGNED_SENSOR,
    CORRELATION_SCAN,
    COUPLING_DIAGNOSIS,
    COUPLING_EVIDENCE,
    DETRENDED_SENSOR,
    NORMALIZED_SENSOR,
    RAW_SENSOR,
    SENSOR_LOG,
)
from ._util import ensure_dict, ensure_number, jsonable, require


# ---------------------------------------------------------------------------
# Ingestion and preprocessing
# ---------------------------------------------------------------------------


def sensor_log_parser(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    raw = ensure_dict(inputs["raw"], "raw sensor CSV")
    text = raw.get("text")
    require(isinstance(text, str) and text.strip(), "raw sensor artifact has no text")
    import csv
    import io

    reader = csv.DictReader(io.StringIO(text))
    fields = [f.strip() for f in (reader.fieldnames or [])]
    require(fields, "sensor CSV has no header")
    lookup = {f.lower(): f for f in fields}
    require("timestamp" in lookup, "sensor CSV needs a timestamp column")
    col_a = lookup.get("sensor_a") or lookup.get("a") or lookup.get("channel_a")
    col_b = lookup.get("sensor_b") or lookup.get("b") or lookup.get("channel_b")
    require(col_a is not None and col_b is not None, "sensor CSV needs sensor_a and sensor_b columns")
    points: list[tuple[float, float | None, float | None]] = []
    for raw_row in reader:
        row = {str(k).strip(): v for k, v in raw_row.items() if k is not None}
        if not any((v or "").strip() for v in row.values()):
            continue
        try:
            ts = float(str(row[lookup["timestamp"]]).strip())
        except (TypeError, ValueError) as exc:
            raise PreconditionError(f"invalid timestamp {row.get(lookup['timestamp'])!r}") from exc

        def _parse_channel(key: str) -> float | None:
            val = str(row.get(key, "") or "").strip()
            if val == "" or val.lower() in ("na", "n/a", "nan", "null"):
                return None
            try:
                return float(val)
            except ValueError as exc:
                raise PreconditionError(f"invalid sensor value {val!r}") from exc

        a, b = _parse_channel(col_a), _parse_channel(col_b)
        if a is not None and not math.isfinite(a):
            a = None
        if b is not None and not math.isfinite(b):
            b = None
        require(ts == ts and math.isfinite(ts), "timestamp must be finite")
        points.append((ts, a, b))
    require(len(points) >= 4, "sensor log needs at least four rows")
    points.sort(key=lambda p: p[0])
    timestamps = [p[0] for p in points]
    require(len(set(timestamps)) == len(timestamps), "sensor log has duplicate timestamps")
    return {
        "log": {
            "timestamps": timestamps,
            "sensor_a": [p[1] for p in points],
            "sensor_b": [p[2] for p in points],
            "n_raw": len(points),
            "columns": [col_a, col_b],
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="sensor_log_parser",
        name="Sensor Log Parser",
        family="Sensors",
        stage="ingest",
        summary="Parse timestamped two-channel sensor rows, keep blanks as missing and sort by time.",
        inputs=(Port("raw", RAW_SENSOR, "RawCSV<SensorRow> with timestamp, sensor_a, sensor_b"),),
        outputs=(
            Port(
                "log",
                SENSOR_LOG,
                "SensorLog: sorted timestamps and raw channels with nulls preserved",
                provides=("parsed_sensor_log",),
            ),
        ),
        effects=("parsed_sensor_log",),
        contribution="turns raw two-channel logs into sorted timestamped observations",
        preconditions=("columns timestamp, sensor_a, sensor_b", "unique finite timestamps"),
        postconditions=("timestamps strictly increasing", "blank channels stay null",),
        constraints=("two channels only", "no unit conversion"),
        cost_units=0.8,
        latency_ms=0.6,
        reliability=0.997,
        failure_modes=("non-numeric timestamps", "duplicate timestamps", "missing channel columns"),
        verification=("unit tests for order, blanks and malformed rows",),
        callable=sensor_log_parser,
        tags=("sensors", "ingest"),
    )
)


def sensor_resampler(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    log = ensure_dict(inputs["log"], "sensor log")
    t = np.asarray(log.get("timestamps"), dtype=float)
    require(t.ndim == 1 and t.size >= 4, "sensor log has too few timestamps")
    require(np.all(np.diff(t) > 0), "timestamps must be strictly increasing")
    dt = float(params.get("dt", 1.0))
    max_gap_s = float(params.get("max_gap_s", 8.0))
    require(dt > 0 and max_gap_s >= dt, "invalid resampling parameters")
    t0 = float(math.floor(t[0] / dt) * dt)
    n = int(math.floor((t[-1] - t0) / dt + 1e-9)) + 1
    require(n >= 8, "resampled series is too short")
    grid = t0 + dt * np.arange(n)
    out: dict[str, Any] = {"dt": dt, "t0": t0, "n": n, "n_raw": int(t.size)}
    interpolated = 0
    for key in ("sensor_a", "sensor_b"):
        vals = log.get(key)
        require(isinstance(vals, list) and len(vals) == t.size, f"{key} length mismatch")
        known_idx = [i for i, v in enumerate(vals) if v is not None]
        require(len(known_idx) >= 3, f"{key} has fewer than three valid samples")
        tk = t[known_idx]
        vk = np.asarray([float(vals[i]) for i in known_idx], dtype=float)
        gaps = np.diff(tk)
        require(float(gaps.max()) <= max_gap_s + 1e-9, f"{key} has a gap of {float(gaps.max()):.1f}s, above {max_gap_s}s")
        resampled = np.interp(grid, tk, vk)
        out[key] = resampled.tolist()
        # count raw samples that were missing relative to a perfect dt grid
        missing_raw = int(np.sum([1 for i in range(int(math.floor((t[-1] - t0) / dt)) + 1) if not np.any(np.isclose(t, t0 + i * dt, atol=1e-6))]))
        interpolated += missing_raw
    return {
        "aligned": {
            **out,
            "interpolated_samples": interpolated,
            "max_gap_s": max_gap_s,
            "regular_grid": True,
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="sensor_resampler",
        name="Sensor Resampler",
        family="Sensors",
        stage="shape",
        summary="Resample two jittered channels onto a uniform dt grid with linear interpolation; refuse large gaps.",
        inputs=(Port("log", SENSOR_LOG, "Parsed sensor log"),),
        outputs=(
            Port(
                "aligned",
                ALIGNED_SENSOR,
                "AlignedSensorLog: uniform grid, linear interpolation, no nulls",
                provides=("uniform_grid", "gap_free"),
            ),
        ),
        effects=("uniform_sensor_streams",),
        contribution="aligns both channels onto a common uniform time grid and fills short gaps",
        preconditions=("strictly increasing timestamps", "largest valid gap <= max_gap_s", "at least three valid samples per channel"),
        postconditions=("equal-length finite channels on a uniform grid",),
        constraints=("linear interpolation", "dt = 1.0 s by default", "gaps above max_gap_s are rejected, not hidden"),
        cost_units=1.0,
        latency_ms=0.8,
        reliability=0.996,
        failure_modes=("large sensor outage", "too few valid samples"),
        verification=("tone-recovery tests after resampling",),
        callable=sensor_resampler,
        params={"dt": 1.0, "max_gap_s": 8.0},
        tags=("sensors", "shape"),
    )
)


def sensor_linear_detrend(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["aligned"], "aligned sensor log")
    n = int(data["n"])
    x = np.arange(n, dtype=float)
    out: dict[str, Any] = {"dt": float(data["dt"]), "t0": float(data["t0"]), "n": n}
    trends: dict[str, float] = {}
    for key in ("sensor_a", "sensor_b"):
        y = np.asarray(data[key], dtype=float)
        require(y.size == n and np.all(np.isfinite(y)), f"{key} must be finite and aligned")
        slope, intercept = np.polyfit(x, y, 1)
        out[key] = (y - (slope * x + intercept)).tolist()
        trends[f"{key}_slope_per_sample"] = float(slope)
        trends[f"{key}_intercept"] = float(intercept)
    return {"detrended": {**out, "trends": trends}}


REGISTRY.register(
    ComponentSpec(
        id="sensor_linear_detrend",
        name="Linear Detrender",
        family="Sensors",
        stage="shape",
        summary="Remove an independent least-squares linear trend from each aligned channel.",
        inputs=(Port("aligned", ALIGNED_SENSOR, "Uniform aligned sensor channels", requires=("uniform_grid", "gap_free")),),
        outputs=(
            Port(
                "detrended",
                DETRENDED_SENSOR,
                "DetrendedSensorLog: zero-mean-per-channel linear residuals",
                provides=("detrended_channels",),
            ),
        ),
        effects=("detrended_sensor_streams",),
        contribution="removes slow drift that would otherwise inflate raw correlations",
        preconditions=("uniform finite channels of equal length",),
        postconditions=("each channel has zero linear slope",),
        constraints=("linear drift only", "removes any genuine linear trend in the signal"),
        cost_units=0.6,
        latency_ms=0.3,
        failure_modes=("non-linear drift remains",),
        verification=("slope-of-residual test",),
        callable=sensor_linear_detrend,
        tags=("sensors", "shape"),
    )
)


def sensor_zscore(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["detrended"], "detrended channels")
    n = int(data["n"])
    out: dict[str, Any] = {"dt": float(data["dt"]), "t0": float(data["t0"]), "n": n}
    for key in ("sensor_a", "sensor_b"):
        y = np.asarray(data[key], dtype=float)
        require(y.size == n and np.all(np.isfinite(y)), f"{key} must be finite and aligned")
        std = float(y.std())
        require(std > 1e-9, f"{key} is constant after detrending; correlation is undefined")
        out[key] = ((y - y.mean()) / std).tolist()
        out[f"{key}_std"] = std
    return {"normalized": {**out, "normalized": True}}


REGISTRY.register(
    ComponentSpec(
        id="sensor_zscore",
        name="Channel Z-Scorer",
        family="Sensors",
        stage="shape",
        summary="Standardise both detrended channels to zero mean and unit population standard deviation.",
        inputs=(Port("detrended", DETRENDED_SENSOR, "Detrended sensor channels", requires=("detrended_channels",)),),
        outputs=(
            Port(
                "normalized",
                NORMALIZED_SENSOR,
                "NormalizedSensorLog: dimensionless channels",
                provides=("normalized_channels",),
            ),
        ),
        effects=("normalized_sensor_streams",),
        contribution="puts both channels on a dimensionless scale so correlation is meaningful",
        preconditions=("finite channels with non-zero variance",),
        postconditions=("each channel has mean 0 and population std 1",),
        constraints=("constant channels raise instead of producing silent zeros",),
        cost_units=0.6,
        latency_ms=0.2,
        failure_modes=("constant channel",),
        verification=("moments test",),
        callable=sensor_zscore,
        tags=("sensors", "shape"),
    )
)


# ---------------------------------------------------------------------------
# Correlation and surrogate test
# ---------------------------------------------------------------------------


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


def cross_correlate_sensors(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["normalized"], "normalized sensor log")
    a = np.asarray(data["sensor_a"], dtype=float)
    b = np.asarray(data["sensor_b"], dtype=float)
    n = int(data["n"])
    require(a.size == b.size == n and n >= 12, "normalized channels must be aligned and long enough")
    require(np.all(np.isfinite(a)) and np.all(np.isfinite(b)), "channels must be finite")
    max_lag = int(params.get("max_lag_steps", 10))
    require(1 <= max_lag <= max(1, (n - 6) // 4), "max_lag_steps out of range for series length")
    lags, corrs, best_lag, signed_best = _scan(a, b, max_lag)
    best_idx = lags.index(best_lag)
    return {
        "scan": {
            "lags": lags,
            "correlations": corrs,
            "best_lag": int(best_lag),
            "best_corr": float(signed_best),
            "max_abs_corr": float(abs(signed_best)),
            "max_lag_steps": max_lag,
            "n": n,
            "dt": float(data["dt"]),
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="cross_correlate_sensors",
        name="Cross-Correlation Scan",
        family="Sensors",
        stage="infer",
        summary="Scan Pearson correlation over lags from -L to +L and return the lag with largest absolute correlation.",
        inputs=(Port("normalized", NORMALIZED_SENSOR, "Normalized aligned channels", requires=("normalized_channels",)),),
        outputs=(
            Port(
                "scan",
                CORRELATION_SCAN,
                "CorrelationScan: lags, correlations, best lag and peak correlation",
                provides=("lag_scan",),
            ),
        ),
        effects=("lagged_correlation_scan",),
        contribution="measures the strongest lagged linear association between the two channels",
        preconditions=("aligned normalized channels of length at least 12", "max lag smaller than overlap guard"),
        postconditions=("scan covers every integer lag in [-L, L]", "reported lag attains maximum absolute correlation",),
        constraints=("Pearson correlation on overlap windows", "linear association only"),
        cost_units=1.2,
        latency_ms=0.9,
        reliability=0.997,
        failure_modes=("non-linear coupling is invisible", "short series inflate variance"),
        verification=("lag recovery test on shifted noisy waves",),
        callable=cross_correlate_sensors,
        params={"max_lag_steps": 10},
        tags=("sensors", "correlation"),
    )
)


def circular_shift_coupling_test(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["normalized"], "normalized sensor log")
    scan = ensure_dict(inputs["scan"], "correlation scan")
    a = np.asarray(data["sensor_a"], dtype=float)
    b = np.asarray(data["sensor_b"], dtype=float)
    n = int(data["n"])
    require(a.size == b.size == n and n >= 12, "normalized channels must be aligned")
    max_lag = int(scan["max_lag_steps"])
    require(int(scan["n"]) == n, "scan and series lengths disagree")
    observed = float(scan["max_abs_corr"])
    lags, corrs, best_lag, signed_best = _scan(a, b, max_lag)
    require(abs(signed_best - float(scan["best_corr"])) <= 1e-9, "scan does not match the supplied series")
    permutations = int(params.get("permutations", 249))
    seed = int(params.get("seed", 1729))
    require(permutations >= 39, "at least 39 permutations are required")
    rng = np.random.default_rng(seed)
    guard = max(1, n // 8)
    lo, hi = guard, n - guard
    require(hi > lo, "series is too short for circular-shift surrogates")
    shifts = rng.integers(lo, hi, size=permutations)
    null_max = np.empty(permutations, dtype=float)
    for k, shift in enumerate(shifts):
        rolled = np.roll(b, int(shift))
        null_max[k] = max(abs(_corr_at_lag(a, rolled, lag)) for lag in range(-max_lag, max_lag + 1))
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


REGISTRY.register(
    ComponentSpec(
        id="circular_shift_coupling_test",
        name="Circular-Shift Coupling Test",
        family="Sensors",
        stage="verify",
        summary="Calibrate the observed peak cross-correlation against circular-shift surrogates that preserve each channel's waveform and autocorrelation.",
        inputs=(
            Port("normalized", NORMALIZED_SENSOR, "Normalized aligned channels", requires=("normalized_channels",)),
            Port("scan", CORRELATION_SCAN, "Observed cross-correlation scan", requires=("lag_scan",)),
        ),
        outputs=(
            Port(
                "evidence",
                COUPLING_EVIDENCE,
                "CouplingEvidence: surrogate p-value, null quantiles, lag and effect size",
                provides=("surrogate_p_value", "lag_evidence"),
            ),
        ),
        effects=("calibrated_coupling_evidence",),
        contribution="tests whether the observed lagged coupling is stronger than chance alignment of the same waveforms",
        preconditions=("normalized channels and matching scan", "at least 39 permutations"),
        postconditions=("p-value lies in [1/(B+1), 1]", "surrogates never inspect case labels",),
        constraints=("circular shifts preserve autocorrelation but assume stationarity over the window", "linear correlation statistic"),
        cost_units=3.0,
        latency_ms=14.0,
        reliability=0.994,
        failure_modes=("non-stationary or transient coupling can be diluted", "short records give a coarse p-value grid", "nonlinear dependence is missed"),
        verification=("null calibration simulations (uniform p-values under independence)", "known-lag recovery tests",),
        callable=circular_shift_coupling_test,
        params={"permutations": 249, "seed": 1729},
        tags=("sensors", "statistics", "surrogate"),
    )
)


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------


def compose_coupling_report(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    ev = ensure_dict(inputs["evidence"], "coupling evidence")
    scan = ensure_dict(inputs["scan"], "correlation scan")
    alpha = float(params.get("alpha", 0.004))
    min_effect = float(params.get("min_effect", 0.2))
    require(0 < alpha < 0.5 and 0 <= min_effect < 1, "invalid report thresholds")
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


REGISTRY.register(
    ComponentSpec(
        id="compose_coupling_report",
        name="Coupling Report Composer",
        family="Sensors",
        stage="report",
        summary="Decide coupled or not from surrogate p-value and effect size, and report lag, correlation and uncertainty.",
        inputs=(
            Port("evidence", COUPLING_EVIDENCE, "Surrogate test evidence"),
            Port("scan", CORRELATION_SCAN, "Lag scan for signed lag and extra context"),
        ),
        outputs=(
            Port(
                "report",
                COUPLING_DIAGNOSIS,
                "CouplingDiagnosis<Sensor>: decision, lag, effect, p-value and limitations",
                provides=("coupling_diagnosis",),
            ),
        ),
        effects=("coupling_diagnosis",),
        contribution="turns calibrated evidence into a bounded coupling decision and lag estimate",
        preconditions=("valid evidence and matching scan",),
        postconditions=("coupled iff p <= alpha and max |r| >= min_effect", "lag is null when not coupled",),
        constraints=("fixed alpha = 0.004 and minimum effect 0.20", "no causal claim"),
        cost_units=0.8,
        latency_ms=0.2,
        failure_modes=("statistically detectable but practically tiny coupling below min_effect is reported as not coupled",),
        verification=("threshold boundary tests",),
        callable=compose_coupling_report,
        params={"alpha": 0.004, "min_effect": 0.2},
        tags=("sensors", "report"),
    )
)


def threshold_coupling_report(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    scan = ensure_dict(inputs["scan"], "correlation scan")
    threshold = float(params.get("threshold", 0.25))
    require(0 < threshold < 1, "threshold must be in (0, 1)")
    max_abs = float(scan["max_abs_corr"])
    coupled = max_abs >= threshold
    dt = float(scan["dt"])
    lag = int(scan["best_lag"])
    report = {
        "decision": "coupled" if coupled else "not_coupled",
        "is_coupled": bool(coupled),
        "lag_samples": lag if coupled else None,
        "lag_seconds": lag * dt if coupled else None,
        "signed_lag": lag if coupled else None,
        "observed_corr": float(scan["best_corr"]),
        "max_abs_corr": max_abs,
        "p_value": None,
        "alpha": None,
        "min_effect": threshold,
        "confidence": None,
        "method": "peak correlation threshold (no significance calibration)",
        "evidence": {"threshold": threshold},
        "limitations": ["no multiple-comparison correction across scanned lags", "peak |r| grows with the number of lags even under independence"],
    }
    return {"report": report}


REGISTRY.register(
    ComponentSpec(
        id="threshold_coupling_report",
        name="Threshold Coupling Report",
        family="Sensors",
        stage="report",
        summary="Declare coupling whenever the largest absolute lag correlation exceeds a fixed threshold; no significance test.",
        inputs=(Port("scan", CORRELATION_SCAN, "Observed lag scan"),),
        outputs=(
            Port(
                "report",
                COUPLING_DIAGNOSIS,
                "CouplingDiagnosis<Sensor> based on effect size alone",
                provides=("coupling_diagnosis", "heuristic"),
            ),
        ),
        effects=("coupling_diagnosis",),
        contribution="applies a peak-correlation threshold without a surrogate null calibration",
        preconditions=("valid scan",),
        postconditions=("coupled iff max |r| >= threshold",),
        constraints=("no correction for scanning 21 lags", "no calibrated uncertainty"),
        cost_units=0.4,
        latency_ms=0.1,
        reliability=0.8,
        failure_modes=("false coupling on noise", "inflated error rate from taking a maximum over lags"),
        verification=("expected to fail proof lab null scenarios",),
        callable=threshold_coupling_report,
        params={"threshold": 0.25},
        tags=("sensors", "heuristic"),
    )
)
