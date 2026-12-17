"""Discovery library features: Atlas, lineage, connections, failed archive, challenges."""

from __future__ import annotations

from typing import Any

from .goals import GOAL_ORDER, get_goal, goal_summary
from .studio_core import evidence_profile, primary_candidate


def _components(candidate: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not candidate:
        return []
    seen: dict[str, dict[str, Any]] = {}
    for n in candidate.get("nodes") or []:
        cid = n.get("component_id")
        if not cid:
            continue
        if cid not in seen:
            seen[cid] = {
                "component_id": cid,
                "name": n.get("title") or cid,
                "family": n.get("family"),
                "stage": n.get("stage"),
                "op_key": n.get("op_key"),
                "is_latent": bool(n.get("is_latent")),
            }
    return list(seen.values())


def _component_names(candidate: dict[str, Any] | None) -> list[str]:
    names: list[str] = []
    for n in (candidate or {}).get("nodes") or []:
        name = n.get("title") or n.get("component_id")
        if name and name not in names:
            names.append(name)
    return names


def evidence_level_text(run: dict[str, Any]) -> str:
    return evidence_profile(run)["summary"]


def discovery_name(run: dict[str, Any]) -> str:
    goal = run.get("goal_short_title") or run.get("goal_id") or "Discovery"
    cls = run.get("classification")
    if cls == "latent":
        suffix = "Emergent latent capability"
    elif cls == "composed":
        suffix = "Verified composition"
    elif cls == "no_viable_capability":
        suffix = "Counterfactual refutation" if run.get("mode") == "counterfactual" else "No viable capability"
    elif cls == "verified_uncertified":
        suffix = "Verified, uncertified"
    else:
        suffix = "Discovery run"
    if run.get("excluded_components"):
        suffix += f" without {', '.join(run['excluded_components'][:2])}" + ("…" if len(run["excluded_components"]) > 2 else "")
    if run.get("include_latent") is False:
        suffix += " · latent roles disabled"
    return f"{goal} — {suffix}"


def atlas_entries(runs: list[dict[str, Any]], notes: dict[str, dict[str, Any]]) -> dict[str, Any]:
    per_goal: dict[str, int] = {}
    entries: list[dict[str, Any]] = []
    runs_sorted = sorted(runs, key=lambda r: (r.get("created_at") or "", r.get("id") or ""))
    for idx, run in enumerate(runs_sorted):
        if run.get("status") not in (None, "complete"):
            continue
        goal_id = run.get("goal_id") or ""
        per_goal[goal_id] = per_goal.get(goal_id, 0) + 1
        primary = primary_candidate(run)
        cert = run.get("certificate") or {}
        profile = evidence_profile(run)
        ann = notes.get(run.get("id", ""), {})
        comps = _components(primary)
        seq = (primary or {}).get("sequence") or []
        limitations = [
            cert.get("scope_note") or "Claims are relative to the declared component library and goal contract.",
        ]
        if run.get("classification") == "latent":
            limitations.append("Emergent classification depends on declared latent roles and leave-one-out ablation within search bounds.")
        if run.get("classification") == "no_viable_capability":
            limitations.append("Rejection is reported for this search bound and candidate budget; absence of a plan outside the bound is not proven.")
        if run.get("include_latent") is False:
            limitations.append("Latent roles were disabled for this run (advertised-only search).")
        entries.append(
            {
                "id": run.get("id"),
                "name": discovery_name(run),
                "description": cert.get("claim") or cert.get("reason") or run.get("error") or "",
                "goal_id": goal_id,
                "goal_short_title": run.get("goal_short_title"),
                "family": run.get("family"),
                "accent": run.get("accent") or "lavender",
                "request": run.get("request"),
                "classification": run.get("classification"),
                "evidence_level": profile["summary"],
                "evidence_profile": profile,
                "verified": bool(primary and primary.get("verified")),
                "emergent": run.get("classification") == "latent" and bool(cert.get("all_passed")),
                "composed": run.get("classification") == "composed",
                "failed": run.get("classification") == "no_viable_capability",
                "mode": run.get("mode"),
                "excluded_components": run.get("excluded_components") or [],
                "include_latent": run.get("include_latent", True),
                "counterfactual_kind": run.get("counterfactual_kind"),
                "architecture": {
                    "sequence": seq,
                    "node_count": (primary or {}).get("node_count") or 0,
                    "components": comps,
                    "component_names": _component_names(primary),
                    "latent_ops": (primary or {}).get("latent_ops") or [],
                    "uses_latent": bool((primary or {}).get("uses_latent")),
                    "outputs": list(((primary or {}).get("plan") or {}).get("outputs", {}).keys()),
                },
                "evidence": {
                    "cases_passed": (primary or {}).get("passed"),
                    "cases_total": (primary or {}).get("total"),
                    "certificate_checks_passed": sum(1 for c in cert.get("checks") or [] if c.get("passed")),
                    "certificate_checks_total": len(cert.get("checks") or []),
                    "certificate_all_passed": bool(cert.get("all_passed")),
                    "reproducible": (run.get("reproducibility") or {}).get("reproducible"),
                    "essential_components": len((run.get("ablation") or {}).get("essential_components") or []),
                    "mutants_rejected": (run.get("validator_audit") or {}).get("mutants_rejected"),
                    "mutants_tested": (run.get("validator_audit") or {}).get("mutants_tested"),
                },
                "experiment_history": {
                    "runs_for_goal": per_goal[goal_id],
                    "sequence_index": per_goal[goal_id],
                    "total_ms": (run.get("timings") or {}).get("total_ms"),
                },
                "limitations": limitations,
                "created_at": run.get("created_at"),
                "completed_at": run.get("completed_at"),
                "dna_code": (run.get("dna") or {}).get("code"),
                "starred": bool(ann.get("starred")),
                "note": ann.get("note") or "",
                "tags": ann.get("tags") or [],
            }
        )
    entries.sort(key=lambda e: (e.get("created_at") or "", e.get("id") or ""), reverse=True)
    stats = {
        "total": len(entries),
        "verified": sum(1 for e in entries if e["verified"]),
        "emergent": sum(1 for e in entries if e["emergent"]),
        "composed": sum(1 for e in entries if e["composed"]),
        "failed": sum(1 for e in entries if e["failed"]),
        "starred": sum(1 for e in entries if e["starred"]),
        "goals": len({e["goal_id"] for e in entries}),
        "components_reused": len({c["component_id"] for e in entries for c in e["architecture"]["components"]}),
    }
    return {"entries": entries, "stats": stats, "total": len(entries)}


def lineage_for_run(run: dict[str, Any], runs: list[dict[str, Any]]) -> dict[str, Any]:
    primary = primary_candidate(run)
    seq = (primary or {}).get("sequence") or []
    seq_set = set(seq)
    comps = {n.get("component_id") for n in (primary or {}).get("nodes") or [] if n.get("component_id")}
    latent_ops = set((primary or {}).get("latent_ops") or [])
    created = run.get("created_at") or ""
    matches: list[dict[str, Any]] = []
    for other in runs:
        oid = other.get("id")
        if not oid or oid == run.get("id") or other.get("status") not in (None, "complete"):
            continue
        oprim = primary_candidate(other)
        oseq = (oprim or {}).get("sequence") or []
        oseq_set = set(oseq)
        ocomps = {n.get("component_id") for n in (oprim or {}).get("nodes") or [] if n.get("component_id")}
        shared_seq = sorted(seq_set & oseq_set)
        shared_comps = sorted(comps & ocomps)
        reasons: list[str] = []
        kinds: list[str] = []
        strength = 0.0

        same_arch = bool(seq) and seq == oseq
        if same_arch:
            kinds.append("same_architecture")
            reasons.append("Identical operator sequence (re-run or duplicate experiment)")
            strength = max(strength, 0.95)
        else:
            jacc = (len(seq_set & oseq_set) / max(1, len(seq_set | oseq_set))) if seq and oseq else 0.0
            if jacc >= 0.5:
                kinds.append("shared_architecture")
                reasons.append(f"Shares {len(shared_seq)}/{len(seq_set | oseq_set)} operators in the same sequence")
                strength = max(strength, 0.55 + 0.35 * jacc)
            elif shared_seq:
                kinds.append("shared_operators")
                reasons.append(f"Shares {len(shared_seq)} operator(s): {', '.join(shared_seq[:4])}")
                strength = max(strength, 0.25 + 0.2 * jacc)
        if run.get("excluded_components"):
            removed = set(run.get("excluded_components") or [])
            if ocomps & removed:
                kinds.append("counterfactual_of_related")
                reasons.append(f"Removed component(s) {', '.join(sorted(ocomps & removed))} that appear in this architecture")
                strength = max(strength, 0.8)
        if other.get("excluded_components"):
            removed_o = set(other.get("excluded_components") or [])
            if comps & removed_o:
                kinds.append("counterfactual_of_this")
                reasons.append(f"Tests removal of {', '.join(sorted(comps & removed_o))} from an architecture like this one")
                strength = max(strength, 0.8)
        if shared_comps and not same_arch:
            reasons.append(f"Shared components: {', '.join(shared_comps[:5])}" + ("…" if len(shared_comps) > 5 else ""))
        if other.get("goal_id") == run.get("goal_id"):
            kinds.append("same_goal")
            reasons.append(f"Same goal contract ({run.get('goal_id')})")
            strength = max(strength, 0.35)
        elif primary and oprim and (primary.get("uses_latent") and oprim.get("uses_latent")):
            shared_latent = latent_ops & set(oprim.get("latent_ops") or [])
            if shared_latent:
                kinds.append("shared_latent_affordance")
                reasons.append(f"Uses the same declared latent role(s): {', '.join(sorted(shared_latent))}")
                strength = max(strength, 0.5)
        if not kinds and not shared_comps:
            continue
        if not reasons:
            continue
        earlier = (other.get("created_at") or "") < created
        matches.append(
            {
                "run_id": oid,
                "name": discovery_name(other),
                "goal_id": other.get("goal_id"),
                "goal_short_title": other.get("goal_short_title"),
                "classification": other.get("classification"),
                "accent": other.get("accent") or "lavender",
                "created_at": other.get("created_at"),
                "relation": "earlier_record" if earlier else "later_record",
                "kinds": list(dict.fromkeys(kinds)),
                "reasons": reasons,
                "strength": round(min(1.0, strength), 3),
                "shared_components": shared_comps,
                "shared_operators": shared_seq,
                "shared_count": len(shared_comps),
            }
        )
    matches.sort(key=lambda m: (-m["strength"], m["created_at"] or "", m["run_id"]))
    return {
        "run_id": run.get("id"),
        "run_name": discovery_name(run),
        "matches": matches,
        "total": len(matches),
        "disclaimer": (
            "Structural relationships between recorded experiments in this local library: shared components, shared "
            "operators, same goal contracts and counterfactual conditions. These are not claims of scientific, "
            "intellectual or historical lineage."
        ),
        "legend": [
            {"kind": "same_architecture", "label": "Identical operator sequence"},
            {"kind": "shared_architecture", "label": "Mostly shared architecture"},
            {"kind": "shared_operators", "label": "Some shared operators"},
            {"kind": "shared_components", "label": "Shared components"},
            {"kind": "counterfactual_of_this", "label": "Counterfactual condition on this architecture"},
            {"kind": "counterfactual_of_related", "label": "Counterfactual with related components"},
            {"kind": "same_goal", "label": "Same goal contract"},
            {"kind": "shared_latent_affordance", "label": "Shared latent role"},
        ],
    }


def build_connections() -> dict[str, Any]:
    """Deterministic hypothesis generator over declared catalogue contracts (never verified)."""
    from .catalog import build_catalog

    catalog = build_catalog()
    comps = {c["id"]: c for c in catalog["components"]}
    edges = catalog["edges"]
    hypotheses: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def comp_ref(cid: str) -> dict[str, Any]:
        c = comps.get(cid, {})
        return {"id": cid, "name": c.get("name", cid), "family": c.get("family"), "stage": c.get("stage"), "summary": c.get("summary")}

    # 1) Declared latent affinities: an output from a hidden role matches another component's input.
    for e in edges:
        if e.get("kind") != "latent":
            continue
        src = comps.get(e["source"], {})
        dst = comps.get(e["target"], {})
        hid = f"hyp-latent-{e['source']}-{e['target']}"
        if hid in seen_ids:
            continue
        seen_ids.add(hid)
        role = None
        for r in src.get("latent_roles") or []:
            # Latent role ids on edges are the role id; match by id or permissions.
            if r.get("id") == e.get("from_role_id") or not e.get("from_role_id"):
                role = r
                break
        if role is None and src.get("latent_roles"):
            role = src["latent_roles"][0]
        role_name = role.get("name") if role else "latent role"
        conditions = list((role or {}).get("assumptions") or [])[:3] + list(dst.get("preconditions") or [])[:2]
        if not conditions:
            conditions = ["Both declared type contracts must hold; verify quality/edge semantics at composition time."]
        hypotheses.append(
            {
                "id": hid,
                "kind": "latent_affinity",
                "status": "hypothesis",
                "label": "HYPOTHESIS — not experimentally validated",
                "title": f"Hidden bridge: {src.get('name', e['source'])} → {dst.get('name', e['target'])}",
                "source": comp_ref(e["source"]),
                "target": comp_ref(e["target"]),
                "intermediate": {"kind": "latent_role", "name": role_name, "role_id": (role or {}).get("id"), "component": comp_ref(e["source"])},
                "why": (
                    f"“{src.get('name')}” is advertised as {src.get('family')}, yet it declares a latent role “{role_name}” whose "
                    f"output port “{e.get('from_port')}” unifies with the input port “{e.get('to_port')}” ({e.get('type')}) of "
                    f"“{dst.get('name')}” ({dst.get('family')}). Type matching and a declared hidden role make the pairing worth testing."
                ),
                "complementarity": f"{src.get('summary')}  →  {dst.get('summary')}",
                "intermediate_transformation": f"Re-bind {src.get('name')} to its latent role “{role_name}” and route “{e.get('from_port')}” to “{e.get('to_port')}”.",
                "conditions": conditions,
                "test_suggestion": (
                    f"Try to build a declarative plan containing {e['source']} → {e['target']} for a goal contract whose outputs "
                    "consume the target's contract. A valid test must run an independent oracle; until then this is only a hypothesis."
                ),
                "evidence": "Derived only from the declared catalogue (latent role + type unification). Not executed or validated.",
            }
        )

    # 2) Cross-family two-hop bridges: A → middle → B where A and B are from different families and no direct edge exists.
    incoming: dict[str, list[dict[str, Any]]] = {}
    outgoing: dict[str, list[dict[str, Any]]] = {}
    direct_pairs = {(e["source"], e["target"]) for e in edges}
    for e in edges:
        if e.get("kind") != "surface":
            continue
        incoming.setdefault(e["target"], []).append(e)
        outgoing.setdefault(e["source"], []).append(e)

    type_freq: dict[str, int] = {}
    for e in edges:
        type_freq[e.get("type")] = type_freq.get(e.get("type"), 0) + 1

    candidates: list[tuple[float, str, str, str, dict[str, Any], dict[str, Any], dict[str, Any]]] = []
    for mid_id, mid_in in incoming.items():
        mid_out = outgoing.get(mid_id, [])
        if not mid_in or not mid_out:
            continue
        for e1 in mid_in:
            a = comps.get(e1["source"], {})
            for e2 in mid_out:
                b_id = e2["target"]
                if e2["source"] != mid_id:
                    continue
                if b_id in (e1["source"], mid_id) or b_id == e1["source"]:
                    continue
                b = comps.get(b_id, {})
                if a.get("family") == b.get("family"):
                    continue
                if (e1["source"], b_id) in direct_pairs:
                    continue
                score = 0.0
                if e1.get("quality") == "satisfied":
                    score += 1.0
                if e2.get("quality") == "satisfied":
                    score += 1.0
                if e1.get("type") != e2.get("type"):
                    score += 1.5  # a genuine intermediate transformation is required
                score += 1.0 / max(1, type_freq.get(e1.get("type"), 1))
                score += 1.0 / max(1, type_freq.get(e2.get("type"), 1))
                if (e1.get("type") == e1.get("type")) and e1.get("from_lane") == "surface" and e2.get("to_lane") == "surface":
                    score += 0.2
                # Prefer stage progression ingest→report.
                stages = ["ingest", "shape", "infer", "verify", "report"]
                try:
                    if stages.index(a.get("stage")) <= stages.index(b.get("stage")):
                        score += 0.3
                except ValueError:
                    pass
                candidates.append((score, e1["source"], mid_id, b_id, e1, e2, comps.get(mid_id, {})))

    candidates.sort(key=lambda t: (-round(t[0], 4), t[1], t[2], t[3]))
    used_triples: set[tuple[str, str, str]] = set()
    used_pairs: set[tuple[str, str]] = set()
    bridges_added = 0
    for score, a_id, mid_id, b_id, e1, e2, mid in candidates:
        if bridges_added >= 8:
            break
        if (a_id, mid_id, b_id) in used_triples or (a_id, b_id) in used_pairs:
            continue
        used_triples.add((a_id, mid_id, b_id))
        used_pairs.add((a_id, b_id))
        bridges_added += 1
        a = comps.get(a_id, {})
        b = comps.get(b_id, {})
        hid = f"hyp-bridge-{a_id}-{mid_id}-{b_id}"
        if hid in seen_ids:
            continue
        seen_ids.add(hid)
        conditions = (
            [f"Port “{e1.get('to_port')}” requires {', '.join(e1.get('requires') or [])} but the source declares {', '.join(e1.get('provides') or []) or 'none'}."]
            if e1.get("quality") != "satisfied" and e1.get("requires")
            else []
        )
        conditions += (
            [f"Port “{e2.get('to_port')}” requires {', '.join(e2.get('requires') or [])} but the source declares {', '.join(e2.get('provides') or []) or 'none'}."]
            if e2.get("quality") != "satisfied" and e2.get("requires")
            else []
        )
        conditions += list(mid.get("preconditions") or [])[:2]
        conditions += [f"Middle component constraints: {c}" for c in (mid.get("constraints") or [])[:2]]
        if not conditions:
            conditions = ["All three declared type contracts must hold at execution time; numeric and semantic limits are not tested."]
        hypotheses.append(
            {
                "id": hid,
                "kind": "cross_family_bridge",
                "status": "hypothesis",
                "label": "HYPOTHESIS — not experimentally validated",
                "title": f"Cross-domain bridge: {a.get('name', a_id)} → {mid.get('name', mid_id)} → {b.get('name', b_id)}",
                "source": comp_ref(a_id),
                "target": comp_ref(b_id),
                "intermediate": {"kind": "component", "name": mid.get("name", mid_id), "component": comp_ref(mid_id), "role_id": None},
                "why": (
                    f"“{a.get('name')}” ({a.get('family')}) and “{b.get('name')}” ({b.get('family')}) come from different families and have no "
                    f"direct type-compatible edge, but “{mid.get('name')}” ({mid.get('family')}) has an input “{e1.get('to_port')}” "
                    f"({e1.get('type')}) that accepts the former's output and an output “{e2.get('from_port')}” ({e2.get('type')}) that "
                    f"feeds the latter's input “{e2.get('to_port')}”."
                ),
                "complementarity": f"{a.get('summary')}  →  {mid.get('summary')}  →  {b.get('summary')}",
                "intermediate_transformation": (
                    f"Route {a_id}.{e1.get('from_port')} → {mid_id}.{e1.get('to_port')}, transform via {mid.get('name')}, "
                    f"then route {mid_id}.{e2.get('from_port')} → {b_id}.{e2.get('to_port')}."
                ),
                "conditions": conditions,
                "test_suggestion": (
                    f"Compose {a_id} → {mid_id} → {b_id} in a declarative candidate and test it on a goal contract whose raw inputs "
                    "match the source and whose required outputs match the target. If no goal contract fits, try it in the "
                    "counterfactual lab against a related goal before trusting it."
                ),
                "evidence": "Derived only from catalogue type edges and declared ports. Not executed or validated.",
                "score_preview": round(score, 3),
            }
        )
    # Deterministic ordering: latent affinities first, then strongest bridges.
    hypotheses.sort(key=lambda h: (0 if h["kind"] == "latent_affinity" else 1, -float(h.get("score_preview") or 0), h["id"]))
    return {
        "hypotheses": hypotheses,
        "total": len(hypotheses),
        "method": (
            "Deterministic heuristic over the declared component catalogue: latent-role port unification and two-hop "
            "cross-family type bridges with no direct edge. Every item is an untested hypothesis."
        ),
        "disclaimer": (
            "Unexpected Connections are hypotheses derived from declared contracts only. None has been executed or "
            "verified. Do not present them as discoveries; run the proof lab to test one."
        ),
        "catalog_stats": catalog.get("stats"),
    }


def failed_archive(runs: list[dict[str, Any]]) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for run in runs:
        rid = run.get("id")
        created = run.get("created_at") or ""
        goal_short = run.get("goal_short_title") or run.get("goal_id")
        if run.get("classification") == "no_viable_capability":
            cf = run.get("counterfactual") or {}
            cert = run.get("certificate") or {}
            cands = cf.get("candidates") or run.get("candidates") or []
            first = cands[0] if cands else None
            failure = (first or {}).get("failures") or []
            first_fail = failure[0] if failure else ((first or {}).get("first_failure") or {})
            cex = (first_fail.get("counterexamples") or [None])[0]
            failed_checks = first_fail.get("failed_checks") or []
            excluded = run.get("excluded_components") or []
            next_steps = []
            if excluded:
                next_steps.append(f"Restore {', '.join(excluded)} and re-run the goal to confirm whether the capability returns.")
            if run.get("include_latent") is False:
                next_steps.append("Re-enable latent roles and compare against this advertised-only result.")
            next_steps.append("Read the rejected candidate's counterexamples and failed checks below; they name the exact violated constraint.")
            if run.get("goal_id") and run.get("mode") == "discovery":
                next_steps.append("Try another goal contract or reduce the candidate budget with the counterfactual lab.")
            entries.append(
                {
                    "id": f"fail:{rid}",
                    "run_id": rid,
                    "kind": "counterfactual_failure" if run.get("mode") == "counterfactual" else "discovery_failure",
                    "title": (
                        f"{goal_short}: removed {', '.join(excluded)}" if excluded else f"{goal_short}: advertised-only search" if run.get("include_latent") is False else f"{goal_short}: no viable capability"
                    ),
                    "goal_id": run.get("goal_id"),
                    "goal_short_title": goal_short,
                    "accent": run.get("accent") or "clay",
                    "request": run.get("request"),
                    "created_at": created,
                    "attempted": (
                        f"Re-ran the full discovery and proof pipeline for “{run.get('request')}” "
                        + (f"with {', '.join(excluded)} removed" if excluded else "with latent roles disabled" if run.get("include_latent") is False else "with the declared library")
                        + f"; {cf.get('candidates_found', len(cands))} candidate(s) proposed, {cf.get('verified', 0)} verified."
                    ),
                    "why_failed": cf.get("reason") or cert.get("reason") or "No candidate survived validation.",
                    "assumption_violated": (
                        "Assumed a viable route exists without the removed/hidden contract. "
                        + (f"Recorded assumptions on rejected candidate: {'; '.join(a.get('text', '') for a in (first or {}).get('assumptions', [])[:2])}" if first and first.get("assumptions") else "No candidate assumptions were recorded.")
                    ),
                    "constraint_violated": ", ".join(failed_checks) if failed_checks else ("No candidate was type-valid, so the binding constraint was the typed input/output contract." if not cands else "Validation failed on at least one hidden or adversarial case."),
                    "counterexample": cex,
                    "failed_checks": failed_checks,
                    "next_steps": next_steps,
                    "evidence": {
                        "candidates_found": cf.get("candidates_found", len(cands)),
                        "verified": cf.get("verified", 0),
                        "classification": run.get("classification"),
                        "candidate_pass": f"{(first or {}).get('passed', '—')}/{(first or {}).get('total', '—')}" if first else "no candidate",
                    },
                }
            )
        for cand in run.get("candidates") or []:
            if cand.get("verified"):
                continue
            failures = cand.get("failures") or []
            first = failures[0] if failures else (cand.get("first_failure") or {})
            cexs = first.get("counterexamples") or []
            failed_checks = first.get("failed_checks") or []
            assumptions = cand.get("assumptions") or []
            entries.append(
                {
                    "id": f"rej:{rid}:{cand.get('digest')}",
                    "run_id": rid,
                    "kind": "rejected_candidate",
                    "title": f"{goal_short}: rejected {cand.get('label')}",
                    "goal_id": run.get("goal_id"),
                    "goal_short_title": goal_short,
                    "accent": run.get("accent") or "clay",
                    "request": run.get("request"),
                    "created_at": created,
                    "attempted": f"Proposed {cand.get('node_count')}-node architecture: {' → '.join(cand.get('sequence') or [])}.",
                    "why_failed": cexs[0] if cexs else (f"Failed checks: {', '.join(failed_checks)}" if failed_checks else "Failed independent validation."),
                    "assumption_violated": "; ".join(a.get("text") for a in assumptions[:3]) if assumptions else "No assumptions were recorded for this candidate.",
                    "constraint_violated": ", ".join(failed_checks) if failed_checks else f"Validation case {first.get('case_id', 'unknown')} failed.",
                    "counterexample": cexs[0] if cexs else None,
                    "failed_checks": failed_checks,
                    "next_steps": [
                        "Compare the counterexample with the requirement it violates to see which component contract failed.",
                        f"Test whether a different architecture over the same library can satisfy “{goal_short}” by running discovery again.",
                    ],
                    "evidence": {
                        "passed": cand.get("passed"),
                        "total": cand.get("total"),
                        "suites": cand.get("suites"),
                        "uses_latent": cand.get("uses_latent"),
                        "classification": run.get("classification"),
                    },
                }
            )
        surface = run.get("surface_closure") or {}
        if surface.get("checked") and not surface.get("pass"):
            for item in surface.get("evaluated") or []:
                if item.get("verified"):
                    continue
                first = item.get("first_failure") or {}
                cexs = first.get("counterexamples") or []
                failed_checks = first.get("failed_checks") or []
                entries.append(
                    {
                        "id": f"surface:{rid}:{item.get('digest')}",
                        "run_id": rid,
                        "kind": "advertised_only_attempt",
                        "title": f"{goal_short}: rejected advertised-only {item.get('label')}",
                        "goal_id": run.get("goal_id"),
                        "goal_short_title": goal_short,
                        "accent": run.get("accent") or "clay",
                        "request": run.get("request"),
                        "created_at": created,
                        "attempted": f"Advertised-only planner proposed {' → '.join(item.get('sequence') or [])}.",
                        "why_failed": cexs[0] if cexs else (f"Failed checks: {', '.join(failed_checks)}" if failed_checks else "Failed independent validation."),
                        "assumption_violated": "Assumed advertised contracts alone could produce the required capability.",
                        "constraint_violated": ", ".join(failed_checks) if failed_checks else "Independent validation rejected the advertised-only plan.",
                        "counterexample": cexs[0] if cexs else None,
                        "failed_checks": failed_checks,
                        "next_steps": [
                            "Compare this advertised-only failure with the verified plan that uses a latent role to see what the latent affordance adds.",
                            "Re-run with latent roles enabled if this was a counterfactual experiment.",
                        ],
                        "evidence": {
                            "passed": item.get("passed"),
                            "total": item.get("total"),
                            "includes_latent": False,
                            "classification": run.get("classification"),
                        },
                    }
                )
    entries.sort(key=lambda e: (e.get("created_at") or "", e["id"]), reverse=True)
    by_kind: dict[str, int] = {}
    for e in entries:
        by_kind[e["kind"]] = by_kind.get(e["kind"], 0) + 1
    return {
        "entries": entries,
        "total": len(entries),
        "by_kind": by_kind,
        "note": (
            "Failure is preserved as research information. Every entry is derived from a recorded run, its rejected "
            "candidates or the planner's advertised-only closure check; nothing here is simulated."
        ),
    }


def build_challenges(runs: list[dict[str, Any]]) -> dict[str, Any]:
    completed_runs = [r for r in runs if r.get("status") in (None, "complete")]
    catalog_stats: dict[str, Any] = {}
    try:
        from .catalog import build_catalog

        catalog_stats = build_catalog().get("stats") or {}
    except Exception:  # noqa: BLE001
        pass

    def run_step(done: bool, label: str, hint: str, run_id: str | None = None) -> dict[str, Any]:
        return {"done": bool(done), "label": label, "hint": hint, "run_id": run_id if done else None}

    def best(run_ids: list[str]) -> dict[str, Any] | None:
        return next((r for r in completed_runs if r.get("id") in run_ids), None)

    # Challenge 1: sensors
    sens = [r for r in completed_runs if r.get("goal_id") == "sensors"]
    sens_ok = [r for r in sens if r.get("classification") == "composed" and (r.get("certificate") or {}).get("all_passed")]
    c1_best = sens_ok[0] if sens_ok else None
    c1_steps = [
        run_step(bool(sens), "Run the sensor coupling contract", "Ask MORI whether the two noisy channels are truly coupled; the full pipeline executes locally.", sens[0].get("id") if sens else None),
        run_step(bool(sens_ok), "Verify the diagnosis with a composed certificate", "A successful run issues a composed certificate with all checks passing.", c1_best.get("id") if c1_best else None),
        run_step(bool(c1_best and any(not c.get("verified") for c in (c1_best.get("candidates") or []))), "Inspect a rejected candidate", "A correct system is not the only proof: check the recorded counterexample on a rejected candidate.", c1_best.get("id") if c1_best else None),
    ]

    # Challenge 2: audit
    aud = [r for r in completed_runs if r.get("goal_id") == "audit"]
    aud_ok = [r for r in aud if r.get("classification") == "composed" and (r.get("certificate") or {}).get("all_passed")]
    c2_best = aud_ok[0] if aud_ok else None
    c2_steps = [
        run_step(bool(aud), "Run the duplicate-payment recovery contract", "Ask MORI to find duplicate vendor payments in the messy ledger.", aud[0].get("id") if aud else None),
        run_step(bool(aud_ok), "Obtain a verified composed capability", "A successful audit run passes visible, held-out and adversarial cases and issues a certificate.", c2_best.get("id") if c2_best else None),
        run_step(bool(c2_best and (c2_best.get("certificate") or {}).get("all_passed")), "Check that no single component solves it", "The certificate's singleton check and every-component-essential check must pass.", c2_best.get("id") if c2_best else None),
    ]

    # Challenge 3: energy latent + counterfactual
    ene = [r for r in completed_runs if r.get("goal_id") == "energy"]
    ene_lat = [r for r in ene if r.get("classification") == "latent" and (r.get("certificate") or {}).get("all_passed")]
    c3_best = ene_lat[0] if ene_lat else None
    ene_essential = set(((c3_best or {}).get("ablation") or {}).get("essential_components") or [])
    ene_cf = [
        r
        for r in ene
        if r.get("mode") == "counterfactual"
        and (r.get("excluded_components") or [])
        and r.get("classification") == "no_viable_capability"
        and (not ene_essential or set(r.get("excluded_components") or []) & ene_essential)
    ]
    c3_cf = ene_cf[0] if ene_cf else None
    c3_steps = [
        run_step(bool(ene_lat), "Discover an emergent latent capability", "Run the battery peak-shaving contract and obtain an emergent certificate (latent role necessary, all components essential).", c3_best.get("id") if c3_best else None),
        run_step(bool(c3_cf), "Remove an essential component and re-run for real", "Use the Counterfactual Lab to remove a component the verified plan depends on. The capability should disappear.", c3_cf.get("id") if c3_cf else None),
        run_step(bool(c3_cf and c3_cf.get("classification") == "no_viable_capability"), "Record the negative result in the Failed Archive", "The counterfactual run is stored with its concrete counterexamples in the Failed Archive.", c3_cf.get("id") if c3_cf else None),
    ]

    # Challenge 4: advertised-only features
    fea = [r for r in completed_runs if r.get("goal_id") == "features"]
    fea_lat = [r for r in fea if r.get("classification") == "latent" and (r.get("certificate") or {}).get("all_passed")]
    c4_base = fea_lat[0] if fea_lat else None
    fea_surface = [r for r in fea if r.get("include_latent") is False]
    fea_surface_fail = [r for r in fea_surface if r.get("classification") == "no_viable_capability"]
    c4_surface = fea_surface_fail[0] if fea_surface_fail else None
    c4_steps = [
        run_step(bool(fea_lat), "Discover the budgeted feature panel", "Run the feature-panel contract with latent roles enabled.", c4_base.get("id") if c4_base else None),
        run_step(bool(fea_surface), "Re-run with latent roles disabled (advertised-only)", "Use an advertised-only counterfactual from the run's studio. The planner can only see advertised contracts.", c4_surface.get("id") if c4_surface else (fea_surface[0].get("id") if fea_surface else None)),
        run_step(bool(c4_surface), "Confirm the advertised-only search fails validation", "A no-viable-capability outcome shows the hidden affordance is doing real work on this contract.", c4_surface.get("id") if c4_surface else None),
    ]

    def summarise(cid: str, title: str, difficulty: str, goal_id: str, question: str, prompt_idea: str, learn: str, constraints: list[str], steps: list[dict[str, Any]], hint: str, start: dict[str, Any], minutes: int) -> dict[str, Any]:
        done_count = sum(1 for s in steps if s["done"])
        return {
            "id": cid,
            "title": title,
            "difficulty": difficulty,
            "goal_id": goal_id,
            "goal_short_title": get_goal(goal_id).short_title,
            "question": question,
            "prompt": prompt_idea,
            "learn": learn,
            "constraints": constraints,
            "available_components": {
                "components": catalog_stats.get("components"),
                "operators": catalog_stats.get("operators"),
                "latent_roles": catalog_stats.get("latent_roles"),
                "note": "All challenges use the same declared library; no hidden components are unlocked.",
            },
            "steps": steps,
            "progress": {"done": done_count, "total": len(steps), "completed": done_count == len(steps) and len(steps) > 0},
            "best_run_id": next((s["run_id"] for s in steps if s["done"] and s.get("run_id")), None),
            "solution_hint": hint,
            "possible_solution": {
                "summary": (
                    "A valid solution is any plan that survives the independent oracle on all three suites and produces a "
                    "certificate that passes its checks. The winning architecture is not hardcoded by the challenge."
                ),
                "verification_steps": [s["label"] for s in steps],
            },
            "start": start,
            "estimated_minutes": minutes,
        }

    challenges = [
        summarise(
            "sensor-coupling",
            "Is this coupling real?",
            "Beginner",
            "sensors",
            get_goal("sensors").question,
            "Are these two noisy sensor channels truly coupled, and by how many samples are they shifted?",
            "How a verified composition cleans messy recordings, calibrates significance against a null, and reports lag only when the coupling is real.",
            ["Use the declared sensor goal contract", "Visible, held-out and adversarial cases must all pass", "Inspect a rejected candidate to see a concrete counterexample"],
            c1_steps,
            "Start the sensor contract from the button below. Once it completes, open the Experiments tab to see the case-by-case oracle checks and the rejected alternative.",
            {"goal_id": "sensors", "exclude_components": [], "include_latent": True},
            4,
        ),
        summarise(
            "ledger-recovery",
            "Recover the duplicate payments",
            "Beginner",
            "audit",
            get_goal("audit").question,
            "Find duplicate vendor payments in this messy ledger and total how much can be recovered.",
            "How normalisation, policy-qualified pair linking and union-find grouping combine into an exact audit report.",
            ["Use the declared audit goal contract", "Composed classification is verified, not emergent — that distinction matters", "Every component in the verified plan must be essential"],
            c2_steps,
            "Run the audit contract. The certificate's check list shows why no single component and no redundant link survives.",
            {"goal_id": "audit", "exclude_components": [], "include_latent": True},
            4,
        ),
        summarise(
            "hidden-affordance",
            "Find the hidden affordance — then prove it is necessary",
            "Advanced",
            "energy",
            get_goal("energy").question,
            "Keep a factory under its 46 kW grid cap and cut its power bill using a 40 kWh battery.",
            "What an emergent, latent capability certificate actually requires: a hidden role, no advertised-only solution, essential components and a real counterfactual disappearance.",
            ["Emergent claim requires all certificate checks to pass", "Counterfactual run must actually execute and be recorded as no_viable_capability", "Remove only a component the verified plan depends on"],
            c3_steps,
            "Run the energy contract first. Then open the run's Counterfactual Lab tab, pick an essential component, and launch a real experiment. The failed archive entry is written automatically.",
            {"goal_id": "energy", "exclude_components": [], "include_latent": True},
            7,
        ),
        summarise(
            "disable-latent",
            "Switch off the hidden capability",
            "Intermediate",
            "features",
            get_goal("features").question,
            "Spend a $60 data budget on the feature set with the highest possible information gain.",
            "Why advertised contracts alone fail on this goal and how an advertised-only counterfactual makes the latent contribution concrete.",
            ["First run the feature-panel contract normally", "Then run the same contract with latent roles disabled", "Compare both recordings in the studio or Atlas"],
            c4_steps,
            "Run the features contract, then use the Counterfactual Lab with “Disable latent roles (advertised-only search)” instead of removing a component.",
            {"goal_id": "features", "exclude_components": [], "include_latent": True},
            6,
        ),
    ]
    return {
        "challenges": challenges,
        "completed_count": sum(1 for c in challenges if c["progress"]["completed"]),
        "total": len(challenges),
        "note": (
            "Progress is computed from real runs stored in this MORI instance. Challenges never fabricate completion; "
            "no points, streaks or arbitrary gamification are attached to serious research."
        ),
    }
