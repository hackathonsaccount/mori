from __future__ import annotations

import json
import time

import pytest

from mori import storage as storage_mod
from mori.adversary import ProofLab, build_certificate
from mori.core import REGISTRY
from mori.goals import GOALS
from mori.pipeline import STAGE_ORDER, run_discovery
from mori.planner import discover
from mori.storage import RunStore


def test_pipeline_features_issues_latent_certificate_with_real_events():
    events = []
    t0 = time.perf_counter()
    run = run_discovery("features", request="Choose the most informative features under a $60 budget.", on_event=events.append)
    assert time.perf_counter() - t0 < 30
    assert run["status"] == "complete"
    assert run["classification"] == "latent"
    cert = run["certificate"]
    assert cert["all_passed"] is True
    check_names = {c["name"] for c in cert["checks"]}
    assert {"passes_all_suites", "no_single_component_solves_it", "no_advertised_only_composition_survives", "every_component_is_essential", "reproducible_in_fresh_worker", "validator_catches_corruptions", "sandboxed_execution"} <= check_names
    assert all(c["passed"] for c in cert["checks"])
    assert cert["verified_plan"]["latent_ops"] == ["knapsack_cargo_planner#additive_budget_selection"]
    assert len(cert["latent_contributions"]) == 1
    assert cert["latent_contributions"][0]["component_id"] == "knapsack_cargo_planner"

    # Candidates: verified latent first, rejected greedy second.
    cands = run["candidates"]
    assert len(cands) == 2
    assert cands[0]["verified"] is True and cands[0]["uses_latent"] is True
    assert cands[1]["verified"] is False and cands[1]["uses_latent"] is False
    assert cands[1]["first_failure"]["counterexamples"]
    # Ordering from the planner was greedy-first (shorter); validation re-ranked it.
    assert run["search"]["candidates_found"] == 2

    # Proof cases hide contexts for held-out and adversarial suites.
    proof = run["proof"]
    assert proof["verified"] is True
    hidden = [c for c in proof["cases"] if c["suite"] in ("holdout", "adversarial")]
    assert hidden and all(c["context"] is None for c in hidden)
    visible = [c for c in proof["cases"] if c["suite"] == "visible"]
    assert visible and all(c["context"] is not None for c in visible)
    assert run["artifact_preview"]["outputs"]["feature_set"]["feature_names"]

    # Events genuinely precede the result: stages arrive running -> done in order, logs after work.
    types = [e["type"] for e in events]
    assert types.count("stage") == 12  # six stages, running + done
    stage_only = [e["stage"] for e in events if e["type"] == "stage"]
    assert [s["id"] for s in stage_only] == [s for s in STAGE_ORDER for _ in range(2)]
    assert all(stage_only[i]["status"] == "running" and stage_only[i + 1]["status"] == "done" for i in range(0, 12, 2))
    # Logs arrive interleaved with the work, not all at the end.
    last_log = max(i for i, e in enumerate(events) if e["type"] == "log")
    last_stage_start = max(i for i, e in enumerate(events) if e["type"] == "stage" and e["stage"]["id"] == "certify" and e["stage"]["status"] == "running")
    assert last_stage_start < last_log
    assert run["stages"][0]["id"] == "decompose" and run["stages"][-1]["id"] == "certify"
    assert run["timings"]["search_ms"] < 5000
    assert len(run["reproducibility"]["case_hashes"]) == len(proof["cases"])
    assert run["reproducibility"]["reproducible"] is True
    assert run["reproducibility"]["original_worker_pid"] != run["reproducibility"]["rerun_worker_pid"]
    # JSON-safe payload.
    json.dumps(run, allow_nan=False)


def test_counterfactual_removing_viterbi_yields_no_viable_capability():
    events = []
    run = run_discovery("energy", exclude_components=["viterbi_decode"], on_event=events.append)
    assert run["mode"] == "counterfactual"
    assert run["classification"] == "no_viable_capability"
    cert = run["certificate"]
    assert cert["all_passed"] is False
    assert cert["classification"] == "no_viable_capability"
    assert run["search"]["candidates_found"] == 1
    cands = run["candidates"]
    assert len(cands) == 1 and cands[0]["verified"] is False
    assert "greedy_threshold_controller" in cands[0]["sequence"]
    assert cands[0]["first_failure"]["counterexamples"]
    assert run["counterfactual"]["excluded_components"] == ["viterbi_decode"]
    assert run["counterfactual"]["classification"] == "no_viable_capability"
    assert "viterbi_decode" in run["counterfactual"]["reason"]
    assert run["proof"] is None and run["artifact_preview"] is None
    assert run["ablation"] is None and run["reproducibility"] is None
    stages = {s["id"]: s for s in run["stages"]}
    assert stages["adversarial"]["status"] == "skipped"
    assert stages["execute"]["status"] == "done"
    json.dumps(run, allow_nan=False)


