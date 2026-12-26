"""Autonomous Capability Invention Engine (MORI 3.0, Phase 2).

ACIE addresses goals or missing capabilities that the declared library cannot
cover.  It follows a strict, auditable lifecycle and never promotes generated
code without independent verification:

    PROPOSED → SPECIFIED → GENERATED → TYPE_CHECKED → TESTED →
    ADVERSARIAL_TESTED → REPRODUCIBLE → VERIFIED → REGISTERED

Any failure transitions the invention to ``REJECTED``; the failed stage,
reasons and counterexamples are retained rather than discarded.

Trust boundary
--------------
Generated source is *never* imported or executed in the API process.  It is
sent to a short-lived subprocess (``mori.acie_worker``) with restricted
builtins, an audit hook blocking filesystem/network/subprocess operations and
POSIX rlimits.  This is process-level isolation with Python-level guards, not
a hardened container/VM; treat it accordingly (see docs/MORI_3_SECURITY.md).
"""

from __future__ import annotations

import ast
import copy
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Mapping, Sequence

from . import __version__
from .core import T, Type, Port, REGISTRY, unify
from .json_safe import sanitize_json
from .planner import discover as planner_discover
from .storage import RunStore, default_store

SCHEMA = "mori.acie.v1"
SCHEMA_INVENTION = "mori.acie.invention.v1"
SCHEMA_SPEC = "mori.acie.component_spec.v1"
NAMESPACE = "acie_inventions"

ROOT = Path(__file__).resolve().parents[1]
GENERATED_TIMEOUT_S = 8.0
GENERATED_CPU_SECONDS = 3

LIFECYCLE = (
    "PROPOSED",
    "SPECIFIED",
    "GENERATED",
    "TYPE_CHECKED",
    "TESTED",
    "ADVERSARIAL_TESTED",
    "REPRODUCIBLE",
    "VERIFIED",
    "REGISTERED",
)

SANDBOX_DESCRIPTION = {
    "type": "fresh subprocess with Python-level restrictions and POSIX rlimits",
    "worker": "mori.acie_worker via python -m",
    "restrictions": [
        "restricted builtin namespace; only the math module can be imported",
        "Python audit hook blocking open(), network sockets, subprocesses, ctypes, dynamic exec/eval",
        "POSIX rlimits: CPU, address space, file size, open files, process count where supported",
        "minimal environment, temporary working directory, parent-enforced wall-clock timeout and output cap",
    ],
    "not_claimed": [
        "NOT a container, virtual machine, seccomp or OS-level syscall sandbox",
        "NOT hardened multi-tenant isolation: same-user process memory/kernel vulnerabilities are out of scope",
        "Generated components are never loaded into the trusted API process or the declared discovery library",
    ],
    "timeout_s": GENERATED_TIMEOUT_S,
    "cpu_seconds": GENERATED_CPU_SECONDS,
}


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


# ---------------------------------------------------------------------------
# Generated source static audit
# ---------------------------------------------------------------------------

FORBIDDEN_NAMES = {
    "open",
    "eval",
    "exec",
    "compile",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "input",
    "breakpoint",
    "help",
    "memoryview",
    "type",
    "object",
    "super",
    "classmethod",
    "staticmethod",
    "property",
    "__builtins__",
    "__loader__",
    "__spec__",
    "__file__",
    "__name__",
    "os",
    "sys",
    "subprocess",
    "socket",
    "pathlib",
    "shutil",
    "ctypes",
    "pickle",
    "marshal",
    "importlib",
}
FORBIDDEN_ATTRS = {
    "__class__",
    "__bases__",
    "__subclasses__",
    "__globals__",
    "__code__",
    "__closure__",
    "__dict__",
    "__mro__",
    "__init_subclass__",
    "__getattribute__",
    "__reduce__",
    "__reduce_ex__",
    "gi_frame",
    "cr_frame",
    "ag_frame",
}


def audit_generated_source(source: str) -> dict[str, Any]:
    """Static AST audit of generated source. Returns {ok, reasons, functions}.

    This is a defence-in-depth check; the isolated worker remains the real
    execution boundary. It rejects imports other than math, dangerous names,
    dunder attribute access, class definitions and top-level statements other
    than the required ``run`` function definition.
    """
    reasons: list[str] = []
    if not isinstance(source, str) or not source.strip():
        return {"ok": False, "reasons": ["source is empty"], "functions": []}
    if len(source) > 40_000:
        reasons.append("source exceeds 40,000 characters")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return {"ok": False, "reasons": [f"syntax error: {exc.msg} (line {exc.lineno})"], "functions": []}
    functions: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "run" and not node.decorator_list:
            functions.append("run")
        elif isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) and isinstance(node.value.value, str):
            continue  # module docstring
        else:
            reasons.append(f"top-level {type(node).__name__} is not allowed; only def run(...) is permitted")
    if functions != ["run"]:
        reasons.append("source must define exactly one top-level function named run")
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            else:
                names = [node.module or ""]
            for name in names:
                if name != "math":
                    reasons.append(f"import of {name!r} is not allowed (only math)")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            reasons.append(f"forbidden name {node.id!r} at line {getattr(node, 'lineno', '?')}")
        elif isinstance(node, ast.Attribute) and (node.attr in FORBIDDEN_ATTRS or node.attr.startswith("__")):
            reasons.append(f"forbidden attribute access .{node.attr} at line {getattr(node, 'lineno', '?')}")
        elif isinstance(node, (ast.ClassDef, ast.Lambda)):
            if isinstance(node, ast.ClassDef):
                reasons.append("class definitions are not allowed")
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            reasons.append(f"{type(node).__name__.lower()} statements are not allowed")
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name) and func.id in FORBIDDEN_NAMES:
                reasons.append(f"forbidden call {func.id}() at line {getattr(node, 'lineno', '?')}")
            if isinstance(func, ast.Name) and func.id == "getattr":
                reasons.append("getattr() is not allowed")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) > 8000:
            reasons.append("string literal too large")
    # dedupe while preserving order
    seen: set[str] = set()
    uniq = [r for r in reasons if not (r in seen or seen.add(r))]
    return {"ok": not uniq, "reasons": uniq, "functions": functions}


# ---------------------------------------------------------------------------
# Safe execution client (parent side)
# ---------------------------------------------------------------------------


def _worker_env() -> dict[str, str]:
    return {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "PYTHONPATH": str(ROOT),
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8",
    }


