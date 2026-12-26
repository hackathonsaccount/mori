"""Tests for MORI 3.0 API v3: auth, rate limits, audit, and every route family."""

from __future__ import annotations

import copy
import json
import os

import pytest
from fastapi.testclient import TestClient

from mori import api_v3 as api_v3_mod
from mori import storage as storage_mod
from mori.api import app
from mori.certificates import build_certificate_artifact
from mori.pipeline import run_discovery

LLM_ENV_VARS = (
    "DEEPSEEK_API_KEY",
    "DEEPSEEK_MODEL",
    "OPENAI_API_KEY",
    "MORI_LLM_PROVIDER",
    "MORI_LLM_API_KEY",
    "MORI_LLM_BASE_URL",
    "MORI_LLM_MODEL",
    "MORI_OLLAMA_MODEL",
    "OLLAMA_HOST",
)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB", str(tmp_path / "mori3-api.sqlite3"))
    monkeypatch.setenv("MORI_KEY_DIR", str(tmp_path / "keys"))
    monkeypatch.setenv("MORI_ARENA_DIR", str(tmp_path / "arena"))
    for key in (
        "MORI_API_KEY",
        "MORI_REQUIRE_API_KEY",
        "MORI_RATE_LIMIT",
        *LLM_ENV_VARS,
    ):
        monkeypatch.delenv(key, raising=False)
    storage_mod.reset_default_store()
    api_v3_mod._RATE_HITS.clear()
    with TestClient(app) as c:
        yield c
    api_v3_mod._RATE_HITS.clear()
    storage_mod.reset_default_store()


@pytest.fixture(scope="module")
def certified_run():
    run = run_discovery("csv_dedupe")
    assert run["certificate"]["all_passed"] is True
    return run


def _detail_error(resp):
    assert resp.headers["content-type"].startswith("application/json")
    body = resp.json()
    assert isinstance(body.get("detail"), dict)
    assert "code" in body["detail"] and "message" in body["detail"]
    return body["detail"]


def test_v3_status_universal_interpret_and_run(client):
    r = client.get("/api/v3/status")
    assert r.status_code == 200
    st = r.json()
    assert st["mori_version"] == "3.0.0"
    assert {
        "universal_discovery",
        "acie",
        "adi",
        "robustness",
        "certificates",
        "arena",
        "ecosystem",
        "missions",
        "network",
    } <= set(st["modules"])
    assert st["modules"]["acie"]["lifecycle"][0] == "PROPOSED"
    assert st["modules"]["acie"]["lifecycle"][-1] == "REGISTERED"
    assert "never in API process" in st["isolation"]["generated_component_execution"]
    assert st["isolation"]["container_isolation"].startswith("unavailable")
    assert any("NOT a container" in x for x in st["sandbox"]["not_claimed"])
    assert any("Docker/container isolation unavailable" in x for x in st["unavailable"])
    assert st["explicit_non_claims"]
    assert st["llm"]["available"] in (True, False)
    assert "reason" in st["llm"]

    goals = client.get("/api/v3/universal/goals").json()["goals"]
    goal_ids = {g["goal_id"] for g in goals}
    assert {"energy", "features", "sensors", "audit", "text_normalize", "csv_parse"} <= goal_ids
    assert len(goals) >= 48

    r = client.post(
        "/api/v3/universal/interpret",
        json={"request": "Normalize whitespace and lowercase the text", "mode": "local"},
    )
    assert r.status_code == 200
    interp = r.json()
    assert interp["status"] == "matched"
    assert interp["goal_id"] == "text_normalize"
    assert interp["requires_clarification"] is False
    assert interp["ready_to_run"] is True
    assert interp["contract"]["goal_id"] == "text_normalize"
    assert interp["model_assistance"]["used"] is False
    assert interp["explicit_non_claims"]

    clar = client.post(
        "/api/v3/universal/interpret",
        json={"request": "do something with text", "mode": "local"},
    ).json()
    assert clar["requires_clarification"] is True
    assert clar["ready_to_run"] is False
    assert clar["clarification_questions"]

    unsup = client.post(
        "/api/v3/universal/interpret",
        json={"request": "write a poem and send an email to my boss", "mode": "local"},
    ).json()
    assert unsup["goal_id"] is None
    assert unsup["status"] in ("unsupported", "needs_clarification")
    assert unsup["unsupported_requirements"]

    # Structured validation failures.
    bad = client.post("/api/v3/universal/interpret", json={})
    assert bad.status_code == 400
    assert _detail_error(bad)["code"] == "validation_error"
    bad_mode = client.post("/api/v3/universal/interpret", json={"request": "x", "mode": "bogus"})
    assert bad_mode.status_code == 400
    assert _detail_error(bad_mode)["code"] == "validation_error"

    # Deterministic run with LLM unavailable ("auto" degrades gracefully).
    r = client.post(
        "/api/v3/universal/run",
        json={"request": "Normalize whitespace and lowercase the text", "mode": "auto"},
    )
    assert r.status_code == 200
    out = r.json()
    assert out["executed"] is True
    assert out["status"] == "completed"
    assert out["stage_reached"] == "CERTIFICATE"
    assert out["goal_id"] == "text_normalize"
    assert out["stages"] == [
        "REQUEST",
        "INTENT",
        "DECOMPOSITION",
        "CONTRACT",
        "TYPE_VALIDATION",
        "ORACLE",
        "DISCOVERY",
        "EXPERIMENTATION",
        "CERTIFICATE",
    ]
    assert out["interpretation"]["model_assistance"]["used"] is False
    assert out["interpretation"]["model_assistance"]["available"] is False
    assert out["persisted"] is True
    assert out["adi_ingested"] is True
    run = out["run"]
    assert run["goal_id"] == "text_normalize"
    assert run["certificate"]["claim"]
    assert client.get(f"/api/runs/{run['id']}").status_code == 200

    adi_st = client.get("/api/v3/adi/status").json()
    assert adi_st["architecture_records"] >= 1

    # Unsupported requests never execute and never persist a run.
    r = client.post(
        "/api/v3/universal/run",
        json={"request": "write a poem and send an email to my boss", "mode": "local"},
    )
    assert r.status_code == 200
    refused = r.json()
    assert refused["executed"] is False
    assert refused["run"] is None
    assert refused["stage_reached"] == "CONTRACT"
    assert any("No capability is claimed" in c for c in refused["explicit_non_claims"])
    assert client.get("/api/runs").json()["runs"] and len(client.get("/api/runs").json()["runs"]) == 1

    bad_ex = client.post(
        "/api/v3/universal/run",
        json={"request": "Normalize whitespace", "exclude_components": "not-a-list"},
    )
    assert bad_ex.status_code == 400
    assert _detail_error(bad_ex)["code"] == "validation_error"


