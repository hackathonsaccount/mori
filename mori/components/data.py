"""Generic data-shaping components (family: Data)."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

from ..algorithms import levenshtein, normalized_levenshtein
from ..core import REGISTRY, ComponentSpec, Port, T, V
from ..vocab import (
    NORMALIZED_TEXT,
    RAW_CSV,
    RAW_TEXT,
    SCORED_TABLE,
    SIMILARITY_SCORE,
    TABLE,
    TEXT_PAIR,
)
from ._util import ensure_dict, ensure_number, require

_INT_RE = re.compile(r"^-?(0|[1-9]\d*)$")
_FLOAT_RE = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?$")


def _coerce_cell(cell: str) -> Any:
    s = cell.strip()
    if s == "":
        return None
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


def csv_parse(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    raw = ensure_dict(inputs["raw"], "raw csv artifact")
    text = raw.get("text")
    require(isinstance(text, str) and text.strip() != "", "raw CSV artifact has no text")
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration as exc:  # pragma: no cover - guarded above
        raise ValueError("empty CSV") from exc
    columns = [h.strip() for h in header]
    require(all(columns), "CSV header contains an empty column name")
    require(len(set(columns)) == len(columns), "CSV header contains duplicate columns")
    rows: list[dict[str, Any]] = []
    for raw_row in reader:
        if not raw_row or all(c.strip() == "" for c in raw_row):
            continue
        if len(raw_row) != len(columns):
            raise ValueError(
                f"CSV row has {len(raw_row)} cells but header has {len(columns)} columns"
            )
        rows.append({col: _coerce_cell(cell) for col, cell in zip(columns, raw_row)})
    require(len(rows) > 0, "CSV contains no data rows")
    return {
        "table": {
            "columns": columns,
            "rows": rows,
            "n_rows": len(rows),
            "n_cols": len(columns),
            "source": raw.get("filename", "input.csv"),
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="csv_parse",
        name="CSV Parser",
        family="Data",
        stage="ingest",
        summary="Parse a raw delimited file into a typed table with inferred scalar cells.",
        inputs=(
            Port("raw", RAW_CSV, "Raw CSV artifact with a header row", role="delimited file"),
        ),
        outputs=(
            Port(
                "table",
                TABLE,
                "Typed table; empty cells become null, numeric cells become numbers",
                role="table",
                provides=("tabular",),
            ),
        ),
        effects=("tabular_artifact",),
        contribution="turns raw delimited text into a typed, inspectable table",
        preconditions=("header row with unique non-empty column names", "at least one data row"),
        postconditions=("every row has the same columns", "empty cells are null"),
        constraints=("UTF-8 text", "comma-separated"),
        cost_units=1.0,
        latency_ms=0.8,
        reliability=0.999,
        failure_modes=("ragged rows", "empty file", "duplicate headers"),
        verification=("unit tests for quoted fields, blanks and ragged rows",),
        callable=csv_parse,
        tags=("ingest", "table"),
    )
)


# ---------------------------------------------------------------------------


def table_dedupe(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "table")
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


REGISTRY.register(
    ComponentSpec(
        id="table_dedupe",
        name="Table Deduplicator",
        family="Data",
        stage="shape",
        summary="Remove exact duplicate rows while preserving first-seen order.",
        inputs=(Port("table", T("Table", V("R")), "Input table"),),
        outputs=(
            Port(
                "table",
                T("Table", V("R")),
                "Deduplicated table",
                provides=("deduplicated", "tabular"),
            ),
        ),
        effects=("deduplicated_table",),
        contribution="removes exact duplicate rows",
        postconditions=("no two rows are identical", "first occurrence is kept"),
        constraints=("row equality compares column values exactly",),
        cost_units=0.8,
        latency_ms=0.6,
        verification=("unit test with repeated rows",),
        callable=table_dedupe,
        tags=("clean", "table"),
    )
)


def table_sort(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "table")
    key = params.get("key")
    descending = bool(params.get("descending", False))
    columns = table["columns"]
    require(key is None or key in columns, f"sort key {key!r} is not a column")
    rows = list(table["rows"])

    def sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
        if key is None:
            return tuple(str(row.get(c)) for c in columns)
        val = row.get(key)
        return (val is None, val if val is not None else 0)

    try:
        rows.sort(key=sort_key, reverse=descending)
    except TypeError as exc:
        raise ValueError(f"column {key!r} is not orderable") from exc
    out = dict(table)
    out["rows"] = rows
    return {"table": out}


REGISTRY.register(
    ComponentSpec(
        id="table_sort",
        name="Table Sorter",
        family="Data",
        stage="shape",
        summary="Stable sort of a table by a named column (or canonical row order).",
        inputs=(Port("table", T("Table", V("R")), "Input table"),),
        outputs=(
            Port(
                "table",
                T("Table", V("R")),
                "Sorted table",
                provides=("sorted", "tabular"),
            ),
        ),
        effects=("sorted_table",),
        contribution="orders rows deterministically for downstream joins and reports",
        preconditions=("sort column, when given, exists and is orderable",),
        constraints=("stable sort",),
        cost_units=0.6,
        latency_ms=0.4,
        verification=("unit test for ascending and descending order",),
        callable=table_sort,
        params={"key": None, "descending": False},
        tags=("shape", "table"),
    )
)


# ---------------------------------------------------------------------------


def _text_of(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict) and isinstance(value.get("text"), str):
        return value["text"]
    raise ValueError("expected a string or an object with a text field")


def text_normalize(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    text = _text_of(inputs["text"])
    norm = re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()
    norm = re.sub(r"\s+", " ", norm)
    return {"text": {"text": norm, "original_length": len(text)}}


REGISTRY.register(
    ComponentSpec(
        id="text_normalize",
        name="Text Normalizer",
        family="Text",
        stage="shape",
        summary="Lowercase, strip punctuation and collapse whitespace.",
        inputs=(Port("text", RAW_TEXT, "Raw text or {text} object"),),
        outputs=(
            Port(
                "text",
                NORMALIZED_TEXT,
                "Normalized text",
                provides=("normalized_text",),
            ),
        ),
        effects=("normalized_text",),
        contribution="canonicalizes text for deterministic comparison",
        postconditions=("ASCII lowercase alphanumeric words separated by single spaces",),
        constraints=("ASCII-oriented normalization",),
        cost_units=0.4,
        latency_ms=0.1,
        failure_modes=("non-string input",),
        verification=("unit test with punctuation and mixed case",),
        callable=text_normalize,
        tags=("text", "clean"),
    )
)


def levenshtein_similarity(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    pair = ensure_dict(inputs["pair"], "pair")
    a, b = str(pair.get("a", "")), str(pair.get("b", ""))
    dist = levenshtein(a, b)
    return {"score": {"distance": dist, "similarity": normalized_levenshtein(a, b), "a": a, "b": b}}


REGISTRY.register(
    ComponentSpec(
        id="levenshtein_similarity",
        name="Edit-Distance Similarity",
        family="Text",
        stage="infer",
        summary="Compute Levenshtein distance and normalized similarity for a string pair.",
        inputs=(Port("pair", TEXT_PAIR, "Object with string fields a and b"),),
        outputs=(
            Port(
                "score",
                SIMILARITY_SCORE,
                "distance and normalized similarity in [0, 1]",
                provides=("string_similarity",),
            ),
        ),
        effects=("string_similarity",),
        contribution="quantifies surface similarity between two labels",
        constraints=("character-level edit distance",),
        cost_units=0.7,
        latency_ms=0.2,
        failure_modes=("very long strings are quadratic in time",),
        verification=("unit tests against known edit distances",),
        callable=levenshtein_similarity,
        tags=("text", "similarity"),
    )
)


def top_k_select(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "scored table")
    rows = list(table.get("rows", []))
    k = int(params.get("k", 5))
    require(k >= 0, "k must be non-negative")
    for row in rows:
        ensure_number(row.get("score"), "score")
    rows.sort(key=lambda r: (-float(r["score"]), str(r.get("id", ""))))
    out = dict(table)
    out["rows"] = rows[:k]
    out["k"] = k
    return {"table": out}


REGISTRY.register(
    ComponentSpec(
        id="top_k_select",
        name="Top-K Selector",
        family="Data",
        stage="shape",
        summary="Select the k highest-scoring rows, breaking ties by id.",
        inputs=(Port("table", SCORED_TABLE, "Table with id and numeric score columns"),),
        outputs=(
            Port(
                "table",
                SCORED_TABLE,
                "Top-k rows in descending score order",
                provides=("top_k", "ranked"),
            ),
        ),
        effects=("ranked_subset",),
        contribution="truncates a ranked table to its k strongest rows",
        preconditions=("every row has a numeric score", "k >= 0"),
        constraints=("score column must exist on every row",),
        cost_units=0.5,
        latency_ms=0.3,
        failure_modes=("missing score", "negative k"),
        verification=("unit test with ties and k > n",),
        callable=top_k_select,
        params={"k": 5},
        tags=("select", "table"),
    )
)
