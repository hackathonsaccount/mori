"""Extended benchmark goals: accounts-payable duplicate payment audit."""

from __future__ import annotations

import csv
import datetime as _dt
import io
import re
from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from .extended_base import GoalSpec, plan_of

DOMAIN = "audit"

_INT_RE = re.compile(r"^-?(0|[1-9]\d*)$")
_FLOAT_RE = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?$")
_SUFFIXES = {
    "inc", "incorporated", "llc", "ltd", "limited", "co", "company", "corp",
    "corporation", "plc", "gmbh", "sa", "ag", "pllc", "lp", "llp",
}
_PLACEHOLDER_INVOICES = {"", "NA", "NONE", "NULL", "TBD", "UNKNOWN", "NIL"}


# ---------------------------------------------------------------------------
# Independent reference oracles
# ---------------------------------------------------------------------------


def _coerce_cell(cell: str) -> Any:
    s = cell.strip()
    if s == "":
        return None
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


def _parse_csv(raw: dict[str, Any]) -> dict[str, Any]:
    reader = csv.reader(io.StringIO(str(raw.get("text"))))
    header = next(reader)
    columns = [h.strip() for h in header]
    rows: list[dict[str, Any]] = []
    for raw_row in reader:
        if not raw_row or all(c.strip() == "" for c in raw_row):
            continue
        rows.append({col: _coerce_cell(cell) for col, cell in zip(columns, raw_row)})
    return {
        "columns": columns,
        "rows": rows,
        "n_rows": len(rows),
        "n_cols": len(columns),
        "source": raw.get("filename", "input.csv"),
    }


def _pick(columns: list[str], options: tuple[str, ...]) -> str:
    lookup = {c.strip().lower(): c for c in columns}
    for opt in options:
        if opt in lookup:
            return lookup[opt]
    raise KeyError(options)


def _canonical_vendor(raw: str) -> str:
    s = str(raw).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    tokens = [t for t in re.sub(r"\s+", " ", s).strip().split(" ") if t]
    while tokens and tokens[0] == "the":
        tokens = tokens[1:]
    while len(tokens) > 1 and tokens[-1] in _SUFFIXES:
        tokens = tokens[:-1]
    return " ".join(tokens)


def _canonical_invoice(raw: Any) -> str | None:
    if raw is None:
        return None
    s = re.sub(r"[^A-Z0-9]", "", str(raw).upper())
    if s in _PLACEHOLDER_INVOICES:
        return None
    return s


def policy_ref(raw: dict[str, Any]) -> dict[str, Any]:
    window = raw.get("window_days", 10)
    threshold = float(raw.get("name_similarity_threshold", 0.84))
    tol = float(raw.get("amount_tolerance_pct", 0.5))
    return {
        "policy": {
            "window_days": int(window),
            "name_similarity_threshold": threshold,
            "amount_tolerance_pct": tol,
            "allow_missing_invoice_rule": bool(raw.get("allow_missing_invoice_rule", True)),
            "currency": (raw.get("currency") or "USD").upper(),
        }
    }


