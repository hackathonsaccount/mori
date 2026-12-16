"""Goal family: coupling diagnosis between two noisy, jittered sensor channels."""

from __future__ import annotations

import copy
import csv
import io
import math
from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from .base import CaseCheck, Goal, TestCase, check

ALPHA = 0.004
MIN_EFFECT = 0.2
MAX_LAG = 10
PERMUTATIONS = 249
SURROGATE_SEED = 1729
THRESHOLD = 0.25

# ---------------------------------------------------------------------------
# Independent reference preprocessing / statistics (generator-side only)
# ---------------------------------------------------------------------------


def parse_sensor_csv(text: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    reader = csv.DictReader(io.StringIO(text))
    ts, a, b = [], [], []
    for row in reader:
        ts.append(float(row["timestamp"]))
        va, vb = (row.get("sensor_a") or "").strip(), (row.get("sensor_b") or "").strip()
        a.append(np.nan if va == "" else float(va))
        b.append(np.nan if vb == "" else float(vb))
    return np.array(ts), np.array(a), np.array(b)


def resample_linear(ts: np.ndarray, vals: np.ndarray, dt: float = 1.0) -> np.ndarray:
    t0 = math.floor(ts[0] / dt) * dt
    n = int(math.floor((ts[-1] - t0) / dt + 1e-9)) + 1
    grid = t0 + dt * np.arange(n)
    ok = ~np.isnan(vals)
    return np.interp(grid, ts[ok], vals[ok])


def detrend_and_zscore(y: np.ndarray) -> np.ndarray:
    x = np.arange(y.size, dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    r = y - (slope * x + intercept)
    return (r - r.mean()) / r.std()


def _corr(a: np.ndarray, b: np.ndarray, lag: int) -> float:
    n = a.size
    if abs(lag) >= n - 2:
        return 0.0
    x, y = (a[: n - lag], b[lag:]) if lag >= 0 else (a[-lag:], b[: n + lag])
    if x.size < 3:
        return 0.0
    xc, yc = x - x.mean(), y - y.mean()
    den = math.sqrt(float(np.dot(xc, xc) * np.dot(yc, yc)))
    return 0.0 if den <= 1e-15 else float(np.dot(xc, yc) / den)


def reference_scan(za: np.ndarray, zb: np.ndarray, max_lag: int = MAX_LAG) -> tuple[int, float, float]:
    lags = list(range(-max_lag, max_lag + 1))
    corrs = [_corr(za, zb, k) for k in lags]
    idx = int(np.argmax([abs(c) for c in corrs]))
    return lags[idx], float(corrs[idx]), float(abs(corrs[idx]))


def reference_surrogate_p(za: np.ndarray, zb: np.ndarray, observed: float, max_lag: int = MAX_LAG) -> float:
    n = za.size
    guard = max(1, n // 8)
    rng = np.random.default_rng(SURROGATE_SEED)
    shifts = rng.integers(guard, n - guard, size=PERMUTATIONS)
    exceed = 0
    lags = list(range(-max_lag, max_lag + 1))
    for shift in shifts:
        rolled = np.roll(zb, int(shift))
        m = max(abs(_corr(za, rolled, k)) for k in lags)
        if m >= observed - 1e-12:
            exceed += 1
    return (1.0 + exceed) / (PERMUTATIONS + 1.0)


# ---------------------------------------------------------------------------
# Signal generation
# ---------------------------------------------------------------------------


def _smooth_latent(rng: np.random.Generator, length: int, sigma: float) -> np.ndarray:
    pad = 24
    z = rng.normal(size=length + 2 * pad)
    radius = int(math.ceil(3 * sigma))
    ks = np.arange(-radius, radius + 1, dtype=float)
    kernel = np.exp(-0.5 * (ks / sigma) ** 2)
    kernel /= kernel.sum()
    smooth = np.convolve(z, kernel, mode="same")[pad : pad + length]
    smooth = (smooth - smooth.mean()) / smooth.std()
    t = np.arange(length, dtype=float)
    period = float(rng.uniform(38.0, 74.0))
    phase = float(rng.uniform(0, 2 * math.pi))
    smooth = smooth + 0.30 * np.sin(2 * math.pi * t / period + phase)
    return (smooth - smooth.mean()) / smooth.std()


def build_channels(sc: dict[str, Any]) -> dict[str, Any]:
    """Build integer-grid channels before timestamps, jitter, noise and blanks."""
    seed = int(sc["seed"])
    n = int(sc["n"])
    rng = np.random.default_rng(seed)
    lag_pad = 20
    sig_a = float(rng.uniform(8.0, 14.0))
    sig_b = float(rng.uniform(2.0, 6.0))
    off_a = float(rng.uniform(120.0, 260.0))
    off_b = float(rng.uniform(-40.0, 30.0))
    drift_a = float(rng.uniform(-0.045, 0.045)) * sig_a
    drift_b = float(rng.uniform(-0.045, 0.045)) * sig_b
    noise_rel = float(sc.get("noise", 0.52))
    t = np.arange(n, dtype=float)
    if sc["kind"] == "coupled":
        lag = int(sc["lag"])
        x = _smooth_latent(rng, n + 2 * lag_pad, float(sc.get("sigma", 3.6)))
        xa = x[lag_pad : lag_pad + n]
        xb = x[lag_pad - lag : lag_pad - lag + n]
        sign = 1.0
    else:
        lag = None
        xa = _smooth_latent(rng, n, float(sc.get("sigma", 3.6)))
        # Independent latent process; vary the smoother so both channels share spectral character.
        xb = _smooth_latent(rng, n, float(sc.get("sigma_b", sc.get("sigma", 3.6))))
        sign = 1.0
    a = off_a + sig_a * xa + drift_a * t + sig_a * noise_rel * rng.normal(size=n)
    b = off_b + sig_b * (sign * xb) + drift_b * t + sig_b * noise_rel * rng.normal(size=n)
    return {
        "true_lag": lag,
        "n": n,
        "sensor_a": a,
        "sensor_b": b,
        "drift_a": drift_a,
        "drift_b": drift_b,
        "off_a": off_a,
        "off_b": off_b,
    }


def make_raw_csv(channels: dict[str, Any], seed: int, n_blanks: int, jitter: float = 0.11) -> str:
    rng = np.random.default_rng(seed + 50000)
    n = channels["n"]
    ts = np.arange(n, dtype=float)
    ts[1:-1] += rng.uniform(-jitter, jitter, size=n - 2)
    # Guarantee strict monotonicity and rounding stability.
    for i in range(1, n):
        if ts[i] <= ts[i - 1] + 0.02:
            ts[i] = ts[i - 1] + 0.05
    ts = np.round(ts, 3)
    blank_idx: set[int] = set()
    if n_blanks > 0:
        candidates = np.arange(5, n - 5)
        chosen = rng.choice(candidates, size=min(n_blanks, candidates.size), replace=False)
        blank_idx = {int(i) for i in chosen}
    lines = ["timestamp,sensor_a,sensor_b"]
    for i in range(n):
        if i in blank_idx:
            lines.append(f"{ts[i]:.3f},,")
        else:
            lines.append(f"{ts[i]:.3f},{channels['sensor_a'][i]:.4f},{channels['sensor_b'][i]:.4f}")
    return "\n".join(lines) + "\n"


# id, suite, title, kind, seed, n, lag, n_blanks, notes/trap
SCENARIOS: list[dict[str, Any]] = [
    {"id": "visible-1", "suite": "visible", "title": "Drive-train vibration coupling, lag +3", "kind": "coupled", "seed": 401, "n": 248, "lag": 3, "blanks": 3, "noise": 0.50},
    {"id": "visible-2", "suite": "visible", "title": "Two unrelated pumps (null)", "kind": "null", "seed": 409, "n": 240, "blanks": 2, "noise": 0.55},
    {"id": "visible-3", "suite": "visible", "title": "Thermal lag on a supply line, lag -2", "kind": "coupled", "seed": 419, "n": 256, "lag": -2, "blanks": 2, "noise": 0.55},
    {"id": "holdout-1", "suite": "holdout", "title": "Chiller coupling, lag +6", "kind": "coupled", "seed": 431, "n": 264, "lag": 6, "blanks": 3, "noise": 0.58},
    {"id": "holdout-2", "suite": "holdout", "title": "Independent air handlers (null)", "kind": "null", "seed": 436, "n": 232, "blanks": 2, "noise": 0.5},
    {"id": "holdout-3", "suite": "holdout", "title": "Compressor coupling at zero lag", "kind": "coupled", "seed": 439, "n": 224, "lag": 0, "blanks": 4, "noise": 0.6},
    {"id": "holdout-4", "suite": "holdout", "title": "Unrelated fans, long record (null)", "kind": "null", "seed": 457, "n": 300, "blanks": 3, "noise": 0.55},
    {"id": "adversarial-1", "suite": "adversarial", "title": "Null with spurious peak above 0.25 (threshold trap)", "kind": "null", "seed": 460, "n": 244, "blanks": 2, "noise": 0.55, "trap": "threshold"},
    {"id": "adversarial-2", "suite": "adversarial", "title": "Coupled with opposite sign drift", "kind": "coupled", "seed": 461, "n": 236, "lag": -7, "blanks": 3, "noise": 0.58},
    {"id": "adversarial-3", "suite": "adversarial", "title": "Null with spurious peak above 0.30 (threshold trap)", "kind": "null", "seed": 465, "n": 252, "blanks": 4, "noise": 0.5, "trap": "threshold"},
    {"id": "adversarial-4", "suite": "adversarial", "title": "Weak coupling near the detection boundary, lag +8", "kind": "coupled", "seed": 479, "n": 272, "lag": 8, "blanks": 4, "noise": 0.78},
]


def _build_case(sc: dict[str, Any]) -> TestCase:
    ch = build_channels(sc)
    csv_text = make_raw_csv(ch, sc["seed"], int(sc.get("blanks", 0)))
    n = ch["n"]
    true_lag = ch["true_lag"]
    coupled = sc["kind"] == "coupled"
    inputs = {"raw": {"text": csv_text, "filename": f"{sc['id']}_sensors.csv"}}
    return TestCase(
        id=sc["id"],
        suite=sc["suite"],
        title=sc["title"],
        inputs=inputs,
        expected={
            "true_coupled": coupled,
            "true_lag_samples": true_lag if coupled else None,
            "true_lag_seconds": float(true_lag) if coupled else None,
            "dt": 1.0,
            "n_samples": n,
            "alpha": ALPHA,
            "min_effect": MIN_EFFECT,
            "permutations": PERMUTATIONS,
            "seed": SURROGATE_SEED,
            "threshold": THRESHOLD,
            "trap": sc.get("trap"),
        },
        tags=("sensors", "coupling", "statistics", "null" if not coupled else "signal"),
        notes=sc.get("notes", ""),
    )


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


class SensorsGoal(Goal):
    id = "sensors"
    title = "Statistically calibrated coupling diagnosis between two sensor channels"
    short_title = "Sensor coupling diagnosis"
    family = "Sensors"
    question = "Are these two noisy sensor channels truly coupled, and by how many samples are they shifted?"
    summary = (
        "Given a messy two-channel time series with jittered timestamps, gaps, drift, noise and different units, "
        "align the channels, estimate the lagged association and decide whether the coupling is statistically real."
    )
    formal_statement = (
        "∃ report ∈ CouplingDiagnosis<Sensor> : raw sensor CSV ⊢ report, with decision, lag estimate when coupled, "
        "calibrated significance evidence (p-value against a multiple-lag-aware null) and honest limitations."
    )
    stakes = "Acting on a spurious correlation between two machines means unnecessary maintenance; missing a real one means failure."
    expected_class = "composed"
    inputs = (GoalPort("raw", v.RAW_SENSOR, ("tabular",)),)
    outputs = (GoalPort("report", v.COUPLING_DIAGNOSIS),)
    keywords = ("sensor", "sensors", "coupling", "coupled", "lag", "correlation", "cross-correlation", "time series", "vibration", "channel", "channels", "signal", "significance")
    example_prompts = (
        "Are these two sensor channels truly coupled, and at what lag?",
        "Tell me whether sensor A leads sensor B once drift and noise are handled.",
    )
    accent = "blue"

    def generate_cases(self) -> list[TestCase]:
        return [_build_case(sc) for sc in SCENARIOS]

    def public_context(self, case: TestCase) -> dict[str, Any]:
        ch = build_channels(next(s for s in SCENARIOS if s["id"] == case.id))
        ts, a, b = parse_sensor_csv(case.inputs["raw"]["text"])
        za = detrend_and_zscore(resample_linear(ts, a))
        zb = detrend_and_zscore(resample_linear(ts, b))
        return {
            "n_raw": int(ts.size),
            "n_grid": int(za.size),
            "dt": 1.0,
            "alpha": ALPHA,
            "min_effect": MIN_EFFECT,
            "max_lag_steps": MAX_LAG,
            "permutations": PERMUTATIONS,
            "surrogate_seed": SURROGATE_SEED,
            "threshold_baseline": THRESHOLD,
            "sensor_a_z": [round(float(x), 3) for x in za],
            "sensor_b_z": [round(float(x), 3) for x in zb],
            "blanks": int(case.expected.get("blanks", 0)),
            "notes": case.notes,
        }

    def validate_case(self, case: TestCase, outputs: dict[str, Any]) -> CaseCheck:
        checks: list[dict[str, Any]] = []
        cex: list[str] = []
        metrics: dict[str, Any] = {}
        exp = case.expected
        true_coupled: bool = bool(exp["true_coupled"])
        true_lag: int | None = exp["true_lag_samples"]
        alpha = float(exp["alpha"])
        min_effect = float(exp["min_effect"])

        def finish() -> CaseCheck:
            return CaseCheck(
                case_id=case.id,
                suite=case.suite,
                passed=bool(checks) and all(c["passed"] for c in checks),
                checks=checks,
                metrics=metrics,
                counterexamples=cex,
            )

        if not isinstance(outputs, dict):
            checks.append(check("outputs_are_object", False, "plan returned no structured output"))
            cex.append("Plan returned no structured output.")
            return finish()
        report = outputs.get("report")
        checks.append(check("report_present", isinstance(report, dict), "CouplingDiagnosis artifact is present"))
        if not isinstance(report, dict):
            cex.append("Missing report artifact.")
            return finish()

        decision = report.get("decision")
        decision_valid = decision in ("coupled", "not_coupled")
        is_coupled = report.get("is_coupled")
        flag_consistent = isinstance(is_coupled, bool) and decision_valid and ((decision == "coupled") == is_coupled)
        checks.append(check("decision_well_formed", decision_valid and flag_consistent, f"decision={decision!r}, is_coupled={is_coupled!r}"))
        if not decision_valid:
            cex.append(f"Report has invalid decision {decision!r}.")
            return finish()
        predicted = bool(is_coupled) if isinstance(is_coupled, bool) else (decision == "coupled")

        p = report.get("p_value")
        eff = report.get("max_abs_corr")
        obs = report.get("observed_corr")
        rep_alpha = report.get("alpha")
        rep_min_eff = report.get("min_effect")

        # 1. Decision versus hidden ground truth.
        decision_ok = predicted == true_coupled
        if decision_ok:
            detail = f"correctly reports {'coupled' if true_coupled else 'not coupled'}"
        elif predicted and not true_coupled:
            detail = "false positive: declares coupling where none exists"
            cex.append(
                f"False positive: report declares coupling (max |r|={eff!r}, p={p!r}) but the channels are independent; "
                f"the peak is a multiple-lag scan artefact."
            )
        else:
            detail = "false negative: misses a genuine lagged coupling"
            cex.append(
                f"False negative: report declares not coupled, but channel B follows channel A at lag {true_lag} samples "
                f"(p would be below alpha={alpha}); claimed p={p!r}."
            )
        checks.append(check("decision_matches_ground_truth", decision_ok, detail))

        # 2. Lag estimate / null reporting.
        lag_issues: list[str] = []
        if true_coupled:
            if predicted:
                lag_samples = report.get("lag_samples")
                lag_seconds = report.get("lag_seconds")
                if not isinstance(lag_samples, int) or isinstance(lag_samples, bool):
                    lag_issues.append(f"coupled report must give an integer lag_samples (got {lag_samples!r}).")
                elif lag_samples != true_lag:
                    lag_issues.append(f"estimated lag {lag_samples} samples, true lag is {true_lag} samples.")
                if abs(float(lag_seconds if _finite(lag_seconds) else -999.0) - float(true_lag)) > 1e-6:
                    lag_issues.append(f"lag_seconds {lag_seconds!r} does not equal true lag {true_lag} s at dt=1.0.")
            else:
                lag_issues.append("no lag was reported because the coupling was missed.")
        else:
            if predicted:
                lag_issues.append("a lag was reported for a non-coupled pair.")
            elif report.get("lag_samples") is not None:
                lag_issues.append(f"non-coupled report should set lag_samples to null (got {report.get('lag_samples')!r}).")
        checks.append(check("lag_estimate", not lag_issues, f"lag estimated at {true_lag} samples" if not lag_issues and true_coupled else ("no lag reported for independent channels" if not lag_issues else lag_issues[0])))
        cex.extend(lag_issues[:2])

        # 3. Calibrated significance evidence (the shortcut lacks this entirely).
        stat_issues: list[str] = []
        p_ok = _finite(p) and 0.0 < float(p) <= 1.0
        if not p_ok:
            stat_issues.append(f"missing calibrated p-value (got {p!r}); an effect-size threshold alone cannot correct for scanning {2 * MAX_LAG + 1} lags.")
        if not (_finite(rep_alpha) and abs(float(rep_alpha) - alpha) <= 1e-9):
            stat_issues.append(f"report alpha {rep_alpha!r} does not match the declared alpha={alpha}.")
        if not (_finite(rep_min_eff) and abs(float(rep_min_eff) - min_effect) <= 1e-9):
            stat_issues.append(f"report min_effect {rep_min_eff!r} does not match the declared minimum effect {min_effect}.")
        if not (_finite(eff) and 0.0 <= float(eff) <= 1.0):
            stat_issues.append(f"max_abs_corr {eff!r} is not a valid correlation magnitude.")
        if not (_finite(obs) and -1.0 <= float(obs) <= 1.0):
            stat_issues.append(f"observed_corr {obs!r} is not a valid signed correlation.")
        if not isinstance(report.get("method"), str) or not report["method"].strip():
            stat_issues.append("report does not name its method.")
        if p_ok and _finite(eff) and _finite(rep_alpha):
            rule = (float(p) <= float(rep_alpha)) and (float(eff) >= min_effect)
            if predicted != rule:
                stat_issues.append(
                    f"decision {decision!r} contradicts the declared rule (coupled iff p ≤ alpha and max |r| ≥ {min_effect}); got p={float(p):.4g}, max |r|={float(eff):.3f}."
                )
        checks.append(check("calibrated_significance", not stat_issues, "p-value, alpha, effect threshold and decision rule are present and consistent" if not stat_issues else stat_issues[0]))
        cex.extend(stat_issues[:2])

        # 4. Independently recompute the lagged correlation from raw data.
        ind_issues: list[str] = []
        try:
            ts, a, b = parse_sensor_csv(case.inputs["raw"]["text"])
            za = detrend_and_zscore(resample_linear(ts, a))
            zb = detrend_and_zscore(resample_linear(ts, b))
            ref_lag, ref_signed, ref_abs = reference_scan(za, zb, MAX_LAG)
            metrics["reference_lag"] = ref_lag
            metrics["reference_max_abs_corr"] = round(ref_abs, 4)
            metrics["reference_signed_corr"] = round(ref_signed, 4)
            if _finite(eff) and abs(float(eff) - ref_abs) > 0.05:
                ind_issues.append(f"reported max |r|={float(eff):.3f} disagrees with the independent recomputation {ref_abs:.3f} from the raw series.")
            if _finite(obs) and abs(float(obs) - ref_signed) > 0.05:
                ind_issues.append(f"reported observed_corr={float(obs):.3f} disagrees with the independent recomputation {ref_signed:.3f}.")
            if true_coupled and predicted and isinstance(report.get("signed_lag"), int) and report.get("signed_lag") != true_lag:
                ind_issues.append(f"reported signed_lag {report.get('signed_lag')!r} disagrees with true source lag {true_lag}.")
            if abs(ref_signed) >= 0.2 and true_coupled and ref_lag != true_lag:
                ind_issues.append(f"scenario sanity: independent scan peaks at {ref_lag}, expected {true_lag}.")
        except Exception as exc:  # noqa: BLE001
            ind_issues.append(f"could not independently recompute correlation: {exc}")
        checks.append(check("evidence_consistent_with_raw_data", not ind_issues, "reported correlations match independent recomputation from raw data" if not ind_issues else ind_issues[0]))
        cex.extend(ind_issues[:2])

        metrics.update(
            {
                "decision": decision,
                "predicted_coupled": predicted,
                "true_coupled": true_coupled,
                "p_value": round(float(p), 6) if _finite(p) else None,
                "alpha": alpha,
                "max_abs_corr": round(float(eff), 4) if _finite(eff) else None,
                "observed_corr": round(float(obs), 4) if _finite(obs) else None,
                "lag_samples": report.get("lag_samples"),
                "true_lag": true_lag,
                "lag_seconds": report.get("lag_seconds"),
                "false_positive": bool(predicted and not true_coupled),
                "false_negative": bool(not predicted and true_coupled),
                "calibrated_significance": not stat_issues,
            }
        )
        if true_lag is not None and isinstance(report.get("lag_samples"), int):
            metrics["lag_error"] = abs(report["lag_samples"] - true_lag)
        checks.append(
            check(
                "final_answer_usable",
                all(c["passed"] for c in checks),
                "diagnosis is correct, lag is accurate and evidence is calibrated" if all(c["passed"] for c in checks) else "diagnosis is not usable as stated",
            )
        )
        return finish()

    def summarize(self, checks: list[CaseCheck]) -> dict[str, Any]:
        return {
            "cases": len(checks),
            "correct_decisions": sum(1 for c in checks if c.passed),
            "false_positives": sum(1 for c in checks if c.metrics.get("false_positive")),
            "false_negatives": sum(1 for c in checks if c.metrics.get("false_negative")),
            "null_cases": sum(1 for c in checks if c.metrics.get("true_coupled") is False),
            "coupled_cases": sum(1 for c in checks if c.metrics.get("true_coupled") is True),
            "lag_errors": [c.metrics.get("lag_error") for c in checks if c.metrics.get("lag_error") is not None],
            "primary": checks[0].metrics if checks else {},
        }

    def manual_plan(self) -> dict[str, Any]:
        return {
            "nodes": [
                {"id": "n0", "component_id": "sensor_log_parser", "mode": "surface", "op_key": "sensor_log_parser", "inputs": {"raw": "input:raw"}, "params": {}},
                {"id": "n1", "component_id": "sensor_resampler", "mode": "surface", "op_key": "sensor_resampler", "inputs": {"log": "n0:log"}, "params": {"dt": 1.0, "max_gap_s": 8.0}},
                {"id": "n2", "component_id": "sensor_linear_detrend", "mode": "surface", "op_key": "sensor_linear_detrend", "inputs": {"aligned": "n1:aligned"}, "params": {}},
                {"id": "n3", "component_id": "sensor_zscore", "mode": "surface", "op_key": "sensor_zscore", "inputs": {"detrended": "n2:detrended"}, "params": {}},
                {"id": "n4", "component_id": "cross_correlate_sensors", "mode": "surface", "op_key": "cross_correlate_sensors", "inputs": {"normalized": "n3:normalized"}, "params": {"max_lag_steps": MAX_LAG}},
                {"id": "n5", "component_id": "circular_shift_coupling_test", "mode": "surface", "op_key": "circular_shift_coupling_test", "inputs": {"normalized": "n3:normalized", "scan": "n4:scan"}, "params": {"permutations": PERMUTATIONS, "seed": SURROGATE_SEED}},
                {"id": "n6", "component_id": "compose_coupling_report", "mode": "surface", "op_key": "compose_coupling_report", "inputs": {"evidence": "n5:evidence", "scan": "n4:scan"}, "params": {"alpha": ALPHA, "min_effect": MIN_EFFECT}},
            ],
            "outputs": {"report": "n6:report"},
        }

    def mutants(self, case: TestCase, valid_outputs: dict[str, Any]) -> list[dict[str, Any]]:
        exp = case.expected
        out: list[dict[str, Any]] = [{"name": "unmodified reference", "outputs": copy.deepcopy(valid_outputs), "expected_pass": True}]
        rep = valid_outputs.get("report") if isinstance(valid_outputs, dict) else None
        if not isinstance(rep, dict):
            return out
        # 1. Flip the decision to the wrong answer.
        m = copy.deepcopy(valid_outputs)
        if exp["true_coupled"]:
            m["report"]["decision"] = "not_coupled"
            m["report"]["is_coupled"] = False
            m["report"]["lag_samples"] = None
            m["report"]["lag_seconds"] = None
            out.append({"name": "flipped decision", "outputs": m, "expected_pass": False})
        else:
            m["report"]["decision"] = "coupled"
            m["report"]["is_coupled"] = True
            m["report"]["lag_samples"] = 1
            m["report"]["lag_seconds"] = 1.0
            m["report"]["p_value"] = max(float(exp["alpha"]) + 0.01, 0.1)
            out.append({"name": "false positive decision", "outputs": m, "expected_pass": False})
        # 2. Drop the calibrated p-value (threshold-only shortcut).
        m = copy.deepcopy(valid_outputs)
        m["report"]["p_value"] = None
        out.append({"name": "uncalibrated threshold report (no p-value)", "outputs": m, "expected_pass": False})
        # 3. Wrong lag / wrong decision rule for coupled cases.
        if exp["true_coupled"]:
            m = copy.deepcopy(valid_outputs)
            if isinstance(m["report"].get("lag_samples"), int):
                m["report"]["lag_samples"] += 1
                m["report"]["lag_seconds"] = float(m["report"]["lag_samples"])
            out.append({"name": "lag off by one sample", "outputs": m, "expected_pass": False})
            # 4. Inconsistent rule: significant p but still declares not coupled / or coupled with p > alpha.
            m = copy.deepcopy(valid_outputs)
            m["report"]["p_value"] = 0.5
            out.append({"name": "claims coupling with p > alpha", "outputs": m, "expected_pass": False})
            # 5. Fabricated evidence: valid decision and p, but correlation value inflated.
            m = copy.deepcopy(valid_outputs)
            m["report"]["max_abs_corr"] = 0.97
            m["report"]["observed_corr"] = 0.97
            out.append({"name": "fabricated correlation magnitude", "outputs": m, "expected_pass": False})
        else:
            # Coupled claim with a p-value that fails significance, or false lag on a null pair.
            m = copy.deepcopy(valid_outputs)
            m["report"]["decision"] = "coupled"
            m["report"]["is_coupled"] = True
            m["report"]["p_value"] = 0.2
            m["report"]["lag_samples"] = 2
            m["report"]["lag_seconds"] = 2.0
            out.append({"name": "false-positive coupling claim", "outputs": m, "expected_pass": False})
        return out


GOAL = SensorsGoal()
