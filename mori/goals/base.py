"""Goal contracts, deterministic test cases and independent validation.

A goal is a *formal capability request*: typed required inputs and typed
required outputs plus a proof obligation. The engine only ever sees the input
port types; validators in this module see the raw scenario data and hidden
expectations and never trust certificates produced by the plan under test.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Callable, Sequence

from ..planner import GoalPort

CORE_SUITES = ("visible", "holdout", "adversarial")
EXTENDED_SUITES = ("development", "public", "heldout", "adversarial")
# Canonical order across both the original three-suite goals and the MORI 2.0
# four-split benchmark goals. Core goals keep their exact original keys/order.
CANONICAL_SUITES = ("visible", "development", "public", "holdout", "heldout", "adversarial")
CONTEXT_SUITES = ("visible", "development", "public")
HIDDEN_SUITES = ("holdout", "heldout", "adversarial")
SUITES = CORE_SUITES


def ordered_suite_names(items: Sequence[Any] = ()) -> list[str]:
    """Return suite names present in ``items`` (TestCase, CaseCheck, mapping or string), canonically ordered."""
    present: set[str] = set()
    for x in items:
        if isinstance(x, dict):
            present.add(str(x.get("suite")))
        elif isinstance(x, str):
            present.add(x)
        else:
            present.add(str(getattr(x, "suite", x)))
    known = [s for s in CANONICAL_SUITES if s in present]
    return known + sorted(present - set(CANONICAL_SUITES))


def suite_rank(suite: str) -> int:
    """Priority used when choosing a representative failure (context suites first)."""
    if suite in CANONICAL_SUITES:
        order = ("visible", "development", "public", "holdout", "heldout", "adversarial")
        return order.index(suite)
    return len(CANONICAL_SUITES)


def is_context_suite(suite: str) -> bool:
    return suite in CONTEXT_SUITES


def suites_of(goal: Any) -> tuple[str, ...]:
    """Declared suite names for a goal, derived from its real cases."""
    names = ordered_suite_names(goal.cases())
    return tuple(names) if names else CORE_SUITES


@dataclass
class TestCase:
    id: str
    suite: str
    title: str
    inputs: dict[str, Any]
    expected: dict[str, Any] = field(default_factory=dict)
    tags: tuple[str, ...] = ()
    notes: str = ""


@dataclass
class CaseCheck:
    case_id: str
    suite: str
    passed: bool
    checks: list[dict[str, Any]] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    counterexamples: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "suite": self.suite,
            "passed": self.passed,
            "checks": self.checks,
            "metrics": self.metrics,
            "counterexamples": self.counterexamples,
        }


def check(name: str, passed: bool, detail: str = "") -> dict[str, Any]:
    return {"name": name, "passed": bool(passed), "detail": detail}


class Goal:
    """Base class for the four supported formal goal contracts."""

    id: str = ""
    title: str = ""
    short_title: str = ""
    family: str = ""
    question: str = ""  # natural-language capability request shown on the landing page
    summary: str = ""
    formal_statement: str = ""
    stakes: str = ""
    expected_class: str = "composed"  # "latent" or "composed" (hypothesis before proof)
    inputs: tuple[GoalPort, ...] = ()
    outputs: tuple[GoalPort, ...] = ()
    keywords: tuple[str, ...] = ()
    example_prompts: tuple[str, ...] = ()
    accent: str = "lavender"
    _cases: list[TestCase] | None = None

    def cases(self) -> list[TestCase]:
        if self._cases is None:
            self._cases = self.generate_cases()
        return self._cases

    def generate_cases(self) -> list[TestCase]:  # pragma: no cover - abstract
        raise NotImplementedError

    def primary_case(self) -> TestCase:
        return self.cases()[0]

    def public_context(self, case: TestCase) -> dict[str, Any]:
        return {}

    def validate_case(self, case: TestCase, outputs: dict[str, Any]) -> CaseCheck:  # pragma: no cover
        raise NotImplementedError

    def summarize(self, checks: Sequence[CaseCheck]) -> dict[str, Any]:
        return {}

    def manual_plan(self) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def mutants(self, case: TestCase, valid_outputs: dict[str, Any]) -> list[dict[str, Any]]:
        """Return deliberately corrupted outputs used to audit the validator.

        Each entry: ``{"name": str, "outputs": dict, "expected_pass": bool}``.
        The list must include a safe deep copy (expected to pass) and mutations
        that violate distinct obligations (expected to be rejected).
        """
        return [
            {
                "name": "unmodified reference",
                "outputs": copy.deepcopy(valid_outputs),
                "expected_pass": True,
            }
        ]


def aggregate_checks(checks: Sequence[CaseCheck]) -> dict[str, Any]:
    suites: dict[str, dict[str, Any]] = {}
    for suite in ordered_suite_names(checks):
        items = [c for c in checks if c.suite == suite]
        if not items:
            continue
        passed = sum(1 for c in items if c.passed)
        suites[suite] = {
            "total": len(items),
            "passed": passed,
            "pass_rate": round(passed / len(items), 4) if items else 0.0,
            "fully_passed": passed == len(items),
        }
    total = len(checks)
    passed_total = sum(1 for c in checks if c.passed)
    return {
        "passed": total > 0 and passed_total == total,
        "total": total,
        "passed_count": passed_total,
        "pass_rate": round(passed_total / total, 4) if total else 0.0,
        "suites": suites,
        "failures": [
            {
                "case_id": c.case_id,
                "suite": c.suite,
                "counterexamples": c.counterexamples,
                "failed_checks": [ck["name"] for ck in c.checks if not ck["passed"]],
            }
            for c in checks
            if not c.passed
        ],
    }


def suite_counts(cases: Sequence[TestCase]) -> dict[str, int]:
    names = ordered_suite_names(cases)
    if not names:
        names = list(SUITES)
    return {s: sum(1 for c in cases if c.suite == s) for s in names}


def mix(a: Any, b: Any) -> Any:
    """Deep-copy helper kept explicit so mutations never touch cached outputs."""
    return copy.deepcopy(a)