def normalize_ledger_ref(table: dict[str, Any]) -> dict[str, Any]:
    columns = [str(c) for c in table.get("columns") or []]
    c_id = _pick(columns, ("payment_id", "id", "payment"))
    c_date = _pick(columns, ("date", "payment_date"))
    c_vendor = _pick(columns, ("vendor", "supplier", "payee"))
    c_invoice = _pick(columns, ("invoice_no", "invoice", "invoice_number"))
    c_amount = _pick(columns, ("amount", "amount_usd", "value"))
    c_currency = _pick(columns, ("currency", "ccy"))
    c_status = _pick(columns, ("status", "payment_status"))
    payments: list[dict[str, Any]] = []
    for row in table.get("rows") or []:
        pid = str(row.get(c_id)).strip()
        d = _dt.date.fromisoformat(str(row.get(c_date)).strip().replace("/", "-"))
        vendor_raw = str(row.get(c_vendor) or "").strip()
        amount = float(row.get(c_amount))
        currency = str(row.get(c_currency) or "").strip().upper()
        status = str(row.get(c_status) or "").strip().lower()
        payments.append(
            {
                "payment_id": pid,
                "date": d.isoformat(),
                "date_ordinal": d.toordinal(),
                "vendor_raw": vendor_raw,
                "vendor_norm": _canonical_vendor(vendor_raw),
                "invoice_raw": row.get(c_invoice),
                "invoice_norm": _canonical_invoice(row.get(c_invoice)),
                "amount": round(amount, 2),
                "currency": currency,
                "status": status,
            }
        )
    missing = [p["payment_id"] for p in payments if p["invoice_norm"] is None]
    return {
        "payments": payments,
        "n": len(payments),
        "missing_invoice_ids": missing,
        "normalization": "lowercase/punctuation-stripped vendor with legal suffixes removed; uppercase alphanumeric invoice; placeholder invoices -> null",
    }


def pairs_ref(ledger: dict[str, Any]) -> dict[str, Any]:
    payments = list(ledger.get("payments") or [])
    pairs: list[dict[str, Any]] = []
    n = len(payments)
    for i in range(n):
        a = payments[i]
        ta = a["vendor_norm"].split(" ")[0] if a["vendor_norm"] else ""
        for j in range(i + 1, n):
            b = payments[j]
            tb = b["vendor_norm"].split(" ")[0] if b["vendor_norm"] else ""
            same_prefix = len(ta) >= 3 and len(tb) >= 3 and ta[:4] == tb[:4]
            near_amount = abs(a["amount"] - b["amount"]) <= 0.02 * max(a["amount"], b["amount"]) + 1e-9
            same_invoice = a["invoice_norm"] is not None and a["invoice_norm"] == b["invoice_norm"]
            if ta == tb or same_prefix or same_invoice or near_amount:
                pairs.append({"i": i, "j": j, "a": a["payment_id"], "b": b["payment_id"]})
    return {"pairs": pairs, "n_pairs": len(pairs), "n_payments": n}


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _norm_similarity(a: str, b: str) -> float:
    if not a and not b:
        return 1.0
    m = max(len(a), len(b))
    if m == 0:
        return 1.0
    return 1.0 - _levenshtein(a, b) / m


def score_ref(ledger: dict[str, Any], policy: dict[str, Any], pairs: dict[str, Any]) -> dict[str, Any]:
    payments = list(ledger.get("payments") or [])
    scored: list[dict[str, Any]] = []
    for pair in pairs.get("pairs") or []:
        a, b = payments[int(pair["i"])], payments[int(pair["j"])]
        v_sim = _norm_similarity(a["vendor_norm"], b["vendor_norm"])
        date_delta = abs(a["date_ordinal"] - b["date_ordinal"])
        denom = max(a["amount"], b["amount"])
        amt_delta_pct = abs(a["amount"] - b["amount"]) / denom * 100.0 if denom > 0 else 0.0
        invoice_match = a["invoice_norm"] is not None and a["invoice_norm"] == b["invoice_norm"]
        missing = a["invoice_norm"] is None or b["invoice_norm"] is None
        scored.append(
            {
                "a": a["payment_id"],
                "b": b["payment_id"],
                "vendor_similarity": round(float(v_sim), 8),
                "date_delta_days": int(date_delta),
                "amount_delta_pct": round(float(amt_delta_pct), 6),
                "invoice_match": bool(invoice_match),
                "either_invoice_missing": bool(missing),
                "same_currency": a["currency"] == b["currency"],
                "within_window": date_delta <= int(policy["window_days"]),
                "within_amount_tolerance": amt_delta_pct <= float(policy["amount_tolerance_pct"]) + 1e-9,
                "vendor_similarity_ok": v_sim + 1e-12 >= float(policy["name_similarity_threshold"]),
            }
        )
    return {"pairs": scored, "n_scored": len(scored), "nodes": [p["payment_id"] for p in payments]}


