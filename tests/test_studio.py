from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from mori import storage as storage_mod
from mori.api import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB", str(tmp_path / "studio-test.sqlite3"))
    storage_mod.reset_default_store()
    with TestClient(app) as c:
        yield c
    storage_mod.reset_default_store()


def _discover(client: TestClient, **body) -> dict:
    r = client.post("/api/discover", json={"goal_id": "features", **body})
    assert r.status_code == 200, r.text
    payload = r.json()
    assert payload["status"] == "ok"
    return payload["run"]


def test_run_embeds_interpretation_dna_and_candidate_science(client):
    run = _discover(client, prompt="Choose the most informative features under a $60 budget.")
    assert run["include_latent"] is True
    interp = run["interpretation"]
    assert interp["provider"] == "deterministic-local"
    assert "never certifies" in interp["disclaimer"]
    assert interp["goal_id"] == "features"
    assert interp["matched_contract"]["id"] == "features"
    assert len(interp["requirements"]) >= 5
    kinds = {r["kind"] for r in interp["requirements"]}
    assert {"input", "output"} <= kinds
    assert interp["requirement_edges"]
    assert interp["bound_to"]["candidate_verified"] is True
    satisfied = [r for r in interp["requirements"] if r["status"] == "satisfied"]
    assert satisfied, "recorded oracle checks should bind to requirements"
    for req in interp["requirements"]:
        assert req["status"] and req["status_label"] and req["evidence"]
        assert isinstance(req["linked_nodes"], list)

    dna = run["dna"]
    assert dna["code"].startswith("DNA-")
    assert len(dna["fingerprint"]) == 64
    assert dna["components"] and dna["dependencies"] and dna["decisions"]
    assert len(dna["arcs"]) == 9
    assert "not biological or bibliographic lineage" in dna["note"]
    assert dna["verification"]["all_passed"] is True

    profile = run["evidence_profile"]
    assert [lv["label"] for lv in profile["levels"]] == ["KNOWN", "COMPOSED", "EMERGENT", "VERIFIED"]
    assert profile["levels"][-1]["active"] is True
    assert "different claims" in profile["note"]

    primary = run["candidates"][0]
    science = primary["science"]
    for key in (
        "hypothesis",
        "expected_behavior",
        "required_assumptions",
        "predicted",
        "actual",
        "test_coverage",
        "known_failure_modes",
        "limitations",
    ):
        assert key in science
    assert science["actual"]["verified"] is True
    assert science["test_coverage"]["checks_total"] > 0


def test_studio_read_endpoints_and_certificate_exports(client):
    run = _discover(client)
    rid = run["id"]

    assert client.get(f"/api/runs/{rid}/interpretation").json()["goal_id"] == "features"
    assert client.get(f"/api/runs/{rid}/dna").json()["fingerprint"] == run["dna"]["fingerprint"]

    replay = client.get(f"/api/runs/{rid}/replay").json()
    assert replay["event_count"] > 0 and replay["events"]
    assert replay["source"].startswith("Recorded stages")
    assert [p["id"] for p in replay["phases"]] == ["decompose", "search", "synthesise", "execute", "adversarial", "certify"]
    assert all("source" in ev and "t_ms" in ev for ev in replay["events"])

    lineage = client.get(f"/api/runs/{rid}/lineage").json()
    assert lineage["run_id"] == rid
    assert "not claims of scientific" in lineage["disclaimer"]

    cert = client.get(f"/api/runs/{rid}/certificate", params={"format": "json"}).json()
    assert cert["schema"] == "mori.proof-certificate.v1"
    assert cert["identifier"]["run_id"] == rid
    assert cert["verification_status"]["evidence_level"]
    assert cert["verification_status"]["checks"]
    assert cert["architecture"]["sequence"]
    assert cert["methodology"]["goal_oracle"]
    assert cert["literature_and_scope"]["limitations"]
    assert "not an independent scientific certification" in cert["disclaimer"]

    md = client.get(f"/api/runs/{rid}/certificate", params={"format": "markdown"})
    assert md.status_code == 200 and md.headers["content-type"].startswith("text/markdown")
    assert "# MORI Proof Certificate" in md.text and "## Limitations" in md.text

    html = client.get(f"/api/runs/{rid}/certificate", params={"format": "html"})
    assert html.status_code == 200 and html.headers["content-type"].startswith("text/html")
    assert "<!doctype html>" in html.text and "not an independent scientific certification" in html.text

    dl = client.get(f"/api/runs/{rid}/certificate", params={"format": "markdown", "download": "true"})
    assert "attachment" in dl.headers["content-disposition"]

    bundle = client.get(f"/api/runs/{rid}/bundle")
    assert bundle.status_code == 200
    data = bundle.json()
    assert data["schema"] == "mori.reproducibility-bundle.v1"
    assert data["request_payload"]["goal_id"] == "features"
    assert data["integrity"]["run_payload_sha256"] and data["integrity"]["certificate_sha256"]
    assert data["replay"]["event_count"] == replay["event_count"]

    assert client.get(f"/api/runs/{rid}/certificate", params={"format": "pdf"}).status_code == 422
    assert client.get("/api/runs/does-not-exist/dna").status_code == 404


