"""Extended benchmark goals: signals and unsupervised learning domain."""

from __future__ import annotations

from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from .extended_base import GoalSpec, plan_of

DOMAIN = "signals"


# ---------------------------------------------------------------------------
# Independent reference oracles
# ---------------------------------------------------------------------------


def fft_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    data = inputs["series"]
    x = np.asarray(data.get("values"), dtype=float).reshape(-1)
    dt = float(data.get("dt", 1.0))
    xc = x - x.mean()
    freqs = np.fft.rfftfreq(x.size, d=dt)
    mags = np.abs(np.fft.rfft(xc)) * 2.0 / x.size
    order = np.argsort(-mags[1:])[:3] + 1
    peaks = [
        {
            "frequency_hz": float(freqs[i]),
            "period": float(1.0 / freqs[i]) if freqs[i] > 0 else None,
            "amplitude": float(mags[i]),
        }
        for i in order
    ]
    return {
        "spectrum": {
            "frequencies_hz": freqs.tolist(),
            "amplitudes": mags.tolist(),
            "peaks": peaks,
            "dt": dt,
            "n": int(x.size),
        }
    }


def moving_avg_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    data = inputs["series"]
    x = np.asarray(data.get("values"), dtype=float).reshape(-1)
    dt = float(data.get("dt", 1.0))
    window = 5
    pad = window // 2
    xp = np.pad(x, (pad, window - 1 - pad), mode="edge")
    kernel = np.ones(window) / window
    smooth = np.convolve(xp, kernel, mode="valid")
    return {"series": {"values": smooth.tolist(), "dt": dt, "window": window, "n": int(x.size)}}


def zscore_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    table = inputs["table"]
    X = np.asarray(table.get("vectors"), dtype=float)
    mean = X.mean(axis=0)
    std = X.std(axis=0, ddof=0)
    Z = (X - mean) / std
    return {
        "table": {
            "vectors": Z.tolist(),
            "ids": table.get("ids"),
            "mean": mean.tolist(),
            "std": std.tolist(),
        }
    }


def pca_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    data = inputs["matrix"]
    X = np.asarray(data.get("matrix"), dtype=float)
    k = 2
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


def kmeans_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    table = inputs["table"]
    X = np.asarray(table.get("vectors"), dtype=float)
    k, iters, seed = 3, 40, 7
    rng = np.random.default_rng(seed)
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
            "seed": seed,
        }
    }


# ---------------------------------------------------------------------------
# Deterministic generators
# ---------------------------------------------------------------------------


def _series(suite: str, variant: int, seed: int) -> list[float]:
    rng = np.random.default_rng(seed)
    n = 48 + 8 * (variant % 3)
    t = np.arange(n, dtype=float)
    f1 = 0.06 + 0.01 * (variant % 3)
    f2 = 0.21 + 0.02 * ((variant + 1) % 3)
    amp = 2.0 + (1 if suite == "adversarial" else 0)
    values = 5.0 + amp * np.sin(2 * np.pi * f1 * t) + 0.6 * np.cos(2 * np.pi * f2 * t)
    values += rng.normal(0.0, 0.25, size=n)
    if suite == "heldout":
        values = values * 0.5 + 10.0 + 0.03 * t
    if suite == "adversarial":
        values = 3.0 * np.sin(2 * np.pi * 0.125 * t) + rng.normal(0.0, 0.1, size=n)
    return [round(float(x), 6) for x in values]


def _gen_fft(suite: str, variant: int, seed: int) -> dict[str, Any]:
    dt = [1.0, 0.5, 0.25][variant % 3]
    vals = _series(suite, variant, seed)
    return {
        "inputs": {"series": {"values": vals, "dt": dt}},
        "title": f"FFT peak spectrum ({suite} #{variant + 1})",
        "notes": "One-sided amplitude spectrum of the mean-removed series with the top three peaks.",
    }


def _gen_mavg(suite: str, variant: int, seed: int) -> dict[str, Any]:
    vals = _series(suite, variant, seed)
    if suite == "adversarial" and variant % 2 == 1:
        vals = [7.25] * len(vals)
    return {
        "inputs": {"series": {"values": vals, "dt": 1.0}},
        "title": f"Edge-padded moving average ({suite} #{variant + 1})",
        "notes": "Centred five-point moving average with edge padding and preserved length.",
    }