def classify_ref(scored: dict[str, Any], policy: dict[str, Any]) -> dict[str, Any]:
    nodes = list(scored.get("nodes") or [])
    edges: list[list[str]] = []
    evidence: list[dict[str, Any]] = []
    for p in scored.get("pairs") or []:
        if not p.get("same_currency"):
            continue
        if not (p.get("vendor_similarity_ok") and p.get("vendor_similarity", 0) + 1e-12 >= float(policy["name_similarity_threshold"])):
            continue
        tol = float(policy["amount_tolerance_pct"]) + 1e-9
        window = int(policy["window_days"])
        strong = bool(p.get("invoice_match")) and float(p.get("amount_delta_pct", 1e9)) <= tol
        weak = (
            bool(policy.get("allow_missing_invoice_rule", True))
            and bool(p.get("either_invoice_missing"))
            and int(p.get("date_delta_days", 10**9)) <= window
            and float(p.get("amount_delta_pct", 1e9)) <= tol
        )
        if strong or weak:
            edges.append([p["a"], p["b"]])
            evidence.append(
                {
                    "a": p["a"],
                    "b": p["b"],
                    "rule": "same_invoice" if strong else "missing_invoice_plus_window",
                    "vendor_similarity": p.get("vendor_similarity"),
                    "date_delta_days": p.get("date_delta_days"),
                    "amount_delta_pct": p.get("amount_delta_pct"),
                }
            )
    return {"nodes": nodes, "edges": edges, "evidence": evidence, "n_edges": len(edges)}


def components_ref(graph: dict[str, Any]) -> dict[str, Any]:
    nodes = list(graph.get("nodes") or [])
    parent = {n: n for n in nodes}
    rank = {n: 0 for n in nodes}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if rank[ra] < rank[rb]:
            ra, rb = rb, ra
        parent[rb] = ra
        if rank[ra] == rank[rb]:
            rank[ra] += 1

    for edge in graph.get("edges") or []:
        union(str(edge[0]), str(edge[1]))
    by_root: dict[str, list[str]] = {}
    for n in nodes:
        by_root.setdefault(find(n), []).append(n)
    groups = sorted(by_root.values(), key=lambda g: nodes.index(g[0]))
    return {
        "groups": groups,
        "n_components": len(groups),
        "n_nodes": len(nodes),
        "n_edges": len(graph.get("edges") or []),
        "edges": list(graph.get("edges") or []),
    }


def report_ref(comps: dict[str, Any], ledger: dict[str, Any]) -> dict[str, Any]:
    by_id = {p["payment_id"]: p for p in ledger.get("payments") or []}
    groups_out: list[dict[str, Any]] = []
    total_recoverable = 0.0
    for group in comps.get("groups") or []:
        if len(group) < 2:
            continue
        rows = [by_id[pid] for pid in group]
        rows.sort(key=lambda p: (p["date_ordinal"], p["payment_id"]))
        retained = rows[0]
        recoverable = round(sum(float(r["amount"]) for r in rows[1:]), 2)
        total_recoverable += recoverable
        groups_out.append(
            {
                "payment_ids": [r["payment_id"] for r in rows],
                "size": len(rows),
                "vendor": rows[0]["vendor_norm"],
                "retained_payment_id": retained["payment_id"],
                "retained_date": retained["date"],
                "total_amount": round(sum(float(r["amount"]) for r in rows), 2),
                "recoverable_amount": recoverable,
                "members": [
                    {
                        "payment_id": r["payment_id"],
                        "date": r["date"],
                        "vendor": r["vendor_raw"],
                        "invoice_no": r["invoice_raw"],
                        "amount": r["amount"],
                        "status": r["status"],
                    }
                    for r in rows
                ],
                "rationale": "connected by policy-qualified duplicate evidence; earliest payment retained",
            }
        )
    groups_out.sort(key=lambda g: g["payment_ids"][0])
    report = {
        "suspect_groups": groups_out,
        "n_groups": len(groups_out),
        "flagged_payment_ids": sorted({pid for g in groups_out for pid in g["payment_ids"]}),
        "total_recoverable": round(total_recoverable, 2),
        "currency": "mixed" if len({by_id[p]["currency"] for g in groups_out for p in g["payment_ids"]}) > 1 else "USD",
        "method": "policy-qualified duplicate links + connected components",
        "limitations": [
            "recoverable amount assumes the earliest payment in each group is legitimate",
            "the audit flags evidence-linked clusters, not proven fraud",
        ],
    }
    return report