def run_generated_batch(
    source: str,
    cases: Sequence[Mapping[str, Any]],
    *,
    timeout_s: float = GENERATED_TIMEOUT_S,
    cpu_seconds: int = GENERATED_CPU_SECONDS,
    max_output_bytes: int = 4 * 1024 * 1024,
) -> dict[str, Any]:
    """Execute generated source in a fresh isolated worker over a batch of cases.

    This function is the *only* path by which ACIE evaluates generated code.
    It never imports or executes the source in the parent process.
    """
    payload = {
        "source": source,
        "cases": [
            {"case_id": str(c.get("case_id") or c.get("id") or f"case-{i}"), "inputs": copy.deepcopy(c.get("inputs"))}
            for i, c in enumerate(cases)
        ],
        "limits": {
            "cpu_seconds": int(cpu_seconds),
            "address_space_bytes": 512 * 1024 * 1024,
            "max_file_bytes": 1024 * 1024,
            "max_open_files": 32,
        },
    }
    raw = json.dumps(payload, allow_nan=False).encode("utf-8")
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="mori-acie-") as tmp:
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "mori.acie_worker"],
                input=raw,
                capture_output=True,
                timeout=timeout_s,
                env=_worker_env(),
                cwd=tmp,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "ok": False,
                "error": "sandbox_timeout",
                "results": [
                    {
                        "case_id": c["case_id"],
                        "ok": False,
                        "error_type": "SandboxTimeout",
                        "error": f"generated component exceeded wall-clock timeout of {timeout_s}s",
                    }
                    for c in payload["cases"]
                ],
                "worker": {"timeout_s": timeout_s},
                "wall_ms": round((time.perf_counter() - started) * 1000.0, 3),
            }
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "error": f"sandbox_spawn_failed: {type(exc).__name__}",
                "results": [],
                "worker": {},
                "wall_ms": round((time.perf_counter() - started) * 1000.0, 3),
            }
    wall_ms = round((time.perf_counter() - started) * 1000.0, 3)
    stderr_tail = proc.stderr.decode("utf-8", errors="replace")[-600:]
    if len(proc.stdout) > max_output_bytes:
        return {
            "ok": False,
            "error": "sandbox_output_too_large",
            "results": [],
            "worker": {"returncode": proc.returncode},
            "wall_ms": wall_ms,
        }
    try:
        data = json.loads(proc.stdout.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False,
            "error": f"sandbox_bad_output: {type(exc).__name__}",
            "results": [],
            "worker": {
                "returncode": proc.returncode,
                "stderr_tail": stderr_tail,
            },
            "wall_ms": wall_ms,
        }
    worker = dict(data.get("worker") or {})
    worker["returncode"] = proc.returncode
    worker["stderr_tail"] = stderr_tail
    return {
        "ok": bool(data.get("ok")) and proc.returncode == 0,
        "error": data.get("error"),
        "results": list(data.get("results") or []),
        "worker": worker,
        "wall_ms": wall_ms,
    }


# ---------------------------------------------------------------------------
# Template library: independent reference oracles + source generators
# ---------------------------------------------------------------------------

NUMERIC_VECTOR = T("NumericVector")
RAW_TEXT = T("RawText")
NORMALIZED_TEXT = T("NormalizedText")
SCORED_ITEMS = T("ScoredItems") if False else T("ScoredItemList")