def test_v3_auth_open_by_default_and_env_gated(client, monkeypatch):
    secret = "sk-api-test-secret-value-123"
    monkeypatch.setenv("MORI_API_KEY", secret)
    # Reads remain open unless MORI_REQUIRE_API_KEY=1.
    assert client.get("/api/v3/status").status_code == 200

    r = client.post("/api/v3/keys", json={"key_id": "auth-key"})
    assert r.status_code == 401
    assert _detail_error(r)["code"] == "unauthorized"
    assert "Bearer" in r.headers.get("www-authenticate", "")
    r = client.post("/api/v3/keys", json={"key_id": "auth-key"}, headers={"X-API-Key": "wrong"})
    assert r.status_code == 401

    ok = client.post(
        "/api/v3/keys",
        json={"key_id": "auth-key"},
        headers={"X-API-Key": secret, "X-MORI-Actor": "tester"},
    )
    assert ok.status_code == 200
    assert ok.json()["ok"] is True and ok.json()["key"]["key_id"] == "auth-key"
    assert secret not in ok.text and "PRIVATE" not in ok.text

    # Responses and stored audit trails never leak the configured secret.
    status = client.get("/api/v3/status")
    assert status.status_code == 200
    assert secret not in status.text
    assert not any("MORI_API_KEY not set" in u for u in status.json()["unavailable"])
    keys = client.get("/api/v3/keys", headers={"X-API-Key": secret})
    assert keys.status_code == 200
    assert secret not in keys.text and "PRIVATE" not in keys.text
    assert any(k["key_id"] == "auth-key" for k in keys.json()["keys"])

    # Requiring auth for all v3 reads.
    monkeypatch.setenv("MORI_REQUIRE_API_KEY", "1")
    denied = client.get("/api/v3/status")
    assert denied.status_code == 401
    assert _detail_error(denied)["code"] == "unauthorized"
    allowed = client.get("/api/v3/status", headers={"Authorization": f"Bearer {secret}"})
    assert allowed.status_code == 200
    # Legacy v2 API routes are untouched and remain available.
    assert client.get("/api/health").status_code == 200

    audit = client.get("/api/v3/audit", headers={"X-API-Key": secret})
    assert audit.status_code == 200
    events = audit.json()["events"]
    assert any(e["action"] == "key.create" and e["actor"] == "tester" for e in events)
    assert secret not in audit.text


def test_v3_rate_limit_on_all_v3_routes(client, monkeypatch):
    monkeypatch.setenv("MORI_RATE_LIMIT", "2")
    api_v3_mod._RATE_HITS.clear()
    assert client.get("/api/v3/status").status_code == 200
    assert client.get("/api/v3/universal/goals").status_code == 200
    blocked = client.get("/api/v3/status")
    assert blocked.status_code == 429
    detail = _detail_error(blocked)
    assert detail["code"] == "rate_limited"
    assert detail["retry_after_s"] >= 1
    assert "retry-after" in {k.lower() for k in blocked.headers}
    # Non-v3 legacy endpoints are not affected by the v3 limiter.
    assert client.get("/api/health").status_code == 200


