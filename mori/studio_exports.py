"""Exportable evidence: proof certificate reports (JSON/Markdown/HTML) and reproducibility bundles."""

from __future__ import annotations

import hashlib
import html
import json
from typing import Any

from .goals import get_goal, goal_summary
from .studio_core import evidence_profile, primary_candidate, replay_events

DISCLAIMER = (
    "This report is generated automatically from a local deterministic MORI proof run. It is a machine-generated "
    "evidence record, not an independent scientific certification or third-party audit. Emergence and necessity "
    "claims are relative to the declared component library and goal contract."
)

GOAL_LIMITS = {
    "energy": [
        "Test scenarios are deterministic synthetic 24-hour profiles, tariffs and battery specs defined by the goal contract; they are not field measurements from a specific site.",
        "Optimality is checked against the contract's reference MILP within the policy tolerance; decomposition and solver details are contract fixtures.",
    ],
    "features": [
        "Feature values and costs are deterministic synthetic catalogues defined by the goal contract; results do not describe a real dataset.",
        "The contract checks exact budget optimality over enumerated/known feature panels, not statistical generalisation to new panels.",
    ],
    "sensors": [
        "Sensor channels are deterministic synthetic series with injected lag, drift, gaps and noise; they are not live machine data.",
        "Calibration is evaluated against the contract's fixed significance threshold and synthetic null scenarios.",
    ],
    "audit": [
        "Ledgers are deterministic synthetic accounts-payable tables; they contain no real vendor or personal data.",
        "Recovery totals are exact for the contract's duplicate policy and synthetic currency/name variations, not a general fraud detector.",
    ],
}


def _source_ref(run: dict[str, Any]) -> dict[str, Any]:
    goal = dict(run.get("goal") or {})
    if not goal.get("id"):
        try:
            goal = goal_summary(get_goal(run.get("goal_id") or "energy"))
        except Exception:  # noqa: BLE001
            goal = {}
    suite_counts: dict[str, int] = {}
    for case in (primary_candidate(run) or {}).get("cases") or []:
        s = case.get("suite") or "unknown"
        suite_counts[s] = suite_counts.get(s, 0) + 1
    return {
        "goal_id": run.get("goal_id"),
        "goal_title": run.get("goal_title") or goal.get("title"),
        "short_title": run.get("goal_short_title") or goal.get("short_title"),
        "family": run.get("family") or goal.get("family"),
        "request": run.get("request"),
        "formal_statement": goal.get("formal_statement"),
        "suite_counts": suite_counts,
    }


