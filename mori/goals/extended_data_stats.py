"""Extended benchmark goals: data/text and statistics domains.

All generators are deterministic seeded functions of ``(suite, variant, seed)``.
All oracles are independent re-implementations of the expected computation and
never call the component implementations.
"""

from __future__ import annotations

import csv
import io
import math
import re
from typing import Any

import numpy as np

from .. import vocab as v
from ..core import T
from ..planner import GoalPort
from .extended_base import GoalSpec, plan_of

DOMAIN = "data_and_text"
DOMAIN_STATS = "statistics"


# ---------------------------------------------------------------------------
# CSV / text helpers
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^-?(0|[1-9]\d*)$")
_FLOAT_RE = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?$")


def coerce_cell(cell: str) -> Any:
    s = cell.strip()
    if s == "":
        return None
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


def _csv_text(header: list[str], rows: list[list[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue()


def csv_parse_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    raw = inputs["raw"]
    text = raw.get("text")
    reader = csv.reader(io.StringIO(str(text)))
    header = next(reader)
    columns = [h.strip() for h in header]
    rows: list[dict[str, Any]] = []
    for raw_row in reader:
        if not raw_row or all(c.strip() == "" for c in raw_row):
            continue
        rows.append({col: coerce_cell(cell) for col, cell in zip(columns, raw_row)})
    return {
        "table": {
            "columns": columns,
            "rows": rows,
            "n_rows": len(rows),
            "n_cols": len(columns),
            "source": raw.get("filename", "input.csv"),
        }
    }


def dedupe_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    table = csv_parse_ref(inputs)["table"]
    seen: set[str] = set()
    rows: list[dict[str, Any]] = []
    for row in table["rows"]:
        key = repr(sorted(row.items()))
        if key not in seen:
            seen.add(key)
            rows.append(dict(row))
    out = dict(table)
    out["rows"] = rows
    out["n_rows"] = len(rows)
    out["removed"] = table["n_rows"] - len(rows)
    return {"table": out}


def sort_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    table = csv_parse_ref(inputs)["table"]
    columns = table["columns"]
    rows = list(table["rows"])
    rows.sort(key=lambda row: tuple(str(row.get(c)) for c in columns))
    out = dict(table)
    out["rows"] = rows
    return {"table": out}


def text_norm_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    raw = inputs["text"]
    if isinstance(raw, str):
        text = raw
    elif isinstance(raw, dict) and isinstance(raw.get("text"), str):
        text = raw["text"]
    else:
        raise ValueError("raw text artifact must be a string or {text: str}")
    norm = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    norm = re.sub(r"\s+", " ", norm)
    return {"text": {"text": norm, "original_length": len(text)}}


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def levenshtein_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    pair = inputs["pair"]
    a, b = str(pair.get("a", "")), str(pair.get("b", ""))
    dist = levenshtein(a, b)
    m = max(len(a), len(b))
    sim = 1.0 if m == 0 else 1.0 - dist / m
    return {"score": {"distance": dist, "similarity": sim, "a": a, "b": b}}


def top_k_ref(inputs: dict[str, Any], k: int = 5) -> dict[str, Any]:
    table = inputs["table"]
    rows = list(table.get("rows", []))
    rows.sort(key=lambda r: (-float(r["score"]), str(r.get("id", ""))))
    out = dict(table)
    out["rows"] = rows[:k]
    out["k"] = k
    return {"table": out}


# ---------------------------------------------------------------------------
# CSV generators
# ---------------------------------------------------------------------------


def _cell_variants(rng: Any, variant: int, adversarial: bool) -> list[str]:
    base = [
        str(int(rng.integers(-20, 120))),
        f"{float(rng.uniform(0.5, 99.5)):.2f}",
        str(int(rng.integers(1, 9))),
        "007",
        " 42 ",
        "",
        "alpha",
        "Q-17",
        "true",
    ]
    if adversarial:
        base += ["a,b", 'quote " inside', "-0.50", "000", "  ", "None", "12,345"]
    return base


def _gen_csv(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    adversarial = suite == "adversarial"
    columns_pool = [
        ["sku", "qty", "price", "note"],
        ["id", "value", "flag"],
        ["name", "score", "ratio", "code"],
        ["region", "units", "revenue"],
    ]
    header = list(columns_pool[variant % len(columns_pool)])
    n = 4 + (variant % 4) + (3 if adversarial else 0) + (1 if suite == "heldout" else 0)
    cells = _cell_variants(rng, variant, adversarial)
    rows: list[list[str]] = []
    for i in range(n):
        row = []
        for j in range(len(header)):
            choice = cells[int(rng.integers(0, len(cells)))]
            if suite == "development" and (i + j) % 3 == 0:
                choice = str(i + j + 1)
            row.append(choice)
        rows.append(row)
    if adversarial and len(rows) >= 2:
        rows.insert(1, ["" for _ in header])
    text = _csv_text(header, rows)
    return {
        "inputs": {"raw": {"text": text, "filename": f"{suite}_{variant}_records.csv"}},
        "title": f"Typed CSV ingest ({suite} #{variant + 1})",
        "notes": "Quoted fields, blanks, mixed scalar cells and leading zeros are preserved exactly.",
    }


def _gen_dedupe(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    adversarial = suite == "adversarial"
    header = ["account", "amount", "memo"]
    base = [
        [f"acct_{int(rng.integers(10, 99))}", str(int(rng.integers(1, 500))), "ok"],
        [f"acct_{int(rng.integers(10, 99))}", f"{float(rng.uniform(1, 50)):.2f}", "review"],
        ["acct_07", "100", ""],
    ]
    rows = [list(r) for r in base]
    for _ in range(2 + (variant % 3) + (2 if adversarial else 0)):
        rows.append(list(base[int(rng.integers(0, len(base)))]))
    if adversarial:
        rows.append([str(x) for x in rows[0]])
        rows.append(["acct_07", "100", ""])
    text = _csv_text(header, rows)
    return {
        "inputs": {"raw": {"text": text, "filename": f"{suite}_{variant}_dupes.csv"}},
        "title": f"Deduplicate exact ledger rows ({suite} #{variant + 1})",
        "notes": "First-seen order is preserved; the removed-row count is recomputed from the parsed table.",
    }


def _gen_sort(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    adversarial = suite == "adversarial"
    header = ["key", "value", "rank"]
    rows = []
    n = 5 + (variant % 4) + (3 if adversarial else 0)
    for i in range(n):
        rows.append(
            [
                str(int(rng.integers(-5, 30))),
                f"{float(rng.uniform(-10, 10)):.2f}",
                str(int(rng.integers(0, 5))),
            ]
        )
    if adversarial:
        rows.append(["010", "1.00", "0"])
        rows.append(["9", "1.0", "0"])
    text = _csv_text(header, rows)
    return {
        "inputs": {"raw": {"text": text, "filename": f"{suite}_{variant}_sort.csv"}},
        "title": f"Canonical table sort ({suite} #{variant + 1})",
        "notes": "The reference plan uses the component's default canonical (all-column, ascending) ordering.",
    }


def _gen_text(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    fragments = [
        "  Hello,   WORLD!! ",
        "Order #A-104: ship & invoice",
        "Café — déjà vu; naïve résumé",
        "MiXeD\tCASE\nwith   newlines",
        "!!!",
        "",
        "Version 2.0.1 (stable)",
        "  leading and trailing  ",
    ]
    if suite == "adversarial":
        fragments += ["A1B2-C3_D4/E5", "    ", "Ünïcödé Ω≈ç√", "1234567890"]
    text = fragments[(variant + len(suite)) % len(fragments)]
    if variant % 3 == 1:
        text = text + " " + fragments[int(rng.integers(0, len(fragments)))]
    return {
        "inputs": {"text": text},
        "title": f"Text normalisation ({suite} #{variant + 1})",
        "notes": "Lowercase ASCII word normalisation with punctuation collapse and length accounting.",
    }


def _gen_pair(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    words = ["acme", "globex", "initech", "umbrella", "stark", "wayne", "tyrell"]
    a = words[int(rng.integers(0, len(words)))]
    b = words[int(rng.integers(0, len(words)))]
    if variant % 2 == 0:
        b = a[:-1] + "x" if a else "x"
    if suite == "adversarial":
        a, b = ("", "") if variant % 2 == 0 else ("kitten", "sitting")
    if suite == "heldout":
        a = f"{a}_supply"
        b = f"{b}_suplly"
    return {
        "inputs": {"pair": {"a": a, "b": b}},
        "title": f"Edit-distance similarity ({suite} #{variant + 1})",
        "notes": "Character edit distance and max-length normalised similarity in [0, 1].",
    }


def _gen_topk(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 4 + variant + (3 if suite == "adversarial" else 0)
    rows = []
    for i in range(n):
        score = float(rng.uniform(-5, 10))
        if suite == "adversarial" and i < 3:
            score = 1.0
        rows.append({"id": f"item_{i:02d}", "score": round(score, 4), "note": f"n{i}"})
    table = {"columns": ["id", "score", "note"], "rows": rows, "source": f"{suite}_scores.csv"}
    return {
        "inputs": {"table": table},
        "title": f"Top-k scored rows ({suite} #{variant + 1})",
        "notes": "Ties are broken by ascending string id; the default k is five.",
    }


# ---------------------------------------------------------------------------
# Data/text goal specs
# ---------------------------------------------------------------------------

DATA_ROW = T("DataRow")
TEXT_ROW = T("TextRow")
DEDUPE_ROW = T("DedupeRow")
SORT_ROW = T("SortRow")


def _data_specs() -> list[GoalSpec]:
    common = dict(family="Data & text", domain=DOMAIN, accent="slate")
    return [
        GoalSpec(
            id="csv_parse",
            title="Parse a raw CSV file into a typed table",
            short_title="Typed CSV ingest",
            question="Parse this delimited export into a table with inferred numeric cells and preserved blanks.",
            summary="Read a comma-separated file with a header row, coerce numeric-looking cells, preserve blank cells as null, and report table dimensions and source.",
            formal_statement="∃ table ∈ Table<DataRow> : raw CSV ⊢ table, with one row per non-empty record, typed scalar cells, null blanks and a stable column list.",
            stakes="Every downstream tabular capability depends on a faithful, typed parse rather than ad-hoc string splitting.",
            expected_class="composed",
            inputs=(GoalPort("raw", T("RawCSV", DATA_ROW), ("tabular",)),),
            outputs=(GoalPort("table", T("Table", DATA_ROW), ("tabular",)),),
            keywords=("csv", "parse", "table", "delimited", "ingest", "typed", "header"),
            example_prompts=("Parse this CSV export into a typed table.",),
            plan=plan_of(
                [("csv_parse", "surface", "csv_parse", {"raw": "input:raw"}, {})],
                {"table": "n0:table"},
            ),
            generate=_gen_csv,
            oracle=csv_parse_ref,
            tags=("data", "csv", "ingest"),
            **common,
        ),
        GoalSpec(
            id="csv_dedupe",
            title="Deduplicate exact rows in a raw CSV",
            short_title="CSV exact dedupe",
            question="Remove exact duplicate rows from this CSV while preserving first-seen order.",
            summary="Parse a raw CSV into a typed table, remove rows whose typed values are identical, and report how many rows were removed.",
            formal_statement="∃ table ∈ Table<DedupeRow> : raw CSV ⊢ table, with no two rows equal and first occurrences retained in order.",
            stakes="Duplicate records silently inflate totals and downstream statistics; exact dedupe is the first cleanup step.",
            expected_class="composed",
            inputs=(GoalPort("raw", T("RawCSV", DEDUPE_ROW), ("tabular",)),),
            outputs=(GoalPort("table", T("Table", DEDUPE_ROW), ("deduplicated",)),),
            keywords=("dedupe", "deduplicate", "duplicate rows", "csv", "clean table"),
            example_prompts=("Drop duplicate rows from this CSV and tell me how many were removed.",),
            plan=plan_of(
                [
                    ("csv_parse", "surface", "csv_parse", {"raw": "input:raw"}, {}),
                    ("table_dedupe", "surface", "table_dedupe", {"table": "n0:table"}, {}),
                ],
                {"table": "n1:table"},
            ),
            generate=_gen_dedupe,
            oracle=dedupe_ref,
            tags=("data", "csv", "dedupe"),
            **common,
        ),
        GoalSpec(
            id="csv_sort",
            title="Canonically sort a typed CSV table",
            short_title="CSV canonical sort",
            question="Sort this CSV table canonically so downstream joins are deterministic.",
            summary="Parse a raw CSV and apply the component's default canonical ordering: all columns compared as strings, ascending, stable.",
            formal_statement="∃ table ∈ Table<SortRow> : raw CSV ⊢ table, with rows in ascending canonical all-column string order.",
            stakes="Deterministic ordering makes downstream comparisons reproducible and eliminates accidental order dependence.",
            expected_class="composed",
            inputs=(GoalPort("raw", T("RawCSV", SORT_ROW), ("tabular",)),),
            outputs=(GoalPort("table", T("Table", SORT_ROW), ("sorted",)),),
            keywords=("sort", "order", "csv", "table", "canonical"),
            example_prompts=("Sort this table canonically by all columns.",),
            plan=plan_of(
                [
                    ("csv_parse", "surface", "csv_parse", {"raw": "input:raw"}, {}),
                    ("table_sort", "surface", "table_sort", {"table": "n0:table"}, {}),
                ],
                {"table": "n1:table"},
            ),
            generate=_gen_sort,
            oracle=sort_ref,
            tags=("data", "csv", "sort"),
            **common,
        ),
        GoalSpec(
            id="text_normalize",
            title="Normalise text into canonical lowercase words",
            short_title="Text normalisation",
            question="Normalise this text to lowercase ASCII alphanumeric words separated by single spaces.",
            summary="Lowercase the text, replace non-alphanumeric runs with spaces, trim and collapse whitespace, and report the original length.",
            formal_statement="∃ text ∈ NormalizedText : raw text ⊢ text, with only lowercase a-z, digits and single spaces.",
            stakes="Canonical text is required for deterministic matching, deduplication and similarity scoring.",
            expected_class="composed",
            inputs=(GoalPort("text", v.RAW_TEXT),),
            outputs=(GoalPort("text", v.NORMALIZED_TEXT, ("normalized_text",)),),
            keywords=("text", "normalize", "lowercase", "punctuation", "whitespace"),
            example_prompts=("Normalise this free-text field for matching.",),
            plan=plan_of(
                [("text_normalize", "surface", "text_normalize", {"text": "input:text"}, {})],
                {"text": "n0:text"},
            ),
            generate=_gen_text,
            oracle=text_norm_ref,
            tags=("data", "text", "clean"),
            **common,
        ),
        GoalSpec(
            id="levenshtein_similarity",
            title="Measure edit-distance similarity between two strings",
            short_title="Edit-distance similarity",
            question="How similar are these two labels under character-level edit distance?",
            summary="Compute the Levenshtein distance and the max-length normalised similarity in [0, 1] for a string pair.",
            formal_statement="∃ score ∈ SimilarityScore : (a, b) ⊢ score, with distance = edit distance and similarity = 1 − distance / max(|a|, |b|).",
            stakes="Fuzzy label matching is the backbone of entity resolution and near-duplicate detection.",
            expected_class="composed",
            inputs=(GoalPort("pair", v.TEXT_PAIR),),
            outputs=(GoalPort("score", v.SIMILARITY_SCORE, ("string_similarity",)),),
            keywords=("levenshtein", "edit distance", "similarity", "string", "fuzzy match"),
            example_prompts=("Score how similar these two vendor names are.",),
            plan=plan_of(
                [("levenshtein_similarity", "surface", "levenshtein_similarity", {"pair": "input:pair"}, {})],
                {"score": "n0:score"},
            ),
            generate=_gen_pair,
            oracle=levenshtein_ref,
            tags=("data", "text", "similarity"),
            **common,
        ),
        GoalSpec(
            id="top_k_select",
            title="Select the top-k highest-scoring rows",
            short_title="Top-k selection",
            question="Keep only the five strongest rows from this scored table, with deterministic tie-breaking.",
            summary="Validate numeric scores, sort descending by score with ascending id tie-breaks, and truncate to the default k = 5.",
            formal_statement="∃ table ∈ ScoredTable : scored rows ⊢ top-5 rows in descending score order, ties by ascending id.",
            stakes="Ranked shortlists drive review queues and alerts; unstable ties make results irreproducible.",
            expected_class="composed",
            inputs=(GoalPort("table", v.SCORED_TABLE),),
            outputs=(GoalPort("table", v.SCORED_TABLE, ("top_k", "ranked")),),
            keywords=("top k", "top-k", "rank", "select", "score", "shortlist"),
            example_prompts=("Give me the five highest-scoring records.",),
            plan=plan_of(
                [("top_k_select", "surface", "top_k_select", {"table": "input:table"}, {})],
                {"table": "n0:table"},
            ),
            generate=_gen_topk,
            oracle=top_k_ref,
            tags=("data", "rank", "select"),
            **common,
        ),
    ]


# ---------------------------------------------------------------------------
# Statistics oracles
# ---------------------------------------------------------------------------


def _xy_regression(data: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(data.get("x"), dtype=float)
    y = np.asarray(data.get("y"), dtype=float).reshape(-1)
    return x, y


def ols_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    X, y = _xy_regression(inputs["data"])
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


def ridge_ref(inputs: dict[str, Any], alpha: float = 1.0) -> dict[str, Any]:
    X, y = _xy_regression(inputs["data"])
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
            "alpha": float(alpha),
        }
    }


def bootstrap_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    sample = inputs["sample"]
    x = np.asarray(sample.get("values"), dtype=float).reshape(-1)
    resamples, alpha, seed = 600, 0.05, 11
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, x.size, size=(resamples, x.size))
    samples = x[idx]
    boots = samples.mean(axis=1)
    est = float(x.mean())
    lo, hi = np.quantile(boots, [alpha / 2, 1 - alpha / 2])
    return {
        "estimate": {
            "statistic": "mean",
            "estimate": est,
            "low": float(lo),
            "high": float(hi),
            "confidence": 1 - alpha,
            "resamples": resamples,
            "n": int(x.size),
        }
    }


def pearson_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    from scipy import stats as st

    data = inputs["data"]
    x = np.asarray(data.get("x"), dtype=float).reshape(-1)
    y = np.asarray(data.get("y"), dtype=float).reshape(-1)
    stat = float(np.corrcoef(x, y)[0, 1])
    p = float(2 * st.t.sf(abs(stat) * np.sqrt((x.size - 2) / max(1e-15, 1 - stat**2)), df=x.size - 2))
    return {
        "summary": {
            "method": "pearson",
            "statistic": stat,
            "p_value": p,
            "n": int(x.size),
            "strength": "strong" if abs(stat) >= 0.7 else ("moderate" if abs(stat) >= 0.4 else "weak"),
        }
    }


def spearman_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    from scipy import stats as st

    data = inputs["data"]
    x = np.asarray(data.get("x"), dtype=float).reshape(-1)
    y = np.asarray(data.get("y"), dtype=float).reshape(-1)
    res = st.spearmanr(x, y)
    stat, p = float(res.statistic), float(res.pvalue)
    return {
        "summary": {
            "method": "spearman",
            "statistic": stat,
            "p_value": p,
            "n": int(x.size),
            "strength": "strong" if abs(stat) >= 0.7 else ("moderate" if abs(stat) >= 0.4 else "weak"),
        }
    }


def histogram_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    values = inputs["values"]
    x = np.asarray(values.get("values"), dtype=float).reshape(-1)
    counts, edges = np.histogram(x, bins=10)
    return {"histogram": {"edges": edges.tolist(), "counts": counts.tolist(), "n": int(x.size), "bins": 10}}


# ---------------------------------------------------------------------------
# Statistics generators
# ---------------------------------------------------------------------------


def _gen_regression(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 6 + variant + (2 if suite == "adversarial" else 0)
    d = 1 + (variant % 2)
    X = rng.normal(0, 2.0, size=(n, d))
    if suite == "adversarial" and d == 2:
        X[:, 1] = X[:, 0] * 2.0 + rng.normal(0, 0.01, size=n)
    beta = rng.normal(1.0, 2.0, size=d)
    intercept = float(rng.normal(3.0, 1.0))
    noise = rng.normal(0, 0.15 if suite != "adversarial" else 0.8, size=n)
    y = intercept + X @ beta + noise
    data = {"x": X.tolist(), "y": y.tolist()}
    return {
        "inputs": {"data": data},
        "title": f"Linear model fit ({suite} #{variant + 1})",
        "notes": "Ordinary least squares with intercept; coefficients and R² are recomputed independently.",
    }


def _gen_ridge(suite: str, variant: int, seed: int) -> dict[str, Any]:
    built = _gen_regression(suite, variant, seed)
    X = np.asarray(built["inputs"]["data"]["x"], dtype=float)
    if suite in ("heldout", "adversarial") and X.shape[1] >= 2:
        X[:, -1] = X[:, 0] * 1.5 + 0.001
        built["inputs"]["data"]["x"] = X.tolist()
    built["title"] = f"Ridge model fit ({suite} #{variant + 1})"
    built["notes"] = "L2-regularised least squares with an unpenalised intercept and alpha = 1.0."
    return built


def _gen_bootstrap(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 7 + variant * 2
    values = rng.normal(10.0, 3.0, size=n).tolist()
    if suite == "adversarial":
        values += [100.0, -60.0, 5.0, 5.0]
    elif suite == "heldout":
        values = (np.asarray(values) ** 1.4).tolist()
    return {
        "inputs": {"sample": {"values": values}},
        "title": f"Bootstrap mean interval ({suite} #{variant + 1})",
        "notes": "Percentile bootstrap with 600 resamples, alpha 0.05 and seed 11.",
    }


def _gen_xy(suite: str, variant: int, seed: int, method: str) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 6 + variant + (3 if suite == "adversarial" else 0)
    x = rng.normal(0, 3.0, size=n)
    if method == "pearson":
        y = 0.8 * x + rng.normal(0, 1.2 if suite != "adversarial" else 4.0, size=n)
        if variant % 4 == 0:
            y = 2.5 * x + 1.0
        if suite == "adversarial" and variant % 2 == 1:
            y = rng.normal(0, 1.0, size=n)
    else:
        y = np.round(0.7 * x + rng.normal(0, 1.5, size=n), 1)
        if suite == "adversarial":
            x = np.round(x, 0)
            y = np.round(y, 0)
    return {
        "inputs": {"data": {"x": x.tolist(), "y": y.tolist()}},
        "title": f"{method.title()} correlation ({suite} #{variant + 1})",
        "notes": "Association statistic, two-sided p-value, sample size and a strength label.",
    }


def _gen_pearson(suite: str, variant: int, seed: int) -> dict[str, Any]:
    return _gen_xy(suite, variant, seed, "pearson")


def _gen_spearman(suite: str, variant: int, seed: int) -> dict[str, Any]:
    return _gen_xy(suite, variant, seed, "spearman")


def _gen_histogram(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    n = 5 + variant * 2 + (3 if suite == "adversarial" else 0)
    values = rng.normal(0, 1, size=n).tolist()
    if suite == "adversarial" and variant % 2 == 1:
        values = [4.2] * n
    elif suite == "heldout":
        values = (np.asarray(values) * 50 + 200).tolist()
    return {
        "inputs": {"values": {"values": values}},
        "title": f"Histogram summary ({suite} #{variant + 1})",
        "notes": "Ten equal-width bins over the observed range; counts must sum to n.",
    }


# ---------------------------------------------------------------------------
# Statistics specs
# ---------------------------------------------------------------------------


def _stats_specs() -> list[GoalSpec]:
    common = dict(family="Statistics", domain=DOMAIN_STATS, accent="teal")
    return [
        GoalSpec(
            id="linear_regression",
            title="Fit an ordinary least-squares linear model",
            short_title="OLS regression",
            question="Fit a linear model with intercept and report its coefficients, RMSE and R².",
            summary="Estimate an ordinary least-squares model from a numeric design matrix and target vector, with intercept, residual error and explained variance.",
            formal_statement="∃ model ∈ RegressionModel : XYTable ⊢ model, minimising squared residuals with an intercept term.",
            stakes="Regression is the default quantitative baseline for effect estimation and forecasting.",
            expected_class="composed",
            inputs=(GoalPort("data", v.XY_TABLE),),
            outputs=(GoalPort("model", v.REGRESSION_MODEL, ("fitted_linear_model",)),),
            keywords=("linear regression", "ols", "least squares", "regression", "rmse", "r2"),
            example_prompts=("Fit a linear model to these observations.",),
            plan=plan_of(
                [("linear_regression", "surface", "linear_regression", {"data": "input:data"}, {})],
                {"model": "n0:model"},
            ),
            generate=_gen_regression,
            oracle=ols_ref,
            tags=("stats", "regression"),
            **common,
        ),
        GoalSpec(
            id="ridge_regression",
            title="Fit an L2-regularised linear model",
            short_title="Ridge regression",
            question="Fit a ridge regression with an unpenalised intercept and alpha = 1.",
            summary="Solve the L2-regularised normal equations, keeping the intercept unpenalised, and report coefficients, RMSE and R².",
            formal_statement="∃ model ∈ RegressionModel : XYTable ⊢ model, minimising squared error plus alpha·||coefficients||² with an unpenalised intercept.",
            stakes="Regularisation stabilises estimates when features are collinear or nearly redundant.",
            expected_class="composed",
            inputs=(GoalPort("data", v.XY_TABLE),),
            outputs=(GoalPort("model", v.REGRESSION_MODEL, ("fitted_linear_model", "regularised")),),
            keywords=("ridge", "regularised", "regularized", "collinearity", "regression"),
            example_prompts=("Fit a ridge model with alpha one to these collinear features.",),
            plan=plan_of(
                [("ridge_regression", "surface", "ridge_regression", {"data": "input:data"}, {})],
                {"model": "n0:model"},
            ),
            generate=_gen_ridge,
            oracle=ridge_ref,
            tags=("stats", "regression", "regularisation"),
            **common,
        ),
        GoalSpec(
            id="bootstrap_ci",
            title="Estimate a bootstrap confidence interval for the mean",
            short_title="Bootstrap mean CI",
            question="Give me a percentile bootstrap interval for the sample mean.",
            summary="Resample the observed values with replacement 600 times and return the 2.5th and 97.5th percentiles of the bootstrap mean distribution.",
            formal_statement="∃ estimate ∈ IntervalEstimate : sample ⊢ estimate, with low/high percentile bounds from a seeded bootstrap.",
            stakes="Point estimates without uncertainty hide how fragile a conclusion is.",
            expected_class="composed",
            inputs=(GoalPort("sample", v.SAMPLE_VECTOR),),
            outputs=(GoalPort("estimate", v.INTERVAL_ESTIMATE, ("uncertainty_interval",)),),
            keywords=("bootstrap", "confidence interval", "uncertainty", "resample", "mean"),
            example_prompts=("Bootstrap a 95% confidence interval for this sample mean.",),
            plan=plan_of(
                [("bootstrap_ci", "surface", "bootstrap_ci", {"sample": "input:sample"}, {})],
                {"estimate": "n0:estimate"},
            ),
            generate=_gen_bootstrap,
            oracle=bootstrap_ref,
            tags=("stats", "uncertainty"),
            **common,
        ),
        GoalSpec(
            id="pearson_correlation",
            title="Measure linear correlation with a significance test",
            short_title="Pearson correlation",
            question="Are these two numeric vectors linearly associated?",
            summary="Compute Pearson's r, a two-sided t-test p-value, the sample size and a strength label.",
            formal_statement="∃ summary ∈ CorrelationSummary : paired vectors ⊢ summary, with r ∈ [-1, 1] and a two-sided p-value.",
            stakes="Correlation screening is a standard first pass before causal or predictive modelling.",
            expected_class="composed",
            inputs=(GoalPort("data", v.XY_TABLE),),
            outputs=(GoalPort("summary", v.CORRELATION_SUMMARY, ("linear_association",)),),
            keywords=("pearson", "correlation", "linear association", "p-value"),
            example_prompts=("Test whether these two measurements are linearly correlated.",),
            plan=plan_of(
                [("pearson_correlation", "surface", "pearson_correlation", {"data": "input:data"}, {})],
                {"summary": "n0:summary"},
            ),
            generate=_gen_pearson,
            oracle=pearson_ref,
            tags=("stats", "correlation"),
            **common,
        ),
        GoalSpec(
            id="spearman_correlation",
            title="Measure rank correlation with a significance test",
            short_title="Spearman correlation",
            question="Do these two measurements move together monotonically, even if not linearly?",
            summary="Compute Spearman's rank correlation, its two-sided p-value, sample size and strength label.",
            formal_statement="∃ summary ∈ CorrelationSummary : paired vectors ⊢ summary, with rank statistic ∈ [-1, 1] and a two-sided p-value.",
            stakes="Rank correlation is robust to monotone non-linearity and heavy-tailed measurements.",
            expected_class="composed",
            inputs=(GoalPort("data", v.XY_TABLE),),
            outputs=(GoalPort("summary", v.CORRELATION_SUMMARY, ("monotonic_association",)),),
            keywords=("spearman", "rank correlation", "monotonic", "p-value"),
            example_prompts=("Check for a monotonic association between these two variables.",),
            plan=plan_of(
                [("spearman_correlation", "surface", "spearman_correlation", {"data": "input:data"}, {})],
                {"summary": "n0:summary"},
            ),
            generate=_gen_spearman,
            oracle=spearman_ref,
            tags=("stats", "correlation", "rank"),
            **common,
        ),
        GoalSpec(
            id="histogram",
            title="Summarise a numeric vector as a histogram",
            short_title="Histogram",
            question="Bin these observations into ten equal-width buckets and report the counts.",
            summary="Compute a ten-bin histogram over a numeric vector, returning bin edges and per-bin counts.",
            formal_statement="∃ histogram ∈ Histogram : numeric values ⊢ histogram, with counts summing to the number of observations.",
            stakes="Distribution shape exposes skew, outliers and multimodality that a mean alone hides.",
            expected_class="composed",
            inputs=(GoalPort("values", v.NUMERIC_VECTOR),),
            outputs=(GoalPort("histogram", v.HISTOGRAM, ("binned_distribution",)),),
            keywords=("histogram", "distribution", "bins", "counts", "summary"),
            example_prompts=("Histogram these measurements into ten bins.",),
            plan=plan_of(
                [("histogram", "surface", "histogram", {"values": "input:values"}, {})],
                {"histogram": "n0:histogram"},
            ),
            generate=_gen_histogram,
            oracle=histogram_ref,
            tags=("stats", "distribution"),
            **common,
        ),
    ]


SPECS: list[GoalSpec] = _data_specs() + _stats_specs()

__all__ = ["SPECS", "csv_parse_ref", "dedupe_ref", "sort_ref", "text_norm_ref", "levenshtein_ref", "top_k_ref", "ols_ref", "ridge_ref", "bootstrap_ref", "pearson_ref", "spearman_ref", "histogram_ref"]