def test_v3_certificates_keys_signing_and_bundle(client, certified_run):
    store = storage_mod.default_store()
    store.save_run(certified_run)
    run_id = certified_run["id"]

    created = client.post("/api/v3/keys", json={"key_id": "cert-key"})
    assert created.status_code == 200
    assert created.json()["ok"] is True
    pem = client.get("/api/v3/keys/cert-key/public")
    assert pem.status_code == 200
    assert pem.text.startswith("-----BEGIN PUBLIC KEY-----")
    assert "PRIVATE" not in pem.text
    assert client.get("/api/v3/keys/missing-key/public").status_code == 404

    signed = client.post(
        "/api/v3/certificates/sign",
        json={"run_id": run_id, "key_id": "cert-key"},
    )
    assert signed.status_code == 200
    body = signed.json()
    assert body["ok"] is True
    envelope = body["envelope"]
    assert envelope["schema"] == "mori.signed_certificate.v1"
    assert envelope["signature"]["algorithm"] == "Ed25519"
    assert body["verification"]["signature_valid"] is True
    assert body["verification"]["verified"] is True
    assert body["verification"]["classification"] in ("VERIFIED", "VERIFIED_WITH_LIMITATIONS")

    verified = client.post(
        "/api/v3/certificates/verify",
        json={"document": envelope, "require_signature": True},
    )
    assert verified.status_code == 200
    v = verified.json()
    assert v["verified"] is True and v["signature_valid"] is True
    assert v["signature_checked"] is True and v["document_type"] == "signed_envelope"

    tampered = copy.deepcopy(envelope)
    tampered["artifact"]["goal"]["id"] = "audit"
    bad = client.post(
        "/api/v3/certificates/verify",
        json={"document": tampered, "require_signature": True},
    )
    assert bad.status_code == 200
    assert bad.json()["classification"] == "REJECTED"
    assert bad.json()["verified"] is False

    # Unsigned legacy artifacts are hash-sealed only and rejected when a
    # signature is required.
    artifact = build_certificate_artifact(certified_run)
    unsigned = client.post(
        "/api/v3/certificates/verify",
        json={"document": artifact, "require_signature": True},
    )
    assert unsigned.status_code == 200
    assert unsigned.json()["classification"] == "REJECTED"
    assert unsigned.json()["verified"] is False
    assert unsigned.json()["signature_valid"] is False

    bundle = client.get(f"/api/v3/certificates/reproduction-bundle/{run_id}")
    assert bundle.status_code == 200
    b = bundle.json()
    assert b["schema"] == "mori.reproduction_bundle.v1"
    assert b["signed_certificate"]["signature"]["algorithm"] == "Ed25519"
    assert b["verification"]["standalone_cli"].startswith("mori verify-certificate")
    assert b["limitations"]

    assert client.post("/api/v3/certificates/sign", json={"run_id": "run_missing"}).status_code == 404
    bad_key = client.post(
        "/api/v3/certificates/sign",
        json={"run_id": run_id, "key_id": "../escape"},
    )
    assert bad_key.status_code == 400
    assert _detail_error(bad_key)["code"] == "validation_error"
    missing_key = client.post(
        "/api/v3/certificates/sign",
        json={"run_id": run_id, "key_id": "missing-key"},
    )
    assert missing_key.status_code == 404
    assert _detail_error(missing_key)["code"] == "key_not_found"

    revoked = client.post(
        "/api/v3/keys/cert-key/revoke",
        json={"reason": "test compromise"},
    )
    assert revoked.status_code == 200
    assert revoked.json()["ok"] is True
    after_revoke = client.post(
        "/api/v3/certificates/verify",
        json={"document": envelope, "require_signature": True},
    ).json()
    assert after_revoke["classification"] == "REJECTED"
    assert after_revoke["verified"] is False and after_revoke["signature_valid"] is False
    assert any("revoked" in reason.lower() for reason in after_revoke["reasons"])

    audit = client.get("/api/v3/audit").json()["events"]
    actions = {e["action"] for e in audit}
    assert {"key.create", "certificate.sign", "key.revoke"} <= actions


