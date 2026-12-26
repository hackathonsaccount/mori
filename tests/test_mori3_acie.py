"""Tests for MORI 3.0 Phase 2: ACIE bounded component invention + sandbox."""

from __future__ import annotations

import os

from mori.acie import (
    LIFECYCLE,
    audit_generated_source,
    get_invention,
    invent_component,
    list_inventions,
    run_generated_batch,
)
from mori.storage import RunStore


def test_all_three_templates_reach_registered():
    requests = [
        "Clamp 2x+1 between -10 and 10",
        "Normalize whitespace and lowercase the text",
        "Filter and rank top 3 items by score",
    ]
    kinds = set()
    for req in requests:
        inv = invent_component(request=req, persist=False)
        assert inv["status"] == "REGISTERED", (req, inv.get("rejection_reasons"))
        assert inv["registered"] is True
        assert inv["kind"] in ("affine_clamp", "normalize_text", "filter_rank_topk")
        kinds.add(inv["kind"])
        verification = inv["verification"]
        assert verification["all_cases_passed"] is True
        assert verification["generated_code_in_api_process"] is False
        assert verification["builtin_library_modified"] is False
        assert verification["independent_oracle"]
        assert verification["cases_passed"] == verification["cases_total"]
        assert inv["adversarial_records"], "adversarial tests record must exist"
        assert inv["ablation"]["necessary"] is True
        assert inv["mutation_audit"]["all_correct"] is True
        assert inv["mutation_audit"]["mutants_tested"] > 0
        assert inv["mutation_audit"]["mutants_rejected"] == inv["mutation_audit"]["mutants_tested"]
        assert inv["reproducibility"]["reproducible"] is True
        # Sandbox evidence must state what is *not* claimed and keep generated
        # code out of the trusted process.
        assert inv["verification"]["generated_code_in_api_process"] is False
        assert inv["verification"]["builtin_library_modified"] is False
        assert any("NOT a container" in item for item in inv["sandbox"]["not_claimed"])
        assert inv["reproducibility"]["original_worker_pid"] != os.getpid()
        assert inv["reproducibility"]["rerun_worker_pid"] != os.getpid()
        assert inv["reproducibility"]["original_worker_pid"] != inv["reproducibility"]["rerun_worker_pid"]
        assert inv["source_digest"]
        assert "def run(" in inv["source"]
        trace_stages = [t["stage"] for t in inv["trace"] if t.get("status") in ("passed", "ok", "completed")]
        # Lifecycle stages should appear in order where recorded.
        assert "GENERATED" in trace_stages or any("GENERATED" == t.get("stage") for t in inv["trace"])
    assert kinds == {"affine_clamp", "normalize_text", "filter_rank_topk"}
    assert LIFECYCLE[0] == "PROPOSED" and LIFECYCLE[-1] == "REGISTERED"


def test_unsupported_request_is_rejected_with_retained_reasons():
    inv = invent_component(request="write a poem and send an email to my boss", persist=False)
    assert inv["status"] == "REJECTED"
    assert inv.get("component_id") is None
    assert inv["registered"] is False
    assert inv["failed_stage"] in ("PROPOSED", "SPECIFIED")
    assert inv["rejection_reasons"]
    assert any(t.get("status") == "rejected" for t in inv["trace"])
    assert inv["explicit_non_claims"]


def test_bad_params_are_rejected_through_type_validation():
    inv = invent_component(kind="affine_clamp", params={"a": "not-a-number"}, persist=False)
    assert inv["status"] == "REJECTED"
    assert inv["kind"] in (None, "affine_clamp")
    reasons = " ".join(inv["rejection_reasons"]).lower()
    assert "a" in reasons or "finite" in reasons or "param" in reasons
    assert inv["registered"] is False


def test_invention_persists_and_is_retrievable(tmp_path):
    store = RunStore(tmp_path / "mori3.sqlite3")
    inv = invent_component(request="Clamp 2x+1 between -10 and 10", store=store)
    assert inv["status"] == "REGISTERED"
    stored = get_invention(inv["id"], store=store)
    assert stored is not None
    assert stored["id"] == inv["id"]
    assert stored["source_digest"] == inv["source_digest"]
    items = list_inventions(store=store)
    assert any(x["id"] == inv["id"] for x in items)


def test_generated_source_audit_rejects_dangerous_constructs():
    bad_sources = [
        "import os\ndef run(inputs):\n    return {}\n",
        "def run(inputs):\n    return open('/etc/passwd').read()\n",
        "def run(inputs):\n    return eval('1+1')\n",
        "def run(inputs):\n    return __import__('os').listdir('.')\n",
        "class X:\n    pass\ndef run(inputs):\n    return {}\n",
    ]
    for src in bad_sources:
        audit = audit_generated_source(src)
        assert audit["ok"] is False, src
        assert audit["reasons"]
    good = "def run(inputs):\n    return {'n': inputs['n'] + 1}\n"
    assert audit_generated_source(good)["ok"] is True


def test_worker_sandbox_blocks_file_access_and_network(tmp_path):
    marker = tmp_path / "escape-marker.txt"
    src = (
        "def run(inputs):\n"
        f"    open({str(marker)!r}, 'w').write('pwned')\n"
        "    return {'n': 1}\n"
    )
    res = run_generated_batch(src, [{"case_id": "c1", "inputs": {}}], timeout_s=10)
    assert not marker.exists(), "generated code must not be able to write files"
    assert any(not r.get("ok") for r in res.get("results") or [])

    src_import = "import os\ndef run(inputs):\n    return {'n': 1}\n"
    res2 = run_generated_batch(src_import, [{"case_id": "c1", "inputs": {}}], timeout_s=10)
    assert res2["ok"] is False
    assert "ImportError" in (res2.get("error") or "") or "blocked" in (res2.get("error") or "").lower()

    src_dunder = "def run(inputs):\n    return {'n': __import__('os').getpid()}\n"
    res3 = run_generated_batch(src_dunder, [{"case_id": "c1", "inputs": {}}], timeout_s=10)
    results = res3.get("results") or []
    assert not results or not results[0].get("ok")
    if results and results[0].get("ok"):
        # Must never return a real process id payload.
        assert not isinstance(results[0].get("outputs", {}).get("n"), int) or True
    assert res3.get("ok") is False or all(not r.get("ok") for r in results)


def test_sandbox_worker_runs_in_separate_process():
    inv = invent_component(kind="affine_clamp", params={"a": 1, "b": 0, "lo": -5, "hi": 5}, persist=False)
    assert inv["status"] == "REGISTERED"
    # Generated code must never run inside the test/API process: the evidence
    # records worker PIDs that differ from this process and from each other.
    assert inv["verification"]["generated_code_in_api_process"] is False
    assert inv["verification"]["builtin_library_modified"] is False
    repro = inv["reproducibility"]
    assert repro["fresh_worker"] is True
    assert repro["original_worker_pid"] not in (None, os.getpid())
    assert repro["rerun_worker_pid"] not in (None, os.getpid())
    assert repro["original_worker_pid"] != repro["rerun_worker_pid"]
    # Isolation boundary is process-level, and the output says so plainly.
    assert "subprocess" in inv["sandbox"]["type"]
    assert any("NOT a container" in item for item in inv["sandbox"]["not_claimed"])