def test_pipeline_sensors_is_classified_composed_not_latent():
    run = run_discovery("sensors")
    assert run["classification"] == "composed"
    cert = run["certificate"]
    assert cert["all_passed"] is True
    assert cert["latent_contributions"] == []
    assert cert["verified_plan"]["uses_latent"] is False
    assert not any(c["name"] == "no_advertised_only_composition_survives" for c in cert["checks"])
    # Surface closure finds the verified surface plan; that is exactly why the class is composed.
    assert run["surface_closure"]["verified"] == 1
    assert run["singleton"]["pass"] is True
    assert run["ablation"]["all_essential"] is True
    verdicts = {c["label"]: c["verified"] for c in run["candidates"]}
    assert list(verdicts.values()).count(True) == 1
    rejected = [c for c in run["candidates"] if not c["verified"]][0]
    assert any("p-value" in cex for cex in rejected["first_failure"]["counterexamples"]) or rejected["passed"] < rejected["total"]


def test_prooflab_and_certificate_handle_no_viable_and_surface_closure():
    goal = GOALS["energy"]
    lab = ProofLab(goal, REGISTRY)
    cf = lab.counterfactual(["viterbi_decode"])
    assert cf["classification"] == "no_viable_capability"
    assert cf["verified"] == 0
    assert cf["candidates_found"] == 1
    evals = cf["all_candidates"]
    assert all(not e.verified for e in evals)
    cert = build_certificate(
        goal,
        primary=None,
        all_evaluations=evals,
        singleton={"pass": False, "candidates_found": 0, "verified": 0},
        surface={"pass": False, "candidates_found": 0, "verified": 0, "verified_sequences": []},
        ablation=None,
        reproducibility=None,
        validator_audit=None,
        registry=REGISTRY,
        search_stats=cf["search"],
        counterfactual={"excluded_components": ["viterbi_decode"], "reason": cf["reason"]},
    )
    assert cert["classification"] == "no_viable_capability"
    assert cert["all_passed"] is False
    assert cert["counts"] == {"candidates": 1, "verified": 0, "rejected": 1}

    # Empty search result is also a legitimate no-viable outcome.
    empty = build_certificate(
        goal,
        primary=None,
        all_evaluations=[],
        singleton={"pass": False, "candidates_found": 0, "verified": 0},
        surface={"pass": False, "candidates_found": 0, "verified": 0, "verified_sequences": []},
        ablation=None,
        reproducibility=None,
        validator_audit=None,
        registry=REGISTRY,
        search_stats={},
    )
    assert empty["classification"] == "no_viable_capability"
    assert "no sequence of operators" in empty["reason"]


def test_prooflab_caching_avoids_reexecution():
    goal = GOALS["audit"]
    lab = ProofLab(goal, REGISTRY)
    res = discover(REGISTRY, goal.inputs, goal.outputs)
    first = lab.evaluate_many(res.candidates)
    assert lab.plans_evaluated == 2
    assert sum(1 for e in first if e.verified) == 1
    batch_count = len(lab.batch_walls_ms)
    again = lab.evaluate_many(res.candidates)
    assert lab.plans_evaluated == 2
    assert len(lab.batch_walls_ms) == batch_count  # all served from cache
    assert [e.digest for e in again] == [e.digest for e in first]
    # Validator audit agrees with expectations for every mutant.
    primary = next(e for e in first if e.verified)
    audit = lab.validator_audit(primary)
    assert audit["all_correct"] is True
    assert audit["detection_rate"] == 1.0
    assert audit["mutants_tested"] >= 10
    assert audit["clean_controls_passed"] == audit["clean_controls"] >= 3


def test_run_store_round_trip(tmp_path):
    store = RunStore(tmp_path / "runs.sqlite3")
    assert store.count() == 0
    run = run_discovery("features", exclude_components=[])
    rid = store.save_run(run)
    assert rid == run["id"]
    loaded = store.get_run(rid)
    assert loaded is not None
    assert loaded["id"] == run["id"]
    assert loaded["classification"] == "latent"
    assert loaded["certificate"]["all_passed"] is True
    assert store.get_run("missing") is None
    listing = store.list_runs(limit=5)
    assert len(listing) == 1
    assert listing[0]["id"] == rid
    assert listing[0]["classification"] == "latent"
    assert listing[0]["verified"] == 1
    assert store.count() == 1