def test_v3_acie_and_ecosystem_lifecycle_never_executes_code_in_api_process(client):
    caps = client.get("/api/v3/acie/capabilities")
    assert caps.status_code == 200
    c = caps.json()
    assert c["lifecycle"][0] == "PROPOSED" and c["lifecycle"][-1] == "REGISTERED"
    assert {"affine_clamp", "normalize_text", "filter_rank_topk"} <= {t["kind"] for t in c["templates"]}
    assert any("NOT a container" in x for x in c["sandbox"]["not_claimed"])

    invented = client.post(
        "/api/v3/acie/invent",
        json={"request": "Clamp 2x+1 between -10 and 10"},
    )
    assert invented.status_code == 200
    inv = invented.json()
    assert inv["status"] == "REGISTERED"
    assert inv["kind"] == "affine_clamp" and inv["registered"] is True
    assert inv["component_id"].startswith("gen_affine_clamp_")
    ver = inv["verification"]
    assert ver["independent_oracle"] is True
    assert ver["generated_code_in_api_process"] is False
    assert ver["all_cases_passed"] is True
    assert ver["cases_passed"] == ver["cases_total"] >= 12
    assert ver["mutation_audit"]["all_correct"] is True
    assert ver["mutation_audit"]["mutants_rejected"] == ver["mutation_audit"]["mutants_tested"] > 0
    assert ver["ablation"]["necessary"] is True
    repro = inv["reproducibility"]
    assert repro["fresh_worker"] is True and repro["reproducible"] is True
    assert repro["original_worker_pid"] != os.getpid()
    assert repro["rerun_worker_pid"] != os.getpid()
    assert repro["original_worker_pid"] != repro["rerun_worker_pid"]
    assert inv["registry"]["loaded_into_trusted_library"] is False
    assert inv["registry"]["registered"] is True
    assert any("NOT a container" in x for x in inv["sandbox"]["not_claimed"])
    assert any("never loaded into the trusted api process" in x.lower() for x in inv["sandbox"]["not_claimed"])

    # Unsupported synthesis requests are rejected, not registered.
    rejected = client.post(
        "/api/v3/acie/invent",
        json={"request": "Write a sonnet about the sea"},
    )
    assert rejected.status_code == 200
    rj = rejected.json()
    assert rj["status"] == "REJECTED" and rj["registered"] is False
    assert rj["rejection_reasons"]
    assert client.post("/api/v3/acie/invent", json={}).status_code == 400

    listing = client.get("/api/v3/acie/inventions").json()["inventions"]
    assert any(x["id"] == inv["id"] for x in listing)
    assert client.get(f"/api/v3/acie/inventions/{inv['id']}").status_code == 200
    assert client.get("/api/v3/acie/inventions/inv_missing").status_code == 404
    assert client.post("/api/v3/acie/invent", json={"request": "Clamp 2x+1 between -10 and 10"}).status_code == 200

    gap = client.post("/api/v3/acie/gap", json={"goal_id": "text_normalize"})
    assert gap.status_code == 200
    assert gap.json()["schema"] == "mori.acie.v1"
    assert gap.json()["candidates_found"] >= 1
    unk = client.post("/api/v3/acie/gap", json={"goal_id": "nope"})
    assert unk.status_code == 404
    assert _detail_error(unk)["code"] == "unknown_goal"
    assert client.post("/api/v3/acie/failures", json={"run_id": "run_missing"}).status_code == 404

    # Ecosystem: submit the invented component as a declarative manifest.
    manifest = {
        "schema": "mori.ecosystem.manifest.v1",
        "component_id": "api_clamp",
        "version": "1.0.0",
        "name": "API clamp",
        "description": "Bounded affine clamp submitted through the API test.",
        "author": {"name": "pytest"},
        "contract": {
            "inputs": [{"name": "values", "type": "NumericVector"}],
            "outputs": [{"name": "values", "type": "NumericVector"}],
            "preconditions": ["values is a list of finite numbers"],
            "postconditions": ["output equals clamp(2*x+1, -10, 10) elementwise"],
        },
        "implementation": {
            "kind": "acie_invention",
            "invention_id": inv["id"],
            "source_digest": inv["source_digest"],
        },
        "permissions": ["read_supplied_inputs", "pure_computation"],
        "dependencies": [],
        "tests": [
            {"id": "t1", "inputs": {"values": [0.0, 100.0]}, "expected": {"values": [1.0, 10.0]}},
            {"id": "t2", "inputs": {"values": ["bad"]}, "expect_error": ["TypeError", "ValueError"]},
        ],
    }
    submitted = client.post("/api/v3/ecosystem/components", json=manifest)
    assert submitted.status_code == 200
    sub = submitted.json()
    assert sub["ok"] is True and sub["status"] == "submitted_unverified"
    assert sub["record"]["activated"] is False and sub["record"]["trust_level"] == "unverified"

    dup = client.post("/api/v3/ecosystem/components", json=manifest).json()
    assert dup["ok"] is False and any("already exists" in e for e in dup["errors"])
    inline = copy.deepcopy(manifest)
    inline["component_id"] = "api_inline"
    inline["source"] = "def run(inputs): return inputs"
    bad_code = client.post("/api/v3/ecosystem/components", json=inline).json()
    assert bad_code["ok"] is False
    assert any("forbidden keys" in e for e in bad_code["errors"])
    arbitrary = copy.deepcopy(manifest)
    arbitrary["component_id"] = "api_arbitrary"
    arbitrary["implementation"] = {"kind": "python_code", "code": "def run(i): return i"}
    arbitrary_code = client.post("/api/v3/ecosystem/components", json=arbitrary).json()
    assert arbitrary_code["ok"] is False

    early = client.post("/api/v3/ecosystem/components/api_clamp/1.0.0/activate", json={"acknowledge_local_scope": True}).json()
    assert early["ok"] is False and early["status"] == "submitted_unverified"

    ev = client.post("/api/v3/ecosystem/components/api_clamp/1.0.0/evaluate", json={})
    assert ev.status_code == 200
    evb = ev.json()
    assert evb["ok"] is True and evb["status"] == "evaluated_verified"
    assert evb["trust_level"] == "verified_local"
    evaluation = evb["evaluation"]
    assert evaluation["passed"] is True and evaluation["classification"] == "VERIFIED_LOCAL"
    assert evaluation["checks"]["oracle_independent"] is True
    assert evaluation["checks"]["reproducibility"]["reproducible"] is True
    assert evaluation["checks"]["reproducibility"]["original_worker_pid"] != os.getpid()
    assert evaluation["checks"]["reproducibility"]["rerun_worker_pid"] != os.getpid()
    assert evaluation["checks"]["worker"]["pid"] != os.getpid()
    assert evaluation["sandbox"]["api_process_executed_source"] is False
    assert evaluation["sandbox"]["not_a_container"] is True
    assert evaluation["checks"]["case_counts"]["independent_oracle_cases"] > 0
    assert evaluation["checks"]["case_counts"]["author_manifest_cases"] == 2
    assert any("not dynamically load" in x.lower() for x in evaluation["limitations"])

    no_ack = client.post("/api/v3/ecosystem/components/api_clamp/1.0.0/activate", json={}).json()
    assert no_ack["ok"] is False and no_ack["status"] == "acknowledgement_required"
    active = client.post(
        "/api/v3/ecosystem/components/api_clamp/1.0.0/activate",
        json={"acknowledge_local_scope": True},
    ).json()
    assert active["ok"] is True and active["status"] == "active"
    assert active["record"]["activated"] is True

    listing = client.get("/api/v3/ecosystem/components").json()["components"]
    assert any(x["component_id"] == "api_clamp" and x["version"] == "1.0.0" for x in listing)
    assert client.get("/api/v3/ecosystem/components/api_clamp/1.0.0").status_code == 200
    assert client.get("/api/v3/ecosystem/components/api_clamp/9.9.9").status_code == 404
    overview = client.get("/api/v3/ecosystem/overview").json()
    assert overview["components"] >= 1
    assert any("not dynamically load" in x.lower() for x in overview["limitations"])

    exported = client.get("/api/v3/ecosystem/export").json()
    assert exported["schema"] == "mori.ecosystem.bundle.v1"
    assert any(c["manifest"]["component_id"] == "api_clamp" for c in exported["components"])
    tampered = copy.deepcopy(exported)
    tampered["components"][0]["manifest"]["description"] = "tampered"
    bad_import = client.post("/api/v3/ecosystem/import", json=tampered).json()
    assert bad_import["ok"] is False
    assert any("digest mismatch" in e for e in bad_import["errors"])

    revoked = client.post(
        "/api/v3/ecosystem/components/api_clamp/1.0.0/revoke",
        json={"reason": "test revocation"},
    ).json()
    assert revoked["ok"] is True and revoked["status"] == "revoked"
    rev_eval = client.post("/api/v3/ecosystem/components/api_clamp/1.0.0/evaluate", json={}).json()
    assert rev_eval["ok"] is False and rev_eval["status"] == "revoked"
    rev_act = client.post(
        "/api/v3/ecosystem/components/api_clamp/1.0.0/activate",
        json={"acknowledge_local_scope": True},
    ).json()
    assert rev_act["ok"] is False and rev_act["status"] == "revoked"

    events = client.get("/api/v3/ecosystem/events").json()["events"]
    event_types = {e.get("event") or e.get("type") for e in events}
    assert event_types
    audit_actions = {e["action"] for e in client.get("/api/v3/audit").json()["events"]}
    assert {"acie.invent", "ecosystem.submit", "ecosystem.evaluate", "ecosystem.activate", "ecosystem.revoke"} <= audit_actions