def _gen_vectors(suite: str, variant: int, seed: int, clusters: bool) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    if clusters:
        centers = np.array([[-4.0, -2.0], [1.0, 5.0], [6.0, -3.0]])
        rows = []
        counts = [3 + (variant % 2), 3, 3 + ((variant + 1) % 2)]
        for c, cnt in zip(centers, counts):
            jitter = rng.normal(0.0, 0.45 + (0.2 if suite == "adversarial" else 0.0), size=(cnt, 2))
            rows.extend((c + jitter).tolist())
        order = rng.permutation(len(rows))
        rows = [rows[i] for i in order]
        table = {
            "vectors": [[round(float(a), 5), round(float(b), 5)] for a, b in rows],
            "ids": [f"vec_{i:02d}" for i in range(len(rows))],
        }
        return {
            "inputs": {"table": table},
            "title": f"K-means clustering ({suite} #{variant + 1})",
            "notes": "Deterministic k-means++ with k = 3, 40 iterations and seed 7.",
        }
    d = 2 + (variant % 2)
    n = 7 + variant
    X = rng.normal(0.0, 1.0, size=(n, d)) * np.array([2.0 + j for j in range(d)]) + np.arange(d)
    if suite == "adversarial" and variant % 2 == 1 and n >= 2:
        X[0] = X[1] = np.full(d, 1.5)
    table = {
        "vectors": [[round(float(x), 5) for x in row] for row in X.tolist()],
        "ids": [f"row_{i:02d}" for i in range(n)],
    }
    return {
        "inputs": {"table": table},
        "title": f"Vector z-score standardisation ({suite} #{variant + 1})",
        "notes": "Population standard deviation per column (ddof = 0) with ids preserved.",
    }


def _gen_zscore(suite: str, variant: int, seed: int) -> dict[str, Any]:
    return _gen_vectors(suite, variant, seed, clusters=False)


def _gen_kmeans(suite: str, variant: int, seed: int) -> dict[str, Any]:
    return _gen_vectors(suite, variant, seed, clusters=True)


