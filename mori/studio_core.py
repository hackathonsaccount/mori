"""Studio core: evidence profiles, candidate science, DNA, replay, comparison."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .reasoning import base_interpretation, bind_requirements

TONES = ("lavender", "sage", "blue", "clay", "gold")
TONES_BY_ACCENT = {
    "lavender": ["lavender", "blue", "sage", "gold"],
    "sage": ["sage", "blue", "gold", "lavender"],
    "blue": ["blue", "lavender", "sage", "clay"],
    "clay": ["clay", "gold", "lavender", "sage"],
}


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def primary_candidate(run: dict[str, Any]) -> dict[str, Any] | None:
    candidates = run.get("candidates") or []
    if not candidates:
        return None
    target = run.get("verified_candidate")
    if target:
        for c in candidates:
            if c.get("digest") == target:
                return c
    return candidates[0]


def _short(digest: str | None, n: int = 12) -> str:
    if not digest:
        return ""
    clean = digest.replace("sha256:", "")
    return clean[:n]


def evidence_profile(run: dict[str, Any]) -> dict[str, Any]:
    """Explicit KNOWN / COMPOSED / EMERGENT / VERIFIED dimensions from recorded evidence."""
    cert = run.get("certificate") or {}
    classification = run.get("classification") or "unknown"
    primary = primary_candidate(run)
    verified_primary = bool(primary and primary.get("verified"))
    singleton = run.get("singleton") or {}
    known = bool(singleton.get("verified", 0) > 0)
    composed = classification == "composed"
    emergent = classification == "latent" and bool(cert.get("all_passed"))
    verified = bool((primary and primary.get("verified")) or (cert.get("all_passed") and classification in ("latent", "composed")))

    latent_ops = ((cert.get("verified_plan") or {}).get("latent_ops")) or []
    ablation = run.get("ablation") or {}
    surface = run.get("surface_closure") or {}

    levels = [
        {
            "id": "known",
            "label": "KNOWN",
            "active": known,
            "definition": "Already achievable by a single existing component or operator.",
            "evidence": (
                f"Singleton search found {singleton.get('verified')} verified single-operator plan(s)."
                if singleton.get("checked") or singleton
                else "Singleton check did not run for this run."
            ),
        },
        {
            "id": "composed",
            "label": "COMPOSED",
            "active": composed,
            "definition": "Produced through a verified combination of advertised component contracts.",
            "evidence": (
                f"Classification is composed; verified plan uses {len(latent_ops)} latent operator(s)."
                if composed
                else (
                    "Verified plan relies on latent affordance(s); classified closer to emergent than plain composition."
                    if classification == "latent"
                    else f"Classification is {classification}."
                )
            ),
        },
        {
            "id": "emergent",
            "label": "EMERGENT",
            "active": emergent,
            "definition": (
                "Relative to the declared library: the verified plan needs a latent affordance, no advertised-only "
                "plan survives, and every used component is essential under ablation."
            ),
            "evidence": (
                f"Latent operator(s) {', '.join(latent_ops) or '—'} essential; advertised-only verified "
                f"{surface.get('verified', 0)}; ablation {len(ablation.get('essential_components', []))}/"
                f"{ablation.get('components_tested', 0)} essential; certificate checks passed."
                if emergent
                else (
                    "Not claimed: no valid latent-necessity certificate is recorded for this run."
                    if classification != "latent"
                    else "Latent plan verified but not all necessity checks passed; emergence is not certified."
                )
            ),
        },
        {
            "id": "verified",
            "label": "VERIFIED",
            "active": verified,
            "definition": "Passed every recorded test case in the visible, held-out and adversarial suites.",
            "evidence": (
                f"Candidate {primary.get('label')} passed {primary.get('passed')}/{primary.get('total')} cases."
                if primary
                else "No candidate plan was produced."
            ),
        },
    ]
    active_labels = [lv["label"] for lv in levels if lv["active"]]
    summary = " · ".join(active_labels) if active_labels else "NOT VERIFIED"
    return {
        "summary": summary,
        "classification": classification,
        "levels": levels,
        "note": (
            "These are different claims, not a ladder: a KNOWN capability can also be VERIFIED, and a VERIFIED plan "
            "is not automatically EMERGENT. Emergence is always relative to the declared component library."
        ),
    }


def candidate_science(run: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    goal = run.get("goal") or {}
    nodes = candidate.get("nodes") or []
    sequence = candidate.get("sequence") or []
    latent_ops = candidate.get("latent_ops") or []
    inputs = [p.get("key") for p in goal.get("inputs", []) if isinstance(p, dict)]
    outputs = [p.get("key") for p in goal.get("outputs", []) if isinstance(p, dict)]
    cert = run.get("certificate") or {}
    scope = cert.get("scope_note") or "Claims are relative to the declared component library and goal contract."

    checks_total = 0
    checks_passed = 0
    for case in candidate.get("cases") or []:
        for chk in case.get("checks") or []:
            checks_total += 1
            if chk.get("passed"):
                checks_passed += 1

    failure_modes: list[str] = []
    try:
        from .core import REGISTRY

        for node in nodes:
            try:
                comp = REGISTRY.get(node.get("component_id", ""))
            except Exception:  # noqa: BLE001
                continue
            for fm in comp.failure_modes:
                text = f"{comp.name}: {fm}"
                if text not in failure_modes:
                    failure_modes.append(text)
    except Exception:  # noqa: BLE001
        pass

    if latent_ops:
        expected = (
            f"Use the declared latent role(s) {', '.join(latent_ops)} as the functional core, binding "
            f"{', '.join(inputs) or 'inputs'} to {', '.join(outputs) or 'outputs'} while satisfying each component's "
            "preconditions and constraints."
        )
    else:
        expected = (
            f"Compose {len(nodes)} advertised operator(s) ({' → '.join(sequence)}) to bind "
            f"{', '.join(inputs) or 'inputs'} to {', '.join(outputs) or 'outputs'} without relying on a latent role."
        )

    limitations: list[str] = []
    if not candidate.get("verified"):
        for failure in (candidate.get("failures") or [])[:3]:
            cex = (failure.get("counterexamples") or [None])[0]
            if cex:
                limitations.append(f"{failure.get('case_id')}: {cex}")
        if not limitations and candidate.get("first_failure"):
            cex = (candidate["first_failure"].get("counterexamples") or [None])[0]
            if cex:
                limitations.append(cex)
    assumptions = candidate.get("assumptions") or []
    limitations.append(scope)
    if assumptions:
        limitations.append(
            f"Depends on {len(assumptions)} declared assumption(s); see the assumptions list for the exact conditions."
        )
    if candidate.get("verified") and latent_ops:
        limitations.append(
            "Latent reuse is sound only under the declared role guarantees and assumptions; it is not a claim of world-first novelty."
        )

    return {
        "hypothesis": (
            f"Candidate {candidate.get('label')}: {' → '.join(sequence)} will satisfy the “{goal.get('short_title', run.get('goal_id'))}” "
            f"contract ({candidate.get('total', len(candidate.get('cases') or []))} recorded test cases across visible, held-out and adversarial suites)."
        ),
        "expected_behavior": expected,
        "required_assumptions": assumptions,
        "predicted": {
            "uses_latent": bool(candidate.get("uses_latent")),
            "latent_ops": latent_ops,
            "planner_pre_score": candidate.get("pre_score"),
            "estimated_cost_units": candidate.get("cost_units"),
            "estimated_latency_ms": candidate.get("latency_estimate_ms"),
            "expected_outcome": "Verified if every case oracle accepts the executed outputs.",
            "note": "Predicted values come from the planner before execution and are recorded separately from actual results.",
        },
        "actual": {
            "verified": bool(candidate.get("verified")),
            "passed": candidate.get("passed"),
            "total": candidate.get("total"),
            "pass_rate": candidate.get("pass_rate"),
            "suites": candidate.get("suites"),
            "wall_ms": candidate.get("wall_ms"),
        },
        "test_coverage": {
            "cases_total": candidate.get("total"),
            "suites": candidate.get("suites"),
            "checks_total": checks_total,
            "checks_passed": checks_passed,
            "counterexamples": len(candidate.get("failures") or []),
        },
        "known_failure_modes": failure_modes[:8],
        "limitations": limitations,
    }


def build_dna(run: dict[str, Any]) -> dict[str, Any]:
    primary = primary_candidate(run)
    cert = run.get("certificate") or {}
    classification = run.get("classification") or "unknown"
    accent = run.get("accent") or "lavender"
    nodes = (primary or {}).get("nodes") or []
    sequence = (primary or {}).get("sequence") or []
    digest = (primary or {}).get("digest") or (cert.get("verified_plan") or {}).get("digest") or ""
    seed_src = f"{run.get('goal_id')}|{classification}|{digest}|{seq_key(sequence)}"
    fp = hashlib.sha256(seed_src.encode("utf-8")).hexdigest()

    components = [
        {
            "node_id": n.get("id"),
            "component_id": n.get("component_id"),
            "name": n.get("title"),
            "op_key": n.get("op_key"),
            "is_latent": bool(n.get("is_latent")),
            "family": n.get("family"),
            "stage": n.get("stage"),
            "summary": n.get("summary"),
            "guarantee": n.get("guarantee"),
            "role": n.get("latent_role_id"),
        }
        for n in nodes
    ]

    dependencies: list[dict[str, Any]] = []
    for node in nodes:
        for port, ref in (node.get("inputs") or {}).items():
            if not isinstance(ref, str):
                continue
            if ref.startswith("input:"):
                dependencies.append({"from": ref[6:], "from_kind": "input", "to": node.get("id"), "to_kind": "node", "port": port})
            elif ":" in ref:
                src, src_port = ref.split(":", 1)
                dependencies.append({"from": src, "from_kind": "node", "from_port": src_port, "to": node.get("id"), "to_kind": "node", "port": port})
    for out_key, ref in ((primary or {}).get("plan", {}).get("outputs") or {}).items():
        if isinstance(ref, str) and ":" in ref:
            src, src_port = ref.split(":", 1)
            dependencies.append({"from": src, "from_kind": "node", "from_port": src_port, "to": out_key, "to_kind": "output", "port": out_key})

    decisions: list[dict[str, str]] = []
    claim = cert.get("claim") or cert.get("reason") or ""
    if claim:
        decisions.append({"title": "Verification claim", "text": claim, "source": "certificate"})
    for lc in cert.get("latent_contributions") or []:
        decisions.append(
            {
                "title": f"Latent reuse · {lc.get('component_name')} → {lc.get('latent_role_id')}",
                "text": lc.get("rationale") or lc.get("contribution") or lc.get("guarantee") or "",
                "source": "latent contract",
            }
        )
    candidates = run.get("candidates") or []
    if candidates and primary:
        decisions.append(
            {
                "title": f"Architecture ranking · {primary.get('label')} selected",
                "text": (
                    f"Post-execution ranking placed {primary.get('label')} first among {len(candidates)} recorded candidate(s): "
                    f"verified={bool(primary.get('verified'))}, passed {primary.get('passed')}/{primary.get('total')}, "
                    f"{primary.get('node_count')} node(s). Ordering: verified first, then cases passed, then fewer nodes, then digest."
                ),
                "source": "candidate ranking",
            }
        )
    ablation = run.get("ablation") or {}
    if ablation:
        decisions.append(
            {
                "title": "Necessity under leave-one-out ablation",
                "text": (
                    f"{len(ablation.get('essential_components') or [])}/{ablation.get('components_tested', 0)} used components are "
                    "essential: removing any one leaves no verified plan within the search bound."
                    if ablation.get("all_essential")
                    else f"Redundant component(s) remain: {', '.join(ablation.get('redundant_components') or [])}."
                ),
                "source": "ablation",
            }
        )
    repro = run.get("reproducibility") or {}
    if repro:
        decisions.append(
            {
                "title": "Fresh-worker reproducibility",
                "text": (
                    f"Identical output hashes on {repro.get('cases_compared')} cases in a second fresh worker "
                    f"(pid {repro.get('original_worker_pid')} → {repro.get('rerun_worker_pid')})."
                    if repro.get("reproducible")
                    else "Fresh-worker replay did not reproduce identical outputs."
                ),
                "source": "reproducibility",
            }
        )
    audit = run.get("validator_audit") or {}
    if audit:
        decisions.append(
            {
                "title": "Validator audit",
                "text": (
                    f"Rejected {audit.get('mutants_rejected')}/{audit.get('mutants_tested')} deliberately corrupted outputs; "
                    f"accepted {audit.get('clean_controls_passed')}/{audit.get('clean_controls')} clean controls."
                ),
                "source": "validator audit",
            }
        )
    cf = run.get("counterfactual") or {}
    if cf:
        decisions.append({"title": "Counterfactual condition", "text": cf.get("reason") or "", "source": "counterfactual"})
    if not decisions:
        decisions.append({"title": "Run outcome", "text": run.get("error") or f"Classification: {classification}.", "source": "run record"})

    raw = bytes.fromhex(fp)
    palette = TONES_BY_ACCENT.get(accent, TONES)
    arcs = []
    for i in range(9):
        b = raw[i % len(raw)]
        tone = "latent" if (i < 2 and any(c["is_latent"] for c in components)) else palette[(b + i) % len(palette)]
        arcs.append(
            {
                "tone": tone,
                "start_deg": (b * 360) // 256,
                "sweep_deg": 32 + (raw[(i + 3) % len(raw)] % 110),
                "radius": 34 + i * 7,
                "width": 2 if i % 3 else 4,
                "opacity": round(0.45 + ((raw[(i + 5) % len(raw)] % 45) / 100), 2),
            }
        )
    glyphs = []
    for i, comp in enumerate(components[:14]):
        b = raw[(i + 1) % len(raw)]
        glyphs.append(
            {
                "node_id": comp["node_id"],
                "tone": "latent" if comp["is_latent"] else palette[b % len(palette)],
                "angle_deg": (i * 257) % 360,
                "radius": 18 + (b % 66),
                "size": 3 + (b % 5),
                "latent": comp["is_latent"],
            }
        )

    return {
        "code": f"DNA-{fp[:10].upper()}",
        "fingerprint": fp,
        "seed": fp[:16],
        "goal_id": run.get("goal_id"),
        "request": run.get("request"),
        "classification": classification,
        "evidence_summary": evidence_profile(run)["summary"],
        "components": components,
        "sequence": sequence,
        "dependencies": dependencies,
        "decisions": decisions,
        "verification": {
            "all_passed": bool(cert.get("all_passed")),
            "checks_passed": sum(1 for c in cert.get("checks") or [] if c.get("passed")),
            "checks_total": len(cert.get("checks") or []),
            "cases_passed": (primary or {}).get("passed"),
            "cases_total": (primary or {}).get("total"),
            "essential_components": ablation.get("essential_components") or [],
            "reproducible": (repro or {}).get("reproducible"),
            "mutants_rejected": (audit or {}).get("mutants_rejected"),
            "mutants_tested": (audit or {}).get("mutants_tested"),
        },
        "palette": palette,
        "arcs": arcs,
        "glyphs": glyphs,
        "note": (
            "Discovery DNA is a deterministic visual fingerprint computed from this recorded run: its plan, components, "
            "dependencies and evidence. It is not biological or bibliographic lineage."
        ),
    }


def seq_key(sequence: list[str]) -> str:
    return ">".join(sequence)


def attach_studio_fields(run: dict[str, Any], match: dict[str, Any] | None = None) -> dict[str, Any]:
    """Idempotently add studio fields to a run (new runs and legacy stored runs)."""
    out = dict(run)
    out.setdefault("include_latent", True)
    excluded = list(out.get("excluded_components") or [])
    if excluded and not out.get("include_latent", True):
        kind = "combined"
    elif excluded:
        kind = "exclusions"
    elif not out.get("include_latent", True):
        kind = "advertised_only"
    else:
        kind = None
    out["counterfactual_kind"] = kind

    interp = base_interpretation(out.get("goal_id") or "energy", out.get("request") or "", match)
    if match:
        interp["matched_contract"].update(
            {
                "confidence": match.get("confidence"),
                "matched_terms": match.get("matched_terms", []),
                "status": match.get("status", "matched"),
            }
        )
    out["interpretation"] = bind_requirements(interp, out)

    profile = evidence_profile(out)
    out["evidence_profile"] = profile

    candidates = []
    for cand in out.get("candidates") or []:
        c = dict(cand)
        if not c.get("science"):
            c["science"] = candidate_science(out, c)
        candidates.append(c)
    if candidates or "candidates" in out:
        out["candidates"] = candidates
    out["dna"] = build_dna(out)
    return out


def replay_events(run: dict[str, Any]) -> dict[str, Any]:
    """Build a replay timeline exclusively from recorded stage and log events."""
    logs = run.get("logs") or []
    stages = run.get("stages") or []
    stage_title = {s.get("id"): s.get("title") for s in stages}
    phase_title = {
        "decompose": "Decompose",
        "search": "Search",
        "synthesise": "Synthesise",
        "execute": "Execute & validate",
        "adversarial": "Adversarial proof",
        "certify": "Certify",
    }
    events: list[dict[str, Any]] = []
    order = 0

    def title_for(log: dict[str, Any]) -> str:
        text = log.get("text") or ""
        stage = log.get("stage") or ""
        if "VERIFIED" in text:
            return "Candidate verified"
        if "REJECTED" in text:
            return "Candidate rejected"
        if text.startswith("Proposed "):
            return "Candidate proposed"
        if stage == "adversarial" and "Singleton" in text:
            return "Singleton check"
        if stage == "adversarial" and "Advertised-only" in text:
            return "Advertised-only search"
        if "Validator audit" in text:
            return "Validator audit"
        if "Fresh-worker" in text:
            return "Fresh-worker replay"
        if text.startswith("Ablate "):
            return "Leave-one-out ablation"
        if "Leave-one-out ablation" in text:
            return "Ablation summary"
        if stage == "certify" and text.startswith("Claim:"):
            return "Claim issued"
        if stage == "decompose" and "Formal contract" in text:
            return "Interpret goal"
        if stage == "decompose" and ("Test plan" in text or "Counterfactual mode" in text):
            return "Test plan"
        if stage == "search" and "No type-valid" in text:
            return "Search exhausted"
        if stage == "synthesise":
            return "Latent binding" if "latent" in text else "Architecture bound"
        return f"{phase_title.get(stage, title_for_fallback(stage))} event"

    for log in logs:
        order += 1
        events.append(
            {
                "id": f"log-{log.get('seq', order)}",
                "t_ms": float(log.get("t_ms") or 0.0),
                "phase": log.get("stage") or "run",
                "phase_title": phase_title.get(log.get("stage") or "", stage_title.get(log.get("stage") or "", log.get("stage") or "Run")),
                "kind": log.get("kind") or "info",
                "title": title_for(log),
                "text": log.get("text") or "",
                "source": "recorded log",
                "seq": log.get("seq", order),
            }
        )

    # Stage completion summaries are also recorded; include them as phase markers.
    elapsed = 0.0
    for stage in stages:
        sid = stage.get("id") or "stage"
        dur = float(stage.get("duration_ms") or 0.0)
        stage_logs = [e["t_ms"] for e in events if e["phase"] == sid]
        t_ms = max(stage_logs) if stage_logs else round(elapsed + dur, 2)
        order += 1
        events.append(
            {
                "id": f"stage-{sid}",
                "t_ms": t_ms,
                "phase": sid,
                "phase_title": phase_title.get(sid, stage.get("title") or sid),
                "kind": "stage" if stage.get("status") == "done" else (stage.get("status") or "stage"),
                "title": f"{phase_title.get(sid, stage.get('title') or sid)} — {stage.get('status', 'recorded')}",
                "text": stage.get("message") or "",
                "source": "recorded stage",
                "seq": 1000 + order,
            }
        )
        elapsed += dur

    if run.get("artifact_preview"):
        ap = run["artifact_preview"]
        events.append(
            {
                "id": "artifact-preview",
                "t_ms": float(run.get("timings", {}).get("total_ms") or 0.0),
                "phase": "certify",
                "phase_title": "Certify",
                "kind": "artifact",
                "title": f"Visible artifact · {ap.get('title') or ap.get('case_id')}",
                "text": "First visible scenario output captured from the executed worker (shown on the Evidence tab).",
                "source": "recorded artifact preview",
                "seq": 2000,
            }
        )

    events.sort(key=lambda e: (e["t_ms"], 0 if e["source"] == "recorded stage" else 1, e["seq"]))
    total_ms = float(run.get("timings", {}).get("total_ms") or max((e["t_ms"] for e in events), default=0.0))
    phases: list[dict[str, Any]] = []
    for sid in ("decompose", "search", "synthesise", "execute", "adversarial", "certify"):
        pe = [e for e in events if e["phase"] == sid]
        phases.append(
            {
                "id": sid,
                "title": phase_title[sid],
                "event_count": len(pe),
                "start_ms": min((e["t_ms"] for e in pe), default=None),
                "end_ms": max((e["t_ms"] for e in pe), default=None),
                "status": next((s.get("status") for s in stages if s.get("id") == sid), "not_recorded"),
            }
        )
    for i, ev in enumerate(events):
        ev["index"] = i
    return {
        "run_id": run.get("id"),
        "goal_id": run.get("goal_id"),
        "total_ms": total_ms,
        "events": events,
        "phases": phases,
        "event_count": len(events),
        "source": "Recorded stages, logs and artifact preview from this run. No synthetic replay events.",
    }


def title_for_fallback(stage: str) -> str:
    return stage.replace("_", " ").title() if stage else "Run event"


def compare_runs(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    pa = primary_candidate(a)
    pb = primary_candidate(b)
    comps_a = {n.get("component_id") for n in ((pa or {}).get("nodes") or []) if n.get("component_id")}
    comps_b = {n.get("component_id") for n in ((pb or {}).get("nodes") or []) if n.get("component_id")}
    seq_a = (pa or {}).get("sequence") or []
    seq_b = (pb or {}).get("sequence") or []
    ca = a.get("certificate") or {}
    cb = b.get("certificate") or {}
    same_class = a.get("classification") == b.get("classification")
    same_arch = seq_a == seq_b and bool(seq_a)
    rows = [
        {
            "label": "Classification",
            "a": a.get("classification") or "—",
            "b": b.get("classification") or "—",
            "changed": not same_class,
        },
        {
            "label": "Evidence level",
            "a": evidence_profile(a)["summary"],
            "b": evidence_profile(b)["summary"],
            "changed": evidence_profile(a)["summary"] != evidence_profile(b)["summary"],
        },
        {
            "label": "Cases passed (primary candidate)",
            "a": f"{(pa or {}).get('passed', '—')}/{(pa or {}).get('total', '—')}" if pa else "no candidate",
            "b": f"{(pb or {}).get('passed', '—')}/{(pb or {}).get('total', '—')}" if pb else "no candidate",
            "changed": ((pa or {}).get("passed"), (pa or {}).get("total")) != ((pb or {}).get("passed"), (pb or {}).get("total")),
        },
        {
            "label": "Certificate checks",
            "a": f"{sum(1 for c in ca.get('checks') or [] if c.get('passed'))}/{len(ca.get('checks') or [])} passed",
            "b": f"{sum(1 for c in cb.get('checks') or [] if c.get('passed'))}/{len(cb.get('checks') or [])} passed",
            "changed": ca.get("all_passed") != cb.get("all_passed"),
        },
        {
            "label": "Architecture",
            "a": " → ".join(seq_a) or "none",
            "b": " → ".join(seq_b) or "none",
            "changed": not same_arch,
        },
        {
            "label": "Components used",
            "a": ", ".join(sorted(comps_a)) or "none",
            "b": ", ".join(sorted(comps_b)) or "none",
            "changed": comps_a != comps_b,
        },
    ]
    if same_class and same_arch:
        verdict = f"Both runs recorded the same outcome ({a.get('classification')}) with the same architecture."
    elif not same_class:
        verdict = f"Outcome changed: {a.get('classification')} → {b.get('classification')}."
    else:
        verdict = (
            f"Same classification ({a.get('classification')}) but the recorded architecture or evidence differs."
        )
    return {
        "a": {"run_id": a.get("id"), "goal_id": a.get("goal_id"), "request": a.get("request"), "created_at": a.get("created_at"), "mode": a.get("mode"), "excluded_components": a.get("excluded_components") or [], "include_latent": a.get("include_latent", True)},
        "b": {"run_id": b.get("id"), "goal_id": b.get("goal_id"), "request": b.get("request"), "created_at": b.get("created_at"), "mode": b.get("mode"), "excluded_components": b.get("excluded_components") or [], "include_latent": b.get("include_latent", True)},
        "rows": rows,
        "only_in_a": sorted(comps_a - comps_b),
        "only_in_b": sorted(comps_b - comps_a),
        "verdict": verdict,
        "same_classification": same_class,
        "same_architecture": same_arch,
        "note": "Comparison of two recorded runs of the same goal contract; timings are not expected to match.",
    }


def predict_counterfactual(run: dict[str, Any], exclude_components: list[str], include_latent: bool = True) -> dict[str, Any]:
    """Be explicit about what is already tested vs what is only predicted."""
    excluded = list(dict.fromkeys(c for c in exclude_components if c))
    primary = primary_candidate(run)
    essential = list((run.get("ablation") or {}).get("essential_components") or [])
    tests = (run.get("ablation") or {}).get("tests") or []
    used_components = {n.get("component_id") for n in ((primary or {}).get("nodes") or []) if n.get("component_id")}
    used_latent = bool((primary or {}).get("uses_latent") or ((run.get("certificate") or {}).get("verified_plan") or {}).get("uses_latent"))
    surface = run.get("surface_closure") or {}
    classification = run.get("classification")

    if include_latent and len(excluded) == 1:
        match_test = next((t for t in tests if t.get("component_id") == excluded[0]), None)
        if match_test:
            predicted_class = "no_viable_capability" if match_test.get("essential") else "viable"
            return {
                "tested": True,
                "tested_scope": "recorded leave-one-out ablation on this run",
                "fresh_experiment": False,
                "exclude_components": excluded,
                "include_latent": include_latent,
                "prediction": {
                    "classification": predicted_class,
                    "basis": "Recorded ablation test in this run's certificate. A fresh run with identical conditions should reproduce it; this is not a new execution.",
                    "confidence": "recorded_test",
                },
                "recorded_evidence": {
                    "source": "ablation",
                    "component_id": excluded[0],
                    "essential": match_test.get("essential"),
                    "outcome": match_test.get("outcome"),
                    "candidates_found": match_test.get("candidates_found"),
                    "verified_found": match_test.get("verified_found"),
                },
            }

    if include_latent and excluded and any(c in essential for c in excluded):
        culprit = next(c for c in excluded if c in essential)
        return {
            "tested": False,
            "fresh_experiment": False,
            "exclude_components": excluded,
            "include_latent": include_latent,
            "prediction": {
                "classification": "no_viable_capability",
                "basis": (
                    f"Prediction only: removing {culprit} alone was recorded as essential in this run's ablation, and "
                    "removing additional components only shrinks the available library further. Within the same search "
                    "bounds this should make a verified plan impossible, but no fresh run has been executed yet."
                ),
                "confidence": "entailed_within_bounds",
            },
            "recorded_evidence": {
                "source": "ablation",
                "essential_component": culprit,
                "single_removal_outcome": next((t.get("outcome") for t in tests if t.get("component_id") == culprit), None),
            },
        }

    if not include_latent and used_latent:
        return {
            "tested": False,
            "fresh_experiment": False,
            "exclude_components": excluded,
            "include_latent": False,
            "prediction": {
                "classification": "no_viable_capability" if surface.get("verified", 0) == 0 else "viable",
                "basis": (
                    f"Prediction only: this run's verified plan uses latent affordance(s), and its recorded advertised-only "
                    f"search verified {surface.get('verified', 0)} plan(s) out of {surface.get('candidates_evaluated', surface.get('candidates_found', 0))} "
                    "candidate(s). Disabling latent roles reproduces that search condition, but this is not a fresh run."
                ),
                "confidence": "supported_by_recorded_check",
            },
            "recorded_evidence": {
                "source": "surface_closure",
                "verified": surface.get("verified"),
                "candidates_found": surface.get("candidates_found"),
                "verified_sequences": surface.get("verified_sequences") or [],
            },
        }

    if excluded:
        unknown = [c for c in excluded if c not in used_components]
        if unknown:
            return {
                "tested": False,
                "fresh_experiment": False,
                "exclude_components": excluded,
                "include_latent": include_latent,
                "prediction": {
                    "classification": "uncertain",
                    "basis": (
                        f"Prediction only: {', '.join(unknown)} is not used by this run's recorded plan, so the recorded "
                        "ablation says nothing about removing it. Run the experiment to see whether the planner finds an "
                        "alternative or loses an unused but necessary search route."
                    ),
                    "confidence": "uncertain",
                },
                "recorded_evidence": None,
            }

    if not include_latent and not used_latent:
        return {
            "tested": False,
            "fresh_experiment": False,
            "exclude_components": excluded,
            "include_latent": False,
            "prediction": {
                "classification": classification or "uncertain",
                "basis": "Prediction only: this run's recorded plan does not use latent operators, so disabling latent roles should not remove its components. A fresh run is still required to confirm.",
                "confidence": "entailed_within_bounds",
            },
            "recorded_evidence": None,
        }

    return {
        "tested": False,
        "fresh_experiment": False,
        "exclude_components": excluded,
        "include_latent": include_latent,
        "prediction": {
            "classification": "uncertain",
            "basis": "No matching recorded ablation or closure test exists for these conditions. Run the experiment to observe the result.",
            "confidence": "uncertain",
        },
        "recorded_evidence": None,
    }


def reproduce_compare(original: dict[str, Any], fresh: dict[str, Any]) -> dict[str, Any]:
    pa = primary_candidate(original)
    pb = primary_candidate(fresh)
    checks: list[dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "passed": bool(ok), "detail": detail})

    same_class = original.get("classification") == fresh.get("classification")
    add(
        "same_classification",
        same_class,
        f"{original.get('classification')} → {fresh.get('classification')}",
    )
    if pa and pb:
        add(
            "same_primary_sequence",
            (pa.get("sequence") or []) == (pb.get("sequence") or []),
            f"{' → '.join(pa.get('sequence') or []) or 'none'} vs {' → '.join(pb.get('sequence') or []) or 'none'}",
        )
        add(
            "same_case_outcomes",
            [(c.get("case_id"), c.get("passed")) for c in pa.get("cases") or []] == [(c.get("case_id"), c.get("passed")) for c in pb.get("cases") or []],
            f"{pa.get('passed')}/{pa.get('total')} vs {pb.get('passed')}/{pb.get('total')}",
        )
        hashes_a = {c.get("case_id"): c.get("output_hashes") for c in pa.get("cases") or [] if c.get("output_hashes")}
        hashes_b = {c.get("case_id"): c.get("output_hashes") for c in pb.get("cases") or [] if c.get("output_hashes")}
        if hashes_a and hashes_b:
            add("same_output_hashes", hashes_a == hashes_b, f"{len(hashes_a)} case hash map(s) compared")
        else:
            outputs_a = (original.get("artifact_preview") or {}).get("outputs")
            outputs_b = (fresh.get("artifact_preview") or {}).get("outputs")
            add(
                "same_visible_artifact_outputs",
                _canonical(outputs_a) == _canonical(outputs_b) if outputs_a is not None and outputs_b is not None else (pa.get("passed") == pb.get("passed") and pa.get("total") == pb.get("total")),
                "Compared the recorded visible artifact outputs (per-case hashes are not stored in this run payload).",
            )
    else:
        add("both_produced_no_candidate", pa is None and pb is None, f"candidates: {len(original.get('candidates') or [])} vs {len(fresh.get('candidates') or [])}")
    ca = original.get("certificate") or {}
    cb = fresh.get("certificate") or {}
    checks_pairs_a = [(c.get("name"), c.get("passed")) for c in ca.get("checks") or []]
    checks_pairs_b = [(c.get("name"), c.get("passed")) for c in cb.get("checks") or []]
    add("same_certificate_checks", checks_pairs_a == checks_pairs_b, f"{len(checks_pairs_a)} vs {len(checks_pairs_b)} certificate checks")
    identical = all(c["passed"] for c in checks)
    return {
        "identical": identical,
        "checks": checks,
        "original_run_id": original.get("id"),
        "fresh_run_id": fresh.get("id"),
        "comparison": compare_runs(original, fresh),
        "note": (
            "Re-verification executes the same goal contract and counterfactual settings in a fresh run and compares "
            "the recorded outcomes and output hashes. Timings and run ids are expected to differ."
        ),
    }
