"""Collect real API payloads used as sources for the MORI demo film.

Run with the server up:  uv run python film/collect_data.py
Every score, graph, certificate and benchmark number in the film is read from
these payloads; nothing is typed in by hand.
"""
from __future__ import annotations

import json
import pathlib
import urllib.request

BASE = "http://127.0.0.1:8000"
OUT = pathlib.Path(__file__).parent / "assets" / "data"
OUT.mkdir(parents=True, exist_ok=True)


def get(path: str):
    with urllib.request.urlopen(BASE + path, timeout=90) as r:
        return json.load(r)


def post(path: str, body: dict):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=150) as r:
        return json.load(r)


def main() -> None:
    data: dict = {}
    data["catalog"] = get("/api/catalog")
    data["goals"] = get("/api/goals")
    data["benchmark"] = get("/api/benchmark")
    data["method"] = get("/api/method")

    for goal in ("energy", "features", "sensors", "audit"):
        resp = post("/api/discover", {"goal_id": goal})
        run = resp["run"]
        data[f"run_{goal}"] = run
        v = next((c for c in run["candidates"] if c["digest"] == run.get("verified_candidate")), {})
        tim = run.get("timings", {})
        print(
            goal,
            "status", run["status"],
            "class", run["classification"],
            "cands", len(run["candidates"]),
            "verified", v.get("label"),
            f"{v.get('passed')}/{v.get('total')}",
            "nodes", v.get("node_count"),
            "essential", (run.get("ablation") or {}).get("essential_count"),
            "wall_ms", round(tim.get("total_ms", 0), 1),
            "search_ms", round(tim.get("search_ms", 0), 2),
        )

    cf = post("/api/discover", {"goal_id": "energy", "exclude_components": ["viterbi_decode"]})["run"]
    data["cf_energy"] = cf
    print("cf_energy", cf["status"], cf["classification"], "|", cf["counterfactual"]["reason"][:130])

    cf2 = post("/api/discover", {"goal_id": "features", "exclude_components": ["knapsack_cargo_planner"]})["run"]
    data["cf_features"] = cf2
    print("cf_features", cf2["status"], cf2["classification"], "|", cf2["counterfactual"]["reason"][:130])

    unsup = post("/api/discover", {"prompt": "Write me a sonnet about the ocean at dusk."})
    data["unsupported"] = unsup
    print("unsupported", unsup.get("status"), "|", (unsup.get("match") or {}).get("message", "")[:110])

    data["runs"] = get("/api/runs")

    (OUT / "all.json").write_text(json.dumps(data, indent=1))
    for k, v in data.items():
        (OUT / f"{k}.json").write_text(json.dumps(v, indent=1))
    print("saved", len(data), "payloads to", OUT)


if __name__ == "__main__":
    main()