# ---- composite oracles keyed by goal inputs -------------------------------


def policy_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    return policy_ref(inputs["policy"])


def ledger_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    return {"ledger": normalize_ledger_ref(_parse_csv(inputs["ledger"]))}


def pairs_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    ledger = normalize_ledger_ref(_parse_csv(inputs["ledger"]))
    return {"pairs": pairs_ref(ledger)}


def _ledger_policy(inputs: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    ledger = normalize_ledger_ref(_parse_csv(inputs["ledger"]))
    policy = policy_ref(inputs["policy"])["policy"]
    return ledger, policy


def scored_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    ledger, policy = _ledger_policy(inputs)
    pairs = pairs_ref(ledger)
    return {"scored": score_ref(ledger, policy, pairs)}


def graph_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    ledger, policy = _ledger_policy(inputs)
    pairs = pairs_ref(ledger)
    scored = score_ref(ledger, policy, pairs)
    return {"graph": classify_ref(scored, policy)}


def report_goal_ref(inputs: dict[str, Any]) -> dict[str, Any]:
    ledger, policy = _ledger_policy(inputs)
    pairs = pairs_ref(ledger)
    scored = score_ref(ledger, policy, pairs)
    graph = classify_ref(scored, policy)
    comps = components_ref(graph)
    return {"report": report_ref(comps, ledger)}


# ---------------------------------------------------------------------------
# Deterministic ledger/policy generators
# ---------------------------------------------------------------------------

_BASE_DATE = _dt.date(2024, 3, 1)


def _raw_ledger_csv(suite: str, variant: int, seed: int) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    day_shift = variant % 3

    # (day_offset, vendor, invoice, amount, currency, status)
    payments: list[list[Any]] = []

    # Group A: strong same-invoice duplicate (survives every policy).
    amt_a = round(1200.0 + 10.0 * (variant % 4), 2)
    payments.append([10, "Acme Supply Inc.", "INV-9001", amt_a, "USD", "paid"])
    payments.append([11 + day_shift, "The Acme Supply LLC", "INV-9001", amt_a, "USD", "paid"])

    # Group B: chain through a missing-invoice resubmission.
    amt_b = round(840.0 + 5.0 * (variant % 3), 2)
    payments.append([20, "Globex & Partners Ltd", "INV-7777", amt_b, "USD", "paid"])
    payments.append([22 + (variant % 2), "Globex and Partners LLC", "N/A", amt_b, "USD", "pending"])
    payments.append([27 + (variant % 2), "GLOBEX AND PARTNERS CORP", "INV-7780", amt_b, "USD", "paid"])

    # Noise C: same vendor prefix, both invoices present, amount gap above tolerance.
    payments.append([30, "Initech LLC", "INV-4100", 310.0, "USD", "paid"])
    payments.append([32, "INITECH CORP", "INV-4101", 435.0, "USD", "paid"])

    # Noise D/E: currency mismatch blocks otherwise exact duplicates.
    amt_e = round(520.0 + 3.0 * (variant % 2), 2)
    payments.append([40, "Stark Industries Ltd", "INV-5500", amt_e, "USD", "paid"])
    payments.append([40, "Stark Industries Inc", "INV-5500", amt_e, "EUR", "paid"])

    # Singleton noise.
    payments.append([45 + day_shift, "Wayne Enterprises Inc", "INV-6100", 990.0, "USD", "pending"])
    payments.append([50, "Umbrella Corporation", "TBD", round(150.0 + float(rng.uniform(0, 5)), 2), "USD", "paid"])

    if suite == "adversarial":
        # Near-vendor variant outside tight thresholds; exercises similarity scoring only.
        payments.append([12, "Acme Suplly Incorporated", "INV-9099", round(amt_a * 1.2, 2), "USD", "paid"])

    order = list(range(len(payments)))
    if suite in ("heldout", "adversarial") and variant % 2 == 1:
        order = rng.permutation(len(payments)).tolist()

    alias = suite == "adversarial" and variant % 2 == 0
    if alias:
        header = ["id", "payment_date", "supplier", "invoice", "amount_usd", "ccy", "payment_status"]
    else:
        header = ["payment_id", "date", "vendor", "invoice_no", "amount", "currency", "status"]

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(header)
    for k, idx in enumerate(order):
        day, vendor, invoice, amount, currency, status = payments[idx]
        d = (_BASE_DATE + _dt.timedelta(days=int(day))).isoformat()
        pid = f"PAY-{idx + 1:03d}-{variant + 1}{k}"
        # Keep ids stable but unique regardless of shuffle.
        pid = f"PAY-{idx + 1:03d}"
        writer.writerow([pid, d, vendor, invoice, f"{amount:.2f}", currency, status])
    return {
        "text": buf.getvalue(),
        "filename": f"{suite}_{variant}_ledger.csv",
    }


def _raw_policy(suite: str, variant: int) -> dict[str, Any]:
    if suite == "development":
        if variant % 2 == 0:
            return {"budget_usd": 0, "window_days": 10}  # unknown keys ignored; defaults fill rest
        return {
            "window_days": 10,
            "name_similarity_threshold": 0.84,
            "amount_tolerance_pct": 0.5,
            "allow_missing_invoice_rule": True,
        }
    if suite == "public":
        return {
            "window_days": 7,
            "name_similarity_threshold": 0.85,
            "amount_tolerance_pct": 0.5,
            "allow_missing_invoice_rule": True,
            "currency": "USD",
        }
    if suite == "heldout":
        return {
            "window_days": 5,
            "name_similarity_threshold": 0.90,
            "amount_tolerance_pct": 0.5,
            "allow_missing_invoice_rule": True,
            "currency": "usd",
        }
    # adversarial: tight, explicitly disabled and boundary policies
    if variant % 2 == 0:
        return {
            "window_days": 2,
            "name_similarity_threshold": 0.95,
            "amount_tolerance_pct": 0.1,
            "allow_missing_invoice_rule": False,
            "currency": "USD",
        }
    return {
        "window_days": 0,
        "name_similarity_threshold": 1.0,
        "amount_tolerance_pct": 0.0,
        "allow_missing_invoice_rule": True,
        "currency": "USD",
    }


def _gen_policy(suite: str, variant: int, seed: int) -> dict[str, Any]:
    return {
        "inputs": {"policy": _raw_policy(suite, variant)},
        "title": f"Audit policy validation ({suite} #{variant + 1})",
        "notes": "Defaults fill omitted policy fields; explicit thresholds must stay in range.",
    }


def _gen_ledger(suite: str, variant: int, seed: int) -> dict[str, Any]:
    return {
        "inputs": {"ledger": _raw_ledger_csv(suite, variant, seed)},
        "title": f"Payment ledger normalization ({suite} #{variant + 1})",
        "notes": "Vendor suffixes, punctuation, placeholder invoices and alias columns are canonicalised while raw values are preserved.",
    }


def _gen_pairs(suite: str, variant: int, seed: int) -> dict[str, Any]:
    return {
        "inputs": {"ledger": _raw_ledger_csv(suite, variant, seed)},
        "title": f"Candidate payment pair blocking ({suite} #{variant + 1})",
        "notes": "Pairs are blocked by vendor prefix, shared invoice number or near amounts.",
    }


def _gen_ledger_policy(suite: str, variant: int, seed: int):
    return {
        "inputs": {
            "ledger": _raw_ledger_csv(suite, variant, seed),
            "policy": _raw_policy(suite, variant),
        }
    }


def _gen_scored(suite: str, variant: int, seed: int) -> dict[str, Any]:
    built = _gen_ledger_policy(suite, variant, seed)
    built["title"] = f"Payment pair scoring ({suite} #{variant + 1})"
    built["notes"] = "Every blocked pair receives vendor similarity, date/amount deltas and policy flags."
    return built


def _gen_graph(suite: str, variant: int, seed: int) -> dict[str, Any]:
    built = _gen_ledger_policy(suite, variant, seed)
    built["title"] = f"Duplicate policy classification ({suite} #{variant + 1})"
    built["notes"] = "Only same-currency pairs passing vendor similarity and an invoice/amount rule become duplicate links."
    return built


def _gen_report(suite: str, variant: int, seed: int) -> dict[str, Any]:
    built = _gen_ledger_policy(suite, variant, seed)
    built["title"] = f"Duplicate payment audit report ({suite} #{variant + 1})"
    built["notes"] = "Connected suspect groups are ordered by earliest payment; recoverable amount excludes the retained earliest payment."
    return built


# ---------------------------------------------------------------------------
# Goal specs
# ---------------------------------------------------------------------------


def _audit_specs() -> list[GoalSpec]:
    common = dict(family="Audit", domain=DOMAIN, accent="rose")

    def parse_csv_step() -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("csv_parse", "surface", "csv_parse", {"raw": "input:ledger"}, {})

    def normalize_step(src: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("ledger_normalizer", "surface", "ledger_normalizer", {"table": src}, {})

    def policy_step() -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("audit_policy_loader", "surface", "audit_policy_loader", {"policy": "input:policy"}, {})

    def pairs_step(src: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return ("payment_pair_generator", "surface", "payment_pair_generator", {"ledger": src}, {})

    def score_step(pairs: str, ledger: str, policy: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return (
            "payment_pair_scorer",
            "surface",
            "payment_pair_scorer",
            {"pairs": pairs, "ledger": ledger, "policy": policy},
            {},
        )

    def classify_step(scored: str, policy: str) -> tuple[str, str, str, dict[str, str], dict[str, Any]]:
        return (
            "duplicate_policy_classifier",
            "surface",
            "duplicate_policy_classifier",
            {"scored": scored, "policy": policy},
            {},
        )

    return [
        GoalSpec(
            id="audit_policy_parse",
            title="Validate a duplicate-payment audit policy",
            short_title="Audit policy validation",
            question="Is this duplicate-payment policy usable and are its thresholds in range?",
            summary="Validate date window, fuzzy vendor similarity threshold, amount tolerance, missing-invoice rule flag and currency, applying documented defaults.",
            formal_statement="∃ policy ∈ AuditPolicy : RawJSON<AuditPolicyRaw> ⊢ policy, with window >= 0, threshold in (0, 1], tolerance in [0, 5]% and 3+ char currency.",
            stakes="Wrongly parsed thresholds silently change which payments are flagged as duplicates.",
            expected_class="composed",
            inputs=(GoalPort("policy", v.RAW_AUDIT_POLICY),),
            outputs=(GoalPort("policy", v.AUDIT_POLICY, ("audit_policy",)),),
            keywords=("audit policy", "duplicate payment", "threshold", "window", "tolerance"),
            example_prompts=("Validate this duplicate-payment audit policy.",),
            plan=plan_of([policy_step()], {"policy": "n0:policy"}),
            generate=_gen_policy,
            oracle=policy_goal_ref,
            tags=("audit", "ingest"),
            **common,
        ),
        GoalSpec(
            id="ledger_normalize",
            title="Normalise a raw payment ledger into canonical comparable fields",
            short_title="Payment ledger normalization",
            question="Canonicalise vendor names, invoices, dates, amounts and currencies in this raw ledger.",
            summary="Parse the raw CSV ledger, resolve accepted header aliases, canonicalise vendors and invoices, parse dates and preserve raw values plus missing-invoice ids.",
            formal_statement="∃ ledger ∈ NormalizedLedger : RawCSV<LedgerRow> ⊢ ledger, with canonical vendors/invoices, ISO dates, date ordinals, rounded positive amounts and valid currencies.",
            stakes="Duplicate detection depends on matching vendor spelling variants and placeholder invoices without destroying audit evidence.",
            expected_class="composed",
            inputs=(GoalPort("ledger", v.RAW_LEDGER),),
            outputs=(GoalPort("ledger", v.NORMALIZED_LEDGER, ("normalized_payments",)),),
            keywords=("ledger", "normalize", "payments", "vendor", "invoice", "canonical"),
            example_prompts=("Normalise this raw payment ledger for duplicate checks.",),
            plan=plan_of(
                [parse_csv_step(), normalize_step("n0:table")],
                {"ledger": "n1:ledger"},
            ),
            generate=_gen_ledger,
            oracle=ledger_goal_ref,
            tags=("audit", "normalize"),
            **common,
        ),
        GoalSpec(
            id="payment_pair_generate",
            title="Block candidate duplicate payment pairs from a raw ledger",
            short_title="Payment pair blocking",
            question="Which payment pairs are plausible duplicates by vendor prefix, invoice or near amount?",
            summary="Normalise the raw ledger, then enumerate unordered candidate pairs sharing a vendor prefix, invoice number or near amount, with i < j.",
            formal_statement="∃ pairs ∈ PaymentPairs : RawCSV<LedgerRow> ⊢ pairs, with every pair i < j matching a blocking key and no qualifying pair omitted.",
            stakes="Complete blocking keeps duplicate detection tractable without missing recoverable payments.",
            expected_class="composed",
            inputs=(GoalPort("ledger", v.RAW_LEDGER),),
            outputs=(GoalPort("pairs", v.PAYMENT_PAIRS, ("blocked_pairs",)),),
            keywords=("payment pairs", "blocking", "duplicate", "candidate", "ledger"),
            example_prompts=("Generate candidate duplicate payment pairs from this ledger.",),
            plan=plan_of(
                [parse_csv_step(), normalize_step("n0:table"), pairs_step("n1:ledger")],
                {"pairs": "n2:pairs"},
            ),
            generate=_gen_pairs,
            oracle=pairs_goal_ref,
            tags=("audit", "blocking"),
            **common,
        ),
        GoalSpec(
            id="payment_pair_score",
            title="Score candidate payment pairs against an audit policy",
            short_title="Payment pair scoring",
            question="How similar are each candidate payment pair's vendor, date, amount and invoice fields?",
            summary="From a raw ledger and raw policy, normalise both, generate blocked pairs and compute vendor edit similarity, date/amount deltas and policy comparison flags.",
            formal_statement="∃ scored ∈ ScoredPaymentPairs : RawCSV<LedgerRow> + RawJSON<AuditPolicyRaw> ⊢ scored, with every metric derived from normalised ledger values and policy thresholds.",
            stakes="Pair-level evidence is the auditable basis for every duplicate link and decision.",
            expected_class="composed",
            inputs=(
                GoalPort("ledger", v.RAW_LEDGER),
                GoalPort("policy", v.RAW_AUDIT_POLICY),
            ),
            outputs=(GoalPort("scored", v.SCORED_PAIRS, ("pair_evidence",)),),
            keywords=("payment scoring", "similarity", "amount tolerance", "date window", "audit"),
            example_prompts=("Score each candidate payment pair against this audit policy.",),
            plan=plan_of(
                [
                    parse_csv_step(),
                    normalize_step("n0:table"),
                    policy_step(),
                    pairs_step("n1:ledger"),
                    score_step("n3:pairs", "n1:ledger", "n2:policy"),
                ],
                {"scored": "n4:scored"},
            ),
            generate=_gen_scored,
            oracle=scored_goal_ref,
            tags=("audit", "scoring"),
            **common,
        ),
        GoalSpec(
            id="duplicate_policy_classifier",
            title="Classify duplicate payment links under an explicit audit policy",
            short_title="Duplicate policy classifier",
            question="Which payment pairs satisfy the policy's duplicate rules and should be linked?",
            summary="Normalise the ledger and policy, score blocked pairs and link same-currency pairs that pass vendor similarity plus either same-invoice or missing-invoice-within-window rules.",
            formal_statement="∃ graph ∈ UndirectedGraph<Payment> : RawCSV<LedgerRow> + RawJSON<AuditPolicyRaw> ⊢ graph, with every edge carrying evidence and a rule label and no cross-currency edges.",
            stakes="Policy-directed links make duplicate accusations explicit, inspectable and consistent.",
            expected_class="composed",
            inputs=(
                GoalPort("ledger", v.RAW_LEDGER),
                GoalPort("policy", v.RAW_AUDIT_POLICY),
            ),
            outputs=(GoalPort("graph", v.PAYMENT_GRAPH, ("duplicate_link_graph",)),),
            keywords=("duplicate policy", "classify", "link", "payments", "audit", "rule"),
            example_prompts=("Link payment pairs that satisfy this duplicate policy.",),
            plan=plan_of(
                [
                    parse_csv_step(),
                    normalize_step("n0:table"),
                    policy_step(),
                    pairs_step("n1:ledger"),
                    score_step("n3:pairs", "n1:ledger", "n2:policy"),
                    classify_step("n4:scored", "n2:policy"),
                ],
                {"graph": "n5:graph"},
            ),
            generate=_gen_graph,
            oracle=graph_goal_ref,
            tags=("audit", "policy"),
            **common,
        ),
        GoalSpec(
            id="compose_audit_report",
            title="Compose a duplicate-payment recovery report from a raw ledger and policy",
            short_title="Duplicate payment audit report",
            question="Which suspect payment groups can be flagged and how much is recoverable if the earliest payment is legitimate?",
            summary="Run the full normalisation, scoring, classification and connected-components pipeline, then report groups sorted by earliest payment with retained payment, members and recoverable totals.",
            formal_statement="∃ report ∈ AuditReport<Payments> : RawCSV<LedgerRow> + RawJSON<AuditPolicyRaw> ⊢ report, with singleton groups omitted, groups sorted by first payment id and recoverable = sum after earliest retained.",
            stakes="Recovery teams need auditable grouped evidence and a conservative recoverable amount, not raw links or unverified claims.",
            expected_class="composed",
            inputs=(
                GoalPort("ledger", v.RAW_LEDGER),
                GoalPort("policy", v.RAW_AUDIT_POLICY),
            ),
            outputs=(GoalPort("report", v.AUDIT_REPORT, ("audit_report",)),),
            keywords=("audit report", "recoverable", "duplicate payments", "suspect groups", "recovery"),
            example_prompts=("Produce a duplicate-payment recovery report for this ledger and policy.",),
            plan=plan_of(
                [
                    parse_csv_step(),
                    normalize_step("n0:table"),
                    policy_step(),
                    pairs_step("n1:ledger"),
                    score_step("n3:pairs", "n1:ledger", "n2:policy"),
                    classify_step("n4:scored", "n2:policy"),
                    (
                        "union_find_components",
                        "surface",
                        "union_find_components",
                        {"graph": "n5:graph"},
                        {},
                    ),
                    (
                        "compose_audit_report",
                        "surface",
                        "compose_audit_report",
                        {"components": "n6:components", "ledger": "n1:ledger"},
                        {},
                    ),
                ],
                {"report": "n7:report"},
            ),
            generate=_gen_report,
            oracle=report_goal_ref,
            tags=("audit", "report"),
            **common,
        ),
    ]


SPECS: list[GoalSpec] = _audit_specs()

__all__ = [
    "SPECS",
    "policy_ref",
    "normalize_ledger_ref",
    "pairs_ref",
    "score_ref",
    "classify_ref",
    "components_ref",
    "report_ref",
]