def _gen_pca(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 8 + (variant % 3) * 2
    d = 3 + (variant % 2)
    latent = rng.normal(0.0, 1.0, size=(n, d))
    scales = np.array([3.5, 1.8, 0.9, 0.4][:d])
    X = latent * scales
    X[:, 0] = X[:, 0] * 2.0 + 0.5 * X[:, 1]
    if suite == "heldout":
        X = X + np.arange(d) * 3.0
    if suite == "adversarial":
        X = np.round(X * 10.0) / 10.0
    return {
        "inputs": {"matrix": {"matrix": [[round(float(x), 5) for x in row] for row in X.tolist()]}},
        "title": f"PCA projection to two components ({suite} #{variant + 1})",
        "notes": "SVD on the column-centred matrix; top two principal components are returned.",
    }


# ---------------------------------------------------------------------------
# Goal specs
# ---------------------------------------------------------------------------


def _signals_specs() -> list[GoalSpec]:
    common = dict(family="Signals", domain=DOMAIN, accent="cyan")
    return [
        GoalSpec(
            id="fft_peaks",
            title="Find the dominant spectral peaks of a uniformly sampled series",
            short_title="FFT peak spectrum",
            question="Which frequencies dominate this uniformly sampled signal?",
            summary="Remove the mean, compute the one-sided amplitude spectrum and report the top three peaks with period and amplitude.",
            formal_statement="∃ spectrum ∈ Spectrum : UniformSeries ⊢ spectrum, with FFT amplitudes scaled by 2/n and the three largest peaks above DC.",
            stakes="Spectral peaks expose periodicity, vibration modes and sampling artefacts invisible in the raw trace.",
            expected_class="composed",
            inputs=(GoalPort("series", v.UNIFORM_SERIES),),
            outputs=(GoalPort("spectrum", v.SPECTRUM, ("spectral_decomposition",)),),
            keywords=("fft", "spectrum", "frequency", "peak", "periodic", "signal"),
            example_prompts=("Find the dominant frequencies in this uniform time series.",),
            plan=plan_of(
                [("fft_peaks", "surface", "fft_peaks", {"series": "input:series"}, {})],
                {"spectrum": "n0:spectrum"},
            ),
            generate=_gen_fft,
            oracle=fft_ref,
            tags=("signals", "spectral"),
            **common,
        ),
        GoalSpec(
            id="moving_average",
            title="Smooth a uniformly sampled series with an edge-padded moving average",
            short_title="Moving average",
            question="Produce a five-point centred moving average of this series without shortening it.",
            summary="Apply an edge-padded five-point moving average with mode-valid convolution so the output length equals the input length.",
            formal_statement="∃ series ∈ UniformSeries : UniformSeries ⊢ series, same length and dt, each output the mean of the padded five-sample window.",
            stakes="Smoothing suppresses noise before lag analysis, but naive windows lose length or distort edges.",
            expected_class="composed",
            inputs=(GoalPort("series", v.UNIFORM_SERIES),),
            outputs=(GoalPort("series", v.UNIFORM_SERIES, ("smoothed", "uniform_series")),),
            keywords=("moving average", "smooth", "window", "filter", "series"),
            example_prompts=("Smooth this series with a five-point moving average.",),
            plan=plan_of(
                [("moving_average", "surface", "moving_average", {"series": "input:series"}, {})],
                {"series": "n0:series"},
            ),
            generate=_gen_mavg,
            oracle=moving_avg_ref,
            tags=("signals", "smooth"),
            **common,
        ),
        GoalSpec(
            id="zscore_standardize",
            title="Standardise numeric columns to zero mean and unit population variance",
            short_title="Column z-scoring",
            question="Put every column of this numeric table on a comparable dimensionless scale.",
            summary="Centre each column and divide by its population standard deviation (ddof = 0), returning mean and std vectors.",
            formal_statement="∃ table ∈ VectorTable : VectorTable ⊢ table, with per-column mean 0 and population std 1, ids preserved.",
            stakes="Distance-based methods compare raw magnitudes unfairly unless each column is standardised.",
            expected_class="composed",
            inputs=(GoalPort("table", v.VECTOR_TABLE),),
            outputs=(GoalPort("table", v.VECTOR_TABLE, ("standardized",)),),
            keywords=("zscore", "z-score", "standardize", "standardise", "normalize", "columns"),
            example_prompts=("Standardise these columns to z-scores.",),
            plan=plan_of(
                [("zscore_standardize", "surface", "zscore_standardize", {"table": "input:table"}, {})],
                {"table": "n0:table"},
            ),
            generate=_gen_zscore,
            oracle=zscore_ref,
            tags=("signals", "scale"),
            **common,
        ),
        GoalSpec(
            id="pca_project",
            title="Project a numeric matrix onto its top two principal components",
            short_title="PCA projection",
            question="Reduce this matrix to two principal components and report explained variance.",
            summary="Compute the column mean, take the SVD of the centred matrix and project onto the top two components, reporting loadings, scores and variance ratios.",
            formal_statement="∃ projection ∈ ProjectionResult : NumericMatrix ⊢ projection, with scores Xc·Vᵀ, explained variance ratios and mean vector.",
            stakes="Dimensionality reduction exposes dominant variation and decorrelates features before modelling.",
            expected_class="composed",
            inputs=(GoalPort("matrix", v.NUMERIC_MATRIX),),
            outputs=(GoalPort("projection", v.PROJECTION_RESULT, ("dimension_reduced",)),),
            keywords=("pca", "principal components", "projection", "svd", "dimension reduction"),
            example_prompts=("Project this matrix onto its two leading principal components.",),
            plan=plan_of(
                [("pca_project", "surface", "pca_project", {"matrix": "input:matrix"}, {})],
                {"projection": "n0:projection"},
            ),
            generate=_gen_pca,
            oracle=pca_ref,
            tags=("signals", "projection"),
            **common,
        ),
        GoalSpec(
            id="kmeans_cluster",
            title="Cluster numeric vectors with deterministic k-means++",
            short_title="K-means clustering",
            question="Partition these vectors into three compact clusters.",
            summary="Run k-means with deterministic k-means++ seeding (k = 3, 40 iterations, seed 7) and report labels, centroids and inertia.",
            formal_statement="∃ labeling ∈ ClusterLabeling : VectorTable ⊢ labeling, with one label per vector, three centroids and recomputed inertia.",
            stakes="Deterministic clustering makes segmentation reproducible across runs and environments.",
            expected_class="composed",
            inputs=(GoalPort("table", v.VECTOR_TABLE),),
            outputs=(GoalPort("labeling", v.CLUSTER_LABELING, ("clustered",)),),
            keywords=("kmeans", "k-means", "cluster", "centroid", "inertia"),
            example_prompts=("Cluster these two-dimensional vectors into three groups.",),
            plan=plan_of(
                [("kmeans_cluster", "surface", "kmeans_cluster", {"table": "input:table"}, {})],
                {"labeling": "n0:labeling"},
            ),
            generate=_gen_kmeans,
            oracle=kmeans_ref,
            tags=("signals", "cluster"),
            **common,
        ),
    ]


SPECS: list[GoalSpec] = _signals_specs()

__all__ = ["SPECS", "fft_ref", "moving_avg_ref", "zscore_ref", "pca_ref", "kmeans_ref"]