def test_v3_robustness_and_adi_routes(client):
    r = client.post("/api/v3/robustness/run", json={"goal_id": "csv_parse", "seed": 7, "per_category": 1})
    assert r.status_code == 200
    exp = r.json()
    assert exp["schema"] == "mori.robustness.experiment.v1"
    assert exp["goal_id"] == "csv_parse" and exp["seed"] == 7
    summary = exp["summary"]
    assert summary["cases_executed"] == 6
    assert summary["passed"] + summary["failed"] == 6
    assert summary["wilson_95_ci"] is not None
    assert exp["reproducibility"]["fresh_worker_rerun"] is True
    assert exp["reproducibility"]["original_worker_pid"] != os.getpid()
    assert exp["cross_platform_reproducibility"]["available"] is False
    assert exp["limitations"] and exp["explicit_non_claims"]
    exp_id = exp["id"]

    listed = client.get("/api/v3/robustness/experiments").json()["experiments"]
    assert any(x["id"] == exp_id for x in listed)
    detail = client.get(f"/api/v3/robustness/experiments/{exp_id}")
    assert detail.status_code == 200 and detail.json()["id"] == exp_id
    replay = client.post(f"/api/v3/robustness/experiments/{exp_id}/replay", json={})
    assert replay.status_code == 200
    rp = replay.json()
    assert rp["schema"] == "mori.robustness.replay.v1"
    assert rp["reproducible"] is True and rp["mismatches"] == []
    assert rp["replay_worker"]["pid"] != os.getpid()

    assert client.get("/api/v3/robustness/experiments/rob_missing").status_code == 404
    assert client.post("/api/v3/robustness/experiments/rob_missing/replay").status_code == 404
    assert client.post("/api/v3/robustness/run", json={"goal_id": "csv_parse", "seed": -1}).status_code == 400
    assert client.post("/api/v3/robustness/run", json={}).status_code == 400
    unk = client.post("/api/v3/robustness/run", json={"goal_id": "nope"})
    assert unk.status_code == 404
    assert _detail_error(unk)["code"] == "unknown_goal"

    # ADI consumes the stored run produced by the robustness experiment.
    run_id = exp["run_id"]
    ingested = client.post("/api/v3/adi/ingest", json={"run_id": run_id})
    assert ingested.status_code == 200
    assert ingested.json()["ok"] is True and ingested.json()["ingested"] == 1
    assert client.get("/api/v3/adi/status").json()["architecture_records"] >= 1

    advice = client.post("/api/v3/adi/advice", json={"goal_id": "csv_parse"})
    assert advice.status_code == 200
    adv = advice.json()
    assert adv["schema"] == "mori.adi.advice.v1"
    assert adv["separation"]["verification_authority"] == "none"
    assert adv["separation"]["deterministic_validation_still_required"] is True
    assert adv["history_records_considered"] >= 1
    assert adv["selection_reasons"]
    for rec in adv["recommendations"]:
        assert rec["verification_status"] == "suggestion_only"

    guided = client.post("/api/v3/adi/guided-search", json={"goal_id": "csv_parse"})
    assert guided.status_code == 200
    g = guided.json()
    assert g["goal_id"] == "csv_parse"
    assert g["candidate_count"] >= 1
    assert g["verification_status"] == "candidates_are_unverified_until_proof_lab"
    assert g["advice"]["history_records_considered"] >= 1

    ablation = client.post("/api/v3/adi/ablation", json={"goal_ids": ["csv_parse"], "evaluate": False})
    assert ablation.status_code == 200
    ab = ablation.json()
    assert ab["schema"] == "mori.adi.ablation.v1"
    assert ab["goal_ids"] == ["csv_parse"] and len(ab["rows"]) == 1

    assert client.post("/api/v3/adi/advice", json={"goal_id": "nope"}).status_code == 404
    assert client.post("/api/v3/adi/ingest", json={}).status_code == 400
    assert client.post("/api/v3/adi/ingest", json={"run_id": "run_missing"}).status_code == 404
    assert client.post("/api/v3/adi/ablation", json={"goal_ids": []}).status_code == 400