def test_annotations_atlas_and_failed_archive(client):
    run = _discover(client)
    rid = run["id"]
    ann = client.put(f"/api/runs/{rid}/annotation", json={"starred": True, "note": "Worth citing", "tags": ["budget", "latent"]})
    assert ann.status_code == 200
    assert ann.json()["starred"] is True and ann.json()["tags"] == ["budget", "latent"]
    got = client.get(f"/api/runs/{rid}/annotation").json()
    assert got["note"] == "Worth citing"

    atlas = client.get("/api/atlas").json()
    assert atlas["total"] == 1
    entry = atlas["entries"][0]
    assert entry["starred"] is True and entry["tags"] == ["budget", "latent"]
    assert entry["dna_code"] == run["dna"]["code"]
    assert entry["architecture"]["components"]
    assert entry["evidence"]["certificate_checks_total"] > 0
    assert entry["limitations"]
    assert client.get("/api/atlas", params={"starred": "true"}).json()["filtered"] == 1
    assert client.get("/api/atlas", params={"q": "cargo"}).json()["filtered"] == 1
    assert client.get("/api/atlas", params={"q": "no-such-term"}).json()["filtered"] == 0
    assert client.get("/api/atlas", params={"classification": "latent"}).json()["filtered"] == 1

    assert client.put(f"/api/runs/{rid}/annotation", json={"tags": ["x" * 41]}).status_code == 400
    assert client.put("/api/runs/nope/annotation", json={"starred": True}).status_code == 404

    # A real counterfactual run is archived with its concrete rejection evidence.
    cf = _discover(client, exclude_components=["knapsack_cargo_planner"])
    assert cf["classification"] == "no_viable_capability"
    archive = client.get("/api/archive/failed").json()
    assert archive["total"] >= 1
    assert archive["by_kind"]
    kinds = {e["kind"] for e in archive["entries"]}
    assert "counterfactual_failure" in kinds or "rejected_candidate" in kinds
    for item in archive["entries"]:
        assert item["attempted"] and item["why_failed"] and item["next_steps"]


def test_counterfactual_prediction_real_run_compare_and_reproduce(client):
    run = _discover(client)
    rid = run["id"]
    essential = run["ablation"]["essential_components"]
    assert essential

    pred = client.post("/api/counterfactual/predict", json={"run_id": rid, "exclude_components": [essential[0]]}).json()
    assert pred["tested"] is True
    assert pred["fresh_experiment"] is False
    assert pred["prediction"]["confidence"] == "recorded_test"
    assert pred["recorded_evidence"]["component_id"] == essential[0]

    adv = client.post("/api/counterfactual/predict", json={"run_id": rid, "exclude_components": [], "include_latent": False}).json()
    assert adv["tested"] is False
    assert "Prediction only" in adv["prediction"]["basis"]

    real = client.post(
        "/api/counterfactual",
        json={"base_run_id": rid, "exclude_components": [essential[0]], "include_latent": True},
    )
    assert real.status_code == 200, real.text
    cf_run = real.json()["run"]
    assert cf_run["classification"] == "no_viable_capability"
    assert cf_run["mode"] == "counterfactual"
    assert cf_run["counterfactual_kind"] == "exclusions"
    assert cf_run["interpretation"]["requirements"]
    comparison = real.json()["comparison"]
    assert comparison["same_classification"] is False
    assert comparison["verdict"].startswith("Outcome changed")

    compare = client.post("/api/counterfactual/compare", json={"a_run_id": rid, "b_run_id": cf_run["id"]}).json()
    assert compare["rows"] and compare["same_classification"] is False

    advertised = client.post("/api/counterfactual", json={"base_run_id": rid, "include_latent": False})
    assert advertised.status_code == 200
    adv_run = advertised.json()["run"]
    assert adv_run["classification"] == "no_viable_capability"
    assert adv_run["include_latent"] is False
    assert adv_run["counterfactual_kind"] == "advertised_only"
    assert "disabling latent roles" in adv_run["counterfactual"]["reason"]

    repro = client.post(f"/api/runs/{rid}/reproduce")
    assert repro.status_code == 200, repro.text
    result = repro.json()["comparison"]
    assert result["identical"] is True
    assert all(c["passed"] for c in result["checks"])
    assert result["fresh_run_id"] != rid

    assert client.post("/api/counterfactual", json={"goal_id": "features"}).status_code == 400
    assert client.post("/api/counterfactual", json={"goal_id": "nope"}).status_code == 404
    assert client.post("/api/counterfactual", json={"goal_id": "features", "exclude_components": ["missing"]}).status_code == 400


