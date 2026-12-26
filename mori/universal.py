"""Universal natural-language discovery front end (MORI 3.0, Phase 1).

Every request is translated into an explicit, inspectable interpretation before
anything runs:

    USER REQUEST → INTENT → GOAL DECOMPOSITION → CONTRACTS → TYPE CHECK →
    ORACLE CHECK → (optional) DISCOVERY

The deterministic matcher is authoritative.  An optional language model can
assist interpretation when a provider is configured, but:
* its output is schema-validated and restricted to registered goals;
* it never determines verification and never runs code;
* failures fall back to the deterministic result with explicit disclosure;
* requests that cannot be mapped to a declared contract and independent oracle
  are refused with clarification questions or unsupported-requirement notes.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from .goals import GOALS, GOAL_ORDER, match_goal as match_core_goal, resolve_goal, resolve_goal_order, goal_summary
from .goals import _normalise, _tokens, _score_goal, MIN_MATCH_SCORE
from .llm_provider import LLMClient, parse_json_object

SCHEMA = "mori.interpretation.v1"

# Clear out-of-scope capabilities that no declared goal contract or independent
# validator covers.  Mentioning one produces an explicit unsupported requirement
# instead of pretending the request is fully supported.
OUT_OF_SCOPE_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\b(image|images|photo|photos|video|videos|audio|speech|voice|music|render|rendering|draw|drawing)\b", "media generation or perception"),
    (r"\b(browse|browsing|crawl|crawler|scrape|scraper|internet|website|websites|url|urls|http|api call|send email|email|tweet|social media)\b", "network access, browsing or messaging"),
    (r"\b(database|sql|postgres|mysql|mongodb|write to disk|save file|filesystem|operating system|shell command|run command|execute code|arbitrary code)\b", "filesystem, database or arbitrary code execution"),
    (r"\b(chatbot|chat bot|conversation|conversational|translate|translation|summari[sz]e|essay|poem|story)\b", "open-ended language generation"),
    (r"\b(train|training|fine-tune|fine tune|neural network|deep learning|transformer|llm|large language model)\b", "model training or neural inference"),
    (r"\b(real-time|real time|live stream|streaming data|trading|stock market|crypto|predict the future|forecast the future)\b", "live external data or speculative forecasting"),
)

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "so", "to", "of", "in", "on", "for", "with", "without", "from", "by", "as",
    "at", "into", "over", "under", "is", "are", "was", "were", "be", "been", "being", "it", "its", "this", "that", "these", "those",
    "i", "we", "you", "my", "our", "your", "me", "us", "can", "could", "would", "should", "will", "may", "might", "must", "do", "does",
    "did", "find", "make", "use", "using", "given", "while", "when", "where", "which", "who", "what", "how", "why", "not", "no", "yes",
    "need", "want", "please", "help", "there", "their", "they", "them", "has", "have", "had", "each", "every", "all", "any", "some",
}

DOMAIN_HINTS: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("transaction", "transactions", "payment", "payments", "ledger", "invoice", "invoices", "vendor", "vendors", "duplicate", "duplicates", "fraud", "recurring"), "audit", "Ledger/payment records with an audit policy"),
    (("sensor", "sensors", "signal", "signals", "channel", "channels", "time series", "timestamp", "waveform", "coupling", "lag"), "sensors", "Two-channel time series with timestamps and values"),
    (("feature", "features", "information gain", "acquisition budget", "column", "columns", "panel"), "features", "Tabular feature catalogue with costs and gains"),
    (("battery", "electricity", "grid", "tariff", "power", "energy", "peak", "charge", "discharge", "factory"), "energy", "Load profile, tariff, battery specification and site policy"),
    (("graph", "graphs", "route", "shortest path", "node", "nodes", "edge", "edges", "network"), "graphs", "Typed graph with nodes and weighted edges"),
    (("regression", "correlation", "statistics", "statistical", "confidence interval", "bootstrap", "histogram", "mean", "median", "variance"), "statistics", "Numeric table or vector with schema metadata"),
    (("text", "string", "strings", "levenshtein", "edit distance"), "data_and_text", "Raw text or CSV input with declared encoding"),
    (("cluster", "clusters", "clustering", "pca", "projection", "spectrum", "fft", "smooth", "moving average"), "signals", "Numeric matrix, series or vectors with sampling metadata"),
)


def _catalog_text(goal: Any) -> str:
    return " ".join(
        [
            goal.id,
            goal.title,
            goal.short_title,
            goal.family,
            goal.summary,
            goal.formal_statement,
            " ".join(goal.keywords),
            " ".join(goal.example_prompts),
        ]
    ).lower()


def _all_goals() -> list[Any]:
    return [resolve_goal(g) for g in resolve_goal_order()]


def match_registered_goal(request: str, *, min_score: int = MIN_MATCH_SCORE) -> dict[str, Any]:
    """Score every declared core + extended goal with the transparent matcher."""
    text = _normalise(request or "")
    prompt_tokens = _tokens(text)
    scored: list[dict[str, Any]] = []
    order = resolve_goal_order()
    for idx, gid in enumerate(order):
        goal = resolve_goal(gid)
        s, terms, jac = _score_goal(goal, text, prompt_tokens)
        scored.append({"goal_id": gid, "score": s, "terms": terms, "jaccard": round(jac, 3), "is_core": gid in GOALS, "order": idx})
    scored.sort(key=lambda r: (-r["score"], r["order"]))
    best = scored[0]
    second = scored[1] if len(scored) > 1 else None
    core = match_core_goal(request or "")
    if best["score"] >= min_score:
        margin = best["score"] - (second["score"] if second else 0)
        confidence = min(0.98, 0.45 + 0.07 * best["score"] + 0.05 * margin + 0.15 * best["jaccard"])
        ambiguous = bool(second and second["score"] >= min_score and margin == 0)
        return {
            "status": "matched",
            "goal_id": best["goal_id"],
            "score": best["score"],
            "confidence": round(min(confidence, 0.55) if ambiguous else confidence, 3),
            "matched_terms": best["terms"],
            "runner_up": second["goal_id"] if second and second["score"] > 0 else None,
            "runner_up_score": second["score"] if second else 0,
            "ambiguous": ambiguous,
            "core_match": core.to_dict(),
            "top_candidates": [{"goal_id": r["goal_id"], "score": r["score"], "terms": r["terms"]} for r in scored[:5] if r["score"] > 0],
        }
    return {
        "status": "unmatched",
        "goal_id": None,
        "score": best["score"],
        "confidence": 0.0,
        "matched_terms": best["terms"],
        "runner_up": None,
        "runner_up_score": best["score"],
        "ambiguous": False,
        "core_match": core.to_dict(),
        "top_candidates": [{"goal_id": r["goal_id"], "score": r["score"], "terms": r["terms"]} for r in scored[:5] if r["score"] > 0],
    }


def _unsupported_scope_items(request: str) -> list[str]:
    text = _normalise(request or "")
    found = []
    for pat, label in OUT_OF_SCOPE_PATTERNS:
        if re.search(pat, text):
            found.append(label)
    return found


def _constraints(request: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"[.;\n]+", request or "") if p.strip()]
    out = []
    for p in parts:
        if re.search(r"\b(must|at most|at least|under|within|budget|cap|limit|preserve|without|only|no more than|exactly|between|before|after|non-overlapping|maximi[sz]e|minimi[sz]e|cut|reduce|keep)\b", p, re.I):
            out.append(p[:260])
    return out[:8]


def _residual_terms(request: str, goal: Any) -> list[str]:
    goal_tokens = set(re.findall(r"[a-z0-9]+", _catalog_text(goal)))
    prompt_tokens = set(re.findall(r"[a-z0-9]+", _normalise(request or "")))
    residual = sorted(t for t in prompt_tokens - goal_tokens - STOPWORDS if len(t) > 2 and not t.isdigit())
    return residual[:12]


def _goal_contract(goal: Any) -> dict[str, Any]:
    summary = goal_summary(goal)
    return {
        "goal_id": goal.id,
        "title": goal.title,
        "family": goal.family,
        "formal_objective": goal.formal_statement,
        "summary": goal.summary,
        "inputs": summary["inputs"],
        "outputs": summary["outputs"],
        "constraints": _goal_constraints(goal),
        "preconditions": [f"Inputs must conform to the declared typed ports: {', '.join(p.key + ': ' + str(p.type) for p in goal.inputs)}"],
        "postconditions": [f"Outputs must provide {', '.join(p.key + ': ' + str(p.type) for p in goal.outputs)} and satisfy the independent validator."],
        "assumptions": [
            "The task is evaluated only on the declared deterministic cases and distributions.",
            "Component contracts and the declared library scope the emergence claim.",
        ],
        "validation_criteria": [
            f"Independent validator/oracle: {getattr(goal, 'provenance', {}).get('oracle', 'goal-specific deterministic validator')}",
            "All visible/development, public and held-out/adversarial suites must pass.",
            "Necessity, ablation, reproducibility and sandbox checks are computed by the proof lab; language-model output is never verification evidence.",
        ],
        "provenance": getattr(goal, "provenance", None) or {"origin": "core_goal", "oracle": "independent_goal_validator"},
        "suite_counts": summary["suite_counts"],
    }


def _goal_constraints(goal: Any) -> list[str]:
    out: list[str] = []
    for p in list(goal.inputs) + list(goal.outputs):
        if p.qualities:
            out.append(f"{p.key}: {str(p.type)} with qualities [{', '.join(p.qualities)}]")
    return out[:12]


def _llm_interpret(client: LLMClient, request: str) -> dict[str, Any]:
    """Optional LLM-assisted interpretation.  Output is untrusted and validated."""
    catalog = [
        {"goal_id": g, "title": resolve_goal(g).short_title, "question": resolve_goal(g).question, "keywords": list(resolve_goal(g).keywords[:8])}
        for g in resolve_goal_order()
    ]
    system = (
        "You are an interpretation assistant for MORI, a deterministic capability-discovery engine. "
        "Map the user request to at most one registered goal id ONLY when the request clearly asks for that formal task. "
        "Do not invent goal ids, do not claim verification, do not write code. Return strict JSON with keys: "
        "goal_id (string or null), objective, inputs (list of strings), outputs (list of strings), constraints (list of strings), "
        "assumptions (list of strings), unsupported_requirements (list of strings), clarification_questions (list of strings), "
        "confidence (0..1), rationale (short string)."
    )
    prompt = "Registered goals:\n" + "\n".join(f"- {g['goal_id']}: {g['title']} — {g['question']} [keywords: {', '.join(g['keywords'])}]" for g in catalog)
    prompt += "\n\nUser request:\n" + request[:4000] + "\n\nReturn JSON only."
    gen = client.complete(prompt, system=system, json_mode=True, max_tokens=900, tag="universal_interpret")
    if not gen.ok:
        return {"attempted": True, "used": False, "provider": client.provider, "model": client.model, "error": gen.error, "usage": gen.to_dict()}
    obj, err = parse_json_object(gen.text)
    if obj is None:
        return {"attempted": True, "used": False, "provider": client.provider, "model": client.model, "error": err, "usage": gen.to_dict()}
    valid_ids = set(resolve_goal_order())
    goal_id = obj.get("goal_id")
    if goal_id not in valid_ids:
        goal_id = None
    def slist(key: str, cap: int = 12) -> list[str]:
        val = obj.get(key)
        if not isinstance(val, list):
            return []
        return [str(x).strip()[:300] for x in val if str(x).strip()][:cap]
    return {
        "attempted": True,
        "used": True,
        "provider": client.provider,
        "model": client.model,
        "goal_id": goal_id,
        "objective": str(obj.get("objective") or "")[:600],
        "inputs": slist("inputs"),
        "outputs": slist("outputs"),
        "constraints": slist("constraints"),
        "assumptions": slist("assumptions"),
        "unsupported_requirements": slist("unsupported_requirements"),
        "clarification_questions": slist("clarification_questions"),
        "confidence": obj.get("confidence") if isinstance(obj.get("confidence"), (int, float)) else None,
        "rationale": str(obj.get("rationale") or "")[:600],
        "error": None,
        "usage": gen.to_dict(),
    }


def _heuristic_draft(request: str) -> dict[str, Any]:
    text = _normalise(request or "")
    hints = [d for d in DOMAIN_HINTS if any(k in text for k in d[0])]
    domain_guess = hints[0][1] if hints else None
    input_guess = hints[0][2] if hints else None
    constraints = _constraints(request)
    draft = {
        "formal_objective": f"Find a deterministic program mapping declared inputs to outputs satisfying: {request.strip()[:400]}",
        "inputs": [input_guess] if input_guess else [],
        "outputs": ["Not yet formalised — an output type with an independently checkable specification is required."],
        "constraints": constraints,
        "assumptions": ["Draft only. No oracle, typed component contract or executable goal has been bound."],
        "validation_criteria": ["No independent validator is registered for this draft; it cannot be verified or run."],
        "domain_guess": domain_guess,
    }
    questions: list[str] = []
    if not input_guess:
        questions.append("What exact input data will be supplied (format, schema and size), and may the data include missing or noisy values?")
    else:
        questions.append(f"Can you confirm the inputs match: {input_guess}?")
    questions.append("What exact output should be computed, including units, tie-breaks and tolerance for numeric answers?")
    if not constraints:
        questions.append("What constraints, budgets or validity conditions must the output satisfy?")
    questions.append("Which registered goal contract (if any) matches your task, or should this remain a documented unsupported draft until a component and independent oracle are contributed?")
    return {"draft": draft, "clarification_questions": questions[:5]}


def interpret_request(request: str, *, mode: str = "local", client: LLMClient | None = None) -> dict[str, Any]:
    """Interpret a natural-language request without executing anything."""
    request = (request or "").strip()
    if not request:
        return {
            "schema": SCHEMA,
            "request": request,
            "status": "needs_clarification",
            "ready_to_run": False,
            "goal_id": None,
            "message": "Describe the computational objective you want MORI to investigate.",
            "clarification_questions": ["What computational result do you need, from what inputs, under what constraints?"],
            "unsupported_requirements": [],
            "model_assistance": {"requested_mode": mode, "used": False, "available": False, "reason": "empty request"},
            "explicit_non_claims": ["No goal was run; no capability is claimed."],
        }
    matched = match_registered_goal(request)
    scope_items = _unsupported_scope_items(request)
    client = client or LLMClient()
    llm_info: dict[str, Any] = {"requested_mode": mode, "used": False, "attempted": False}
    if mode in ("llm", "auto"):
        avail = client.availability()
        if avail.get("available"):
            llm_info = _llm_interpret(client, request)
        else:
            llm_info.update({"attempted": False, "available": False, "provider": client.provider, "model": client.model, "reason": avail.get("reason")})
    elif mode not in ("local",):
        raise ValueError("mode must be 'local', 'auto' or 'llm'")

    # Deterministic mapping wins unless the deterministic match is absent and
    # the model proposed a registered goal id. A model can never override a
    # deterministic match or introduce an unregistered goal.
    goal_id = matched["goal_id"]
    source = "deterministic" if goal_id else "none"
    if goal_id is None and llm_info.get("used") and llm_info.get("goal_id"):
        goal_id = llm_info["goal_id"]
        source = "llm_assisted_validated"
    unsupported = [f"Out-of-scope capability requested: {s}." for s in scope_items]
    if llm_info.get("used"):
        for u in llm_info.get("unsupported_requirements") or []:
            if u not in unsupported:
                unsupported.append(u)
    resolution = {"goal_id": goal_id, "source": source, "deterministic_match": matched}
    if goal_id:
        goal = resolve_goal(goal_id)
        contract = _goal_contract(goal)
        residual = _residual_terms(request, goal)
        notes = list(contract["assumptions"])
        if residual:
            notes.append(
                "Request terms not explicitly present in the declared contract (treated as unresolved scope, not silently claimed): "
                + ", ".join(residual)
            )
        if llm_info.get("used"):
            # Merge only non-authoritative descriptive fields.
            for key in ("constraints", "assumptions"):
                for item in llm_info.get(key) or []:
                    if item not in contract[key]:
                        contract[key].append(item)
            contract["assumptions"].append("LLM-assisted interpretation was used for phrasing only; the deterministic goal contract and independent validator remain authoritative.")
        blocking = False  # scope notes are disclosed as limitations; the mapped contract still runs on its declared scope.
        status = "matched"
        message = f"Mapped to registered contract “{goal.short_title}” ({goal_id}); independent validator and proof lab are available."
        if unsupported:
            message += " Some requested capabilities are outside this contract and are listed explicitly."
        return {
            "schema": SCHEMA,
            "request": request,
            "status": status,
            "ready_to_run": not blocking,
            "requires_clarification": False,
            "goal_id": goal_id,
            "goal_title": goal.title,
            "goal_short_title": goal.short_title,
            "message": message,
            "confidence": matched["confidence"] if matched["status"] == "matched" else (llm_info.get("confidence") or 0.55),
            "contract": contract,
            "constraints_extracted": _constraints(request),
            "residual_terms": residual,
            "unsupported_requirements": unsupported,
            "clarification_questions": [],
            "resolution": resolution,
            "model_assistance": {
                "requested_mode": mode,
                "used": bool(llm_info.get("used")),
                "attempted": bool(llm_info.get("attempted")),
                "provider": llm_info.get("provider"),
                "model": llm_info.get("model"),
                "available": bool(llm_info.get("used")) or (client.availability().get("available") if mode in ("auto", "llm") else False),
                "reason": llm_info.get("error") or llm_info.get("reason"),
                "deterministic_fallback": True,
                "verification_authority": "none",
            },
            "explicit_non_claims": [
                "Interpretation is not verification. Only the deterministic discovery pipeline can produce a verified capability.",
                "The mapped contract does not establish requirements outside its declared scope.",
            ],
            "draft": None,
        }

    # No registered contract matched.
    heuristic = _heuristic_draft(request)
    questions = list(heuristic["clarification_questions"])
    if llm_info.get("used"):
        for q in llm_info.get("clarification_questions") or []:
            if q not in questions:
                questions.append(q)
    if llm_info.get("used") and llm_info.get("goal_id") is None and llm_info.get("objective"):
        heuristic["draft"]["formal_objective"] = llm_info["objective"]
        for key in ("inputs", "outputs", "constraints", "assumptions"):
            vals = llm_info.get(key) or []
            if vals:
                heuristic["draft"][key] = vals
    domain_guess = heuristic["draft"].get("domain_guess")
    scope_blocked = bool(scope_items)
    # A request with a recognised domain and no out-of-scope demand is
    # "needs_clarification"; everything else is explicitly unsupported.
    if domain_guess and not scope_blocked and matched["score"] > 0:
        status = "needs_clarification"
        message = (
            "MORI can see a possible task family, but no registered goal contract, typed component path and independent validator cover this request yet. "
            "Answer the clarification questions or choose a registered goal; MORI will not fabricate a capability for it."
        )
        ready = False
        requires = True
    else:
        status = "unsupported"
        message = (
            "This request cannot be translated into a sufficiently precise, independently verifiable MORI contract. "
            "No discovery was run and no result is claimed."
        )
        ready = False
        requires = True
    return {
        "schema": SCHEMA,
        "request": request,
        "status": status,
        "ready_to_run": ready,
        "requires_clarification": requires,
        "goal_id": None,
        "message": message,
        "confidence": matched["confidence"],
        "contract": None,
        "draft": heuristic["draft"],
        "constraints_extracted": heuristic["draft"]["constraints"],
        "residual_terms": [],
        "unsupported_requirements": unsupported or (["No declared goal contract or independent oracle matches this request."] if not domain_guess else []),
        "clarification_questions": questions[:6],
        "resolution": resolution,
        "model_assistance": {
            "requested_mode": mode,
            "used": bool(llm_info.get("used")),
            "attempted": bool(llm_info.get("attempted")),
            "provider": llm_info.get("provider"),
            "model": llm_info.get("model"),
            "available": bool(llm_info.get("used")) or (client.availability().get("available") if mode in ("auto", "llm") else False),
            "reason": llm_info.get("error") or llm_info.get("reason") or ("not requested (local deterministic mode)" if mode == "local" else None),
            "deterministic_fallback": True,
            "verification_authority": "none",
        },
        "explicit_non_claims": [
            "No goal was executed.",
            "The draft is not a verified or executable contract.",
            "MORI does not claim support for computational tasks outside its declared library and validators.",
        ],
    }


def universal_goal_catalog() -> list[dict[str, Any]]:
    out = []
    for gid in resolve_goal_order():
        g = resolve_goal(gid)
        out.append(
            {
                "goal_id": g.id,
                "title": g.title,
                "short_title": g.short_title,
                "family": g.family,
                "question": g.question,
                "summary": g.summary,
                "keywords": list(g.keywords),
                "is_core": gid in GOALS,
                "domain": getattr(g, "domain", None),
            }
        )
    return out


__all__ = ["SCHEMA", "interpret_request", "match_registered_goal", "universal_goal_catalog"]


# ---------------------------------------------------------------------------
# Full request → interpretation → goal pipeline → certificate run
# ---------------------------------------------------------------------------

PIPELINE_SCHEMA = "mori.universal.pipeline.v1"


def run_goal_pipeline(
    request: str,
    *,
    mode: str = "local",
    client: LLMClient | None = None,
    exclude_components: Sequence[str] = (),
    on_event: Any | None = None,
) -> dict[str, Any]:
    """Interpret a request and, when a registered goal contract matches, run
    the full deterministic discovery + certificate pipeline.

    Stages on the returned record: REQUEST → INTENT → DECONTRACT → CONTRACT →
    TYPE VALIDATION → ORACLE → DISCOVERY → EXPERIMENTATION → CERTIFICATE.
    Unsupported or under-specified requests stop before execution with an
    explicit message and never claim a capability.
    """
    interp = interpret_request(request, mode=mode, client=client)
    status = interp.get("status")
    if status != "matched" or not interp.get("goal_id"):
        return {
            "schema": PIPELINE_SCHEMA,
            "request": request,
            "executed": False,
            "status": status,
            "stage_reached": "CONTRACT",
            "interpretation": interp,
            "run": None,
            "message": interp.get("message"),
            "clarification_questions": interp.get("clarification_questions", []),
            "explicit_non_claims": [
                "No capability is claimed: the request was not mapped to a registered goal contract.",
                "Unsupported or ambiguous requests are never silently approximated.",
            ],
        }
    from .pipeline import run_discovery

    det_match = (interp.get("resolution") or {}).get("deterministic_match")
    if not isinstance(det_match, Mapping) or det_match.get("goal_id") != interp.get("goal_id"):
        det_match = {
            "goal_id": interp.get("goal_id"),
            "status": "matched",
            "confidence": interp.get("confidence"),
            "matched_terms": [],
        }
    run = run_discovery(
        str(interp["goal_id"]),
        request=request,
        exclude_components=list(exclude_components),
        include_latent=True,
        on_event=on_event,
        match=dict(det_match),
    )
    run["universal_interpretation"] = {
        k: interp.get(k)
        for k in ("schema", "status", "goal_id", "confidence", "message", "contract", "constraints_extracted", "unsupported_requirements", "residual_terms", "model_assistance", "explicit_non_claims")
    }
    return {
        "schema": PIPELINE_SCHEMA,
        "request": request,
        "executed": True,
        "status": "completed",
        "stage_reached": "CERTIFICATE",
        "stages": [
            "REQUEST",
            "INTENT",
            "DECOMPOSITION",
            "CONTRACT",
            "TYPE_VALIDATION",
            "ORACLE",
            "DISCOVERY",
            "EXPERIMENTATION",
            "CERTIFICATE",
        ],
        "goal_id": interp.get("goal_id"),
        "interpretation": interp,
        "run": run,
        "classification": run.get("classification"),
        "certificate": run.get("certificate"),
        "explicit_non_claims": list(interp.get("explicit_non_claims") or []),
    }


__all__ = [name for name in globals() if not name.startswith("_")] if "__all__" not in globals() else __all__