def test_v3_arena_routes_and_baseline_comparison(client):
    before = client.get("/api/v3/arena/latest")
    assert before.status_code == 200
    assert before.json()["available"] is False and before.json()["ok"] is False
    report_before = client.get("/api/v3/arena/report")
    assert report_before.status_code == 404
    assert _detail_error(report_before)["code"] == "not_found"

    r = client.post(
        "/api/v3/arena/run",
        json={
            "goals": ["audit"],
            "methods": ["mori", "manual_predefined", "surface_graph_search"],
            "trials": 1,
            "skip_llm": True,
        },
    )
    assert r.status_code == 200
    out = r.json()
    assert out["ok"] is True
    assert out["schema"] == "mori.benchmark.arena.v1"
    assert {m["id"] for m in out["methods"]} == {"mori", "manual_predefined", "surface_graph_search"}
    agg = {a["method"]: a for a in out["aggregate"]}
    assert agg["mori"]["available"] is True and agg["mori"]["completion_rate"] == 1.0
    assert agg["mori"]["certified_emergence"]["certified_goals_unique"] == 1
    assert out["baseline_comparison"]["available"] is True
    assert out["baseline_comparison"]["total_regressions"] == 0
    assert out["raw_files"] and len(out["raw_files"]) == 3

    latest = client.get("/api/v3/arena/latest")
    assert latest.status_code == 200
    lj = latest.json()
    assert lj["available"] is True and lj["ok"] is True
    assert lj["result"]["schema"] == "mori.benchmark.arena.v1"
    assert "# MORI 3.0 Benchmark Arena Report" in lj["report_markdown"]

    report = client.get("/api/v3/arena/report")
    assert report.status_code == 200
    assert report.headers["content-type"].startswith("text/markdown")
    assert report.text.startswith("# MORI 3.0 Benchmark Arena Report")

    bad_method = client.post(
        "/api/v3/arena/run",
        json={"goals": ["audit"], "methods": ["bogus"], "skip_llm": True},
    )
    assert bad_method.status_code == 400
    assert _detail_error(bad_method)["code"] == "validation_error"
    bad_goal = client.post(
        "/api/v3/arena/run",
        json={"goals": ["nope"], "skip_llm": True},
    )
    assert bad_goal.status_code == 404
    assert _detail_error(bad_goal)["code"] == "unknown_goal"
    bad_trials = client.post(
        "/api/v3/arena/run",
        json={"goals": ["audit"], "trials": 99, "skip_llm": True},
    )
    assert bad_trials.status_code == 400
    audit_actions = {e["action"] for e in client.get("/api/v3/audit").json()["events"]}
    assert "arena.run" in audit_actions