def test_discover_accepts_advertised_only_and_candidate_budget(client):
    run = _discover(client, include_latent=False, max_candidates=2)
    assert run["include_latent"] is False
    assert run["mode"] == "counterfactual"
    assert run["counterfactual"]["include_latent"] is False
    assert run["classification"] == "no_viable_capability"
    assert run["evidence_profile"]["levels"][1]["active"] is False
    assert run["certificate"]["all_passed"] is False

    with client.stream("GET", "/api/discover/stream", params={"goal_id": "features", "include_latent": "false", "max_candidates": 2}) as resp:
        events = []
        event = None
        for line in resp.iter_lines():
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                events.append((event, json.loads(line.split(":", 1)[1])))
    opened = events[0][1]
    assert opened["include_latent"] is False
    result = [p for n, p in events if n == "result"][0]["run"]
    assert result["include_latent"] is False
    assert result["classification"] == "no_viable_capability"

    bad = client.post("/api/discover", json={"goal_id": "features", "max_candidates": 0})
    assert bad.status_code == 422
    bad = client.post("/api/discover", json={"goal_id": "features", "exclude_components": ["not-a-component"]})
    assert bad.status_code == 400


def test_connections_challenges_and_method_are_honest(client):
    conn = client.get("/api/connections").json()
    assert conn["total"] >= 1
    assert "hypotheses" in conn["disclaimer"]
    for h in conn["hypotheses"]:
        assert h["status"] == "hypothesis"
        assert "HYPOTHESIS" in h["label"]
        assert h["why"] and h["conditions"] and h["test_suggestion"]
        assert "Not executed" in h["evidence"]
    kinds = {h["kind"] for h in conn["hypotheses"]}
    assert "latent_affinity" in kinds

    challenges = client.get("/api/challenges").json()
    assert challenges["total"] == 4
    assert challenges["completed_count"] == 0
    for c in challenges["challenges"]:
        assert c["difficulty"] in {"Beginner", "Intermediate", "Advanced"}
        assert c["steps"] and c["constraints"] and c["start"]["goal_id"] in {"energy", "features", "sensors", "audit"}
        assert c["progress"]["done"] == 0
        assert "never fabricate completion" in challenges["note"]

    _discover(client)
    client.post("/api/counterfactual", json={"goal_id": "features", "include_latent": False})
    after = client.get("/api/challenges").json()
    disable = next(c for c in after["challenges"] if c["id"] == "disable-latent")
    assert disable["progress"]["done"] == 3
    assert disable["progress"]["completed"] is True
    assert disable["best_run_id"]

    method = client.get("/api/method").json()
    assert set(method["evidence_levels"]) >= {"known", "composed", "emergent", "verified", "note"}
    assert "never executes or certifies" in method["reasoning_separation"]["reasoning_layer"]
    assert "no unrestricted generated code" in method["reasoning_separation"]["rule"].lower()
    assert len(method["studio_features"]) >= 8

    catalog = client.get("/api/catalog").json()
    edge = next(e for e in catalog["edges"] if e["kind"] == "surface")
    assert edge["compatibility"]["dimensions"]["data"] == "type-unifies"
    assert set(edge["compatibility"]["dimensions"]) == {"data", "semantic", "functional", "operational", "dependency"}
    assert "not execution evidence" in edge["compatibility"]["note"]