def _num(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


def _affine_ref(params: Mapping[str, Any], inputs: Mapping[str, Any]) -> dict[str, Any]:
    a = float(params["a"])
    b = float(params["b"])
    lo = params.get("lo")
    hi = params.get("hi")
    vals = inputs.get("values")
    if not isinstance(vals, list) or not all(_num(v) for v in vals):
        raise ValueError("values must be a list of finite numbers")
    out = []
    for v in vals:
        y = a * float(v) + b
        if lo is not None and y < float(lo):
            y = float(lo)
        if hi is not None and y > float(hi):
            y = float(hi)
        out.append(y)
    return {"values": out}


def _affine_source(params: Mapping[str, Any]) -> str:
    a = repr(float(params["a"]))
    b = repr(float(params["b"]))
    lo = params.get("lo")
    hi = params.get("hi")
    lines = [
        "def run(inputs):",
        "    if not isinstance(inputs, dict) or 'values' not in inputs:",
        "        raise TypeError('inputs must contain values')",
        "    values = inputs['values']",
        "    if not isinstance(values, list):",
        "        raise TypeError('values must be a list of finite numbers')",
        "    out = []",
        "    for x in values:",
        "        if isinstance(x, bool) or not isinstance(x, (int, float)):",
        "            raise TypeError('values must be a list of finite numbers')",
        "        xf = float(x)",
        "        if xf != xf or xf == float('inf') or xf == float('-inf'):",
        "            raise ValueError('values must be finite')",
        f"        y = {a} * xf + {b}",
    ]
    if lo is not None:
        lines.append(f"        if y < {repr(float(lo))}: y = {repr(float(lo))}")
    if hi is not None:
        lines.append(f"        if y > {repr(float(hi))}: y = {repr(float(hi))}")
    lines += ["        out.append(y)", "    return {'values': out}", ""]
    return "\n".join(lines)


def _normalize_ref(params: Mapping[str, Any], inputs: Mapping[str, Any]) -> dict[str, Any]:
    text = inputs.get("text")
    if not isinstance(text, str):
        raise ValueError("text must be a string")
    value = text
    if params.get("strip", True):
        value = value.strip()
    if params.get("collapse_whitespace", True):
        value = re.sub(r"\s+", " ", value)
    if params.get("lowercase", True):
        value = value.lower()
    return {"text": value}


def _normalize_source(params: Mapping[str, Any]) -> str:
    strip = bool(params.get("strip", True))
    collapse = bool(params.get("collapse_whitespace", True))
    lower = bool(params.get("lowercase", True))
    lines = [
        "def run(inputs):",
        "    if not isinstance(inputs, dict) or 'text' not in inputs:",
        "        raise TypeError('inputs must contain text')",
        "    text = inputs['text']",
        "    if not isinstance(text, str):",
        "        raise TypeError('text must be a string')",
    ]
    if strip:
        lines.append("    value = text.strip()")
    else:
        lines.append("    value = text")
    if collapse:
        lines += [
            "    parts = value.split()",
            "    value = ' '.join(parts)",
        ]
    if lower:
        lines.append("    value = value.lower()")
    lines += ["    return {'text': value}", ""]
    return "\n".join(lines)


def _topk_ref(params: Mapping[str, Any], inputs: Mapping[str, Any]) -> dict[str, Any]:
    items = inputs.get("items")
    if not isinstance(items, list):
        raise ValueError("items must be a list")
    threshold = float(params.get("threshold", 0.0))
    k = int(params.get("k", 5))
    if k < 0:
        raise ValueError("k must be non-negative")
    cleaned = []
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not _num(it.get("score")):
            raise ValueError("each item must be {id: str, score: finite number}")
        cleaned.append({"id": it["id"], "score": float(it["score"])})
    kept = [it for it in cleaned if it["score"] >= threshold]
    kept.sort(key=lambda it: (-it["score"], it["id"]))
    return {"items": kept[:k]}


def _topk_source(params: Mapping[str, Any]) -> str:
    threshold = repr(float(params.get("threshold", 0.0)))
    k = int(params.get("k", 5))
    return "\n".join(
        [
            "def run(inputs):",
            "    if not isinstance(inputs, dict) or 'items' not in inputs:",
            "        raise TypeError('inputs must contain items')",
            "    items = inputs['items']",
            "    if not isinstance(items, list):",
            "        raise TypeError('items must be a list')",
            "    cleaned = []",
            "    for it in items:",
            "        if not isinstance(it, dict) or not isinstance(it.get('id'), str):",
            "            raise TypeError('each item needs a string id')",
            "        score = it.get('score')",
            "        if isinstance(score, bool) or not isinstance(score, (int, float)):",
            "            raise TypeError('each item needs a numeric score')",
            "        sf = float(score)",
            "        if sf != sf or sf == float('inf') or sf == float('-inf'):",
            "            raise ValueError('scores must be finite')",
            "        cleaned.append({'id': it['id'], 'score': sf})",
            "    kept = []",
            "    for it in cleaned:",
            f"        if it['score'] >= {threshold}:",
            "            kept.append(it)",
            f"    kept = sorted(kept, key=lambda it: (-it['score'], it['id']))[:{k}]",
            "    return {'items': kept}",
            "",
        ]
    )


def _affine_cases(p: Mapping[str, Any]) -> list[dict[str, Any]]:
    a, b, lo, hi = float(p["a"]), float(p["b"]), p.get("lo"), p.get("hi")
    return [
        {"id": "dev-1", "suite": "development", "inputs": {"values": [0, 1, 2, -1]}},
        {"id": "dev-2", "suite": "development", "inputs": {"values": [10.5, -3.25]}},
        {"id": "dev-3", "suite": "development", "inputs": {"values": []}},
        {"id": "pub-1", "suite": "public", "inputs": {"values": [100, -100, 0.5]}},
        {"id": "pub-2", "suite": "public", "inputs": {"values": [2.5, 2.5, -7.125]}},
        {"id": "pub-3", "suite": "public", "inputs": {"values": [1]}},
        {"id": "adv-1", "suite": "adversarial", "inputs": {"values": [1e9, -1e9, 0]}},
        {"id": "adv-2", "suite": "adversarial", "inputs": {"values": [0.1, 0.2, 0.30000000000000004]}},
        {"id": "adv-3", "suite": "adversarial", "inputs": {"values": [-0.0, 1e-12]}},
        {"id": "adv-4", "suite": "adversarial", "inputs": {"values": [3, "x"]}, "expect_error": ["TypeError", "ValueError"]},
        {"id": "adv-5", "suite": "adversarial", "inputs": {"values": "not-a-list"}, "expect_error": ["TypeError", "ValueError"]},
        {"id": "adv-6", "suite": "adversarial", "inputs": {}, "expect_error": ["TypeError", "ValueError", "KeyError"]},
    ]


def _normalize_cases(p: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        {"id": "dev-1", "suite": "development", "inputs": {"text": "  Hello   World  "}},
        {"id": "dev-2", "suite": "development", "inputs": {"text": "MIXED\tcase\nlines "}},
        {"id": "dev-3", "suite": "development", "inputs": {"text": ""}},
        {"id": "pub-1", "suite": "public", "inputs": {"text": "  multiple   spaces  "}},
        {"id": "pub-2", "suite": "public", "inputs": {"text": "Already normal"}},
        {"id": "pub-3", "suite": "public", "inputs": {"text": "\t\n "}},
        {"id": "adv-1", "suite": "adversarial", "inputs": {"text": "A\u00a0B\u2003C"}},
        {"id": "adv-2", "suite": "adversarial", "inputs": {"text": "ÜBER  Straße"}},
        {"id": "adv-3", "suite": "adversarial", "inputs": {"text": "x" * 400}},
        {"id": "adv-4", "suite": "adversarial", "inputs": {"text": 123}, "expect_error": ["TypeError", "ValueError"]},
        {"id": "adv-5", "suite": "adversarial", "inputs": {}, "expect_error": ["TypeError", "ValueError", "KeyError"]},
    ]


def _topk_cases(p: Mapping[str, Any]) -> list[dict[str, Any]]:
    return [
        {"id": "dev-1", "suite": "development", "inputs": {"items": [{"id": "a", "score": 0.9}, {"id": "b", "score": 0.4}, {"id": "c", "score": 0.7}]}},
        {"id": "dev-2", "suite": "development", "inputs": {"items": [{"id": "z", "score": 1.0}, {"id": "y", "score": 1.0}, {"id": "x", "score": 0.5}]}},
        {"id": "dev-3", "suite": "development", "inputs": {"items": []}},
        {"id": "pub-1", "suite": "public", "inputs": {"items": [{"id": f"i{i}", "score": i / 10.0} for i in range(8)]}},
        {"id": "pub-2", "suite": "public", "inputs": {"items": [{"id": "neg", "score": -2.0}, {"id": "zero", "score": 0.0}, {"id": "pos", "score": 2.0}]}},
        {"id": "pub-3", "suite": "public", "inputs": {"items": [{"id": "same", "score": 0.75}] * 4}},
        {"id": "adv-1", "suite": "adversarial", "inputs": {"items": [{"id": "b", "score": 0.5}, {"id": "a", "score": 0.5}, {"id": "c", "score": 0.5}]}},
        {"id": "adv-2", "suite": "adversarial", "inputs": {"items": [{"id": "big", "score": 1e12}, {"id": "small", "score": -1e12}]}},
        {"id": "adv-3", "suite": "adversarial", "inputs": {"items": [{"id": "x", "score": 0.5}] * 20}},
        {"id": "adv-4", "suite": "adversarial", "inputs": {"items": [{"id": "ok", "score": 1.0}, {"id": "bad", "score": "high"}]}, "expect_error": ["TypeError", "ValueError"]},
        {"id": "adv-5", "suite": "adversarial", "inputs": {"items": "nope"}, "expect_error": ["TypeError", "ValueError"]},
        {"id": "adv-6", "suite": "adversarial", "inputs": {}, "expect_error": ["TypeError", "ValueError", "KeyError"]},
    ]


TEMPLATES: dict[str, dict[str, Any]] = {
    "affine_clamp": {
        "title": "Clamped affine transform on numeric vector",
        "summary": "Apply y = clamp(a*x + b, lo, hi) elementwise to a finite numeric vector.",
        "keywords": ("affine", "clamp", "scale", "linear transform", "multiply", "number vector", "numeric vector"),
        "input_type": NUMERIC_VECTOR,
        "output_type": NUMERIC_VECTOR,
        "default_params": {"a": 2.0, "b": 1.0, "lo": -10.0, "hi": 10.0},
        "param_types": {"a": "number", "b": "number", "lo": "number|null", "hi": "number|null"},
        "source": _affine_source,
        "oracle": _affine_ref,
        "cases": _affine_cases,
        "preconditions": [
            "inputs contains 'values': a list of finite JSON numbers",
            "a and b are finite numbers; if both lo and hi are present then lo <= hi",
        ],
        "postconditions": [
            "outputs contains 'values': a list of the same length with finite numbers",
            "every output value equals a*x+b clamped to [lo, hi] within 1e-9",
        ],
    },
    "normalize_text": {
        "title": "Canonical text normalisation",
        "summary": "Strip, optionally collapse whitespace and optionally lowercase text.",
        "keywords": ("normalize text", "normalise text", "lowercase", "whitespace", "clean text", "canonical text"),
        "input_type": RAW_TEXT,
        "output_type": NORMALIZED_TEXT,
        "default_params": {"strip": True, "collapse_whitespace": True, "lowercase": True},
        "param_types": {"strip": "bool", "collapse_whitespace": "bool", "lowercase": "bool"},
        "source": _normalize_source,
        "oracle": _normalize_ref,
        "cases": _normalize_cases,
        "preconditions": ["inputs contains 'text': a string"],
        "postconditions": [
            "outputs contains 'text': a string",
            "output equals the independent reference under the declared strip/collapse/lowercase flags",
        ],
    },
    "filter_rank_topk": {
        "title": "Threshold filter and deterministic top-k ranking",
        "summary": "Keep scored items at or above threshold, sort by score descending then id ascending, take k.",
        "keywords": ("top-k", "top k", "threshold", "rank", "filter scores", "highest scoring"),
        "input_type": SCORED_ITEMS,
        "output_type": SCORED_ITEMS,
        "default_params": {"threshold": 0.0, "k": 5},
        "param_types": {"threshold": "number", "k": "non-negative integer"},
        "source": _topk_source,
        "oracle": _topk_ref,
        "cases": _topk_cases,
        "preconditions": ["inputs contains 'items': list of {id: string, score: finite number}"],
        "postconditions": [
            "outputs contains 'items': filtered at score >= threshold, sorted by (-score, id), truncated to k",
            "no mutation of the input list is visible in the output",
        ],
    },
}


def _validate_params(kind: str, params: Mapping[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    spec = TEMPLATES.get(kind)
    if spec is None:
        return None, [f"unknown template kind {kind!r}; available: {', '.join(sorted(TEMPLATES))}"]
    errors: list[str] = []
    merged = dict(spec["default_params"])
    if not isinstance(params, Mapping):
        return None, ["params must be an object"]
    if kind == "affine_clamp":
        for key in ("a", "b", "lo", "hi"):
            if key in params:
                val = params[key]
                if val is None and key in ("lo", "hi"):
                    merged[key] = None
                elif not _num(val):
                    errors.append(f"param {key!r} must be a finite number" + (" or null" if key in ("lo", "hi") else ""))
                else:
                    merged[key] = float(val)
        if merged.get("lo") is not None and merged.get("hi") is not None and float(merged["lo"]) > float(merged["hi"]):
            errors.append("param lo must be <= hi")
    elif kind == "normalize_text":
        for key in ("strip", "collapse_whitespace", "lowercase"):
            if key in params:
                if not isinstance(params[key], bool):
                    errors.append(f"param {key!r} must be a boolean")
                else:
                    merged[key] = params[key]
    elif kind == "filter_rank_topk":
        if "threshold" in params:
            if not _num(params["threshold"]):
                errors.append("param 'threshold' must be a finite number")
            else:
                merged["threshold"] = float(params["threshold"])
        if "k" in params:
            if isinstance(params["k"], bool) or not isinstance(params["k"], int) or params["k"] < 0:
                errors.append("param 'k' must be a non-negative integer")
            else:
                merged["k"] = params["k"]
    return (merged if not errors else None), errors


# ---------------------------------------------------------------------------
# Validation & oracle (independent of generated source)
# ---------------------------------------------------------------------------


def _compare_values(kind: str, expected: Any, actual: Any, *, tol: float = 1e-9) -> list[str]:
    problems: list[str] = []
    if not isinstance(actual, dict):
        return ["output must be a dict"]
    if set(actual.keys()) != set(expected.keys()):
        return [f"output keys {sorted(actual)} do not match required {sorted(expected)}"]
    if kind == "affine_clamp":
        if not isinstance(actual.get("values"), list) or len(actual["values"]) != len(expected["values"]):
            return ["values must be a list of the expected length"]
        for i, (e, a) in enumerate(zip(expected["values"], actual["values"])):
            if not _num(a) or abs(float(a) - float(e)) > tol + tol * abs(float(e)):
                problems.append(f"values[{i}]: expected {e!r}, got {a!r}")
                if len(problems) >= 5:
                    break
    elif kind == "normalize_text":
        if not isinstance(actual.get("text"), str):
            problems.append("text must be a string")
        elif actual["text"] != expected["text"]:
            problems.append(f"text mismatch: expected {expected['text'][:60]!r}, got {str(actual['text'])[:60]!r}")
    elif kind == "filter_rank_topk":
        got = actual.get("items")
        if not isinstance(got, list):
            problems.append("items must be a list")
        elif len(got) != len(expected["items"]):
            problems.append(f"expected {len(expected['items'])} items, got {len(got)}")
        else:
            for i, (e, a) in enumerate(zip(expected["items"], got)):
                if not isinstance(a, dict):
                    problems.append(f"items[{i}] must be an object")
                    break
                if a.get("id") != e["id"] or not _num(a.get("score")) or abs(float(a["score"]) - float(e["score"])) > tol:
                    problems.append(f"items[{i}]: expected {e!r}, got {a!r}")
                    if len(problems) >= 5:
                        break
    return problems


def validate_template_case(
    kind: str,
    params: Mapping[str, Any],
    case: Mapping[str, Any],
    raw: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Independent case validator over isolated-worker case result."""
    case_id = case["id"]
    expected_error = case.get("expect_error")
    if raw is None or not isinstance(raw, Mapping):
        return {"case_id": case_id, "suite": case.get("suite"), "passed": False, "problems": ["no worker result for case"]}
    if expected_error:
        if raw.get("ok"):
            return {
                "case_id": case_id,
                "suite": case.get("suite"),
                "passed": False,
                "problems": [f"expected rejection ({'/'.join(expected_error)}), but generated component accepted invalid input"],
            }
        actual_type = str(raw.get("error_type") or "")
        passed = actual_type in expected_error
        return {
            "case_id": case_id,
            "suite": case.get("suite"),
            "passed": passed,
            "problems": [] if passed else [f"expected error {expected_error}, got {actual_type}: {raw.get('error')}"],
            "expected_error": True,
            "error_type": actual_type,
        }
    if not raw.get("ok"):
        return {
            "case_id": case_id,
            "suite": case.get("suite"),
            "passed": False,
            "problems": [f"execution failed: {raw.get('error_type')}: {raw.get('error')}"],
        }
    try:
        expected = TEMPLATES[kind]["oracle"](params, case["inputs"])
    except Exception as exc:  # noqa: BLE001
        return {"case_id": case_id, "suite": case.get("suite"), "passed": False, "problems": [f"oracle failed: {exc}"]}
    problems = _compare_values(kind, expected, raw.get("outputs"))
    return {
        "case_id": case_id,
        "suite": case.get("suite"),
        "passed": not problems,
        "problems": problems,
        "oracle_expected_digest": _sha256_text(_canonical(expected)),
        "actual_output_digest": _sha256_text(_canonical(raw.get("outputs"))),
    }


def _mutant_audit(kind: str, params: Mapping[str, Any], case: Mapping[str, Any], outputs: Mapping[str, Any]) -> dict[str, Any]:
    """Confirm the validator rejects corrupted outputs and accepts the clean control."""
    records = []
    clean = validate_template_case(kind, params, case, {"ok": True, "outputs": copy.deepcopy(outputs)})
    records.append({"name": "clean_control", "expected_pass": True, "passed": clean["passed"]})
    mutations: list[tuple[str, dict[str, Any]]] = []
    if kind == "affine_clamp":
        vals = list(outputs.get("values") or [])
        if vals:
            mut = list(vals)
            mut[0] = float(mut[0]) + 1.0
            mutations.append(("perturb_first_value", {"values": mut}))
        mutations.append(("wrong_type", {"values": "not-a-list"}))
        mutations.append(("missing_key", {"other": 1}))
    elif kind == "normalize_text":
        text = str(outputs.get("text") or "")
        mutations.append(("append_character", {"text": text + "x"}))
        mutations.append(("wrong_type", {"text": 123}))
        mutations.append(("missing_key", {"value": text}))
    elif kind == "filter_rank_topk":
        items = [dict(x) for x in (outputs.get("items") or []) if isinstance(x, dict)]
        if items:
            mut = [dict(x) for x in items]
            mut[0]["score"] = float(mut[0].get("score", 0)) + 1.0
            mutations.append(("perturb_score", {"items": mut}))
            mutations.append(("append_extra_item", {"items": items + [{"id": "__extra__", "score": 1e9}]}))
            if len({x.get("id") for x in items}) > 1:
                mutations.append(("reverse_order", {"items": list(reversed(items))}))
        mutations.append(("wrong_type", {"items": "not-a-list"}))
        mutations.append(("missing_key", {"rows": items}))
    for name, mutated in mutations:
        res = validate_template_case(kind, params, case, {"ok": True, "outputs": mutated})
        records.append({"name": name, "expected_pass": False, "passed": not res["passed"]})
    correct = all(r["passed"] for r in records)
    rejected = sum(1 for r in records if r["expected_pass"] is False and r["passed"] is True)
    return {
        "correct": correct,
        "mutants_tested": len(mutations),
        "mutants_rejected": rejected,
        "controls_tested": 1,
        "records": records,
    }


def _numeric_ci(wilson: tuple[int, int], z: float = 1.96) -> list[float]:
    n, k = wilson
    if n == 0:
        return [0.0, 1.0]
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


# ---------------------------------------------------------------------------
# Lifecycle implementation
# ---------------------------------------------------------------------------


def probe_output_type_ok(kind: str, value: Any) -> bool:
    if kind in ("affine_clamp",):
        return isinstance(value, list)
    if kind == "normalize_text":
        return isinstance(value, str)
    if kind == "filter_rank_topk":
        return isinstance(value, list)
    return False


def _type_check_spec(kind: str, params: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    spec = TEMPLATES.get(kind)
    if spec is None:
        return [f"unknown template kind {kind!r}"]
    for goal_port, expected in ((spec["input_type"], spec["input_type"]), (spec["output_type"], spec["output_type"])):
        if not isinstance(goal_port, Type) or str(goal_port) != str(expected) or goal_port.args:
            errors.append("contract type must be a ground non-generic Type")
    allowed = set(spec["param_types"].keys())
    unknown = set(params.keys()) - allowed
    if unknown:
        errors.append(f"unknown params: {sorted(unknown)}")
    return errors


def analyze_run_failures(run: Mapping[str, Any]) -> dict[str, Any]:
    """Analyse rejected candidates/counterexamples in a recorded run (no execution)."""
    rejected = []
    categories: dict[str, int] = {}
    counterexamples: list[dict[str, Any]] = []
    for cand in run.get("candidates") or []:
        if not isinstance(cand, Mapping) or cand.get("verified"):
            continue
        failure = cand.get("first_failure") or {}
        failed_checks = list(failure.get("failed_checks") or [])
        cex = list(failure.get("counterexamples") or [])
        text = " ".join(cex).lower()
        if "timeout" in text:
            category = "sandbox_timeout"
        elif "sandbox" in text or "execution failed" in text:
            category = "execution_error"
        elif "precondition" in text:
            category = "precondition_violation"
        elif failed_checks:
            category = "validation_mismatch"
        else:
            category = "rejected_unknown"
        categories[category] = categories.get(category, 0) + 1
        rejected.append(
            {
                "digest": cand.get("digest"),
                "sequence": cand.get("sequence"),
                "passed": cand.get("passed"),
                "total": cand.get("total"),
                "failure_category": category,
                "failed_checks": failed_checks,
                "counterexamples": cex[:3],
            }
        )
        for quote in cex[:1]:
            counterexamples.append({"digest": cand.get("digest"), "sequence": cand.get("sequence"), "quote": quote})
    refinement = run.get("refinement") or {}
    proposals = []
    for p in refinement.get("proposals") or []:
        proposals.append(
            {
                "failure_classification": (p.get("failure_classification") or {}).get("failure_class"),
                "status": p.get("status"),
                "proposal": p.get("proposal") or p.get("action") or None,
            }
        )
    missing_gap = None
    if not (run.get("candidates") or []):
        missing_gap = {
            "diagnosis": "planner produced no type-valid candidate plan for this goal under the declared exclusions",
            "suggested_investigation": "Inspect input/output type gap or request synthesis of a missing typed transform with an independent oracle via /api/acie/invent.",
        }
    return {
        "schema": SCHEMA,
        "run_id": run.get("id"),
        "goal_id": run.get("goal_id"),
        "classification": run.get("classification"),
        "rejected_candidates": len(rejected),
        "failure_categories": categories,
        "rejected": rejected,
        "counterexamples": counterexamples,
        "refinement_proposals": proposals,
        "type_gap": missing_gap,
        "note": "Analysis is descriptive only; it proposes no verified capability and never executes candidate code.",
    }


def analyze_goal_gap(goal_id: str, *, exclude_components: Sequence[str] = (), include_latent: bool = True) -> dict[str, Any]:
    """Check whether the declared library has any type-valid plan for a goal."""
    from .goals import resolve_goal
    from .core import Registry

    goal = resolve_goal(goal_id)
    excluded = set(exclude_components)
    reg = Registry()
    for comp in REGISTRY.all():
        if comp.id not in excluded:
            reg.register(comp)
    result = planner_discover(
        reg,
        goal.inputs,
        goal.outputs,
        include_latent=include_latent,
        max_expansions=4000,
        max_candidates=3,
    )
    input_types = [f"{p.key}:{p.type}" for p in goal.inputs]
    output_types = [f"{p.key}:{p.type}" for p in goal.outputs]
    op_outputs = {str(p.type) for op in reg.operators(include_latent=True) for p in op.outputs}
    op_inputs = {str(p.type) for op in reg.operators(include_latent=True) for p in op.inputs}
    missing_inputs = [str(p.type) for p in goal.inputs if str(p.type) not in op_inputs]
    missing_outputs = [str(p.type) for p in goal.outputs if str(p.type) not in op_outputs]
    return {
        "schema": SCHEMA,
        "goal_id": goal_id,
        "title": goal.title,
        "excluded_components": list(exclude_components),
        "include_latent": include_latent,
        "candidates_found": len(result.candidates),
        "candidate_sequences": [c.sequence for c in result.candidates[:3]],
        "reachable_without_new_component": bool(result.candidates),
        "input_types": input_types,
        "output_types": output_types,
        "types_consumed_by_no_operator": missing_inputs,
        "types_produced_by_no_operator": missing_outputs,
        "search_stats": {
            "operators_indexed": result.stats.operators_indexed,
            "states_generated": result.stats.states_generated,
            "states_expanded": result.stats.states_expanded,
            "prune_reasons": dict(result.stats.prune_reasons),
        },
        "note": "Static type search only; a type-valid plan is not a verified capability.",
    }


def _record_progress(
    stage: str,
    status: str,
    message: str,
    details: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return {"stage": stage, "status": status, "message": message, "details": dict(details or {}), "at": _now_iso()}


def _select_template(request: str | None, explicit_kind: str | None) -> tuple[str | None, str | None]:
    if explicit_kind:
        return (explicit_kind if explicit_kind in TEMPLATES else None), (None if explicit_kind in TEMPLATES else f"unknown template kind {explicit_kind!r}")
    text = (request or "").lower()
    if not text.strip():
        return None, "no template kind or natural-language request supplied"
    scores: list[tuple[int, str]] = []
    for kind, spec in TEMPLATES.items():
        score = sum(1 for kw in spec["keywords"] if kw in text)
        if score:
            scores.append((score, kind))
    if not scores:
        return None, f"request does not clearly match a supported bounded template ({', '.join(sorted(TEMPLATES))}); provide explicit kind and params"
    scores.sort(key=lambda s: (-s[0], s[1]))
    if len(scores) > 1 and scores[0][0] == scores[1][0]:
        return None, f"request is ambiguous between templates {scores[0][1]!r} and {scores[1][1]!r}"
    return scores[0][1], None


def _parse_nl_params(kind: str, request: str | None, spec_params: Mapping[str, Any] | None) -> dict[str, Any]:
    """Start from explicit params; only a few unambiguous numeric patterns are read from text."""
    params = dict(spec_params or {})
    text = (request or "").lower()
    if kind == "affine_clamp":
        for key, pat in (("a", r"(?:scale|multiply by|a\s*=)\s*(-?\d+(?:\.\d+)?)"), ("b", r"(?:offset|add|b\s*=)\s*(-?\d+(?:\.\d+)?)")):
            if key not in params:
                m = re.search(pat, text)
                if m:
                    params[key] = float(m.group(1))
        if "lo" not in params or "hi" not in params:
            m = re.search(r"(?:between|clamp(?:ed)? to)\s*(-?\d+(?:\.\d+)?)\s*(?:and|to|\.\.)\s*(-?\d+(?:\.\d+)?)", text)
            if m:
                params.setdefault("lo", float(m.group(1)))
                params.setdefault("hi", float(m.group(2)))
    elif kind == "filter_rank_topk":
        if "k" not in params:
            m = re.search(r"top[- ]?(\d+)", text)
            if m:
                params["k"] = int(m.group(1))
        if "threshold" not in params:
            m = re.search(r"(?:threshold|at least|>=)\s*(-?\d+(?:\.\d+)?)", text)
            if m:
                params["threshold"] = float(m.group(1))
    elif kind == "normalize_text":
        if "lowercase" not in params and ("case-sensitive" in text or "preserve case" in text):
            params["lowercase"] = False
    return params


def invent_component(
    *,
    kind: str | None = None,
    request: str | None = None,
    params: Mapping[str, Any] | None = None,
    objective: str | None = None,
    store: RunStore | None = None,
    persist: bool = True,
    actor: str = "api",
) -> dict[str, Any]:
    """Run the complete ACIE lifecycle for a bounded generated component."""
    store = store or default_store()
    started = time.perf_counter()
    invention_id = f"inv_{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d%H%M%S')}_{hashlib.sha256((request or kind or '') .encode()).hexdigest()[:8]}"
    trace: list[dict[str, Any]] = []
    status = "PROPOSED"
    reasons: list[str] = []

    def finish_rejected(stage: str, msg: str, extra: Mapping[str, Any] | None = None) -> dict[str, Any]:
        nonlocal status
        status = "REJECTED"
        trace.append(_record_progress(stage, "rejected", msg, extra))
        record = {
            "schema": SCHEMA_INVENTION,
            "id": invention_id,
            "version": __version__,
            "status": status,
            "failed_stage": stage,
            "rejection_reasons": reasons + [msg],
            "trace": trace,
            "created_at": created_at,
            "completed_at": _now_iso(),
            "objective": objective or request or f"Synthesise {kind} component",
            "request": request,
            "kind": kind,
            "registered": False,
            "wall_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "sandbox": SANDBOX_DESCRIPTION,
            "explicit_non_claims": [
                "Generated components are not loaded into the trusted MORI API process or declared library.",
                "Verification holds only for the declared contract, template semantics and test distributions.",
                "Process-level sandbox is not a container, VM or hardened multi-tenant isolation.",
            ],
        }
        if persist:
            store.put_record(NAMESPACE, invention_id, record)
        return sanitize_json(record)

    created_at = _now_iso()
    trace.append(_record_progress("PROPOSED", "done", "Invention request recorded", {"request": request, "requested_kind": kind}))
    selected_kind, selection_error = _select_template(request, kind)
    if selection_error or selected_kind is None:
        reasons.append(selection_error or "template could not be selected")
        return finish_rejected("SPECIFIED", selection_error or "template could not be selected")
    kind = selected_kind
    spec = TEMPLATES[kind]
    trace.append(_record_progress("PROPOSED", "done", f"Matched bounded template {kind!r}", {"template": kind}))
    raw_params = _parse_nl_params(kind, request, params)
    merged_params, param_errors = _validate_params(kind, raw_params)
    if param_errors or merged_params is None:
        reasons.extend(param_errors)
        return finish_rejected("SPECIFIED", "; ".join(param_errors), {"kind": kind, "params": raw_params})
    component_id = f"gen_{kind}_{hashlib.sha256(_canonical(merged_params).encode()).hexdigest()[:8]}"
    component_spec = {
        "schema": SCHEMA_SPEC,
        "id": component_id,
        "kind": kind,
        "title": spec["title"],
        "summary": spec["summary"],
        "inputs": [
            {
                "name": "input",
                "type": str(spec["input_type"]),
                "description": spec["preconditions"][0],
            }
        ],
        "outputs": [
            {
                "name": "output",
                "type": str(spec["output_type"]),
                "description": spec["postconditions"][0],
            }
        ],
        "params": merged_params,
        "preconditions": list(spec["preconditions"]),
        "postconditions": list(spec["postconditions"]),
        "constraints": [
            "No filesystem, network, subprocess or external dependency access.",
            "Only deterministic pure computation; no hidden state.",
        ],
        "assumptions": ["Inputs are JSON-serialisable and conform to the declared preconditions."],
        "independent_oracle": {
            "kind": "reference implementation in mori.acie, independent of generated source",
            "template": kind,
        },
        "permissions": ["read supplied inputs only", "pure deterministic computation"],
        "non_goals": ["No claim of generality beyond declared template and test distributions."],
    }
    trace.append(
        _record_progress(
            "SPECIFIED",
            "done",
            "Typed contract, params, preconditions, postconditions, constraints and independent oracle defined",
            {"component_spec": component_spec},
        )
    )
    status = "SPECIFIED"

    source = spec["source"](merged_params)
    source_digest = _sha256_text(source)
    audit = audit_generated_source(source)
    if not audit["ok"]:
        reasons.extend(audit["reasons"])
        out = finish_rejected("GENERATED", "Static source audit failed", {"ast_audit": audit})
        return out
    trace.append(
        _record_progress(
            "GENERATED",
            "done",
            "Source generated deterministically and passed static AST audit",
            {"source_digest": source_digest, "source_chars": len(source), "ast_audit": audit},
        )
    )
    status = "GENERATED"

    type_errors = _type_check_spec(kind, merged_params)
    if type_errors:
        reasons.extend(type_errors)
        return finish_rejected("TYPE_CHECKED", "; ".join(type_errors))
    # Type-check the contract against the declared vocabulary and verify a
    # minimal isolated probe returns the declared output keys/types.
    probe = {"case_id": "type-probe", "inputs": spec["cases"](merged_params)[0]["inputs"]}
    probe_run = run_generated_batch(source, [probe])
    probe_ok = bool(probe_run.get("ok")) and bool(probe_run.get("results")) and bool(probe_run["results"][0].get("ok"))
    probe_out = probe_run["results"][0].get("outputs") if probe_ok else None
    output_key = {"affine_clamp": "values", "normalize_text": "text", "filter_rank_topk": "items"}.get(kind)
    probe_value = probe_out.get(output_key) if isinstance(probe_out, dict) else None
    probe_type_ok = probe_output_type_ok(kind, probe_value)
    type_probe_ok = isinstance(probe_out, dict) and output_key in probe_out and probe_type_ok
    if not probe_ok or not type_probe_ok:
        reasons.append("type probe failed in isolated worker")
        return finish_rejected(
            "TYPE_CHECKED",
            "Output contract not satisfied by an isolated type probe",
            {"type_errors": type_errors, "probe": probe_run},
        )
    trace.append(
        _record_progress(
            "TYPE_CHECKED",
            "done",
            "Contract types are ground and non-empty; isolated type probe matched declared output structure",
            {"probe_worker_pid": (probe_run.get("worker") or {}).get("pid"), "probe_wall_ms": probe_run.get("wall_ms")},
        )
    )
    status = "TYPE_CHECKED"

    # Build all independent test cases (expected outputs from the independent oracle).
    raw_cases = spec["cases"](merged_params)
    cases: list[dict[str, Any]] = []
    oracle_errors: list[str] = []
    for c in raw_cases:
        case = dict(c)
        if not case.get("expect_error"):
            try:
                case["expected"] = spec["oracle"](merged_params, case["inputs"])
            except Exception as exc:  # noqa: BLE001
                oracle_errors.append(f"{case['id']}: {exc}")
        cases.append(case)
    if oracle_errors:
        reasons.extend(oracle_errors)
        return finish_rejected("TESTED", "Independent oracle could not evaluate generated case inputs", {"errors": oracle_errors})

    test_cases = [c for c in cases if c["suite"] in ("development", "public")]
    test_run = run_generated_batch(source, test_cases)
    raw_by_id = {r.get("case_id"): r for r in test_run.get("results") or []}
    test_records = [validate_template_case(kind, merged_params, c, raw_by_id.get(c["id"])) for c in test_cases]
    test_passed = sum(1 for r in test_records if r["passed"])
    if test_run.get("error") or not test_run.get("ok"):
        reasons.append(f"isolated test execution failed: {test_run.get('error')}")
        return finish_rejected(
            "TESTED",
            "Isolated test execution did not complete",
            {"worker": test_run.get("worker"), "test_records": test_records, "error": test_run.get("error")},
        )
    if test_passed != len(test_records) or not test_records:
        failed = [r for r in test_records if not r["passed"]]
        reasons.extend(f"{r['case_id']}: {'; '.join(r.get('problems') or [])}" for r in failed[:5])
        return finish_rejected(
            "TESTED",
            f"{test_passed}/{len(test_records)} development+public cases passed independent validation",
            {"test_records": test_records, "failed": failed[:5]},
        )
    trace.append(
        _record_progress(
            "TESTED",
            "done",
            f"{test_passed}/{len(test_records)} development+public cases passed independent oracle validation in isolated worker",
            {
                "passed": test_passed,
                "total": len(test_records),
                "cases": test_records,
                "worker": test_run.get("worker"),
                "wall_ms": test_run.get("wall_ms"),
            },
        )
    )
    status = "TESTED"

    # Adversarial cases (including invalid inputs and mutation audit).
    adversarial_cases = [c for c in cases if c["suite"] == "adversarial"]
    adv_run = run_generated_batch(source, adversarial_cases)
    adv_by_id = {r.get("case_id"): r for r in adv_run.get("results") or []}
    adv_records = [validate_template_case(kind, merged_params, c, adv_by_id.get(c["id"])) for c in adversarial_cases]
    adv_passed = sum(1 for r in adv_records if r["passed"])
    mutation_audits = [
        _mutant_audit(kind, merged_params, c, raw_by_id[c["id"]].get("outputs"))
        for c in test_cases
        if raw_by_id.get(c["id"], {}).get("ok")
    ]
    mutation_audit = {
        "all_correct": bool(mutation_audits) and all(m["correct"] for m in mutation_audits),
        "cases_tested": len(mutation_audits),
        "mutants_tested": sum(m["mutants_tested"] for m in mutation_audits),
        "mutants_rejected": sum(m["mutants_rejected"] for m in mutation_audits),
        "controls_tested": sum(m["controls_tested"] for m in mutation_audits),
    }
    if adv_passed != len(adv_records) or not mutation_audit["all_correct"] or not adv_run.get("ok"):
        failed = [r for r in adv_records if not r["passed"]]
        reasons.extend(f"{r['case_id']}: {'; '.join(r.get('problems') or [])}" for r in failed[:5])
        if not mutation_audit["all_correct"]:
            reasons.append("validator mutation audit failed")
        return finish_rejected(
            "ADVERSARIAL_TESTED",
            f"adversarial {adv_passed}/{len(adv_records)} passed; mutation audit correct={mutation_audit['all_correct']}",
            {"adversarial": adv_records, "mutation_audit": mutation_audit, "worker": adv_run.get("worker")},
        )
    trace.append(
        _record_progress(
            "ADVERSARIAL_TESTED",
            "done",
            f"adversarial {adv_passed}/{len(adv_records)} passed; validator rejected {mutation_audit['mutants_rejected']}/{mutation_audit['mutants_tested']} corrupted outputs and accepted all controls",
            {"adversarial": adv_records, "mutation_audit": mutation_audit},
        )
    )
    status = "ADVERSARIAL_TESTED"

    # Reproducibility: fresh worker rerun, compare canonical output digest per case.
    all_cases = test_cases + adversarial_cases
    rerun = run_generated_batch(source, all_cases)
    rerun_by_id = {r.get("case_id"): r for r in rerun.get("results") or []}
    first_by_id = {**raw_by_id, **adv_by_id}
    compared = 0
    mismatches: list[str] = []
    for c in all_cases:
        a = first_by_id.get(c["id"])
        b = rerun_by_id.get(c["id"])
        if a is None or b is None:
            mismatches.append(f"{c['id']}: missing result on rerun")
            continue
        compared += 1
        if bool(a.get("ok")) != bool(b.get("ok")):
            mismatches.append(f"{c['id']}: execution status differed")
        elif a.get("ok") and _canonical(a.get("outputs")) != _canonical(b.get("outputs")):
            mismatches.append(f"{c['id']}: outputs differed")
    pid_a = (test_run.get("worker") or {}).get("pid")
    pid_b = (rerun.get("worker") or {}).get("pid")
    reproducible = not mismatches and compared == len(all_cases) and pid_a != pid_b
    if not reproducible:
        reasons.append(f"reproducibility failed ({len(mismatches)} mismatches; pids {pid_a} vs {pid_b})")
        return finish_rejected(
            "REPRODUCIBLE",
            "Fresh-worker rerun did not reproduce identical outputs",
            {"mismatches": mismatches, "compared": compared, "pids": [pid_a, pid_b]},
        )
    trace.append(
        _record_progress(
            "REPRODUCIBLE",
            "done",
            f"Fresh worker rerun matched on {compared}/{len(all_cases)} cases (pids {pid_a} vs {pid_b})",
            {"cases_compared": compared, "mismatches": [], "original_worker_pid": pid_a, "rerun_worker_pid": pid_b, "rerun_wall_ms": rerun.get("wall_ms")},
        )
    )
    status = "REPRODUCIBLE"

    # Ablation / necessity: without this transform the raw input fails the
    # independent validator on at least one non-error case.
    ablation_failures = 0
    ablation_total = 0
    for c in test_cases:
        ablation_total += 1
        raw_identity = {"ok": True, "outputs": copy.deepcopy(c["inputs"])}
        res = validate_template_case(kind, merged_params, c, raw_identity)
        if not res["passed"]:
            ablation_failures += 1
    ablation = {
        "description": "raw identity pass-through (component removed) evaluated by the same independent validator",
        "cases_tested": ablation_total,
        "cases_failed_without_component": ablation_failures,
        "necessary": ablation_failures > 0,
    }
    if not ablation["necessary"]:
        reasons.append("ablation could not show necessity of the generated component")
        return finish_rejected("VERIFIED", "Necessity ablation failed", {"ablation": ablation})

    # Independent verification summary + verification replay of the oracle on
    # every visible and adversarial non-error case (no generated code involved).
    oracle_checked = 0
    oracle_mismatch: list[str] = []
    for c in all_cases:
        if c.get("expect_error"):
            continue
        oracle_checked += 1
        try:
            direct = spec["oracle"](merged_params, c["inputs"])
        except Exception as exc:  # noqa: BLE001
            oracle_mismatch.append(f"{c['id']}: oracle raised {exc}")
            continue
        got = first_by_id.get(c["id"], {}).get("outputs") if first_by_id.get(c["id"], {}).get("ok") else None
        if got is None or _compare_values(kind, direct, got):
            oracle_mismatch.append(f"{c['id']}: output differs from independent oracle")
    if oracle_mismatch:
        reasons.extend(oracle_mismatch[:5])
        return finish_rejected("VERIFIED", "Independent oracle verification failed", {"mismatches": oracle_mismatch})
    total_cases = len(all_cases)
    passed_cases = test_passed + adv_passed
    verification = {
        "independent_oracle_cases_checked": oracle_checked,
        "all_cases_passed": passed_cases == total_cases,
        "cases_passed": passed_cases,
        "cases_total": total_cases,
        "pass_rate": round(passed_cases / total_cases, 4) if total_cases else 0.0,
        "wilson_95_ci": _numeric_ci((total_cases, passed_cases)),
        "mutation_audit": mutation_audit,
        "ablation": ablation,
        "source_digest": source_digest,
        "oracle_digest": _sha256_text(kind + ":" + _canonical(merged_params)),
        "builtin_library_modified": False,
        "generated_code_in_api_process": False,
        "independent_oracle": True,
    }
    trace.append(
        _record_progress(
            "VERIFIED",
            "done",
            f"{passed_cases}/{total_cases} cases passed; oracle consistent on {oracle_checked} non-error cases; ablation necessary on {ablation_failures}/{ablation_total} cases",
            {"verification": verification},
        )
    )
    status = "VERIFIED"

    # Registration happens only here, after every prior check passed.
    registry_fingerprint = _sha256_text(kind + ":" + source_digest + ":" + _canonical(verification))
    record = {
        "schema": SCHEMA_INVENTION,
        "id": invention_id,
        "version": __version__,
        "status": "REGISTERED",
        "component_id": component_id,
        "kind": kind,
        "objective": objective or request or f"Synthesise {kind} component",
        "request": request,
        "created_at": created_at,
        "completed_at": _now_iso(),
        "registered_at": _now_iso(),
        "registered": True,
        "component_spec": component_spec,
        "params": merged_params,
        "source": source,
        "source_digest": source_digest,
        "ast_audit": audit,
        "type_check": {"ok": True, "type_errors": []},
        "test_records": test_records,
        "adversarial_records": adv_records,
        "mutation_audit": mutation_audit,
        "reproducibility": {
            "reproducible": True,
            "cases_compared": compared,
            "mismatches": [],
            "original_worker_pid": pid_a,
            "rerun_worker_pid": pid_b,
            "fresh_worker": pid_a != pid_b,
        },
        "ablation": ablation,
        "verification": verification,
        "trace": trace,
        "registry": {
            "registered": True,
            "registry_namespace": NAMESPACE,
            "registry_fingerprint": registry_fingerprint,
            "loaded_into_trusted_library": False,
            "note": "Registered in the ACIE generated-component catalog with full evidence; not loaded into the trusted API process or declared discovery library.",
        },
        "sandbox": SANDBOX_DESCRIPTION,
        "classification": "VERIFIED_GENERATED_COMPONENT",
        "limitations": [
            "Bounded template synthesis only; NOT open-ended arbitrary code synthesis.",
            "Process-level sandbox with Python guards, not a container/VM.",
            "Evidence covers declared contract and test distributions only; no mathematical proof is claimed.",
            "Registered component is not auto-loaded into discovery; activation requires explicit deployment review.",
        ],
        "explicit_non_claims": [
            "No claim that arbitrary natural-language requests can be invented.",
            "No claim of mathematical proof or world-first novelty.",
            "No trust elevation or automatic execution inside the MORI API process.",
        ],
        "wall_ms": round((time.perf_counter() - started) * 1000.0, 2),
    }
    trace.append(
        _record_progress(
            "REGISTERED",
            "done",
            "Registered in the isolated generated-component catalog after independent oracle verification",
            {"component_id": component_id, "registry_fingerprint": registry_fingerprint},
        )
    )
    if persist:
        store.put_record(NAMESPACE, invention_id, record)
    return sanitize_json(record)


def list_inventions(store: RunStore | None = None, limit: int = 100) -> list[dict[str, Any]]:
    store = store or default_store()
    out = []
    for rec in store.list_records(NAMESPACE, limit=limit):
        out.append(
            {
                "id": rec.get("id"),
                "status": rec.get("status"),
                "kind": rec.get("kind"),
                "component_id": rec.get("component_id"),
                "objective": rec.get("objective"),
                "created_at": rec.get("created_at"),
                "completed_at": rec.get("completed_at"),
                "rejection_reasons": rec.get("rejection_reasons") or [],
                "source_digest": rec.get("source_digest"),
                "registered": bool(rec.get("registered")),
                "classification": rec.get("classification"),
                "cases_passed": (rec.get("verification") or {}).get("cases_passed"),
                "cases_total": (rec.get("verification") or {}).get("cases_total"),
            }
        )
    return out


def get_invention(invention_id: str, store: RunStore | None = None) -> dict[str, Any] | None:
    store = store or default_store()
    return store.get_record(NAMESPACE, invention_id)


def acie_capabilities() -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "version": __version__,
        "lifecycle": list(LIFECYCLE),
        "templates": [
            {
                "kind": kind,
                "title": spec["title"],
                "summary": spec["summary"],
                "keywords": list(spec["keywords"]),
                "input_type": str(spec["input_type"]),
                "output_type": str(spec["output_type"]),
                "default_params": dict(spec["default_params"]),
                "param_types": dict(spec["param_types"]),
                "preconditions": list(spec["preconditions"]),
                "postconditions": list(spec["postconditions"]),
                "oracle": "independent reference implementation (not generated source)",
            }
            for kind, spec in sorted(TEMPLATES.items())
        ],
        "sandbox": SANDBOX_DESCRIPTION,
        "scope": {
            "supports": "Bounded parametric component synthesis for the declared templates with typed contracts, independent oracle, adversarial tests, mutation audit, reproducible fresh-worker replay and ablation.",
            "does_not_support": "Open-ended arbitrary code synthesis, truthful claims for requests outside declared templates, loading generated code into the trusted API process, or container-grade isolation.",
        },
    }


__all__ = [
    "LIFECYCLE",
    "NAMESPACE",
    "SANDBOX_DESCRIPTION",
    "SCHEMA",
    "TEMPLATES",
    "acie_capabilities",
    "analyze_goal_gap",
    "analyze_run_failures",
    "audit_generated_source",
    "get_invention",
    "invent_component",
    "list_inventions",
    "run_generated_batch",
    "validate_template_case",
]
