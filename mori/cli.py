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


def _cmd_arena(args: argparse.Namespace) -> int:
    from .benchmark.arena import run_arena_cli

    return run_arena_cli(args)


def _load_trusted_keys(paths: Sequence[str] | None) -> dict[str, str] | None:
    if not paths:
        return None
    out: dict[str, str] = {}
    for p in paths:
        path = __import__("pathlib").Path(p)
        pem = path.read_text(encoding="utf-8")
        out[path.name] = pem
        out[path.stem] = pem
    return out


def _cmd_verify_certificate(args: argparse.Namespace) -> int:
    """Standalone offline verification of a signed envelope or legacy artifact."""
    import datetime as dt
    from pathlib import Path

    from . import components as _components  # noqa: F401 - populate REGISTRY
    from .cert_verify import load_document, verify_certificate_document
    try:
        doc = load_document(args.path)
    except Exception as exc:  # noqa: BLE001
        out = {
            "classification": "REJECTED",
            "verified": False,
            "reasons": [f"Could not read JSON document: {type(exc).__name__}: {exc}"],
        }
        if args.json:
            print(json.dumps(out, indent=2, ensure_ascii=False))
        else:
            print(f"REJECTED — {out['reasons'][0]}", file=sys.stderr)
        return 1
    trusted = _load_trusted_keys(args.trusted_key)
    now = None
    if args.as_of:
        try:
            now = dt.datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
            if now.tzinfo is None:
                now = now.replace(tzinfo=dt.timezone.utc)
        except ValueError:
            print(f"Invalid --as-of timestamp: {args.as_of}", file=sys.stderr)
            return 2
    res = verify_certificate_document(
        doc,
        trusted_public_keys=trusted,
        require_signature=bool(args.require_signature),
        revalidate=bool(args.revalidate),
        now=now,
    )
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False, default=str))
    else:
        print(f"{res.get('classification')} — verified={res.get('verified')} · document={res.get('document_type')} · signature={res.get('signature_valid')}")
        print(f"  authenticity: {res.get('authenticity')}")
        for r in res.get("reasons") or []:
            print(f"  - {r}")
        for chk in res.get("checks") or []:
            print(f"  [{'x' if chk.get('passed') else ' '}] {chk.get('name')}: {chk.get('detail')}")
        for nc in res.get("non_claims") or []:
            print(f"  non-claim: {nc}")
    return 0 if res.get("verified") else 1


def _cmd_keygen(args: argparse.Namespace) -> int:
    from .signing import ensure_keypair, key_dir, key_index, public_key_pem

    if args.list:
        print(json.dumps({"key_dir": str(key_dir()), "keys": key_index()}, indent=2))
        return 0
    key_id = (args.key_id or "mori-default").strip()
    meta = ensure_keypair(key_id)
    out = {"key": meta, "key_dir": str(key_dir())}
    if args.export_public_key:
        from pathlib import Path

        Path(args.export_public_key).write_text(public_key_pem(key_id), encoding="utf-8")
        out["exported_public_key"] = args.export_public_key
    if args.json:
        print(json.dumps(out, indent=2))
    else:
        print(f"Key {meta['key_id']} ready (Ed25519, fingerprint {meta['fingerprint']}).")
        print(f"Public key directory: {key_dir()} (private keys are never printed).")
        if args.export_public_key:
            print(f"Exported public key: {args.export_public_key}")
    return 0


def _cmd_revoke_key(args: argparse.Namespace) -> int:
    from .signing import revoke_key

    try:
        meta = revoke_key(args.key_id, args.reason or "revoked by operator", actor=args.actor or "cli")
    except KeyError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(json.dumps(meta, indent=2))
    return 0


