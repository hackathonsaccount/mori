"""Proof lab: adversarial validation, counterfactuals and necessity certificates.

Everything here runs *outside* the discovery engine. The planner proposes
declarative plans; this module executes them in the isolated worker, checks
them with independent validators/oracles, audits the validators themselves
with deliberately corrupted outputs, tests re-runs in a fresh worker, and
performs the counterfactual experiments behind a necessity certificate:

* singleton check — can any single operator bind the raw inputs to the goal?
* surface closure — does an advertised-only composition survive validation?
* leave-one-out ablation — if each component used by the verified plan is
  removed from the library, does any verified plan remain?
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from .executor import run_jobs
from .goals.base import (
    CaseCheck,
    Goal,
    TestCase,
    aggregate_checks,
    check,
    ordered_suite_names,
    is_context_suite,
    suite_rank,
)
from .planner import PlannedCandidate, Plan, SearchResult, discover

REPRO_TIMEOUT_S = 90.0


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def plan_digest(plan: dict[str, Any]) -> str:
    return hashlib.sha256(canonical_json(plan).encode("utf-8")).hexdigest()


def plan_sequence(plan: dict[str, Any]) -> list[str]:
    return [str(n.get("op_key", "")) for n in plan.get("nodes") or [] if isinstance(n, dict)]


def plan_latent_ops(plan: dict[str, Any]) -> list[str]:
    return [str(n.get("op_key")) for n in plan.get("nodes") or [] if isinstance(n, dict) and str(n.get("op_key", "")).find("#") >= 0]


def plan_node_count(plan: dict[str, Any]) -> int:
    return len(plan.get("nodes") or [])


@dataclass
class PlanEvaluation:
    digest: str
    label: str
    plan: dict[str, Any]
    sequence: list[str]
    node_count: int
    latent_ops: list[str]
    case_results: list[dict[str, Any]]
    checks: list[CaseCheck]
    agg: dict[str, Any]
    worker_meta: dict[str, Any]
    wall_ms: float
    verified: bool
    first_failure: dict[str, Any] | None
    source: str = "planner"
    fingerprint: str = ""

    def to_summary(self, *, include_checks: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "digest": self.digest,
            "label": self.label,
            "sequence": self.sequence,
            "node_count": self.node_count,
            "latent_ops": self.latent_ops,
            "uses_latent": bool(self.latent_ops),
            "verified": self.verified,
            "passed": self.agg.get("passed_count", 0),
            "total": self.agg.get("total", 0),
            "pass_rate": self.agg.get("pass_rate", 0.0),
            "suites": self.agg.get("suites", {}),
            "failures_count": len(self.agg.get("failures", [])),
            "first_failure": self.first_failure,
            "wall_ms": round(self.wall_ms, 3),
            "worker_peak_rss_bytes": self.worker_meta.get("peak_rss_bytes"),
            "source": self.source,
        }
        if include_checks:
            out["checks"] = [self._check_to_dict(c) for c in self.checks]
        return out

    def _check_to_dict(self, c: CaseCheck) -> dict[str, Any]:
        return c.to_dict()


class ProofLab:
    """Evaluation cache and counterfactual experiments for one goal contract."""

    def __init__(self, goal: Goal, registry: Any, label_prefix: str = "candidate") -> None:
        self.goal = goal
        self.registry = registry
        self.cases: list[TestCase] = goal.cases()
        self.cases_by_id: dict[str, TestCase] = {c.id: c for c in self.cases}
        self.cache: dict[str, PlanEvaluation] = {}
        self.label_prefix = label_prefix
        self._label_counter = 0
        self.batch_walls_ms: list[float] = []
        self.plans_evaluated = 0

    # ------------------------------------------------------------------
    # Evaluation
    # ------------------------------------------------------------------

    def _next_label(self) -> str:
        self._label_counter += 1
        return f"{self.label_prefix}-{self._label_counter}"

    def _normalise_entry(self, item: Any) -> tuple[str, str, dict[str, Any], str, dict[str, Any]]:
        source = "planner"
        meta: dict[str, Any] = {}
        if isinstance(item, PlannedCandidate):
            plan = item.plan.to_dict()
            digest = plan_digest(plan)
            label = self._next_label()
            meta = {
                "pre_score": item.pre_score,
                "cost_units": item.cost_units,
                "latency_estimate_ms": item.latency_estimate_ms,
            }
        elif isinstance(item, tuple) and len(item) == 2 and isinstance(item[1], dict):
            label, plan = str(item[0]), item[1]
            digest = plan_digest(plan)
        elif isinstance(item, dict) and "nodes" in item:
            plan = item
            digest = plan_digest(plan)
            label = self._next_label()
        else:
            raise TypeError(f"Unsupported plan entry: {type(item).__name__}")
        return digest, label, copy.deepcopy(plan), source, meta

    def _failed_case_result(self, case: TestCase, error_type: str, error: str) -> dict[str, Any]:
        return {
            "case_id": case.id,
            "ok": False,
            "error_type": error_type,
            "error": error,
            "outputs": None,
            "output_hashes": None,
            "nodes_executed": [],
        }

    def _validate_one(self, case: TestCase, raw: dict[str, Any]) -> CaseCheck:
        if raw.get("ok"):
            try:
                return self.goal.validate_case(case, raw.get("outputs"))
            except Exception as exc:  # noqa: BLE001 - a validator crash is a failed test, not a server crash
                return CaseCheck(
                    case_id=case.id,
                    suite=case.suite,
                    passed=False,
                    checks=[check("validator_completed", False, f"validator raised {type(exc).__name__}: {exc}")],
                    metrics={},
                    counterexamples=[f"Independent validator could not process the output: {type(exc).__name__}: {exc}"],
                )
        error_type = raw.get("error_type") or "ExecutionError"
        error = raw.get("error") or "plan execution failed"
        return CaseCheck(
            case_id=case.id,
            suite=case.suite,
            passed=False,
            checks=[check("execution_ok", False, f"{error_type}: {error}")],
            metrics={},
            counterexamples=[f"Sandbox execution failed ({error_type}): {error}"],
        )

    def evaluate_many(self, items: Sequence[Any], *, force: bool = False) -> list[PlanEvaluation]:
        """Execute and validate plans across every visible, holdout and adversarial case.

        Plans not already in the cache are executed together in a single fresh
        worker subprocess (one job per plan, all cases per job).
        """
        resolved: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = []
        missing: dict[str, dict[str, Any]] = {}
        for item in items:
            digest, label, plan, _, meta = self._normalise_entry(item)
            resolved.append((digest, label, plan, meta))
            if digest not in self.cache and (digest not in missing or force):
                missing[digest] = {"label": label, "plan": plan, "meta": meta}

        if missing:
            jobs = []
            for digest, entry in missing.items():
                jobs.append(
                    {
                        "job_id": digest,
                        "plan": entry["plan"],
                        "cases": [{"case_id": c.id, "inputs": c.inputs} for c in self.cases],
                    }
                )
            timeout_s = max(60.0, 12.0 + 6.0 * len(jobs))
            cpu_seconds = max(20, min(100, 5 + 4 * len(jobs)))
            started = time.perf_counter()
            run = run_jobs(jobs, timeout_s=timeout_s, cpu_seconds=cpu_seconds)
            batch_wall = round((time.perf_counter() - started) * 1000.0, 3)
            self.batch_walls_ms.append(batch_wall)
            by_job: dict[str, list[dict[str, Any]]] = {}
            for job_res in run.results:
                jid = job_res.get("job_id")
                if jid is not None:
                    by_job[jid] = list(job_res.get("cases") or [])
            worker_meta = dict(run.worker or {})
            worker_meta["sandbox_ok"] = bool(run.ok)
            worker_meta["wall_ms"] = run.wall_ms
            if run.error:
                worker_meta["error"] = run.error

            for digest, entry in missing.items():
                plan = entry["plan"]
                raw_cases = by_job.get(digest)
                if raw_cases is None or len(raw_cases) != len(self.cases):
                    reasons = {
                        "sandbox_timeout": "worker exceeded the wall-clock limit",
                        "sandbox_crash": f"worker crashed: {run.stderr_tail[-200:] if run.stderr_tail else 'unknown'}",
                        "sandbox_bad_output": "worker returned malformed output",
                        "sandbox_output_too_large": "worker output exceeded the size limit",
                        "sandbox_spawn_failed": "worker could not be started",
                    }
                    reason = reasons.get(run.error or "", run.error or "worker produced no results")
                    by_id = {r.get("case_id"): r for r in (raw_cases or []) if isinstance(r, dict)}
                    raw_cases = [
                        by_id.get(c.id) or self._failed_case_result(c, "SandboxError", reason) for c in self.cases
                    ]
                checks = [self._validate_one(c, raw) for c, raw in zip(self.cases, raw_cases)]
                agg = aggregate_checks(checks)
                execution_ok = all(bool(raw.get("ok")) for raw in raw_cases)
                verified = bool(agg["passed"]) and execution_ok and len(checks) == len(self.cases)
                first_failure = self._first_failure(raw_cases, checks)
                ev = PlanEvaluation(
                    digest=digest,
                    label=entry["label"],
                    plan=copy.deepcopy(plan),
                    sequence=plan_sequence(plan),
                    node_count=plan_node_count(plan),
                    latent_ops=plan_latent_ops(plan),
                    case_results=raw_cases,
                    checks=checks,
                    agg=agg,
                    worker_meta=copy.deepcopy(worker_meta),
                    wall_ms=batch_wall,
                    verified=verified,
                    first_failure=first_failure,
                    source="planner",
                    fingerprint=canonical_json(plan),
                )
                self.cache[digest] = ev
                self.plans_evaluated += 1

        out: list[PlanEvaluation] = []
        for digest, label, plan, meta in resolved:
            ev = self.cache[digest]
            # Keep the caller-friendly label for display when an explicit label was given.
            if label and not label.startswith(self.label_prefix + "-") and ev.source == "planner":
                # Do not mutate cached label permanently in a way that breaks caching; wrap a shallow copy view.
                view = copy.copy(ev)
                view.label = label
                out.append(view)
            else:
                out.append(ev)
        return out

    def evaluate(self, item: Any) -> PlanEvaluation:
        return self.evaluate_many([item])[0]

    @staticmethod
    def _first_failure(raw_cases: list[dict[str, Any]], checks: list[CaseCheck]) -> dict[str, Any] | None:
        # Prefer a context-suite failure for reporting, otherwise the first failure in canonical suite order.
        failed = [
            (c, raw)
            for c, raw in zip(checks, raw_cases)
            if not c.passed
        ]
        if not failed:
            return None
        failed.sort(key=lambda pair: (suite_rank(pair[0].suite), pair[0].case_id))
        c, raw = failed[0]
        return {
            "case_id": c.case_id,
            "suite": c.suite,
            "execution_ok": bool(raw.get("ok")),
            "failed_checks": [ck["name"] for ck in c.checks if not ck["passed"]],
            "counterexamples": c.counterexamples[:3],
            "metrics": c.metrics,
        }

    # ------------------------------------------------------------------
    # Case detail / public evidence
    # ------------------------------------------------------------------

    def case_detail(self, ev: PlanEvaluation, case: TestCase) -> dict[str, Any]:
        idx = next(i for i, c in enumerate(self.cases) if c.id == case.id)
        raw = ev.case_results[idx]
        chk = ev.checks[idx]
        detail: dict[str, Any] = {
            "case_id": case.id,
            "suite": case.suite,
            "title": case.title,
            "passed": chk.passed,
            "execution_ok": bool(raw.get("ok")),
            "checks": chk.checks,
            "metrics": chk.metrics,
            "counterexamples": chk.counterexamples,
            "execution_ms": raw.get("wall_ms"),
            "output_hashes": raw.get("output_hashes"),
        }
        if is_context_suite(case.suite):
            detail["context"] = self.goal.public_context(case)
        else:
            detail["context"] = None
            detail["note"] = "Held-out scenario: inputs and expected values are not exposed."
        return detail

    def proof_payload(self, ev: PlanEvaluation, *, visible_only_context: bool = True) -> dict[str, Any]:
        cases = []
        for case in self.cases:
            d = self.case_detail(ev, case)
            if not visible_only_context:
                d.pop("context", None)
            cases.append(d)
        return {
            "digest": ev.digest,
            "label": ev.label,
            "verified": ev.verified,
            "summary": ev.agg,
            "cases": cases,
            "node_count": ev.node_count,
            "latent_ops": ev.latent_ops,
            "wall_ms": round(ev.wall_ms, 3),
        }

    # ------------------------------------------------------------------
    # Validator audit via deliberately corrupted outputs
    # ------------------------------------------------------------------

    def validator_audit(self, ev: PlanEvaluation, max_cases_per_suite: int = 1) -> dict[str, Any]:
        """Run the goal's mutants through the validator and check it catches every one."""
        chosen: list[TestCase] = []
        for suite in ordered_suite_names(self.cases):
            suite_cases = [c for c in self.cases if c.suite == suite]
            chosen.extend(suite_cases[:max_cases_per_suite])
        records: list[dict[str, Any]] = []
        total_mutants = 0
        total_expected_reject = 0
        total_rejected = 0
        clean_controls = 0
        clean_controls_passed = 0
        disagreements: list[dict[str, Any]] = []
        for case in chosen:
            idx = next(i for i, c in enumerate(self.cases) if c.id == case.id)
            raw = ev.case_results[idx]
            entry: dict[str, Any] = {"case_id": case.id, "suite": case.suite, "mutants": []}
            if not raw.get("ok"):
                entry["error"] = "primary plan did not produce outputs for this case"
                records.append(entry)
                disagreements.append({"case_id": case.id, "mutant": "(no outputs)", "reason": "execution failed"})
                continue
            valid_outputs = raw.get("outputs")
            try:
                mutants = self.goal.mutants(case, valid_outputs)
            except Exception as exc:  # noqa: BLE001
                entry["error"] = f"mutant generation failed: {type(exc).__name__}: {exc}"
                records.append(entry)
                disagreements.append({"case_id": case.id, "mutant": "(generator)", "reason": str(exc)})
                continue
            for m in mutants:
                name = str(m.get("name", "unnamed"))
                expected_pass = bool(m.get("expected_pass"))
                try:
                    actual = self.goal.validate_case(case, m.get("outputs"))
                    actual_pass = bool(actual.passed)
                    failed_checks = [ck["name"] for ck in actual.checks if not ck["passed"]]
                    first_cex = actual.counterexamples[0] if actual.counterexamples else None
                except Exception as exc:  # noqa: BLE001
                    actual_pass = False
                    failed_checks = ["validator_exception"]
                    first_cex = f"{type(exc).__name__}: {exc}"
                agreement = actual_pass == expected_pass
                if expected_pass:
                    clean_controls += 1
                    clean_controls_passed += int(actual_pass)
                else:
                    total_mutants += 1
                    total_expected_reject += 1
                    total_rejected += int(not actual_pass)
                if not agreement:
                    disagreements.append(
                        {
                            "case_id": case.id,
                            "mutant": name,
                            "expected_pass": expected_pass,
                            "actual_pass": actual_pass,
                        }
                    )
                entry["mutants"].append(
                    {
                        "name": name,
                        "expected_pass": expected_pass,
                        "actual_pass": actual_pass,
                        "agreement": agreement,
                        "failed_checks": failed_checks,
                        "first_counterexample": first_cex,
                    }
                )
            records.append(entry)
        detection_rate = round(total_rejected / total_expected_reject, 4) if total_expected_reject else 0.0
        all_correct = len(disagreements) == 0 and total_expected_reject > 0 and clean_controls == clean_controls_passed
        return {
            "cases_tested": len(chosen),
            "mutants_tested": total_mutants,
            "mutants_rejected": total_rejected,
            "detection_rate": detection_rate,
            "clean_controls": clean_controls,
            "clean_controls_passed": clean_controls_passed,
            "all_correct": bool(all_correct),
            "disagreements": disagreements,
            "records": records,
        }

    # ------------------------------------------------------------------
    # Fresh-worker reproducibility
    # ------------------------------------------------------------------

    def reproducibility_check(self, ev: PlanEvaluation) -> dict[str, Any]:
        job = {
            "job_id": "repro-" + ev.digest[:16],
            "plan": ev.plan,
            "cases": [{"case_id": c.id, "inputs": c.inputs} for c in self.cases],
        }
        run = run_jobs([job], timeout_s=REPRO_TIMEOUT_S, cpu_seconds=25)
        raw_cases: list[dict[str, Any]] = []
        if run.results and run.results[0].get("cases") is not None:
            by_id = {r.get("case_id"): r for r in run.results[0]["cases"] if isinstance(r, dict)}
            raw_cases = [by_id.get(c.id) or self._failed_case_result(c, "SandboxError", run.error or "missing result") for c in self.cases]
        else:
            raw_cases = [self._failed_case_result(c, "SandboxError", run.error or "worker produced no results") for c in self.cases]

        mismatches: list[dict[str, Any]] = []
        case_hashes: list[dict[str, Any]] = []
        for case, first, second in zip(self.cases, ev.case_results, raw_cases):
            h1 = first.get("output_hashes") if first.get("ok") else None
            h2 = second.get("output_hashes") if second.get("ok") else None
            same = bool(first.get("ok")) and bool(second.get("ok")) and h1 is not None and h1 == h2
            if not same:
                mismatches.append(
                    {
                        "case_id": case.id,
                        "suite": case.suite,
                        "first_ok": bool(first.get("ok")),
                        "rerun_ok": bool(second.get("ok")),
                        "first_hashes": h1,
                        "rerun_hashes": h2,
                    }
                )
            case_hashes.append(
                {
                    "case_id": case.id,
                    "suite": case.suite,
                    "first": h1,
                    "rerun": h2,
                    "identical": same,
                }
            )
        checks = [self._validate_one(c, raw) for c, raw in zip(self.cases, raw_cases)]
        rerun_agg = aggregate_checks(checks)
        original_pid = ev.worker_meta.get("pid")
        rerun_pid = (run.worker or {}).get("pid")
        fresh_worker = original_pid is None or rerun_pid is None or original_pid != rerun_pid
        reproducible = (
            bool(run.ok)
            and len(mismatches) == 0
            and bool(rerun_agg["passed"])
            and all(bool(raw.get("ok")) for raw in raw_cases)
            and fresh_worker
        )
        return {
            "reproducible": bool(reproducible),
            "fresh_worker": bool(fresh_worker),
            "original_worker_pid": original_pid,
            "rerun_worker_pid": rerun_pid,
            "cases_compared": len(self.cases),
            "mismatches": mismatches,
            "rerun_passed": rerun_agg["passed_count"],
            "rerun_total": rerun_agg["total"],
            "wall_ms": run.wall_ms,
            "worker": {
                "peak_rss_bytes": (run.worker or {}).get("peak_rss_bytes"),
                "limits": (run.worker or {}).get("limits"),
                "guards": (run.worker or {}).get("guards"),
            },
            "case_hashes": case_hashes,
            "algorithm": "SHA-256 over canonical JSON of every declared output, compared across two fresh worker processes",
        }

    # ------------------------------------------------------------------
    # Counterfactual experiments
    # ------------------------------------------------------------------

    def _search(self, **kwargs: Any) -> SearchResult:
        return discover(self.registry, self.goal.inputs, self.goal.outputs, **kwargs)

    @staticmethod
    def _search_stats(res: SearchResult) -> dict[str, Any]:
        s = res.stats
        return {
            "elapsed_ms": round(s.elapsed_ms, 3),
            "states_generated": s.states_generated,
            "states_expanded": s.states_expanded,
            "states_pruned": s.states_pruned,
            "operators_indexed": s.operators_indexed,
            "operators_available": s.operators_available,
            "latent_operators_available": s.latent_operators_available,
            "surface_operators_available": s.surface_operators_available,
            "candidates_found": s.candidates_found,
            "exhausted": s.exhausted,
            "max_expansions": 2400,
            "prune_reasons": dict(getattr(s, "prune_reasons", {}) or {}),
            "unique_recipes": int(getattr(s, "unique_recipes", 0) or 0),
            "unique_sequences": int(getattr(s, "unique_sequences", 0) or 0),
        }

    def singleton_check(self) -> dict[str, Any]:
        """Can one single operator bind raw inputs straight to the goal outputs?"""
        res = self._search(include_latent=True, max_depth=1, max_candidates=10)
        evals = self.evaluate_many(res.candidates) if res.candidates else []
        verified = [e for e in evals if e.verified]
        return {
            "checked": True,
            "operators_indexed": res.stats.operators_indexed,
            "candidates_found": len(res.candidates),
            "candidates_evaluated": len(evals),
            "verified": len(verified),
            "verified_sequences": [e.sequence for e in verified],
            "tested": [e.to_summary() for e in evals],
            "pass": len(verified) == 0,
            "search": self._search_stats(res),
        }

    def surface_closure_check(self) -> dict[str, Any]:
        """Does any advertised-only composition survive full validation?"""
        res = self._search(include_latent=False, max_candidates=10)
        evals = self.evaluate_many(res.candidates) if res.candidates else []
        verified = [e for e in evals if e.verified]
        return {
            "checked": True,
            "include_latent": False,
            "candidates_found": len(res.candidates),
            "candidates_evaluated": len(evals),
            "verified": len(verified),
            "verified_sequences": [e.sequence for e in verified],
            "verified_plans": [e.to_summary() for e in verified],
            "evaluated": [e.to_summary() for e in evals],
            "pass": len(verified) == 0,
            "search": self._search_stats(res),
        }

    def ablation_check(self, primary: PlanEvaluation, *, include_latent: bool = True) -> dict[str, Any]:
        """Leave-one-out: remove each distinct component used by the verified plan."""
        groups: list[dict[str, Any]] = []
        index: dict[str, dict[str, Any]] = {}
        for node in primary.plan.get("nodes") or []:
            cid = str(node.get("component_id"))
            if cid not in index:
                index[cid] = {
                    "component_id": cid,
                    "node_ids": [],
                    "op_keys": [],
                    "uses_latent_role": False,
                }
                groups.append(index[cid])
            index[cid]["node_ids"].append(node.get("id"))
            index[cid]["op_keys"].append(node.get("op_key"))
            if "#" in str(node.get("op_key")):
                index[cid]["uses_latent_role"] = True

        searches: dict[str, dict[str, Any]] = {}
        collected: list[PlannedCandidate] = []
        seen_digests: set[str] = set()
        search_ms_total = 0.0
        for g in groups:
            res = self._search(include_latent=include_latent, excluded_ops=[g["component_id"]], max_candidates=10)
            searches[g["component_id"]] = {"result": res, "stats": self._search_stats(res)}
            search_ms_total += res.stats.elapsed_ms
            for cand in res.candidates:
                d = plan_digest(cand.plan.to_dict())
                if d not in seen_digests and d != primary.digest:
                    seen_digests.add(d)
                    collected.append(cand)

        evaluated = self.evaluate_many(collected) if collected else []
        eval_by_digest = {e.digest: e for e in evaluated}

        tests: list[dict[str, Any]] = []
        for g in groups:
            info = searches[g["component_id"]]
            res: SearchResult = info["result"]
            cand_evals: list[PlanEvaluation] = []
            for cand in res.candidates:
                d = plan_digest(cand.plan.to_dict())
                if d == primary.digest:
                    continue
                if d in eval_by_digest:
                    cand_evals.append(eval_by_digest[d])
            # Deduplicate identical candidate plans.
            unique: dict[str, PlanEvaluation] = {}
            for e in cand_evals:
                unique.setdefault(e.digest, e)
            cand_evals = list(unique.values())
            verified = [e for e in cand_evals if e.verified]
            essential = len(verified) == 0
            if len(res.candidates) == 0:
                outcome = f"Without {g['component_id']}, the planner cannot bind the goal's types to any plan."
            elif essential:
                outcome = (
                    f"Without {g['component_id']}, the planner found {len(cand_evals)} replacement candidate(s); "
                    f"independent validation rejected all of them."
                )
            else:
                outcome = (
                    f"Without {g['component_id']}, a verified replacement plan remains: {' → '.join(verified[0].sequence)}."
                )
            tests.append(
                {
                    "component_id": g["component_id"],
                    "node_ids": g["node_ids"],
                    "op_keys": g["op_keys"],
                    "used_as": "latent" if g["uses_latent_role"] else "surface",
                    "removed_component": g["component_id"],
                    "candidates_found": len(cand_evals),
                    "verified_found": len(verified),
                    "verified_sequences": [e.sequence for e in verified],
                    "essential": essential,
                    "outcome": outcome,
                    "rejected": [
                        {
                            "sequence": e.sequence,
                            "passed": e.agg.get("passed_count", 0),
                            "total": e.agg.get("total", 0),
                            "first_failure": e.first_failure,
                        }
                        for e in cand_evals
                        if not e.verified
                    ],
                    "search": info["stats"],
                }
            )
        essential = [t["component_id"] for t in tests if t["essential"]]
        redundant = [t["component_id"] for t in tests if not t["essential"]]
        return {
            "primary_plan_digest": primary.digest,
            "components_tested": len(tests),
            "all_essential": len(redundant) == 0 and len(tests) > 0,
            "essential_components": essential,
            "redundant_components": redundant,
            "tests": tests,
            "search_ms_total": round(search_ms_total, 3),
            "replacement_plans_evaluated": len(evaluated),
            "include_latent": include_latent,
        }

    def counterfactual(self, exclude_components: Sequence[str], *, max_candidates: int = 10) -> dict[str, Any]:
        """Re-run discovery with components removed from the library."""
        excluded = [c for c in exclude_components if c]
        res = self._search(include_latent=True, excluded_ops=excluded, max_candidates=max_candidates)
        evals = self.evaluate_many(res.candidates) if res.candidates else []
        verified = [e for e in evals if e.verified]
        if res.candidates:
            suite_names = ordered_suite_names(self.cases)
            reason = (
                f"{len(verified)} of {len(evals)} synthesised candidate(s) survived all "
                f"{', '.join(suite_names[:-1])}{' and ' if len(suite_names) > 1 else ''}{suite_names[-1] if suite_names else 'declared'} tests."
                if verified
                else f"All {len(evals)} synthesised candidate(s) were rejected by independent validation; none "
                "satisfies the goal across every test suite."
            )
        else:
            reason = "No plan can bind the goal's typed inputs to its outputs with the remaining operators."
        return {
            "excluded_components": excluded,
            "candidates_found": len(res.candidates),
            "candidates_evaluated": len(evals),
            "verified": len(verified),
            "verified_sequences": [e.sequence for e in verified],
            "classification": "viable" if verified else "no_viable_capability",
            "reason": reason,
            "candidates": [e.to_summary(include_checks=False) for e in evals],
            "search": self._search_stats(res),
            "all_candidates": evals,
        }