def certificate_report(run: dict[str, Any]) -> dict[str, Any]:
    primary = primary_candidate(run)
    cert = run.get("certificate") or {}
    profile = evidence_profile(run)
    source = _source_ref(run)
    goal_id = run.get("goal_id") or ""
    scope_note = cert.get("scope_note")
    nodes = (primary or {}).get("nodes") or []
    plan_outputs = (primary or {}).get("plan", {}).get("outputs") or {}

    cases = []
    failed_cases = []
    for case in (primary or {}).get("cases") or []:
        checks = case.get("checks") or []
        row = {
            "case_id": case.get("case_id"),
            "suite": case.get("suite"),
            "title": case.get("title"),
            "passed": bool(case.get("passed")),
            "checks_passed": sum(1 for c in checks if c.get("passed")),
            "checks_total": len(checks),
            "failed_checks": [c.get("name") for c in checks if not c.get("passed")],
            "execution_ms": case.get("execution_ms"),
            "counterexamples": case.get("counterexamples") or [],
            "metrics": case.get("metrics") or {},
        }
        cases.append(row)
        if not row["passed"]:
            failed_cases.append(row)

    rejected = []
    for cand in run.get("candidates") or []:
        if not cand.get("verified"):
            first = cand.get("first_failure") or ((cand.get("failures") or [None])[0] or {})
            rejected.append(
                {
                    "label": cand.get("label"),
                    "digest": cand.get("digest"),
                    "sequence": cand.get("sequence") or [],
                    "node_count": cand.get("node_count"),
                    "passed": cand.get("passed"),
                    "total": cand.get("total"),
                    "suites": cand.get("suites") or {},
                    "failed_checks": first.get("failed_checks") or [],
                    "counterexamples": first.get("counterexamples") or [],
                }
            )

    surface = run.get("surface_closure") or {}
    surface_rejected = []
    for item in surface.get("evaluated") or []:
        if not item.get("verified"):
            first = item.get("first_failure") or {}
            surface_rejected.append(
                {
                    "label": item.get("label"),
                    "sequence": item.get("sequence") or [],
                    "passed": item.get("passed"),
                    "total": item.get("total"),
                    "counterexamples": first.get("counterexamples") or [],
                    "failed_checks": first.get("failed_checks") or [],
                }
            )

    report = {
        "schema": "mori.proof-certificate.v1",
        "issuer": "MORI local proof pipeline",
        "disclaimer": DISCLAIMER,
        "identifier": {
            "run_id": run.get("id"),
            "goal_id": goal_id,
            "mode": run.get("mode"),
            "created_at": run.get("created_at"),
            "completed_at": run.get("completed_at"),
            "plan_digest": (cert.get("verified_plan") or {}).get("digest") or (primary or {}).get("digest"),
            "dna_code": (run.get("dna") or {}).get("code"),
            "exclude_components": run.get("excluded_components") or [],
            "include_latent": run.get("include_latent", True),
        },
        "goal": source,
        "verification_status": {
            "classification": run.get("classification"),
            "evidence_level": profile["summary"],
            "all_checks_passed": bool(cert.get("all_passed")),
            "claim": cert.get("claim"),
            "reason": cert.get("reason"),
            "checks": cert.get("checks") or [],
            "evidence_dimensions": profile["levels"],
        },
        "architecture": {
            "sequence": (primary or {}).get("sequence") or [],
            "node_count": (primary or {}).get("node_count"),
            "uses_latent": bool((primary or {}).get("uses_latent")),
            "latent_ops": (primary or {}).get("latent_ops") or [],
            "outputs": plan_outputs,
            "nodes": [
                {
                    "id": n.get("id"),
                    "component_id": n.get("component_id"),
                    "name": n.get("title"),
                    "op_key": n.get("op_key"),
                    "mode": n.get("mode"),
                    "is_latent": bool(n.get("is_latent")),
                    "family": n.get("family"),
                    "stage": n.get("stage"),
                    "inputs": n.get("inputs") or {},
                    "guarantee": n.get("guarantee"),
                    "rationale": n.get("rationale"),
                    "params": n.get("params") or {},
                }
                for n in nodes
            ],
            "assumptions": (primary or {}).get("assumptions") or [],
        },
        "methodology": {
            "goal_oracle": f"Independent deterministic validator defined by the “{source.get('short_title')}” goal contract in mori/goals/{goal_id}.py.",
            "search": run.get("environment", {}).get("planner") or "typed best-first search with additive relaxation and capability dominance",
            "execution": {
                "sandbox": run.get("sandbox") or {},
                "note": "Plans are declarative DAGs of registered operators; no unrestricted generated code is executed.",
            },
            "suites": {
                "visible": "Public scenarios whose raw inputs are echoed as examples; expected values are still validated independently.",
                "holdout": "Unseen scenarios; inputs and expected values are never exposed to the planner or shown in evidence.",
                "adversarial": "Trap scenarios designed to catch shortcut heuristics, naive thresholds or greedy choices.",
            },
            "adversarial_checks": {
                "singleton": run.get("singleton") and {
                    k: (run["singleton"].get(k) if k != "tested" else len(run["singleton"].get("tested") or []))
                    for k in ("checked", "candidates_found", "candidates_evaluated", "verified", "pass")
                },
                "advertised_only": run.get("surface_closure") and {
                    k: run["surface_closure"].get(k)
                    for k in ("checked", "candidates_found", "candidates_evaluated", "verified", "pass")
                },
                "ablation": run.get("ablation") and {
                    "components_tested": run["ablation"].get("components_tested"),
                    "essential_components": run["ablation"].get("essential_components"),
                    "redundant_components": run["ablation"].get("redundant_components"),
                    "all_essential": run["ablation"].get("all_essential"),
                    "tests": [
                        {
                            "component_id": t.get("component_id"),
                            "used_as": t.get("used_as"),
                            "essential": t.get("essential"),
                            "outcome": t.get("outcome"),
                            "candidates_found": t.get("candidates_found"),
                            "verified_found": t.get("verified_found"),
                        }
                        for t in run["ablation"].get("tests") or []
                    ],
                },
                "validator_audit": run.get("validator_audit") and {
                    k: run["validator_audit"].get(k)
                    for k in ("cases_tested", "mutants_tested", "mutants_rejected", "detection_rate", "clean_controls", "clean_controls_passed", "all_correct")
                },
            },
            "reproducibility_method": (
                "The verified plan is re-executed in a second fresh isolated worker and per-case canonical output hashes are compared; the /reproduce endpoint repeats the entire run."
                if run.get("reproducibility")
                else "Not applicable: no verified plan existed to replay."
            ),
        },
        "execution_results": {
            "primary_candidate": {
                "label": (primary or {}).get("label"),
                "verified": (primary or {}).get("verified"),
                "passed": (primary or {}).get("passed"),
                "total": (primary or {}).get("total"),
                "pass_rate": (primary or {}).get("pass_rate"),
                "suites": (primary or {}).get("suites") or {},
                "cases": cases,
            },
            "rejected_candidates": rejected,
            "advertised_only_attempts": surface_rejected,
            "artifact_preview": run.get("artifact_preview"),
            "counterfactual": run.get("counterfactual"),
        },
        "failed_tests": {
            "verified_plan_failures": failed_cases,
            "rejected_candidates": rejected,
            "advertised_only_rejections": surface_rejected,
            "summary": (
                "The verified plan has no failing cases across the recorded suites."
                if primary and primary.get("verified") and not failed_cases
                else (
                    f"No candidate survived validation; {len(rejected)} rejected candidate(s) carry counterexamples."
                    if not (primary and primary.get("verified"))
                    else f"{len(failed_cases)} failing case(s) recorded."
                )
            ),
        },
        "performance": {
            "timings_ms": run.get("timings") or {},
            "search": run.get("search") or {},
            "primary_candidate_wall_ms": (primary or {}).get("wall_ms"),
            "worker_peak_rss_bytes": (primary or {}).get("worker_peak_rss_bytes"),
            "planner_estimates": {
                "pre_score": (primary or {}).get("pre_score"),
                "cost_units": (primary or {}).get("cost_units"),
                "latency_estimate_ms": (primary or {}).get("latency_estimate_ms"),
            },
            "note": "Timings are real measured wall-clock values from this run and are not expected to be bit-identical on re-execution.",
        },
        "reproducibility": {
            "run_reproducibility": run.get("reproducibility"),
            "environment": run.get("environment") or {},
            "route": "Re-run with the /api/runs/{id}/reproduce endpoint or the command in the reproducibility bundle.",
        },
        "literature_and_scope": {
            "scope_note": scope_note,
            "limitations": list(GOAL_LIMITS.get(goal_id, []))
            + [
                scope_note or "Claims are relative to the declared component library, not world-first novelty.",
                "Latent roles are declared in the library manifest; the proof lab tests whether they are necessary and sound, not whether they were discovered from scratch.",
                "Search is bounded; a rejection is reported for this search bound and selected candidate budget, not as a proof that no plan exists anywhere.",
                "The AI/interpretation layer is deterministic and never certifies results; execution, validation and certification are separate deterministic stages.",
                DISCLAIMER,
            ],
        },
        "provenance": {
            "mori_version": (run.get("environment") or {}).get("mori_version"),
            "python": (run.get("environment") or {}).get("python"),
            "platform": (run.get("environment") or {}).get("platform"),
            "commands": {
                "cli": _cli_command(run),
                "api": f"POST /api/runs/{run.get('id')}/reproduce",
            },
        },
    }
    return report