def _cmd_expire_key(args: argparse.Namespace) -> int:
    from .signing import set_key_expiry

    try:
        meta = set_key_expiry(args.key_id, args.not_after)
    except (KeyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(json.dumps(meta, indent=2))
    return 0


def _cmd_invent(args: argparse.Namespace) -> int:
    from .acie import invent_component

    inv = invent_component(request=args.request, persist=not args.no_persist)
    if args.json:
        print(json.dumps(inv, indent=2, ensure_ascii=False, default=str))
    else:
        print(f"{inv.get('status')} · kind={inv.get('kind')} · component={inv.get('component_id')} · id={inv.get('id')}")
        for r in inv.get("rejection_reasons") or []:
            print(f"  rejected: {r}")
        for chk in inv.get("type_check") or []:
            print(f"  [{'x' if chk.get('ok') else ' '}] {chk.get('name')}")
    return 0 if inv.get("status") in ("REGISTERED", "VERIFIED") else 1


def _cmd_universal(args: argparse.Namespace) -> int:
    from .universal import run_goal_pipeline

    out = run_goal_pipeline(
        args.request,
        mode=("local" if args.local else "auto"),
        exclude_components=list(args.exclude or []),
    )
    if args.json:
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
        return 0 if out.get("executed") else 2
    print(f"{out.get('status')} · stage={out.get('stage_reached')} · executed={out.get('executed')}")
    if out.get("message"):
        print(out["message"])
    run = out.get("run") or {}
    if run:
        print(f"run={run.get('id')} classification={run.get('classification')}")
        cert = run.get("certificate") or {}
        if cert.get("claim"):
            print(cert["claim"])
    for q in out.get("clarification_questions") or []:
        print(f"clarify: {q}")
    return 0 if out.get("executed") else 2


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

    # --- MORI 3.0 commands -------------------------------------------------
    a = sub.add_parser("arena", help="Run the MORI 3.0 Benchmark Arena against all baselines")
    a.add_argument("--goals", nargs="+", default=None, help="Explicit goal ids (core or extended)")
    a.add_argument("--methods", nargs="+", default=None, help="Subset of arena methods")
    a.add_argument("--trials", type=int, default=1, help="Repeated trials per goal")
    a.add_argument("--provider", default=None, help="LLM provider: deepseek | openai | ollama | auto")
    a.add_argument("--model", default=None, help="LLM model id override")
    a.add_argument("--output-dir", default=None, help="Directory for arena results")
    a.add_argument("--baseline", default=None, help="Baseline latest.json to compare against")
    a.add_argument("--skip-llm", action="store_true", help="Skip LLM baselines and mark them unavailable")
    a.add_argument("--extended", action="store_true", help="Include extended MORI 2.0 goals")
    a.add_argument("--notes", default="", help="Free-text note stored with the results")
    a.add_argument("--json", action="store_true", help="Print the full JSON result to stdout")
    a.set_defaults(func=_cmd_arena)

    vc = sub.add_parser("verify-certificate", help="Standalone verification of a signed certificate envelope or legacy artifact")
    vc.add_argument("path", help="Path to a JSON certificate document")
    vc.add_argument("--require-signature", action="store_true", help="Reject unsigned legacy artifacts")
    vc.add_argument("--trusted-key", action="append", default=[], help="Path to a trusted public key PEM (repeatable)")
    vc.add_argument("--revalidate", action="store_true", help="Re-execute the certified plan in a fresh isolated worker")
    vc.add_argument("--as-of", default=None, help="ISO timestamp to evaluate expiry against")
    vc.add_argument("--json", action="store_true", help="Print full JSON verification result")
    vc.set_defaults(func=_cmd_verify_certificate)

    kg = sub.add_parser("keygen", help="Create or inspect local Ed25519 signing keys")
    kg.add_argument("--key-id", default="mori-default")
    kg.add_argument("--list", action="store_true", help="List public key metadata")
    kg.add_argument("--export-public-key", default=None, help="Write the public key PEM to a file")
    kg.add_argument("--json", action="store_true")
    kg.set_defaults(func=_cmd_keygen)

    rk = sub.add_parser("revoke-key", help="Revoke a signing key")
    rk.add_argument("key_id")
    rk.add_argument("--reason", default="revoked by operator")
    rk.add_argument("--actor", default="cli")
    rk.set_defaults(func=_cmd_revoke_key)

    ek = sub.add_parser("expire-key", help="Set or clear a signing key expiry")
    ek.add_argument("key_id")
    ek.add_argument("not_after", nargs="?", default=None)
    ek.set_defaults(func=_cmd_expire_key)

    inv = sub.add_parser("invent", help="Attempt bounded component invention (ACIE)")
    inv.add_argument("request", help="Natural-language component request")
    inv.add_argument("--json", action="store_true")
    inv.add_argument("--no-persist", action="store_true")
    inv.set_defaults(func=_cmd_invent)

    uni = sub.add_parser("universal", help="Run the universal natural-language discovery pipeline")
    uni.add_argument("request", help="Natural-language objective")
    uni.add_argument("--exclude", action="append", default=[])
    uni.add_argument("--local", action="store_true", help="Deterministic local interpretation only")
    uni.add_argument("--json", action="store_true")
    uni.set_defaults(func=_cmd_universal)

    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
