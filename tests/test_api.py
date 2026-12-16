from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from mori import storage as storage_mod
from mori.api import app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MORI_DB", str(tmp_path / "api-test.sqlite3"))
    storage_mod.reset_default_store()
    with TestClient(app) as c:
        yield c
    storage_mod.reset_default_store()


def test_health_catalog_and_method(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    h = r.json()
    assert h["status"] == "ok" and h["components"] == 53 and h["operators"] == 55 and h["latent_roles"] == 2
    r = client.get("/api/catalog")
    assert r.status_code == 200
    cat = r.json()
    assert cat["stats"]["components"] == 53 and cat["stats"]["surface_edges"] + cat["stats"]["latent_edges"] == cat["stats"]["type_edges"]
    latent_edges = [e for e in cat["edges"] if e["kind"] == "latent"]
    assert {(e["source"], e["target"]) for e in latent_edges} == {("compile_objective_lattice", "viterbi_decode"), ("selection_problem_builder", "knapsack_cargo_planner")}
    for comp in cat["components"]:
        assert comp["inputs"] and comp["outputs"] and comp["summary"]
        for role in comp["latent_roles"]:
            assert role["id"] and role["rationale"] and role["guarantee"] and role["inputs"] and role["outputs"]
    r = client.get("/api/components/viterbi_decode")
    assert r.status_code == 200
    detail = r.json()
    assert detail["component"]["latent_roles"][0]["id"] == "layered_argmin_path"
    assert any(e["kind"] == "latent" for e in detail["incoming"])
    assert client.get("/api/components/unknown").status_code == 404
    r = client.get("/api/method")
    m = r.json()
    assert len(m["pipeline"]) == 6 and len(m["references"]) >= 8 and m["not_claimed"]


def test_match_and_unsupported_requests(client):
    r = client.post("/api/match", json={"prompt": "Find duplicate vendor payments in this ledger"})
    assert r.status_code == 200 and r.json()["goal_id"] == "audit"
    r = client.post("/api/match", json={"prompt": "Write a sonnet about the sea"})
    m = r.json()
    assert m["status"] == "unsupported" and m["goal_id"] is None and len(m["suggestions"]) == 4
    r = client.post("/api/discover", json={"prompt": "Write a sonnet about the sea"})
    assert r.status_code == 200
    assert r.json()["status"] == "unsupported" and r.json()["run"] is None
    r = client.post("/api/discover", json={})
    assert r.status_code == 400
    r = client.post("/api/discover", json={"goal_id": "nope"})
    assert r.status_code == 404


def test_sync_discover_persists_run(client):
    r = client.post("/api/discover", json={"prompt": "Choose the most informative features under a $60 budget."})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["match"]["goal_id"] == "features"
    run = body["run"]
    assert run["classification"] == "latent" and run["certificate"]["all_passed"] is True
    rid = run["id"]
    r2 = client.get(f"/api/runs/{rid}")
    assert r2.status_code == 200 and r2.json()["id"] == rid
    listing = client.get("/api/runs").json()["runs"]
    assert listing and listing[0]["id"] == rid and listing[0]["verified"] == 1
    assert client.get("/api/runs/does-not-exist").status_code == 404
    # Counterfactual sync run
    r3 = client.post("/api/discover", json={"goal_id": "features", "exclude_components": ["knapsack_cargo_planner"]})
    cf = r3.json()["run"]
    assert cf["classification"] == "no_viable_capability"
    assert cf["certificate"]["all_passed"] is False
    assert cf["candidates"][0]["verified"] is False


def _read_sse(resp):
    events = []
    event = None
    for line in resp.iter_lines():
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            events.append((event, json.loads(line.split(":", 1)[1])))
    return events


def test_sse_stream_emits_real_stage_events_and_result(client):
    with client.stream("GET", "/api/discover/stream", params={"goal_id": "audit"}) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        events = _read_sse(resp)
    names = [n for n, _ in events]
    assert names[0] == "open" and names[-1] == "result"
    stage_events = [p for n, p in events if n == "stage"]
    assert [p["stage"]["id"] for p in stage_events if p["stage"]["status"] == "done"] == ["decompose", "search", "synthesise", "execute", "adversarial", "certify"]
    logs = [p["log"] for n, p in events if n == "log"]
    assert any("VERIFIED" in l["text"] for l in logs) and any("REJECTED" in l["text"] for l in logs)
    result = events[-1][1]
    run = result["run"]
    assert run["classification"] == "composed"
    assert run["id"] == client.get("/api/runs").json()["runs"][0]["id"]
    # Stored run equals streamed run (modulo JSON round trip).
    stored = client.get(f"/api/runs/{run['id']}").json()
    assert stored["certificate"] == run["certificate"]


def test_sse_unsupported_and_counterfactual(client):
    with client.stream("GET", "/api/discover/stream", params={"prompt": "Book me a flight to Tokyo"}) as resp:
        events = _read_sse(resp)
    assert [n for n, _ in events] == ["unsupported", "done"]
    assert events[0][1]["match"]["status"] == "unsupported"
    with client.stream("GET", "/api/discover/stream", params={"goal_id": "energy", "exclude": "viterbi_decode"}) as resp:
        events = _read_sse(resp)
    run = [p for n, p in events if n == "result"][0]["run"]
    assert run["classification"] == "no_viable_capability"
    assert run["counterfactual"]["excluded_components"] == ["viterbi_decode"]
    stages = {p["stage"]["id"]: p["stage"]["status"] for n, p in events if n == "stage"}
    assert stages["adversarial"] == "skipped"


def test_benchmark_endpoint_reports_absence_or_real_results(client):
    r = client.get("/api/benchmark")
    assert r.status_code == 200
    data = r.json()
    if data["available"]:
        assert "methods" in data or "rows" in data or "results" in data
    else:
        assert "not been run" in data["message"]
        assert client.get("/api/benchmark/raw").status_code == 404
        assert client.get("/api/benchmark/report").status_code == 404