def test_v3_missions_routes_with_approval_gate_and_report(client):
    assert client.get("/api/v3/missions").json()["missions"] == []
    assert client.post("/api/v3/missions", json={}).status_code == 400
    assert client.post("/api/v3/missions", json={"objective": "x", "budget_usd": -1}).status_code == 400
    assert client.post("/api/v3/missions", json={"objective": "x", "max_experiments": 99}).status_code == 400

    created = client.post(
        "/api/v3/missions",
        json={"objective": "Clamp 2x+1 between -10 and 10", "require_approval": True},
    )
    assert created.status_code == 200
    m = created.json()
    mid = m["id"]
    assert m["status"] == "awaiting_approval"
    assert m["approval"]["required"] is True and m["approval"]["approved"] is False

    blocked = client.post(f"/api/v3/missions/{mid}/run")
    assert blocked.status_code == 200
    assert blocked.json()["ok"] is False
    assert blocked.json()["status"] == "awaiting_approval"
    assert any("approval" in e.lower() for e in blocked.json()["errors"])
    no_report = client.get(f"/api/v3/missions/{mid}/report", params={"format": "markdown"})
    assert no_report.status_code == 404
    assert _detail_error(no_report)["code"] == "not_found"

    approved = client.post(f"/api/v3/missions/{mid}/approve", json={"approver": "lead", "note": "approved in test"})
    assert approved.status_code == 200
    assert approved.json()["ok"] is True

    ran = client.post(f"/api/v3/missions/{mid}/run")
    assert ran.status_code == 200
    rr = ran.json()
    assert rr["ok"] is True and rr["status"] == "completed"
    assert rr["outcome"] == "bounded_component_invented"

    full = client.get(f"/api/v3/missions/{mid}")
    assert full.status_code == 200
    fj = full.json()
    assert fj["schema"] == "mori.research_mission.v1"
    hyps = {h["name"]: h["status"] for h in fj["hypotheses"]}
    assert hyps["bounded_invention_feasible"] == "supported"
    assert hyps["unsupported_scope"] == "rejected"
    assert fj["final_report"]["outcome"] == "bounded_component_invented"
    assert fj["final_report"]["markdown"].startswith("# Research mission")
    assert len(fj["final_report"]["evidence_digest"]) == 64
    assert fj["experiments"][0]["invention_status"] == "REGISTERED"
    assert fj["approval"]["approved"] is True and fj["approval"]["approved_by"] == "lead"

    md = client.get(f"/api/v3/missions/{mid}/report", params={"format": "markdown"})
    assert md.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown")
    assert "# Research mission" in md.text and "Clamp 2x+1" in md.text
    rep_json = client.get(f"/api/v3/missions/{mid}/report").json()
    assert rep_json["mission_id"] == mid and rep_json["report"]["schema"] == "mori.research_mission.report.v1"

    listed = client.get("/api/v3/missions").json()["missions"]
    assert any(x["id"] == mid for x in listed)

    # Cancelled missions cannot run and report requests stay structured.
    other = client.post("/api/v3/missions", json={"objective": "Normalize whitespace"}).json()
    oid = other["id"]
    cancelled = client.post(f"/api/v3/missions/{oid}/cancel", json={"reason": "not needed"})
    assert cancelled.status_code == 200 and cancelled.json()["ok"] is True
    assert client.get(f"/api/v3/missions/{oid}").json()["status"] == "cancelled"
    blocked2 = client.post(f"/api/v3/missions/{oid}/run")
    assert blocked2.status_code == 200 and blocked2.json()["ok"] is False
    assert blocked2.json()["status"] == "cancelled"

    assert client.get("/api/v3/missions/mis_missing").status_code == 404
    assert client.post("/api/v3/missions/mis_missing/run").status_code == 404
    assert client.post("/api/v3/missions/mis_missing/approve", json={"approver": "x"}).status_code == 404
    actions = {e["action"] for e in client.get("/api/v3/audit").json()["events"]}
    assert {"mission.create", "mission.approve", "mission.run_result"} <= actions


