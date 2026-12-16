"""Statistics and machine-learning primitives (family: Stats)."""

from __future__ import annotations

from typing import Any

import numpy as np

from ..core import REGISTRY, ComponentSpec, Port
from ..vocab import (
    CLUSTER_LABELING,
    CORRELATION_SUMMARY,
    HISTOGRAM,
    INTERVAL_ESTIMATE,
    NUMERIC_MATRIX,
    NUMERIC_VECTOR,
    PROJECTION_RESULT,
    REGRESSION_MODEL,
    SAMPLE_VECTOR,
    SPECTRUM,
    UNIFORM_SERIES,
    VECTOR_TABLE,
    XY_TABLE,
)
from ._util import ensure_dict, jsonable, require


def _xy(data: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(data.get("x"), dtype=float)
    y = np.asarray(data.get("y"), dtype=float).reshape(-1)
    require(x.ndim == 2 and y.ndim == 1, "XYTable requires a 2-D x matrix and 1-D y vector")
    require(x.shape[0] == y.shape[0], "x and y must have the same number of rows")
    require(x.shape[0] >= 2, "at least two observations are required")
    require(np.all(np.isfinite(x)) and np.all(np.isfinite(y)), "x and y must be finite")
    return x, y


# ---------------------------------------------------------------------------


def kmeans_cluster(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "vector table")
    X = np.asarray(table.get("vectors"), dtype=float)
    require(X.ndim == 2 and X.shape[0] > 0, "VectorTable needs a non-empty 2-D vectors array")
    require(np.all(np.isfinite(X)), "vectors must be finite")
    k = int(params.get("k", 3))
    require(1 <= k <= X.shape[0], "k must be between 1 and the number of vectors")
    iters = int(params.get("iterations", 40))
    rng = np.random.default_rng(int(params.get("seed", 7)))
    # k-means++ initialisation
    centroids = [X[rng.integers(0, X.shape[0])]]
    for _ in range(1, k):
        d2 = np.min(((X[:, None, :] - np.asarray(centroids)[None, :, :]) ** 2).sum(axis=2), axis=1)
        total = d2.sum()
        if total <= 0:
            centroids.append(X[rng.integers(0, X.shape[0])])
        else:
            centroids.append(X[rng.choice(X.shape[0], p=d2 / total)])
    C = np.asarray(centroids, dtype=float)
    labels = np.zeros(X.shape[0], dtype=int)
    for _ in range(iters):
        dist2 = ((X[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)
        new_labels = np.argmin(dist2, axis=1)
        changed = not np.array_equal(labels, new_labels)
        labels = new_labels
        for j in range(k):
            members = X[labels == j]
            if len(members) > 0:
                C[j] = members.mean(axis=0)
        if not changed:
            break
    dist2 = ((X[:, None, :] - C[None, :, :]) ** 2).sum(axis=2)
    return {
        "labeling": {
            "labels": labels.tolist(),
            "centroids": C.tolist(),
            "k": k,
            "inertia": float(np.min(dist2, axis=1).sum()),
            "iterations": iters,
            "seed": int(params.get("seed", 7)),
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="kmeans_cluster",
        name="K-Means Clustering",
        family="Stats",
        stage="infer",
        summary="Partition numeric vectors into k compact clusters with deterministic k-means++ seeding.",
        inputs=(Port("table", VECTOR_TABLE, "VectorTable: {vectors: [[float]], ids?: [str]}"),),
        outputs=(
            Port(
                "labeling",
                CLUSTER_LABELING,
                "Cluster labels, centroids and inertia",
                provides=("clustered",),
            ),
        ),
        effects=("clustered_vectors",),
        contribution="groups numeric vectors by Euclidean proximity",
        preconditions=("at least k vectors", "finite coordinates"),
        postconditions=("one label per vector", "k centroids"),
        constraints=("Euclidean distance", "fixed seed for deterministic initialisation"),
        cost_units=2.0,
        latency_ms=3.0,
        failure_modes=("empty vectors", "k larger than n"),
        verification=("synthetic blob recovery tests",),
        callable=kmeans_cluster,
        params={"k": 3, "iterations": 40, "seed": 7},
        tags=("ml", "cluster"),
    )
)


# ---------------------------------------------------------------------------


def pca_project(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["matrix"], "numeric matrix")
    X = np.asarray(data.get("matrix"), dtype=float)
    require(X.ndim == 2 and min(X.shape) >= 1, "NumericMatrix needs a 2-D matrix")
    require(np.all(np.isfinite(X)), "matrix must be finite")
    k = int(params.get("components", 2))
    require(1 <= k <= min(X.shape), "components must be between 1 and min(rows, cols)")
    mean = X.mean(axis=0)
    Xc = X - mean
    U, S, Vt = np.linalg.svd(Xc, full_matrices=False)
    var = (S**2) / max(1, X.shape[0] - 1)
    total = var.sum()
    ratio = (var[:k] / total) if total > 0 else np.zeros(k)
    projected = Xc @ Vt[:k].T
    return {
        "projection": {
            "projected": projected.tolist(),
            "explained_variance_ratio": ratio.tolist(),
            "mean": mean.tolist(),
            "components": Vt[:k].tolist(),
            "k": k,
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="pca_project",
        name="PCA Projection",
        family="Stats",
        stage="infer",
        summary="Project a numeric matrix onto its top-k principal components via SVD.",
        inputs=(Port("matrix", NUMERIC_MATRIX, "NumericMatrix: {matrix: [[float]]}"),),
        outputs=(
            Port(
                "projection",
                PROJECTION_RESULT,
                "Projected scores, loadings and explained variance ratios",
                provides=("dimension_reduced",),
            ),
        ),
        effects=("dimension_reduced_matrix",),
        contribution="reduces dimensionality while preserving maximal variance",
        preconditions=("2-D finite numeric matrix", "1 <= k <= min(rows, cols)"),
        postconditions=("projection has k columns", "components are orthonormal"),
        constraints=("linear projection", "features centred, not scaled"),
        cost_units=1.8,
        latency_ms=2.0,
        failure_modes=("non-numeric matrix", "k out of range"),
        verification=("reconstruction test on rank-1 matrices",),
        callable=pca_project,
        params={"components": 2},
        tags=("ml", "projection"),
    )
)


# ---------------------------------------------------------------------------


def linear_regression(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    X, y = _xy(ensure_dict(inputs["data"], "xy table"))
    A = np.column_stack([np.ones(X.shape[0]), X])
    coef, *_ = np.linalg.lstsq(A, y, rcond=None)
    pred = A @ coef
    resid = y - pred
    rmse = float(np.sqrt(np.mean(resid**2)))
    ss_res = float(np.sum(resid**2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0
    return {
        "model": {
            "intercept": float(coef[0]),
            "coefficients": coef[1:].tolist(),
            "rmse": rmse,
            "r2": r2,
            "n": int(X.shape[0]),
            "method": "ols",
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="linear_regression",
        name="Linear Regression",
        family="Stats",
        stage="infer",
        summary="Fit an ordinary least-squares linear model with intercept.",
        inputs=(Port("data", XY_TABLE, "XYTable: {x: [[float]], y: [float]}"),),
        outputs=(
            Port(
                "model",
                REGRESSION_MODEL,
                "Intercept, coefficients, RMSE and R²",
                provides=("fitted_linear_model",),
            ),
        ),
        effects=("fitted_linear_model",),
        contribution="estimates a linear relationship between features and a target",
        preconditions=("finite numeric x and y", "at least two rows"),
        constraints=("linear in parameters", "Gaussian errors assumed for inference"),
        cost_units=1.2,
        latency_ms=0.8,
        failure_modes=("rank-deficient x yields minimum-norm solution",),
        verification=("exact recovery test on a noiseless line",),
        callable=linear_regression,
        tags=("ml", "regression"),
    )
)


def ridge_regression(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    X, y = _xy(ensure_dict(inputs["data"], "xy table"))
    alpha = float(params.get("alpha", 1.0))
    require(alpha >= 0, "ridge alpha must be non-negative")
    A = np.column_stack([np.ones(X.shape[0]), X])
    reg = np.eye(A.shape[1]) * alpha
    reg[0, 0] = 0.0
    coef = np.linalg.solve(A.T @ A + reg, A.T @ y)
    pred = A @ coef
    resid = y - pred
    ss_res = float(np.sum(resid**2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    return {
        "model": {
            "intercept": float(coef[0]),
            "coefficients": coef[1:].tolist(),
            "rmse": float(np.sqrt(np.mean(resid**2))),
            "r2": 1.0 - ss_res / ss_tot if ss_tot > 0 else 1.0,
            "n": int(X.shape[0]),
            "method": "ridge",
            "alpha": alpha,
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="ridge_regression",
        name="Ridge Regression",
        family="Stats",
        stage="infer",
        summary="Fit an L2-regularised linear model (intercept unpenalised).",
        inputs=(Port("data", XY_TABLE, "XYTable: {x: [[float]], y: [float]}"),),
        outputs=(
            Port(
                "model",
                REGRESSION_MODEL,
                "Intercept, coefficients, RMSE and R²",
                provides=("fitted_linear_model", "regularised"),
            ),
        ),
        effects=("fitted_linear_model",),
        contribution="estimates a stabilised linear relationship under collinearity",
        preconditions=("finite numeric x and y", "alpha >= 0"),
        constraints=("quadratic L2 penalty",),
        cost_units=1.4,
        latency_ms=1.0,
        failure_modes=("non-finite inputs", "negative alpha"),
        verification=("closed-form comparison against normal equations",),
        callable=ridge_regression,
        params={"alpha": 1.0},
        tags=("ml", "regression"),
    )
)


# ---------------------------------------------------------------------------


def bootstrap_ci(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["sample"], "sample")
    x = np.asarray(data.get("values"), dtype=float).reshape(-1)
    require(x.size >= 2 and np.all(np.isfinite(x)), "SampleVector needs at least two finite values")
    stat = str(params.get("statistic", "mean"))
    require(stat in ("mean", "median"), "statistic must be mean or median")
    resamples = int(params.get("resamples", 600))
    alpha = float(params.get("alpha", 0.05))
    require(0 < alpha < 1 and resamples >= 20, "invalid bootstrap parameters")
    rng = np.random.default_rng(int(params.get("seed", 11)))
    idx = rng.integers(0, x.size, size=(resamples, x.size))
    samples = x[idx]
    boots = samples.mean(axis=1) if stat == "mean" else np.median(samples, axis=1)
    est = float(x.mean() if stat == "mean" else np.median(x))
    lo, hi = np.quantile(boots, [alpha / 2, 1 - alpha / 2])
    return {
        "estimate": {
            "statistic": stat,
            "estimate": est,
            "low": float(lo),
            "high": float(hi),
            "confidence": 1 - alpha,
            "resamples": resamples,
            "n": int(x.size),
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="bootstrap_ci",
        name="Bootstrap Confidence Interval",
        family="Stats",
        stage="infer",
        summary="Percentile bootstrap interval for a sample mean or median.",
        inputs=(Port("sample", SAMPLE_VECTOR, "SampleVector: {values: [float]}"),),
        outputs=(
            Port(
                "estimate",
                INTERVAL_ESTIMATE,
                "Point estimate, interval bounds and confidence level",
                provides=("uncertainty_interval",),
            ),
        ),
        effects=("uncertainty_interval",),
        contribution="quantifies sampling uncertainty without a parametric model",
        preconditions=("at least two finite values", "valid resample count and alpha"),
        postconditions=("low <= estimate is not guaranteed in skewed samples", "interval respects confidence"),
        constraints=("i.i.d. observations", "deterministic RNG seed"),
        cost_units=1.2,
        latency_ms=1.5,
        failure_modes=("too few observations", "non-numeric values"),
        verification=("coverage sanity test on normal samples",),
        callable=bootstrap_ci,
        params={"statistic": "mean", "resamples": 600, "alpha": 0.05, "seed": 11},
        tags=("stats", "uncertainty"),
    )
)


def histogram(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["values"], "numeric vector")
    x = np.asarray(data.get("values"), dtype=float).reshape(-1)
    require(x.size > 0 and np.all(np.isfinite(x)), "NumericVector needs finite values")
    bins = int(params.get("bins", 10))
    require(bins >= 1, "bins must be positive")
    counts, edges = np.histogram(x, bins=bins)
    return {"histogram": {"edges": edges.tolist(), "counts": counts.tolist(), "n": int(x.size), "bins": bins}}


REGISTRY.register(
    ComponentSpec(
        id="histogram",
        name="Histogram",
        family="Stats",
        stage="infer",
        summary="Bin numeric values into equal-width histogram bins.",
        inputs=(Port("values", NUMERIC_VECTOR, "NumericVector: {values: [float]}"),),
        outputs=(
            Port(
                "histogram",
                HISTOGRAM,
                "Bin edges and counts",
                provides=("binned_distribution",),
            ),
        ),
        effects=("binned_distribution",),
        contribution="summarises the empirical distribution of a numeric vector",
        preconditions=("non-empty finite values", "positive bin count"),
        constraints=("equal-width bins",),
        cost_units=0.6,
        latency_ms=0.3,
        failure_modes=("empty vector",),
        verification=("counts sum to n",),
        callable=histogram,
        params={"bins": 10},
        tags=("stats", "distribution"),
    )
)


# ---------------------------------------------------------------------------


def fft_peaks(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["series"], "uniform series")
    x = np.asarray(data.get("values"), dtype=float).reshape(-1)
    dt = float(data.get("dt", 1.0))
    require(x.size >= 8 and np.all(np.isfinite(x)), "UniformSeries needs at least 8 finite values")
    require(dt > 0, "dt must be positive")
    xc = x - x.mean()
    freqs = np.fft.rfftfreq(x.size, d=dt)
    mags = np.abs(np.fft.rfft(xc)) * 2.0 / x.size
    top_k = int(params.get("top_k", 3))
    require(top_k >= 1, "top_k must be positive")
    order = np.argsort(-mags[1:])[:top_k] + 1
    peaks = [{"frequency_hz": float(freqs[i]), "period": float(1.0 / freqs[i]) if freqs[i] > 0 else None, "amplitude": float(mags[i])} for i in order]
    return {
        "spectrum": {
            "frequencies_hz": freqs.tolist(),
            "amplitudes": mags.tolist(),
            "peaks": peaks,
            "dt": dt,
            "n": int(x.size),
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="fft_peaks",
        name="FFT Peak Finder",
        family="Signal",
        stage="infer",
        summary="Compute a one-sided amplitude spectrum and report the strongest frequency peaks.",
        inputs=(Port("series", UNIFORM_SERIES, "UniformSeries: {values:[float], dt: float}"),),
        outputs=(
            Port(
                "spectrum",
                SPECTRUM,
                "Frequencies, amplitudes and strongest peaks",
                provides=("spectral_decomposition",),
            ),
        ),
        effects=("spectral_decomposition",),
        contribution="identifies dominant periodicities in a uniformly sampled series",
        preconditions=("at least 8 finite values", "positive sample spacing"),
        postconditions=("peak frequencies lie in (0, Nyquist]",),
        constraints=("uniform sampling", "real-valued signal"),
        cost_units=1.5,
        latency_ms=1.4,
        failure_modes=("non-uniform samples are not corrected",),
        verification=("tone-recovery test on a synthetic sine wave",),
        callable=fft_peaks,
        params={"top_k": 3},
        tags=("signal", "spectral"),
    )
)


def moving_average(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["series"], "uniform series")
    x = np.asarray(data.get("values"), dtype=float).reshape(-1)
    dt = float(data.get("dt", 1.0))
    require(x.size >= 1 and np.all(np.isfinite(x)), "UniformSeries needs finite values")
    window = int(params.get("window", 5))
    require(1 <= window <= x.size, "window must be between 1 and n")
    pad = window // 2
    xp = np.pad(x, (pad, window - 1 - pad), mode="edge")
    kernel = np.ones(window) / window
    smooth = np.convolve(xp, kernel, mode="valid")
    return {"series": {"values": smooth.tolist(), "dt": dt, "window": window, "n": int(x.size)}}


REGISTRY.register(
    ComponentSpec(
        id="moving_average",
        name="Moving Average",
        family="Signal",
        stage="shape",
        summary="Edge-padded centered moving average with configurable window.",
        inputs=(Port("series", UNIFORM_SERIES, "UniformSeries: {values:[float], dt: float}"),),
        outputs=(
            Port(
                "series",
                UNIFORM_SERIES,
                "Smoothed series of the same length",
                provides=("smoothed", "uniform_series"),
            ),
        ),
        effects=("smoothed_series",),
        contribution="suppresses high-frequency noise while preserving series length",
        preconditions=("finite values", "1 <= window <= n"),
        postconditions=("output length equals input length",),
        constraints=("uniform sampling", "edge padding biases boundaries slightly"),
        cost_units=0.8,
        latency_ms=0.5,
        failure_modes=("window larger than series",),
        verification=("constant-series preservation test",),
        callable=moving_average,
        params={"window": 5},
        tags=("signal", "smooth"),
    )
)


# ---------------------------------------------------------------------------


def _xy_summary(inputs: dict[str, Any], method: str, params: dict[str, Any]) -> dict[str, Any]:
    data = ensure_dict(inputs["data"], "xy table")
    x = np.asarray(data.get("x"), dtype=float).reshape(-1)
    y = np.asarray(data.get("y"), dtype=float).reshape(-1)
    require(x.size == y.size and x.size >= 3, "XYTable needs matching x and y vectors with at least 3 rows")
    require(np.all(np.isfinite(x)) and np.all(np.isfinite(y)), "x and y must be finite")
    if method == "pearson":
        if np.std(x) == 0 or np.std(y) == 0:
            raise ValueError("Pearson correlation is undefined for a constant vector")
        stat = float(np.corrcoef(x, y)[0, 1])
        # two-sided p-value via Student t approximation
        from scipy import stats as st

        p = float(2 * st.t.sf(abs(stat) * np.sqrt((x.size - 2) / max(1e-15, 1 - stat**2)), df=x.size - 2))
    else:
        from scipy import stats as st

        res = st.spearmanr(x, y)
        stat, p = float(res.statistic), float(res.pvalue)
        if not np.isfinite(stat):
            raise ValueError("Spearman correlation is undefined for constant input")
    return {
        "summary": {
            "method": method,
            "statistic": stat,
            "p_value": p,
            "n": int(x.size),
            "strength": "strong" if abs(stat) >= 0.7 else ("moderate" if abs(stat) >= 0.4 else "weak"),
        }
    }


def pearson_correlation(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    return _xy_summary(inputs, "pearson", params)


def spearman_correlation(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    return _xy_summary(inputs, "spearman", params)


for _cid, _name, _method, _desc, _effect in (
    ("pearson_correlation", "Pearson Correlation", "pearson", "Linear correlation between two numeric vectors with a two-sided t-test p-value.", "linear_association"),
    ("spearman_correlation", "Spearman Correlation", "spearman", "Rank correlation (monotonic association) between two numeric vectors.", "monotonic_association"),
):
    REGISTRY.register(
        ComponentSpec(
            id=_cid,
            name=_name,
            family="Stats",
            stage="infer",
            summary=_desc,
            inputs=(Port("data", XY_TABLE, "XYTable: {x: [float], y: [float]}"),),
            outputs=(
                Port(
                    "summary",
                    CORRELATION_SUMMARY,
                    "Method, statistic, p-value, n and strength label",
                    provides=(_effect,),
                ),
            ),
            effects=(_effect,),
            contribution="measures bivariate association and attaches a p-value",
            preconditions=("matching x and y with at least 3 finite values", "non-constant vectors"),
            postconditions=("-1 <= statistic <= 1",),
            constraints=("Pearson assumes linearity; Spearman assumes monotonicity",),
            cost_units=0.9,
            latency_ms=0.4,
            failure_modes=("constant input makes the statistic undefined",),
            verification=("perfect-monotone and independent-noise tests",),
            callable=pearson_correlation if _method == "pearson" else spearman_correlation,
            tags=("stats", "correlation"),
        )
    )


def zscore_standardize(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "vector table")
    X = np.asarray(table.get("vectors"), dtype=float)
    require(X.ndim == 2 and X.shape[0] >= 2, "VectorTable needs at least two rows")
    require(np.all(np.isfinite(X)), "vectors must be finite")
    mean = X.mean(axis=0)
    std = X.std(axis=0, ddof=0)
    require(np.all(std > 1e-12), "cannot standardize a constant column")
    Z = (X - mean) / std
    return {"table": {"vectors": Z.tolist(), "ids": table.get("ids"), "mean": mean.tolist(), "std": std.tolist()}}


REGISTRY.register(
    ComponentSpec(
        id="zscore_standardize",
        name="Z-Score Standardizer",
        family="Stats",
        stage="shape",
        summary="Centre each numeric column and scale it to unit variance.",
        inputs=(Port("table", VECTOR_TABLE, "VectorTable: {vectors: [[float]], ids?: [str]}"),),
        outputs=(
            Port(
                "table",
                VECTOR_TABLE,
                "Standardized vectors with per-column mean and std",
                provides=("standardized",),
            ),
        ),
        effects=("standardized_features",),
        contribution="puts numeric columns on a common dimensionless scale",
        preconditions=("at least two rows", "no constant column"),
        postconditions=("each output column has mean 0 and population std 1",),
        constraints=("population standard deviation (ddof=0)",),
        cost_units=0.8,
        latency_ms=0.5,
        failure_modes=("constant column",),
        verification=("moments test",),
        callable=zscore_standardize,
        tags=("stats", "scale"),
    )
)