def _cli_command(run: dict[str, Any]) -> str:
    parts = ["uv run mori discover", f"--goal {run.get('goal_id')}"]
    for c in run.get("excluded_components") or []:
        parts.append(f"--exclude {c}")
    if run.get("include_latent") is False:
        parts.append("--advertised-only")
    return " ".join(parts)


def certificate_markdown(report: dict[str, Any]) -> str:
    lines: list[str] = []
    ident = report["identifier"]
    status = report["verification_status"]
    arch = report["architecture"]
    lines.append("# MORI Proof Certificate")
    lines.append("")
    lines.append(f"> {report['disclaimer']}")
    lines.append("")
    lines.append(f"- **Run:** `{ident['run_id']}`")
    lines.append(f"- **Goal:** {report['goal'].get('goal_title')} (`{report['goal'].get('goal_id')}`)")
    lines.append(f"- **Request:** {report['goal'].get('request')}")
    lines.append(f"- **Evidence level:** **{status['evidence_level']}**")
    lines.append(f"- **Classification:** `{status['classification']}`")
    lines.append(f"- **Checks passed:** {'yes' if status['all_checks_passed'] else 'no'}")
    if ident.get("plan_digest"):
        lines.append(f"- **Plan digest:** `{ident['plan_digest']}`")
    if ident.get("exclude_components"):
        lines.append(f"- **Excluded components:** {', '.join(ident['exclude_components'])}")
    if ident.get("include_latent") is False:
        lines.append("- **Latent roles:** disabled (advertised-only search)")
    lines.append("")
    lines.append("## Claim")
    lines.append("")
    lines.append(status.get("claim") or status.get("reason") or "—")
    if status.get("reason") and status.get("claim"):
        lines.append("")
        lines.append(status["reason"])
    lines.append("")
    lines.append("## Certificate checks")
    lines.append("")
    for chk in status.get("checks") or []:
        lines.append(f"- [{'x' if chk.get('passed') else ' '}] **{chk.get('name')}** — {chk.get('detail')}")
    lines.append("")
    lines.append("## Architecture")
    lines.append("")
    lines.append(f"`{' → '.join(arch.get('sequence') or []) or 'none'}`")
    lines.append("")
    if arch.get("nodes"):
        lines.append("| Node | Component | Operator | Mode | Inputs |")
        lines.append("|---|---|---|---|---|")
        for n in arch["nodes"]:
            inputs = ", ".join(f"{k}←{v}" for k, v in (n.get("inputs") or {}).items())
            mode = "latent" if n.get("is_latent") else "advertised"
            lines.append(f"| {n.get('id')} | {n.get('name')} (`{n.get('component_id')}`) | `{n.get('op_key')}` | {mode} | {inputs} |")
        lines.append("")
    if arch.get("assumptions"):
        lines.append("### Assumptions")
        lines.append("")
        for a in arch["assumptions"][:20]:
            lines.append(f"- [{a.get('kind')}] {a.get('text')}")
        lines.append("")
    lines.append("## Test methodology")
    lines.append("")
    meth = report["methodology"]
    lines.append(f"- **Oracle:** {meth.get('goal_oracle')}")
    lines.append(f"- **Search:** {meth.get('search')}")
    lines.append(f"- **Reproducibility:** {meth.get('reproducibility_method')}")
    suites = meth.get("suites") or {}
    for k in ("visible", "holdout", "adversarial"):
        if k in suites:
            lines.append(f"- **{k.title()} suite:** {suites[k]}")
    for name, payload in (meth.get("adversarial_checks") or {}).items():
        if payload:
            lines.append(f"- **{name.replace('_', ' ').title()}:** `{json.dumps(payload, ensure_ascii=False)}`")
    lines.append("")
    lines.append("## Execution results")
    lines.append("")
    pc = report["execution_results"]["primary_candidate"]
    if pc.get("label"):
        lines.append(
            f"Primary candidate **{pc.get('label')}** — verified: **{pc.get('verified')}**, passed **{pc.get('passed')}/{pc.get('total')}** "
            f"({round(float(pc.get('pass_rate') or 0) * 100, 1)}%)."
        )
        lines.append("")
        if pc.get("suites"):
            lines.append("| Suite | Passed | Total | Pass rate |")
            lines.append("|---|---:|---:|---:|")
            for s, info in pc["suites"].items():
                lines.append(f"| {s} | {info.get('passed')} | {info.get('total')} | {info.get('pass_rate')} |")
            lines.append("")
        if pc.get("cases"):
            lines.append("| Case | Suite | Outcome | Checks | Detail |")
            lines.append("|---|---|---|---|---|")
            for c in pc["cases"]:
                outcome = "PASS" if c.get("passed") else "FAIL"
                detail = "; ".join(c.get("counterexamples") or []) or ("—" if c.get("passed") else ", ".join(c.get("failed_checks") or []))
                detail = detail.replace("|", "\\|").replace("\n", " ")
                lines.append(f"| {c.get('case_id')} | {c.get('suite')} | {outcome} | {c.get('checks_passed')}/{c.get('checks_total')} | {detail} |")
            lines.append("")
    else:
        lines.append("No candidate plan was produced for this run.")
        lines.append("")
    failed = report["failed_tests"]
    lines.append("## Failed tests and rejected candidates")
    lines.append("")
    lines.append(failed.get("summary") or "")
    lines.append("")
    if failed.get("verified_plan_failures"):
        for c in failed["verified_plan_failures"]:
            lines.append(f"- **{c.get('case_id')}** ({c.get('suite')}): {'; '.join(c.get('counterexamples') or []) or ', '.join(c.get('failed_checks') or [])}")
    if failed.get("rejected_candidates"):
        for r in failed["rejected_candidates"]:
            cex = "; ".join(r.get("counterexamples") or []) or ", ".join(r.get("failed_checks") or []) or "failed validation"
            lines.append(f"- Rejected **{r.get('label')}** ({r.get('passed')}/{r.get('total')} cases): {cex}")
    if failed.get("advertised_only_rejections"):
        for r in failed["advertised_only_rejections"]:
            cex = "; ".join(r.get("counterexamples") or []) or ", ".join(r.get("failed_checks") or []) or "failed validation"
            lines.append(f"- Advertised-only **{r.get('label')}** ({r.get('passed')}/{r.get('total')} cases): {cex}")
    if not (failed.get("verified_plan_failures") or failed.get("rejected_candidates") or failed.get("advertised_only_rejections")):
        lines.append("No failed tests or rejected candidates were recorded for this run.")
    lines.append("")
    if report["execution_results"].get("artifact_preview"):
        ap = report["execution_results"]["artifact_preview"]
        lines.append("### Visible artifact preview")
        lines.append("")
        lines.append(f"**{ap.get('title')}** (`{ap.get('case_id')}`)")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(ap.get("outputs"), indent=2, ensure_ascii=False)[:6000])
        lines.append("```")
        lines.append("")
    lines.append("## Performance measurements")
    lines.append("")
    perf = report["performance"]
    lines.append("| Stage | Duration |")
    lines.append("|---|---:|")
    for k, v in (perf.get("timings_ms") or {}).items():
        lines.append(f"| {k} | {v} ms |")
    lines.append("")
    lines.append(f"- Search states expanded: {((perf.get('search') or {}).get('states_expanded'))}")
    lines.append(f"- Search candidates found: {((perf.get('search') or {}).get('candidates_found'))}")
    lines.append(f"- Primary candidate execution wall time: {perf.get('primary_candidate_wall_ms')} ms")
    lines.append(f"- Worker peak RSS: {perf.get('worker_peak_rss_bytes')} bytes")
    lines.append(f"- {perf.get('note')}")
    lines.append("")
    lines.append("## Reproducibility")
    lines.append("")
    repro = report["reproducibility"].get("run_reproducibility")
    if repro:
        lines.append(f"- Reproducible in a fresh worker: **{repro.get('reproducible')}**")
        lines.append(f"- Worker pids: {repro.get('original_worker_pid')} → {repro.get('rerun_worker_pid')}")
        lines.append(f"- Cases compared: {repro.get('cases_compared')}; mismatches: {len(repro.get('mismatches') or [])}")
        lines.append(f"- Re-run passed: {repro.get('rerun_passed')}/{repro.get('rerun_total')}")
    else:
        lines.append("No fresh-worker reproducibility check was recorded (no verified plan).")
    env = report["reproducibility"].get("environment") or {}
    lines.append(f"- Environment: MORI {env.get('mori_version')}, Python {env.get('python')}, {env.get('platform')}")
    cli = _cli_command({"goal_id": report["goal"].get("goal_id"), "excluded_components": ident.get("exclude_components") or [], "include_latent": ident.get("include_latent", True)})
    lines.append(f"- CLI re-run: `{cli}`")
    lines.append(f"- API re-run: `POST /api/runs/{ident['run_id']}/reproduce`")
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    for lim in report["literature_and_scope"]["limitations"]:
        lines.append(f"- {lim}")
    lines.append("")
    lines.append("---")
    lines.append(f"Generated by MORI · {report['issuer']} · schema {report['schema']}")
    lines.append("")
    return "\n".join(lines)


