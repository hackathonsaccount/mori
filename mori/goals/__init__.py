"""Formal goal families supported by MORI plus a deterministic goal matcher.

MORI does not pretend to understand arbitrary natural language requests. A
request is matched against the four *formal goal contracts* by a transparent
keyword/phrase scorer. Anything that does not clearly match is reported as
unsupported, with the list of contracts the proof lab can actually certify.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from . import audit, energy, features, sensors
from .base import CaseCheck, Goal, TestCase, aggregate_checks, suite_counts
from .audit import GOAL as AUDIT
from .energy import GOAL as ENERGY
from .features import GOAL as FEATURES
from .sensors import GOAL as SENSORS

GOALS: dict[str, Goal] = {
    ENERGY.id: ENERGY,
    FEATURES.id: FEATURES,
    SENSORS.id: SENSORS,
    AUDIT.id: AUDIT,
}
GOAL_ORDER: tuple[str, ...] = (ENERGY.id, FEATURES.id, SENSORS.id, AUDIT.id)

MIN_MATCH_SCORE = 2


def get_goal(goal_id: str) -> Goal:
    try:
        return GOALS[goal_id]
    except KeyError as exc:
        raise KeyError(f"Unknown goal: {goal_id}") from exc


def resolve_goal(goal_id: str) -> Goal:
    """Resolve a core or extended MORI 2.0 benchmark goal without changing the core API."""
    if goal_id in GOALS:
        return GOALS[goal_id]
    from .extended import get_extended_goal

    return get_extended_goal(goal_id)


def resolve_goal_order() -> tuple[str, ...]:
    """Core goals first (API compatibility), followed by extended goals in a stable order."""
    from .extended import EXTENDED_ORDER

    return tuple(GOAL_ORDER) + tuple(g for g in EXTENDED_ORDER if g not in GOALS)


def _normalise(text: str) -> str:
    s = text.lower().replace("’", "'").replace("–", "-").replace("—", "-")
    s = re.sub(r"[^a-z0-9%$\.\s\-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text) if t}


def _phrase_hit(phrase: str, text: str) -> bool:
    p = _normalise(phrase)
    if not p:
        return False
    # Allow simple plural forms for single-word keywords.
    if " " not in p:
        if re.search(rf"\b{re.escape(p)}(?:s|es)?\b", text):
            return True
        if p.endswith("y") and re.search(rf"\b{re.escape(p[:-1])}ies\b", text):
            return True
        return False
    return re.search(rf"\b{re.escape(p)}\b", text) is not None


@dataclass(frozen=True)
class GoalMatch:
    goal_id: str | None
    status: str  # "matched" | "unsupported"
    score: int
    confidence: float
    matched_terms: tuple[str, ...]
    runner_up: str | None
    runner_up_score: int
    message: str
    suggestions: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal_id": self.goal_id,
            "status": self.status,
            "score": self.score,
            "confidence": round(self.confidence, 3),
            "matched_terms": list(self.matched_terms),
            "runner_up": self.runner_up,
            "runner_up_score": self.runner_up_score,
            "message": self.message,
            "suggestions": list(self.suggestions),
        }


def _score_goal(goal: Goal, text: str, prompt_tokens: set[str]) -> tuple[int, list[str], float]:
    score = 0
    matched: list[str] = []
    for kw in goal.keywords:
        if _phrase_hit(kw, text):
            words = kw.split()
            weight = len(words) if len(words) > 1 else 1
            # Longer, more specific phrases carry a little more evidence.
            if len(words) >= 3:
                weight += 1
            score += weight
            matched.append(kw)
    # Light bonus for closely paraphrasing a published example prompt.
    best_jaccard = 0.0
    for ex in goal.example_prompts:
        et = _tokens(_normalise(ex))
        if not et:
            continue
        j = len(et & prompt_tokens) / max(1, len(et | prompt_tokens))
        best_jaccard = max(best_jaccard, j)
    if best_jaccard >= 0.6:
        score += 2
        matched.append("example paraphrase")
    elif best_jaccard >= 0.42:
        score += 1
    return score, matched, best_jaccard


def _suggestions() -> tuple[dict[str, Any], ...]:
    out = []
    for gid in GOAL_ORDER:
        g = GOALS[gid]
        out.append(
            {
                "goal_id": g.id,
                "title": g.title,
                "short_title": g.short_title,
                "family": g.family,
                "question": g.question,
                "example_prompts": list(g.example_prompts),
                "expected_class": g.expected_class,
                "accent": g.accent,
            }
        )
    return tuple(out)


def match_goal(request: str) -> GoalMatch:
    """Deterministically route a free-text request to a supported goal contract."""
    text = _normalise(request or "")
    prompt_tokens = _tokens(text)
    scored: list[tuple[int, str, list[str], float]] = []
    for gid in GOAL_ORDER:
        s, terms, jac = _score_goal(GOALS[gid], text, prompt_tokens)
        scored.append((s, gid, terms, jac))
    scored.sort(key=lambda item: (-item[0], GOAL_ORDER.index(item[1])))
    best_score, best_id, best_terms, best_jac = scored[0]
    second_score, second_id = scored[1][0], scored[1][1]

    if best_score < MIN_MATCH_SCORE:
        return GoalMatch(
            goal_id=None,
            status="unsupported",
            score=best_score,
            confidence=0.0,
            matched_terms=tuple(best_terms),
            runner_up=None,
            runner_up_score=second_score,
            message=(
                "I can't certify a capability for that request yet. MORI only runs discovery and "
                "proof for the formal goal contracts below — it will not invent a plan or fake a result "
                "for anything outside them. Pick a goal to see it work end to end."
            ),
            suggestions=_suggestions(),
        )

    goal = GOALS[best_id]
    margin = best_score - second_score
    confidence = min(0.98, 0.45 + 0.07 * best_score + 0.05 * margin + 0.15 * best_jac)
    message = f"Matched the formal contract “{goal.short_title}” ({goal.family}) from {len(best_terms)} signal(s)."
    if margin == 0 and second_score >= MIN_MATCH_SCORE:
        runner = GOALS[second_id]
        message = (
            f"Matched “{goal.short_title}” ({goal.family}); the wording also touches "
            f"“{runner.short_title}”. Add a specific noun (battery, sensors, features, vendor payments) to disambiguate."
        )
        confidence = min(confidence, 0.55)
    return GoalMatch(
        goal_id=best_id,
        status="matched",
        score=best_score,
        confidence=confidence,
        matched_terms=tuple(best_terms),
        runner_up=second_id if second_score > 0 else None,
        runner_up_score=second_score,
        message=message,
        suggestions=_suggestions(),
    )


def goal_summary(goal: Goal) -> dict[str, Any]:
    """Public description of a goal contract (no hidden test data)."""
    return {
        "id": goal.id,
        "title": goal.title,
        "short_title": goal.short_title,
        "family": goal.family,
        "question": goal.question,
        "summary": goal.summary,
        "formal_statement": goal.formal_statement,
        "stakes": goal.stakes,
        "expected_class": goal.expected_class,
        "accent": goal.accent,
        "keywords": list(goal.keywords),
        "example_prompts": list(goal.example_prompts),
        "inputs": [{"key": p.key, "type": str(p.type), "qualities": list(p.qualities)} for p in goal.inputs],
        "outputs": [{"key": p.key, "type": str(p.type), "qualities": list(p.qualities)} for p in goal.outputs],
        "suite_counts": suite_counts(goal.cases()),
        "has_manual_reference": True,
    }


__all__ = [
    "AUDIT",
    "ENERGY",
    "FEATURES",
    "GOALS",
    "GOAL_ORDER",
    "SENSORS",
    "CaseCheck",
    "Goal",
    "GoalMatch",
    "TestCase",
    "aggregate_checks",
    "get_goal",
    "goal_summary",
    "match_goal",
    "resolve_goal",
    "resolve_goal_order",
    "suite_counts",
]
