"""Tests for MORI 3.0 Phase 1: LLM provider abstraction + universal discovery."""

from __future__ import annotations

import json

from mori.llm_provider import LLMClient, parse_json_object, provider_status
from mori.universal import interpret_request, run_goal_pipeline, universal_goal_catalog


def _clear_llm_env(monkeypatch):
    for key in (
        "DEEPSEEK_API_KEY",
        "DEEPSEEK_MODEL",
        "MORI_LLM_PROVIDER",
        "MORI_LLM_API_KEY",
        "MORI_LLM_BASE_URL",
        "MORI_LLM_MODEL",
        "MORI_OLLAMA_MODEL",
        "OLLAMA_HOST",
    ):
        monkeypatch.delenv(key, raising=False)


def test_unconfigured_llm_provider_degrades_gracefully(monkeypatch):
    _clear_llm_env(monkeypatch)
    monkeypatch.setenv("MORI_LLM_PROVIDER", "auto")
    client = LLMClient()
    avail = client.availability()
    assert avail["available"] is False
    assert "No LLM provider configured" in avail["reason"]
    assert avail["verification_authority"].startswith("none")
    gen = client.complete("hello")
    assert gen.ok is False
    assert gen.error
    assert "No LLM provider configured" in gen.error or "unavailable" in gen.error.lower()
    # Secret-free status used by health/UI.
    status = provider_status()
    assert "api_key" not in status or status.get("api_key") is None
    assert json.dumps(status).count("sk-") == 0


def test_llm_provider_never_leaks_secret(monkeypatch):
    _clear_llm_env(monkeypatch)
    secret = "sk-super-secret-test-key-12345"
    client = LLMClient(
        provider="deepseek",
        model="deepseek-chat",
        api_key=secret,
        base_url="http://127.0.0.1:9",
        timeout_s=0.4,
    )
    avail = client.availability()
    assert avail["available"] is True
    assert avail["api_key_present"] is True
    assert secret not in json.dumps(avail)
    gen = client.complete("hello")
    assert gen.ok is False
    assert secret not in json.dumps(gen.to_dict())
    assert "sk-super-secret" not in str(gen.error)


def test_parse_json_object_tolerates_fences():
    obj, err = parse_json_object('```json\n{"hypothesis": "x", "operators": ["csv_parse"]}\n```')
    assert err is None and obj == {"hypothesis": "x", "operators": ["csv_parse"]}
    obj2, err2 = parse_json_object("thinking... {\"a\": 1} trailing")
    assert err2 is None and obj2 == {"a": 1}
    obj3, err3 = parse_json_object("not json")
    assert obj3 is None and err3


def test_interpret_matches_canonical_goal_locally():
    out = interpret_request("Normalize whitespace and lowercase the text", mode="local")
    assert out["status"] == "matched"
    assert out["goal_id"] == "text_normalize"
    assert out["ready_to_run"] is True
    assert out["requires_clarification"] is False
    assert out["contract"]["goal_id"] == "text_normalize"
    assert out["contract"]["inputs"] and out["contract"]["outputs"]
    assert out["explicit_non_claims"]
    assert out["model_assistance"]["used"] is False
    # Deterministic interpretation is tracked separately from any model draft.
    assert out["resolution"]["source"] in ("deterministic", "local_deterministic", "exact")


def test_under_specified_request_asks_for_clarification():
    out = interpret_request("do something with text", mode="local")
    assert out["requires_clarification"] is True
    assert out["ready_to_run"] is False
    assert out["clarification_questions"]
    assert out["goal_id"] is None
    pipe = run_goal_pipeline("do something with text", mode="local")
    assert pipe["executed"] is False
    assert pipe["stage_reached"] == "CONTRACT"


def test_unsupported_request_is_refused_without_execution():
    out = interpret_request("write a poem and send an email to my boss", mode="local")
    assert out["status"] in ("unsupported", "needs_clarification")
    assert out["goal_id"] is None
    assert out["unsupported_requirements"]
    pipe = run_goal_pipeline("write a poem and send an email to my boss", mode="local")
    assert pipe["executed"] is False
    assert pipe["run"] is None
    assert pipe["stage_reached"] == "CONTRACT"
    assert any("No capability is claimed" in c for c in pipe["explicit_non_claims"])


def test_goal_pipeline_runs_full_deterministic_chain_without_llm(monkeypatch):
    _clear_llm_env(monkeypatch)
    out = run_goal_pipeline("Normalize whitespace and lowercase the text", mode="auto")
    assert out["executed"] is True
    assert out["status"] == "completed"
    assert out["stage_reached"] == "CERTIFICATE"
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
    run = out["run"]
    assert run["goal_id"] == "text_normalize"
    assert run["classification"] in ("composed", "latent", "no_viable_capability")
    assert run["certificate"]["claim"]
    # LLM unavailable must not break deterministic discovery.
    assert out["interpretation"]["model_assistance"]["used"] is False
    assert out["interpretation"]["model_assistance"]["available"] is False
    assert out["goal_id"] == "text_normalize"
    assert run["universal_interpretation"]["status"] == "matched"


def test_goal_catalog_lists_core_and_extended_goals():
    goals = universal_goal_catalog()
    ids = {g["goal_id"] for g in goals}
    assert {"energy", "features", "sensors", "audit", "text_normalize", "csv_parse"} <= ids
    assert len(goals) >= 48