def certificate_html(report: dict[str, Any]) -> str:
    e = html.escape
    ident = report["identifier"]
    status = report["verification_status"]
    arch = report["architecture"]
    pc = report["execution_results"]["primary_candidate"]
    perf = report["performance"]
    failed = report["failed_tests"]

    checks_html = "".join(
        f'<li class="{"ok" if c.get("passed") else "no"}"><span class="mark">{"✓" if c.get("passed") else "✗"}</span>'
        f'<strong>{e(str(c.get("name")))}</strong><span>{e(str(c.get("detail") or ""))}</span></li>'
        for c in status.get("checks") or []
    )
    nodes_html = "".join(
        f'<tr><td><code>{e(str(n.get("id")))}</code></td><td>{e(str(n.get("name")))}<br><code>{e(str(n.get("component_id")))}</code></td>'
        f'<td><code>{e(str(n.get("op_key")))}</code></td><td>{"latent" if n.get("is_latent") else "advertised"}</td>'
        f'<td>{e(", ".join(f"{k}←{v}" for k, v in (n.get("inputs") or {}).items()))}</td></tr>'
        for n in arch.get("nodes") or []
    )
    cases_html = "".join(
        f'<tr><td>{e(str(c.get("case_id")))}</td><td>{e(str(c.get("suite")))}</td>'
        f'<td>{"PASS" if c.get("passed") else "FAIL"}</td><td>{c.get("checks_passed")}/{c.get("checks_total")}</td>'
        f'<td>{e("; ".join(c.get("counterexamples") or []) or ("—" if c.get("passed") else ", ".join(c.get("failed_checks") or [])))}</td></tr>'
        for c in pc.get("cases") or []
    )
    rejected_html = "".join(
        f'<li><strong>{e(str(r.get("label")))}</strong> ({r.get("passed")}/{r.get("total")} cases): '
        f'{e("; ".join(r.get("counterexamples") or []) or ", ".join(r.get("failed_checks") or []) or "failed validation")}</li>'
        for r in failed.get("rejected_candidates") or []
    ) or "<li>None recorded.</li>"
    surface_html = "".join(
        f'<li><strong>{e(str(r.get("label")))}</strong> ({r.get("passed")}/{r.get("total")} cases): '
        f'{e("; ".join(r.get("counterexamples") or []) or ", ".join(r.get("failed_checks") or []) or "failed validation")}</li>'
        for r in failed.get("advertised_only_rejections") or []
    ) or "<li>None recorded.</li>"
    timings_html = "".join(f"<tr><td>{e(str(k))}</td><td>{e(str(v))} ms</td></tr>" for k, v in (perf.get("timings_ms") or {}).items())
    assumptions_html = "".join(
        f'<li><span class="tag">{e(str(a.get("kind")))}</span> {e(str(a.get("text")))}</li>' for a in arch.get("assumptions") or []
    ) or "<li>None recorded.</li>"
    limits_html = "".join(f"<li>{e(str(x))}</li>" for x in report["literature_and_scope"]["limitations"])
    suites = report["methodology"].get("suites") or {}
    suites_html = "".join(f"<li><strong>{e(k.title())}:</strong> {e(str(v))}</li>" for k, v in suites.items())
    repro = report["reproducibility"].get("run_reproducibility")
    repro_html = (
        f'<p><strong>Fresh-worker replay:</strong> {"reproduced" if repro.get("reproducible") else "did not reproduce"} · '
        f'pids {e(str(repro.get("original_worker_pid")))} → {e(str(repro.get("rerun_worker_pid")))} · '
        f'{e(str(repro.get("cases_compared")))} case(s) compared · {len(repro.get("mismatches") or [])} mismatch(es)</p>'
        if repro
        else "<p>No fresh-worker replay was recorded (no verified plan).</p>"
    )
    artifact = report["execution_results"].get("artifact_preview")
    artifact_html = (
        f'<h3>Visible artifact preview — {e(str(artifact.get("title")))}</h3><pre>{e(json.dumps(artifact.get("outputs"), indent=2, ensure_ascii=False)[:5000])}</pre>'
        if artifact
        else ""
    )
    cli = _cli_command({"goal_id": report["goal"].get("goal_id"), "excluded_components": ident.get("exclude_components") or [], "include_latent": ident.get("include_latent", True)})
    stamp = "certified" if status.get("all_checks_passed") else ("verified" if pc.get("verified") else "not certified")
    title = f"MORI Proof Certificate — {report['goal'].get('short_title') or report['goal'].get('goal_id')}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{e(title)}</title>