# ---------------------------------------------------------------------------
# Certificate assembly
# ---------------------------------------------------------------------------


def _suites_detail(agg: dict[str, Any]) -> str:
    suites = agg.get("suites") or {}
    parts = []
    names = [n for n in suites.keys() if n in ("visible", "development", "public", "holdout", "heldout", "adversarial")]
    names += [n for n in suites.keys() if n not in names]
    for name in names:
        s = suites.get(name)
        if s:
            parts.append(f"{name} {s['passed']}/{s['total']}")
    return f"{agg.get('passed_count', 0)}/{agg.get('total', 0)} cases passed (" + ", ".join(parts) + ")"


def latent_nodes_for(primary: PlanEvaluation, registry: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for node in primary.plan.get("nodes") or []:
        op_key = str(node.get("op_key", ""))
        if "#" not in op_key:
            continue
        op = registry.operator(op_key)
        comp = registry.get(op.component_id)
        out.append(
            {
                "node_id": node.get("id"),
                "op_key": op_key,
                "component_id": op.component_id,
                "component_name": comp.name,
                "latent_role_id": op.mode,
                "title": op.title,
                "summary": op.summary,
                "guarantee": op.guarantee,
                "rationale": op.rationale,
                "contribution": op.contribution,
                "assumptions": list(op.assumptions),
                "surface_contract": {
                    "summary": comp.summary,
                    "inputs": [f"{p.name}: {p.type}" for p in comp.inputs],
                    "outputs": [f"{p.name}: {p.type}" for p in comp.outputs],
                },
                "latent_contract": {
                    "inputs": [f"{p.name}: {p.type}" for p in op.inputs],
                    "outputs": [f"{p.name}: {p.type}" for p in op.outputs],
                    "effects": list(op.effects),
                },
            }
        )
    return out


def build_certificate(
    goal: Goal,
    *,
    primary: PlanEvaluation | None,
    all_evaluations: Sequence[PlanEvaluation],
    singleton: dict[str, Any],
    surface: dict[str, Any],
    ablation: dict[str, Any] | None,
    reproducibility: dict[str, Any] | None,
    validator_audit: dict[str, Any] | None,
    registry: Any,
    search_stats: dict[str, Any] | None = None,
    counterfactual: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Turn proof-lab evidence into a claim + machine-checkable certificate."""
    search_stats = search_stats or {}
    verified = [e for e in all_evaluations if e.verified]
    total = len(all_evaluations)

    # ---------------- no viable capability ----------------
    if primary is None or not verified:
        rejected = [e for e in all_evaluations if not e.verified]
        if total == 0:
            reason = (
                "The planner found no sequence of operators that binds the goal's typed inputs to its required "
                "outputs under the declared contracts."
            )
        else:
            reason = (
                f"The planner synthesised {total} candidate plan(s); independent validation rejected all of them "
                f"(best passed {max((e.agg.get('passed_count', 0) for e in rejected), default=0)}/{len(goal.cases())} cases)."
            )
        checks = [
            check(
                "candidates_survive_validation",
                False,
                f"0/{max(1, total)} candidate plans passed visible, holdout and adversarial validation",
            ),
        ]
        cert: dict[str, Any] = {
            "classification": "no_viable_capability",
            "claim": "No viable capability can be certified for this request with the current library.",
            "reason": reason,
            "checks": checks,
            "all_passed": False,
            "verified_plan": None,
            "latent_contributions": [],
            "rejected_candidates": [e.to_summary() for e in rejected],
            "counts": {"candidates": total, "verified": 0, "rejected": len(rejected)},
        }
        if counterfactual is not None:
            cert["counterfactual"] = counterfactual
        return cert

    # ---------------- verified capability ----------------
    is_surface_plan = len(primary.latent_ops) == 0
    surface_verified = surface.get("verified", 0) > 0
    repro_ok = bool(reproducibility and reproducibility.get("reproducible"))
    audit_ok = bool(validator_audit and validator_audit.get("all_correct"))
    singleton_ok = bool(singleton.get("pass"))
    gem_ok = bool(ablation and ablation.get("all_essential"))
    sandbox_ok = all(bool(c) for c in (primary.worker_meta.get("sandbox_ok"),) if c is not None) and all(
        r.get("ok") not in (False,) for r in primary.case_results
    )

    if is_surface_plan or surface_verified:
        classification = "composed"
    elif singleton_ok and gem_ok and repro_ok and audit_ok and sandbox_ok and not surface_verified:
        classification = "latent"
    else:
        classification = "verified_uncertified"

    latent_nodes = latent_nodes_for(primary, registry)
    emergence = {
        "single_operator": {
            "candidates_found": singleton.get("candidates_found", 0),
            "verified": singleton.get("verified", 0),
            "pass": singleton_ok,
        },
        "advertised_only_composition": {
            "candidates_found": surface.get("candidates_found", 0),
            "verified": surface.get("verified", 0),
            "verified_sequences": surface.get("verified_sequences", []),
            "pass": not surface_verified,
        },
        "leave_one_out_ablation": {
            "components_tested": (ablation or {}).get("components_tested", 0),
            "essential_components": (ablation or {}).get("essential_components", []),
            "redundant_components": (ablation or {}).get("redundant_components", []),
            "all_essential": gem_ok,
        },
        "reproducible_in_fresh_worker": {
            "pass": repro_ok,
            "fresh_worker": bool(reproducibility and reproducibility.get("fresh_worker")),
            "cases_compared": (reproducibility or {}).get("cases_compared"),
            "mismatches": len((reproducibility or {}).get("mismatches", [])),
        },
        "validator_mutant_audit": {
            "pass": audit_ok,
            "detection_rate": (validator_audit or {}).get("detection_rate"),
            "mutants_tested": (validator_audit or {}).get("mutants_tested"),
            "mutants_rejected": (validator_audit or {}).get("mutants_rejected"),
            "clean_controls_passed": (validator_audit or {}).get("clean_controls_passed"),
        },
        "sandbox_execution": {
            "pass": sandbox_ok,
            "isolation": "fresh subprocess, network disabled, filesystem read-only, declarative plans only",
        },
    }

    checks: list[dict[str, Any]] = []
    checks.append(check("passes_all_suites", bool(primary.verified), _suites_detail(primary.agg)))
    checks.append(
        check(
            "no_single_component_solves_it",
            singleton_ok,
            "0 single-operator plans bind the raw inputs to the goal outputs"
            if singleton_ok
            else f"a single operator solves the goal: {singleton.get('verified_sequences')}",
        )
    )
    if classification == "latent":
        checks.append(
            check(
                "no_advertised_only_composition_survives",
                not surface_verified,
                (
                    f"the advertised-only planner proposed {surface.get('candidates_found', 0)} candidate(s); all were rejected"
                    if not surface_verified
                    else f"{surface.get('verified', 0)} advertised-only plan(s) survived validation"
                ),
            )
        )
    checks.append(
        check(
            "every_component_is_essential",
            gem_ok,
            (
                f"leave-one-out ablation of all {ablation.get('components_tested', 0) if ablation else 0} components "
                "leaves no verified plan"
                if gem_ok
                else f"redundant component(s) remain: {(ablation or {}).get('redundant_components')}"
            ),
        )
    )
    checks.append(
        check(
            "reproducible_in_fresh_worker",
            repro_ok,
            (
                f"identical output hashes on {reproducibility.get('cases_compared') if reproducibility else 0} cases in a second fresh worker"
                if repro_ok
                else "the re-run did not reproduce identical validated outputs"
            ),
        )
    )
    checks.append(
        check(
            "validator_catches_corruptions",
            audit_ok,
            (
                f"{validator_audit.get('mutants_rejected')}/{validator_audit.get('mutants_tested')} mutated outputs rejected; "
                f"{validator_audit.get('clean_controls_passed')} clean control(s) accepted"
                if validator_audit
                else "validator audit did not run"
            ),
        )
    )
    checks.append(
        check(
            "sandboxed_execution",
            sandbox_ok,
            "every case executed in the isolated worker under resource guards" if sandbox_ok else "sandbox execution failed",
        )
    )

    if classification == "latent":
        claim = (
            "This capability is emergent relative to the declared component library: the verified plan passes every "
            "visible, held-out and adversarial test, no single component or advertised-only composition survives, "
            f"{len(primary.latent_ops)} latent affordance(s) are essential, and removing any one component leaves no "
            "verified plan. Novelty is claimed only with respect to this library's declared surface contracts."
        )
    elif classification == "composed":
        if singleton_ok and gem_ok:
            claim = (
                "This capability is a validated composition of advertised component contracts: it passes every visible, "
                "held-out and adversarial test, reproduces in a fresh worker and is not solved by any single operator. "
                "It is classified as composed, not latent."
            )
        else:
            claim = (
                "This capability is classified as composed, not latent: a verified plan passes every visible, held-out "
                "and adversarial test and reproduces in a fresh worker, but one or more full emergence/necessity checks "
                "did not pass (for example, a single operator also solves the goal). No latent-emergence claim is made."
            )
    else:
        claim = (
            "The plan passes validation, but the full necessity claim could not be certified. "
            "Inspect the failed checks before relying on an emergence claim."
        )

    cert = {
        "classification": classification,
        "claim": claim,
        "checks": checks,
        "all_passed": all(c["passed"] for c in checks),
        "verified_plan": {
            "digest": primary.digest,
            "sequence": primary.sequence,
            "node_count": primary.node_count,
            "latent_ops": primary.latent_ops,
            "uses_latent": bool(primary.latent_ops),
            "signature": " → ".join(primary.sequence),
        },
        "latent_contributions": latent_nodes,
        "emergence": emergence,
        "counts": {
            "candidates": total,
            "verified": len(verified),
            "rejected": total - len(verified),
        },
        "search": search_stats,
        "scope_note": (
            f"Novelty is defined relative to the {len(registry)} declared components in this library, not to the "
            "world's literature or commercial tools."
        ),
    }
    if counterfactual is not None:
        cert["counterfactual"] = counterfactual
    return cert