def test_v3_network_routes(client, certified_run):
    assert client.get("/api/v3/network/overview").json()["records_total"] == 0
    storage_mod.default_store().save_run(certified_run)

    published = client.post(
        "/api/v3/network/publish",
        json={"run_id": certified_run["id"], "title": "API published discovery"},
    )
    assert published.status_code == 200
    pub = published.json()
    assert pub["ok"] is True and pub["status"] == "published"
    rec = pub["record"]
    rid = rec["id"]
    assert rec["identity_type"] == "original"
    assert rec["certificate_envelope"]["schema"] == "mori.signed_certificate.v1"
    assert rec["certificate_verification"]["signature_valid"] is True
    assert rec["evidence_quality"]["no_social_metrics_used"] is True
    score_initial = rec["evidence_quality"]["score"]

    overview = client.get("/api/v3/network/overview").json()
    assert overview["records_total"] == 1
    assert "No likes, views or follower metrics exist" in overview["ranking_rule"]
    assert overview["evidence_first_ranking"][0]["record_id"] == rid
    assert any(x["id"] == rid for x in client.get("/api/v3/network/records").json()["records"])
    assert any(
        x["id"] == rid
        for x in client.get("/api/v3/network/records", params={"goal_id": "csv_dedupe"}).json()["records"]
    )
    assert client.get("/api/v3/network/records", params={"identity_type": "bogus"}).status_code == 400
    detail = client.get(f"/api/v3/network/records/{rid}")
    assert detail.status_code == 200 and detail.json()["id"] == rid
    assert client.get("/api/v3/network/records/net_missing").status_code == 404

    inspected = client.post("/api/v3/network/inspect", json={"record_id": rid})
    assert inspected.status_code == 200
    ins = inspected.json()
    assert ins["ok"] is True
    assert ins["verification"]["verified"] is True
    assert ins["verification"]["signature_valid"] is True

    annotated = client.post(
        f"/api/v3/network/records/{rid}/annotate",
        json={"note": "peer commentary only", "author": "reviewer", "tags": ["peer-review"]},
    )
    assert annotated.status_code == 200
    ann = annotated.json()
    assert ann["ok"] is True and ann["annotation"]["schema"] == "mori.network.annotation.v1"
    assert "commentary only" in ann["annotation"]["note_on_credibility"].lower()
    after_ann = client.get(f"/api/v3/network/records/{rid}").json()
    assert after_ann["evidence_quality"]["score"] == score_initial
    assert len(after_ann["annotations"]) == 1
    assert client.post(f"/api/v3/network/records/{rid}/annotate", json={}).status_code == 400
    assert client.post("/api/v3/network/records/net_missing/annotate", json={"note": "x"}).status_code == 404

    replicated = client.post(f"/api/v3/network/records/{rid}/replicate", json={"replicator": "lab-b"})
    assert replicated.status_code == 200
    rep = replicated.json()
    assert rep["ok"] is True and rep["status"] == "replicated"
    rep_rec = rep["replication_record"]
    assert rep_rec["identity_type"] == "independent_replication"
    assert rep_rec["replication"]["outcome"] == "independent_replication"
    score_after_replication = rep["parent_record"]["evidence_quality"]["score"]
    assert score_after_replication > score_initial
    assert client.post(f"/api/v3/network/records/{rid}/replicate", json={}).status_code == 400
    assert client.post("/api/v3/network/records/net_missing/replicate", json={"replicator": "x"}).status_code == 404

    related = client.get(f"/api/v3/network/records/{rid}/related")
    assert related.status_code == 200
    assert related.json()["ok"] is True
    assert any(x["record_id"] == rep_rec["id"] for x in related.json()["related"])
    lineage = client.get(f"/api/v3/network/records/{rid}/lineage")
    assert lineage.status_code == 200
    lin = lineage.json()
    assert lin["ok"] is True and "csv_parse" in lin["component_ids"]
    assert any(e["to"] == rep_rec["id"] for e in lin["lineage_edges"])

    failed = client.post(
        f"/api/v3/network/records/{rid}/failure-report",
        json={"reason": "Failed to reproduce on a second host", "reporter": "lab-c"},
    )
    assert failed.status_code == 200
    fr = failed.json()
    assert fr["ok"] is True and fr["status"] == "reported"
    assert fr["report"]["schema"] == "mori.network.reproduction_failure.v1"
    assert fr["record"]["evidence_quality"]["score"] < score_after_replication
    assert fr["record"]["risk_flags"]["reproduction_failure_reports"] == 1

    # Publish validation and structured errors.
    bad_pub = client.post(
        "/api/v3/network/publish",
        json={"run_id": certified_run["id"], "identity_type": "independent_replication"},
    )
    assert bad_pub.status_code == 200
    assert bad_pub.json()["ok"] is False and bad_pub.json()["status"] == "rejected"
    assert client.post("/api/v3/network/publish", json={"title": "no cert"}).status_code == 400
    assert client.post("/api/v3/network/publish", json={"run_id": "run_missing"}).status_code == 200

    exported = client.get("/api/v3/network/export")
    assert exported.status_code == 200
    bundle = exported.json()
    assert bundle["schema"] == "mori.network.exchange_bundle.v1"
    assert len(bundle["records"]) == 2
    tampered = copy.deepcopy(bundle)
    tampered["records"][0]["title"] = "tampered"
    bad_import = client.post("/api/v3/network/import", json={"bundle": tampered})
    assert bad_import.status_code == 200
    assert bad_import.json()["ok"] is False
    assert any("digest mismatch" in e for e in bad_import.json()["errors"])
    # Importing the untouched bundle into the same node is a safe no-op.
    noop_import = client.post("/api/v3/network/import", json={"bundle": bundle})
    assert noop_import.status_code == 200
    assert noop_import.json()["ok"] is True
    assert noop_import.json()["imported"] == []
    assert len(noop_import.json()["skipped"]) == 2

    actions = {e["action"] for e in client.get("/api/v3/audit").json()["events"]}
    assert {
        "network.publish",
        "network.annotate",
        "network.replicate",
        "network.reproduction_failure",
    } <= actions
