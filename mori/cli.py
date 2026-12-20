"""MORI command line: serve the product, run a discovery, run the benchmark."""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any, Sequence

from . import __version__


def _cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run("mori.api:app", host=args.host, port=args.port, reload=args.reload, log_level="info")
    return 0


def _cmd_discover(args: argparse.Namespace) -> int:
    from .goals import GOALS, get_goal, match_goal
    from .pipeline import run_discovery
    from .storage import default_store

    prompt = args.prompt
    goal_id = args.goal
    if goal_id is None:
        if not prompt:
            print("Provide --goal <energy|features|sensors|audit> or --prompt \"...\"", file=sys.stderr)
            return 2
        m = match_goal(prompt)
        if m.goal_id is None:
            print(json.dumps({"status": "unsupported", "match": m.to_dict()}, indent=2) if args.json else m.message)
            return 2
        goal_id = m.goal_id
    if goal_id not in GOALS:
        print(f"Unknown goal: {goal_id}. Choose from {', '.join(GOALS)}", file=sys.stderr)
        return 2
    goal = get_goal(goal_id)
    exclude = list(args.exclude or [])

    def on_event(event: dict[str, Any]) -> None:
        if args.json:
            return
        if event.get("type") == "stage":
            s = event["stage"]
            if s["status"] != "running":
                dur = f" ({s['duration_ms']:.0f} ms)" if s.get("duration_ms") is not None else ""
                print(f"[{s['id']:>11}] {s['status'].upper():<7}{dur}  {s['message']}")
        elif event.get("type") == "log":
            log = event["log"]
            if args.verbose or log["stage"] in ("execute", "certify"):
                print(f"    · {log['text']}")

    run = run_discovery(
        goal_id,
        request=(prompt or goal.question).strip(),
        exclude_components=exclude,
        on_event=on_event,
    )
    default_store().save_run(run)
    if args.json:
        print(json.dumps(run, indent=2, ensure_ascii=False))
        return 0
    cert = run["certificate"]
    print()
    print(f"Run {run['id']} · goal={run['goal_id']} · classification={run['classification']} · total={run['timings']['total_ms']:.0f} ms")
    print(f"  {cert['claim']}")
    if run.get("counterfactual"):
        print(f"  Counterfactual: {run['counterfactual']['reason']}")
    for c in run["candidates"]:
        tag = "VERIFIED" if c["verified"] else "REJECTED"
        print(f"  - {tag} {c['passed']}/{c['total']}  {' → '.join(c['sequence'])}")
        if not c["verified"] and c["first_failure"]:
            for cex in c["first_failure"]["counterexamples"][:2]:
                print(f"      counterexample: {cex}")
    for chk in cert["checks"]:
        print(f"  [{'x' if chk['passed'] else ' '}] {chk['name']}: {chk['detail']}")
    return 0


def _cmd_benchmark(args: argparse.Namespace) -> int:
    from .benchmark.runner import run_benchmark_cli

    return run_benchmark_cli(args)


def _cmd_catalog(args: argparse.Namespace) -> int:
    from .catalog import build_catalog

    cat = build_catalog()
    st = cat["stats"]
    print(f"MORI {__version__} — {st['components']} components, {st['operators']} operators ({st['surface_operators']} surface + {st['latent_operators']} latent), {st['type_edges']} type-compatible edges")
    print()
    by_family: dict[str, list[dict[str, Any]]] = {}
    for c in cat["components"]:
        by_family.setdefault(c["family"], []).append(c)
    for fam in cat["family_order"]:
        print(f"{fam} ({len(by_family[fam])})")
        for c in sorted(by_family[fam], key=lambda x: (x["stage"], x["id"])):
            lat = f"  [latent: {', '.join(r['name'] for r in c['latent_roles'])}]" if c["latent_roles"] else ""
            print(f"  {c['id']:<32} {c['stage']:<7} {c['name']}{lat}")
        print()
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mori", description="MORI — Discover what becomes possible.")
    p.add_argument("--version", action="version", version=f"mori {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("serve", help="Start the API and serve the built frontend")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--reload", action="store_true")
    s.set_defaults(func=_cmd_serve)

    d = sub.add_parser("discover", help="Run one discovery + proof run from the terminal")
    d.add_argument("--goal", choices=["energy", "features", "sensors", "audit"])
    d.add_argument("--prompt", help="Natural-language request (matched against the four formal goal contracts)")
    d.add_argument("--exclude", action="append", default=[], help="Component id to remove from the library (counterfactual)")
    d.add_argument("--json", action="store_true", help="Print the full run JSON")
    d.add_argument("-v", "--verbose", action="store_true", help="Show all log lines")
    d.set_defaults(func=_cmd_discover)

    b = sub.add_parser("benchmark", help="Run the measured benchmark against all baselines")
    b.add_argument("--skip-llm", action="store_true", help="Skip the local LLM baselines (Ollama)")
    b.add_argument("--skip-coding-agent", action="store_true", help="Skip the isolated coding-agent baseline")
    b.add_argument("--output-dir", default=None, help="Directory for results (default: benchmark/results)")
    b.add_argument("--notes", default="", help="Free-text note stored with the results")
    b.add_argument("--extended", action="store_true", help="Include the 44 extended MORI 2.0 benchmark goals")
    b.add_argument("--goals", nargs="+", default=None, help="Explicit list of core/extended goal ids")
    b.set_defaults(func=_cmd_benchmark)

    c = sub.add_parser("catalog", help="List the declared component library")
    c.set_defaults(func=_cmd_catalog)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
