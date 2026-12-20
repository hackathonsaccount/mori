"""Shared machinery for the extended MORI 2.0 benchmark goals.

Every extended goal is generated from a declarative :class:`GoalSpec`:

* metadata (id, domain, formal contract, keywords, provenance),
* a deterministic input generator,
* an *independent* reference oracle that recomputes the expected outputs from
  the raw inputs without importing component implementations,
* a hand-authored reference plan (upper-bound plan, not a discovery method).

Validators compare actual plan outputs against the oracle recursively with
numeric tolerance. Mutants are generated generically from valid outputs and
must all be rejected by the validator (with the unmodified control passing).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable

from ..planner import GoalPort
from .base import CaseCheck, Goal, TestCase, check, ordered_suite_names, suite_rank

FLOAT_ATOL = 1e-6
FLOAT_RTOL = 1e-7

# Seventeen goals carry one additional heldout scenario, giving 457 extended
# cases (440 + 17) and 500 cases together with the 43 core cases. The uneven
# per-goal sample size is intentional and mirrored in the methodology counts.
EXTRA_HELDOUT_GOAL_IDS: frozenset[str] = frozenset(
    {
        # data_and_text
        "csv_parse",
        "csv_dedupe",
        # statistics
        "linear_regression",
        "ridge_regression",
        # signals
        "fft_peaks",
        "moving_average",
        # optimization
        "cargo_knapsack",
        "cargo_latent_selection",
        # features
        "budget_policy_parse",
        "feature_catalog_build",
        # sensors
        "sensor_detrend_zscore",
        "sensor_coupling_evidence",
        # graphs
        "dijkstra_city",
        "union_find_account",
        # audit
        "audit_policy_parse",
        "ledger_normalize",
        "compose_audit_report",
    }
)


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def digest_value(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def case_seed(goal_id: str, suite: str, variant: int) -> int:
    raw = f"mori2-extended:{goal_id}:{suite}:{variant}:v1".encode("utf-8")
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def _short(value: Any, max_len: int = 160) -> str:
    text = repr(value)
    return text if len(text) <= max_len else text[: max_len - 3] + "..."


def diff_values(expected: Any, actual: Any, path: str = "root") -> list[str]:
    """Recursively compare JSON-like values with numeric tolerance.

    Returns human-readable differences; empty means exact structure/values match.
    """
    diffs: list[str] = []

    def add(msg: str) -> None:
        if len(diffs) < 24:
            diffs.append(msg)

    def rec(exp: Any, act: Any, where: str) -> None:
        if len(diffs) >= 24:
            return
        if isinstance(exp, bool):
            if not isinstance(act, bool) or act is not exp:
                add(f"{where}: expected boolean {exp!r}, got {_short(act)}")
            return
        if isinstance(exp, (int, float)):
            if isinstance(act, bool) or not isinstance(act, (int, float)):
                add(f"{where}: expected number {exp!r}, got {_short(act)}")
                return
            e, a = float(exp), float(act)
            if not (math.isfinite(e) and math.isfinite(a)):
                if e != a:
                    add(f"{where}: expected non-finite {exp!r}, got {act!r}")
                return
            if abs(e - a) > FLOAT_ATOL + FLOAT_RTOL * max(abs(e), abs(a)):
                add(f"{where}: expected {exp!r}, got {act!r}")
            return
        if exp is None:
            if act is not None:
                add(f"{where}: expected null, got {_short(act)}")
            return
        if isinstance(exp, str):
            if not isinstance(act, str) or act != exp:
                add(f"{where}: expected string {exp!r}, got {_short(act)}")
            return
        if isinstance(exp, list):
            if not isinstance(act, list):
                add(f"{where}: expected list of length {len(exp)}, got {type(act).__name__}")
                return
            if len(exp) != len(act):
                add(f"{where}: expected list length {len(exp)}, got {len(act)}")
            for i in range(min(len(exp), len(act))):
                rec(exp[i], act[i], f"{where}[{i}]")
            return
        if isinstance(exp, dict):
            if not isinstance(act, dict):
                add(f"{where}: expected object with keys {sorted(exp)}, got {type(act).__name__}")
                return
            ek, ak = set(exp.keys()), set(act.keys())
            missing = sorted(ek - ak)
            extra = sorted(ak - ek)
            if missing:
                add(f"{where}: missing key(s) {missing[:5]}")
            if extra:
                add(f"{where}: unexpected key(s) {extra[:5]}")
            for key in sorted(ek & ak):
                rec(exp[key], act[key], f"{where}.{key}")
            return
        if exp != act:
            add(f"{where}: expected {_short(exp)}, got {_short(act)}")

    rec(expected, actual, path)
    return diffs


def _leaf_paths(obj: Any, path: tuple[Any, ...] = ()) -> list[tuple[tuple[Any, ...], Any]]:
    if isinstance(obj, dict):
        out: list[tuple[tuple[Any, ...], Any]] = []
        for key in sorted(obj.keys()):
            out.extend(_leaf_paths(obj[key], path + (key,)))
        return out
    if isinstance(obj, list):
        out = []
        for i, item in enumerate(obj):
            out.extend(_leaf_paths(item, path + (i,)))
        return out
    return [(path, obj)]


def _set_path(obj: Any, path: tuple[Any, ...], value: Any) -> None:
    if not path:
        return
    cur = obj
    for key in path[:-1]:
        cur = cur[key]
    cur[path[-1]] = value


def _list_paths(obj: Any, path: tuple[Any, ...] = ()) -> list[tuple[tuple[Any, ...], list[Any]]]:
    out: list[tuple[tuple[Any, ...], list[Any]]] = []
    if isinstance(obj, list):
        out.append((path, obj))
    if isinstance(obj, dict):
        for key in sorted(obj.keys()):
            out.extend(_list_paths(obj[key], path + (key,)))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            out.extend(_list_paths(item, path + (i,)))
    return out


def _dict_paths(obj: Any, path: tuple[Any, ...] = ()) -> list[tuple[tuple[Any, ...], dict[str, Any]]]:
    out: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    if isinstance(obj, dict):
        for key in sorted(obj.keys()):
            if isinstance(obj[key], dict):
                out.append((path + (key,), obj[key]))
            out.extend(_dict_paths(obj[key], path + (key,)))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            out.extend(_dict_paths(item, path + (i,)))
    return out


class ReferenceGoal(Goal):
    """Goal whose validation is an independent reference oracle."""

    domain = ""
    provenance: dict[str, Any] = {
        "origin": "mori2_extended_generator",
        "generator": "deterministic_seeded",
        "oracle": "independent_reference",
        "spec_version": "mori2-benchmark-v1",
    }

    def __init__(self, spec: "GoalSpec") -> None:
        self.spec = spec
        self.id = spec.id
        self.title = spec.title
        self.short_title = spec.short_title
        self.family = spec.family
        self.domain = spec.domain
        self.question = spec.question
        self.summary = spec.summary
        self.formal_statement = spec.formal_statement
        self.stakes = spec.stakes
        self.expected_class = spec.expected_class
        self.inputs = tuple(spec.inputs)
        self.outputs = tuple(spec.outputs)
        self.keywords = tuple(spec.keywords)
        self.example_prompts = tuple(spec.example_prompts)
        self.accent = spec.accent
        self.provenance = {
            "origin": "mori2_extended_generator",
            "generator": spec.generator_name or "deterministic_seeded",
            "oracle": spec.oracle_name or "independent_reference",
            "domain": spec.domain,
            "spec_version": "mori2-benchmark-v1",
        }
        self._cases = None
        self._oracle_cache: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    def _suites(self) -> list[tuple[str, int]]:
        counts = [("development", 2), ("public", 3), ("heldout", 3), ("adversarial", 2)]
        if self.id in EXTRA_HELDOUT_GOAL_IDS:
            counts = [(suite, n + (1 if suite == "heldout" else 0)) for suite, n in counts]
        return counts

    def build_case(
        self,
        suite: str,
        variant: int,
        seed: int,
        *,
        case_id: str | None = None,
    ) -> TestCase:
        """Build one deterministic case via the goal's generator + independent oracle.

        Public so generalisation/perturbation probes can create fresh scenarios
        without mutating the declared benchmark case set.
        """
        built = self.spec.generate(suite, variant, seed)
        inputs = built["inputs"]
        ref = self._oracle_for_inputs(inputs)
        cid = case_id or f"{self.id}-{suite}-{variant + 1:02d}"
        return TestCase(
            id=cid,
            suite=suite,
            title=str(built.get("title", f"{self.short_title} ({suite} #{variant + 1})")),
            inputs=inputs,
            expected={
                "goal_id": self.id,
                "domain": self.domain,
                "oracle": self.spec.oracle_name or "independent_reference",
                "reference_digest": digest_value(ref),
                "notes": str(built.get("notes", "")),
                "tags": list(self.spec.tags),
            },
            tags=tuple(self.spec.tags) + (self.domain, suite),
            notes=str(built.get("notes", "")),
        )

    def generate_cases(self) -> list[TestCase]:
        cases: list[TestCase] = []
        for suite, count in self._suites():
            for variant in range(count):
                seed = case_seed(self.id, suite, variant)
                cases.append(self.build_case(suite, variant, seed))
        return cases

    def _oracle_for_inputs(self, inputs: dict[str, Any]) -> dict[str, Any]:
        key = digest_value(inputs)
        cached = self._oracle_cache.get(key)
        if cached is not None:
            return cached
        computed = self.spec.oracle(copy.deepcopy(inputs))
        if not isinstance(computed, dict):
            raise TypeError(f"oracle for {self.id} must return a dict")
        self._oracle_cache[key] = computed
        return computed

    def public_context(self, case: TestCase) -> dict[str, Any]:
        # Only exposed context suites show scenario-level context. Hidden splits
        # return no derived context beyond the case id/suite metadata.
        if case.suite not in ("visible", "development", "public"):
            return {}
        return {
            "scenario": case.id,
            "suite": case.suite,
            "title": case.title,
            "notes": case.notes,
            "inputs": copy.deepcopy(case.inputs),
        }

    # ------------------------------------------------------------------
    # Reference plans / validation
    # ------------------------------------------------------------------

    def manual_plan(self) -> dict[str, Any]:
        return copy.deepcopy(self.spec.plan)

    def validate_case(self, case: TestCase, outputs: dict[str, Any]) -> CaseCheck:
        checks: list[dict[str, Any]] = []
        cex: list[str] = []
        metrics: dict[str, Any] = {}

        def finish() -> CaseCheck:
            return CaseCheck(
                case_id=case.id,
                suite=case.suite,
                passed=bool(checks) and all(c["passed"] for c in checks),
                checks=checks,
                metrics=metrics,
                counterexamples=cex,
            )

        checks.append(check("outputs_are_object", isinstance(outputs, dict), "plan returned a structured output object"))
        if not isinstance(outputs, dict):
            cex.append("Plan returned no structured object for the required goal outputs.")
            return finish()

        ref = self._oracle_for_inputs(case.inputs)
        expected_keys = [p.key for p in self.outputs]
        missing = [k for k in expected_keys if k not in outputs]
        unexpected = sorted(k for k in outputs if k not in expected_keys)
        checks.append(
            check(
                "required_outputs_present",
                not missing,
                "all required goal outputs are present" if not missing else f"missing required output(s): {missing}",
            )
        )
        checks.append(
            check(
                "no_unexpected_outputs",
                not unexpected,
                "output keys match the goal contract" if not unexpected else f"unexpected output(s): {unexpected}",
            )
        )
        if missing:
            cex.append(f"Missing required output artifact(s): {', '.join(missing)}.")
        if unexpected:
            cex.append(f"Unexpected top-level output artifact(s): {', '.join(unexpected)}.")

        matched = 0
        total = 0
        all_diffs: list[str] = []
        for port in self.outputs:
            total += 1
            if port.key not in outputs:
                checks.append(check(f"{port.key}_matches_oracle", False, "artifact missing; cannot match oracle"))
                continue
            diffs = diff_values(ref.get(port.key), outputs.get(port.key), path=port.key)
            all_diffs.extend(diffs)
            matched += 1 if not diffs else 0
            checks.append(
                check(
                    f"{port.key}_matches_oracle",
                    not diffs,
                    f"{port.key} matches the independent reference oracle" if not diffs else diffs[0],
                )
            )
        metrics["matched_outputs"] = matched
        metrics["total_outputs"] = total
        metrics["reference_digest"] = case.expected.get("reference_digest")
        metrics["differences"] = len(all_diffs)
        for d in all_diffs[:5]:
            cex.append(d)
        return finish()

    def summarize(self, checks: list[CaseCheck]) -> dict[str, Any]:
        passed = sum(1 for c in checks if c.passed)
        return {
            "cases": len(checks),
            "passed": passed,
            "passed_count": passed,
            "pass_rate": round(passed / len(checks), 4) if checks else 0.0,
            "suites": {s: sum(1 for c in checks if c.suite == s) for s in ordered_suite_names(checks)},
            "primary": checks[0].metrics if checks else {},
        }

    # ------------------------------------------------------------------
    # Validator audit mutants (generic)
    # ------------------------------------------------------------------

    def mutants(self, case: TestCase, valid_outputs: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [
            {"name": "unmodified reference", "outputs": copy.deepcopy(valid_outputs), "expected_pass": True}
        ]
        keys = [p.key for p in self.outputs]

        # 1. Missing artifact: drop the first declared output.
        m = copy.deepcopy(valid_outputs)
        if isinstance(m, dict) and keys:
            m.pop(keys[0], None)
        out.append({"name": "missing required output artifact", "outputs": m, "expected_pass": False})

        # 2. Numeric/value tamper.
        m = copy.deepcopy(valid_outputs)
        leaves = _leaf_paths(m)
        mutated = False
        for path, value in leaves:
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                if path:
                    delta = max(1.0, abs(float(value)) * 0.05)
                    _set_path(m, path, value + delta)
                    mutated = True
                    break
            elif isinstance(value, str) and value:
                if path:
                    _set_path(m, path, value + " [tampered]")
                    mutated = True
                    break
        if not mutated and keys:
            m[keys[0]] = {"tampered": True}
        out.append({"name": "numeric/value tamper", "outputs": m, "expected_pass": False})

        # 3. Structural corruption of the first list (or nested dict) found.
        m = copy.deepcopy(valid_outputs)
        lists = _list_paths(m)
        changed = False
        for path, value in lists:
            if path:
                if value:
                    value.pop()
                else:
                    value.append("__injected__")
                changed = True
                break
        if not changed:
            for path, value in _dict_paths(m):
                if path:
                    if value:
                        value.pop(sorted(value.keys())[0])
                    else:
                        value["__injected__"] = True
                    changed = True
                    break
        if not changed and isinstance(m, dict) and keys:
            m[keys[0]] = [m.get(keys[0])]
        out.append({"name": "structural corruption", "outputs": m, "expected_pass": False})

        # 4. Secondary value tamper (string/bool/None or last number).
        m = copy.deepcopy(valid_outputs)
        leaves = _leaf_paths(m)
        mutated = False
        for path, value in leaves:
            if not path:
                continue
            if isinstance(value, bool):
                _set_path(m, path, not value)
                mutated = True
                break
            if isinstance(value, str):
                _set_path(m, path, value + "_x")
                mutated = True
                break
            if value is None:
                _set_path(m, path, 0)
                mutated = True
                break
        if not mutated:
            for path, value in reversed(leaves):
                if path and isinstance(value, (int, float)) and not isinstance(value, bool):
                    _set_path(m, path, float(value) - max(1.0, abs(float(value)) * 0.07))
                    mutated = True
                    break
        if not mutated and isinstance(m, dict) and keys and isinstance(m.get(keys[0]), dict):
            m[keys[0]]["__unexpected_field__"] = True
        out.append({"name": "secondary value tamper", "outputs": m, "expected_pass": False})
        return out


@dataclass
class GoalSpec:
    id: str
    title: str
    short_title: str
    family: str
    domain: str
    question: str
    summary: str
    formal_statement: str
    stakes: str
    expected_class: str
    inputs: tuple[GoalPort, ...]
    outputs: tuple[GoalPort, ...]
    keywords: tuple[str, ...]
    example_prompts: tuple[str, ...]
    accent: str
    plan: dict[str, Any]
    generate: Callable[[str, int, int], dict[str, Any]]
    oracle: Callable[[dict[str, Any]], dict[str, Any]]
    tags: tuple[str, ...] = ()
    generator_name: str = "deterministic_seeded"
    oracle_name: str = "independent_reference"

    def build(self) -> ReferenceGoal:
        return ReferenceGoal(self)


def plan_of(
    steps: list[tuple[str, str, str, dict[str, str], dict[str, Any]]],
    outputs: dict[str, str],
) -> dict[str, Any]:
    """Construct a declarative plan.

    Each step is ``(component_id, mode, op_key, inputs, params)``; node ids are
    assigned ``n0, n1, ...`` in order.
    """
    nodes = []
    for i, (cid, mode, op_key, inputs, params) in enumerate(steps):
        nodes.append(
            {
                "id": f"n{i}",
                "component_id": cid,
                "mode": mode,
                "op_key": op_key,
                "inputs": dict(inputs),
                "params": dict(params),
            }
        )
    return {"nodes": nodes, "outputs": dict(outputs)}


__all__ = [
    "EXTRA_HELDOUT_GOAL_IDS",
    "FLOAT_ATOL",
    "FLOAT_RTOL",
    "GoalSpec",
    "ReferenceGoal",
    "canonical_json",
    "case_seed",
    "diff_values",
    "digest_value",
    "plan_of",
]