<style>
  :root {{ --ink:#22241f; --muted:#6e6b62; --line:#ded7c8; --paper:#faf7f0; --ivory:#f3efe5; --lav:#65537f; --sage:#4f694a; --clay:#985239; --gold:#8a6b25; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:var(--ivory); color:var(--ink); font-family: Georgia, 'Iowan Old Style', serif; line-height:1.55; }}
  .page {{ max-width: 940px; margin: 32px auto; background: var(--paper); border:1px solid var(--line); border-radius: 18px; padding: 48px 54px; box-shadow: 0 24px 60px -40px rgba(34,36,31,.45); }}
  header {{ border-bottom: 1px solid var(--line); padding-bottom: 22px; margin-bottom: 26px; display:flex; justify-content:space-between; gap:20px; align-items:flex-start; flex-wrap:wrap; }}
  .brand {{ font-family: ui-monospace, Menlo, monospace; letter-spacing:.18em; font-size:12px; color:var(--lav); font-weight:700; }}
  h1 {{ font-size: 34px; font-weight:500; line-height:1.1; margin:6px 0 8px; letter-spacing:-.02em; }}
  h2 {{ font-size: 13px; letter-spacing:.14em; text-transform:uppercase; color:var(--muted); margin: 30px 0 10px; font-family: ui-sans-serif, system-ui, sans-serif; }}
  h3 {{ font-size: 17px; margin: 18px 0 8px; font-weight: 500; }}
  .stamp {{ border:1px solid var(--line); border-radius:999px; padding:6px 14px; font-family: ui-sans-serif, system-ui, sans-serif; font-size:11px; letter-spacing:.1em; text-transform:uppercase; font-weight:700; color: var(--sage); background:#ecf2e8; }}
  .stamp.no {{ color: var(--clay); background:#f8ebe3; }}
  .disclaimer {{ background:#faf2df; border:1px solid #ead8ae; border-left:4px solid var(--gold); border-radius:8px; padding:12px 16px; font-family: ui-sans-serif, system-ui, sans-serif; font-size:12.5px; color:#4a3c1d; margin-bottom:22px; }}
  .meta {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); gap:10px 22px; font-family: ui-sans-serif, system-ui, sans-serif; font-size:12.5px; margin: 16px 0 8px; }}
  .meta div span {{ display:block; color:var(--muted); font-size:10.5px; text-transform:uppercase; letter-spacing:.1em; font-weight:700; }}
  .claim {{ font-size: 17px; line-height: 1.6; background:#f5f0e5; border:1px solid var(--line); border-radius:12px; padding:16px 20px; }}
  ul {{ padding-left: 0; list-style:none; }}
  li {{ margin: 7px 0; font-family: ui-sans-serif, system-ui, sans-serif; font-size: 13px; }}
  .checks li {{ display:flex; gap:10px; align-items:flex-start; padding:8px 10px; border:1px solid var(--line); border-radius:8px; background:#fffdf8; }}
  .checks .mark {{ width:18px; height:18px; border-radius:50%; display:inline-flex; align-items:center; justify-content:center; font-size:11px; flex:0 0 18px; font-weight:700; }}
  .checks .ok .mark {{ background:#ecf2e8; color:var(--sage); }}
  .checks .no .mark {{ background:#f8ebe3; color:var(--clay); }}
  .checks li span:last-child {{ color: var(--muted); }}
  code {{ font-family: ui-monospace, Menlo, monospace; font-size: 11.5px; background: #f0ebdf; padding: 1px 5px; border-radius: 4px; word-break: break-word; }}
  table {{ width:100%; border-collapse: collapse; font-family: ui-sans-serif, system-ui, sans-serif; font-size: 12px; margin: 10px 0 16px; }}
  th, td {{ text-align:left; padding: 7px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }}
  th {{ font-size: 10px; text-transform: uppercase; letter-spacing:.08em; color: var(--muted); }}
  pre {{ background:#22241f; color:#f3efe5; padding:14px 16px; border-radius:10px; font-size:11px; overflow:auto; white-space:pre-wrap; word-break:break-word; }}
  .tag {{ font-family: ui-monospace, Menlo, monospace; font-size:10px; background:#eee9f5; color:var(--lav); border-radius:4px; padding:1px 5px; margin-right:4px; }}
  .two {{ display:grid; grid-template-columns:1fr 1fr; gap: 18px; }}
  footer {{ margin-top: 34px; padding-top: 16px; border-top:1px solid var(--line); font-family: ui-monospace, Menlo, monospace; font-size: 10.5px; color: var(--muted); }}
  @media print {{ body {{ background:#fff; }} .page {{ box-shadow:none; border:none; margin:0; padding: 24px; max-width:none; }} }}
  @media (max-width: 700px) {{ .page {{ padding: 24px 20px; margin: 12px; }} .two {{ grid-template-columns:1fr; }} h1 {{ font-size: 27px; }} }}
</style>
</head>
<body>
<article class="page">
  <header>
    <div>
      <div class="brand">MORI · PROOF CERTIFICATE</div>
      <h1>{e(str(report['goal'].get('goal_title') or 'Capability discovery'))}</h1>
      <div style="font-family: ui-sans-serif, system-ui, sans-serif; font-size: 12.5px; color: var(--muted);">{e(str(report['goal'].get('request') or ''))}</div>
    </div>
    <div class="stamp {'no' if not status.get('all_checks_passed') else ''}">{e(status.get('evidence_level') or stamp)}</div>
  </header>
  <div class="disclaimer">{e(report['disclaimer'])}</div>
  <div class="meta">
    <div><span>Run identifier</span><code>{e(str(ident.get('run_id')))}</code></div>
    <div><span>Goal contract</span>{e(str(report['goal'].get('goal_title')))} (<code>{e(str(report['goal'].get('goal_id')))}</code>)</div>
    <div><span>Classification</span>{e(str(status.get('classification')))}</div>
    <div><span>Certificate checks</span>{e(str(sum(1 for c in status.get('checks') or [] if c.get('passed'))))}/{e(str(len(status.get('checks') or [])))} passed</div>
    <div><span>Plan digest</span><code>{e(str(ident.get('plan_digest') or '—'))}</code></div>
    <div><span>Recorded</span>{e(str(ident.get('completed_at') or ident.get('created_at') or '—'))}</div>
    <div><span>Counterfactual</span>{e(', '.join(ident.get('exclude_components') or []) or 'none')}{' · latent roles disabled' if ident.get('include_latent') is False else ''}</div>
  </div>

  <h2>Verification status</h2>
  <div class="claim">{e(str(status.get('claim') or status.get('reason') or ''))}</div>
  <ul class="checks">{checks_html or '<li>No certificate checks recorded.</li>'}</ul>

  <h2>Architecture</h2>
  <p><code>{e(' → '.join(arch.get('sequence') or []) or 'No verified architecture')}</code></p>
  <table>
    <thead><tr><th>Node</th><th>Component</th><th>Operator</th><th>Mode</th><th>Inputs</th></tr></thead>
    <tbody>{nodes_html or '<tr><td colspan="5">No plan nodes.</td></tr>'}</tbody>
  </table>
  <h3>Declared assumptions</h3>
  <ul>{assumptions_html}</ul>

  <h2>Test methodology</h2>
  <ul>
    <li><strong>Oracle:</strong> {e(str(report['methodology'].get('goal_oracle')))}</li>
    <li><strong>Search:</strong> {e(str(report['methodology'].get('search')))}</li>
    <li><strong>Execution:</strong> {e(str((report['methodology'].get('execution') or {}).get('note') or ''))}</li>
    <li><strong>Reproducibility:</strong> {e(str(report['methodology'].get('reproducibility_method')))}</li>
  </ul>
  <ul>{suites_html}</ul>

  <h2>Execution results</h2>
  {'<p><strong>Primary candidate ' + e(str(pc.get('label'))) + ':</strong> ' + ('verified' if pc.get('verified') else 'not verified') + ' · ' + e(str(pc.get('passed'))) + '/' + e(str(pc.get('total'))) + ' cases passed</p>' if pc.get('label') else '<p>No candidate plan was produced.</p>'}
  <table>
    <thead><tr><th>Case</th><th>Suite</th><th>Outcome</th><th>Checks</th><th>Detail</th></tr></thead>
    <tbody>{cases_html or '<tr><td colspan="5">No cases recorded.</td></tr>'}</tbody>
  </table>
  {artifact_html}

  <h2>Failed tests and rejected candidates</h2>
  <p style="font-family: ui-sans-serif, system-ui, sans-serif; font-size: 13px;">{e(str(failed.get('summary') or ''))}</p>
  <h3>Rejected candidates</h3>
  <ul>{rejected_html}</ul>
  <h3>Advertised-only attempts</h3>
  <ul>{surface_html}</ul>

  <h2>Performance measurements</h2>
  <table><thead><tr><th>Stage</th><th>Duration</th></tr></thead><tbody>{timings_html or '<tr><td colspan="2">No timings recorded.</td></tr>'}</tbody></table>
  <p style="font-family: ui-sans-serif, system-ui, sans-serif; font-size: 12.5px; color: var(--muted);">
    States expanded: {e(str((perf.get('search') or {}).get('states_expanded')))} · candidates found: {e(str((perf.get('search') or {}).get('candidates_found')))} · worker peak RSS: {e(str(perf.get('worker_peak_rss_bytes')))} bytes · {e(str(perf.get('note')))}
  </p>

  <h2>Reproducibility</h2>
  {repro_html}
  <p style="font-family: ui-sans-serif, system-ui, sans-serif; font-size: 12.5px;">CLI re-run: <code>{e(cli)}</code><br/>API re-run: <code>POST /api/runs/{e(str(ident.get('run_id')))}/reproduce</code></p>

  <h2>Limitations</h2>
  <ul>{limits_html}</ul>

  <footer>Generated by MORI · {e(report['issuer'])} · schema {e(report['schema'])} · run {e(str(ident.get('run_id')))}</footer>
</article>
</body>
</html>
"""


def repro_bundle(run: dict[str, Any]) -> dict[str, Any]:
    report = certificate_report(run)
    core = {
        "run_id": run.get("id"),
        "goal_id": run.get("goal_id"),
        "request": run.get("request"),
        "exclude_components": run.get("excluded_components") or [],
        "include_latent": run.get("include_latent", True),
    }
    cli = _cli_command(run)
    return {
        "schema": "mori.reproducibility-bundle.v1",
        "generated_from": core,
        "disclaimer": DISCLAIMER,
        "commands": {
            "cli": cli,
            "api_reproduce": f"POST /api/runs/{run.get('id')}/reproduce",
            "api_discover_sync": "POST /api/discover",
            "api_discover_stream": f"/api/discover/stream?goal_id={run.get('goal_id')}"
            + "".join(f"&exclude={c}" for c in run.get("excluded_components") or [])
            + ("" if run.get("include_latent", True) else "&include_latent=false"),
        },
        "request_payload": {
            "goal_id": run.get("goal_id"),
            "prompt": run.get("request"),
            "exclude_components": run.get("excluded_components") or [],
            "include_latent": run.get("include_latent", True),
        },
        "environment": run.get("environment") or {},
        "reproducibility": run.get("reproducibility"),
        "certificate": report,
        "dna": run.get("dna"),
        "replay": replay_events(run),
        "artifact_preview": run.get("artifact_preview"),
        "limitations": report["literature_and_scope"]["limitations"],
        "integrity": {
            "run_payload_sha256": hashlib.sha256(json.dumps(run, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")).hexdigest(),
            "certificate_sha256": hashlib.sha256(json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode("utf-8")).hexdigest(),
        },
    }
