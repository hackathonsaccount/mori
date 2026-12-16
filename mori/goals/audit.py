"""Goal family: duplicate vendor-payment recovery from a messy accounts-payable ledger."""

from __future__ import annotations

import copy
import csv
import datetime as dt
import io
import math
import re
from typing import Any

import numpy as np

from .. import vocab as v
from ..planner import GoalPort
from .base import CaseCheck, Goal, TestCase, check

# ---------------------------------------------------------------------------
# Independent reference helpers (generator + validator; separate from components)
# ---------------------------------------------------------------------------

SUFFIXES = {"inc", "incorporated", "llc", "ltd", "limited", "co", "company", "corp", "corporation", "plc", "gmbh", "sa", "ag", "pllc", "lp", "llp"}
PLACEHOLDER_INVOICES = {"", "NA", "NONE", "NULL", "TBD", "UNKNOWN", "NIL"}

VENDOR_POOL = [
    "Acme Supply",
    "Northwind Logistics",
    "Blue Harbor Foods",
    "Meridian Office Group",
    "Cobalt Analytics",
    "Summit Paper",
    "Harbor Freight",
    "Ridgeway Catering",
    "Juniper Labs",
    "Silverline Electric",
    "Oakwood Medical",
    "Lakeshore Print",
    "Copperfield Tools",
    "Brightwater Textiles",
    "Kestrel Security",
    "Marlow & Sons",
]


def norm_vendor(raw: str) -> str:
    s = str(raw).lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    tokens = [t for t in re.sub(r"\s+", " ", s).strip().split(" ") if t]
    while tokens and tokens[0] == "the":
        tokens = tokens[1:]
    while len(tokens) > 1 and tokens[-1] in SUFFIXES:
        tokens = tokens[:-1]
    return " ".join(tokens)


def norm_invoice(raw: Any) -> str | None:
    if raw is None:
        return None
    s = re.sub(r"[^A-Z0-9]", "", str(raw).upper())
    return None if s in PLACEHOLDER_INVOICES else s


def levenshtein(a: str, b: str) -> int:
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


def vendor_sim(a: str, b: str) -> float:
    m = max(len(a), len(b))
    return 1.0 if m == 0 else 1.0 - levenshtein(a, b) / m


def norm_date(raw: str) -> dt.date:
    return dt.date.fromisoformat(str(raw).strip())


def parse_ledger_csv(text: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(text))
    rows = []
    for row in reader:
        rows.append(
            {
                "payment_id": str(row["payment_id"]).strip(),
                "date": str(row["date"]).strip(),
                "vendor": str(row["vendor"]).strip(),
                "invoice_no": (row["invoice_no"] if row.get("invoice_no") not in (None, "") else None),
                "amount": round(float(row["amount"]), 2),
                "currency": str(row["currency"]).strip().upper(),
                "status": str(row.get("status") or "").strip().lower(),
            }
        )
    return rows


def parse_policy(obj: dict[str, Any]) -> dict[str, Any]:
    return {
        "window_days": int(obj.get("window_days", 10)),
        "name_similarity_threshold": float(obj.get("name_similarity_threshold", 0.84)),
        "amount_tolerance_pct": float(obj.get("amount_tolerance_pct", 0.5)),
        "allow_missing_invoice_rule": bool(obj.get("allow_missing_invoice_rule", True)),
        "currency": str(obj.get("currency", "USD")).upper(),
    }


def pair_policy_edge(a: dict[str, Any], b: dict[str, Any], policy: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    va, vb = norm_vendor(a["vendor"]), norm_vendor(b["vendor"])
    sim = vendor_sim(va, vb)
    ia, ib = norm_invoice(a["invoice_no"]), norm_invoice(b["invoice_no"])
    da, db = norm_date(a["date"]), norm_date(b["date"])
    days = abs((da - db).days)
    amt_delta = abs(a["amount"] - b["amount"]) / max(a["amount"], b["amount"]) * 100.0
    same_ccy = a["currency"].upper() == b["currency"].upper()
    tol = policy["amount_tolerance_pct"]
    window = policy["window_days"]
    invoice_match = ia is not None and ia == ib
    missing = ia is None or ib is None
    strong = invoice_match and amt_delta <= tol + 1e-9
    weak = bool(policy["allow_missing_invoice_rule"]) and missing and days <= window and amt_delta <= tol + 1e-9
    edge = same_ccy and sim + 1e-12 >= policy["name_similarity_threshold"] and (strong or weak)
    return edge, {
        "vendor_sim": sim,
        "date_days": days,
        "amount_delta_pct": amt_delta,
        "invoice_match": invoice_match,
        "missing_invoice": missing,
        "same_currency": same_ccy,
        "rule": "same_invoice" if strong else ("missing_invoice_plus_window" if weak else None),
    }


def policy_groups(rows: list[dict[str, Any]], policy: dict[str, Any]) -> list[list[str]]:
    parent = {r["payment_id"]: r["payment_id"] for r in rows}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            edge, _ = pair_policy_edge(rows[i], rows[j], policy)
            if edge:
                ra, rb = find(rows[i]["payment_id"]), find(rows[j]["payment_id"])
                if ra != rb:
                    parent[rb] = ra
    groups: dict[str, list[str]] = {}
    for r in rows:
        groups.setdefault(find(r["payment_id"]), []).append(r["payment_id"])
    out = []
    for g in groups.values():
        if len(g) >= 2:
            members = [next(r for r in rows if r["payment_id"] == pid) for pid in g]
            members.sort(key=lambda r: (norm_date(r["date"]), r["payment_id"]))
            out.append([m["payment_id"] for m in members])
    out.sort(key=lambda g: g[0])
    return out


def recoverable_of_group(ids: list[str], rows_by_id: dict[str, dict[str, Any]]) -> tuple[str, float]:
    members = sorted((rows_by_id[i] for i in ids), key=lambda r: (norm_date(r["date"]), r["payment_id"]))
    retained = members[0]["payment_id"]
    return retained, round(sum(float(m["amount"]) for m in members[1:]), 2)


# ---------------------------------------------------------------------------
# Ledger generator
# ---------------------------------------------------------------------------

DATE_BASE = dt.date(2026, 3, 2)


def _typo(name: str) -> str:
    words = name.split(" ")
    idx = int(np.argmax([len(w) for w in words]))
    word = words[idx]
    if len(word) >= 5:
        cut = len(word) // 2
        mutated = word[:cut] + word[cut + 1 :] if word[cut - 1] == word[cut] else word[:cut - 1] + word[cut:]
    else:
        mutated = word[:-1] + word[-1] * 2
    if mutated == word:
        mutated = word[:-1]
    words[idx] = mutated
    return " ".join(words)


def _iso(day: dt.date) -> str:
    return day.isoformat()


def build_ledger(sc: dict[str, Any]) -> tuple[list[dict[str, Any]], list[list[str]]]:
    rng = np.random.default_rng(int(sc["seed"]))
    pool = [VENDOR_POOL[i] for i in rng.permutation(len(VENDOR_POOL))]
    date_cursor = DATE_BASE + dt.timedelta(days=int(sc.get("day_offset", 0)))
    next_id = 1001 + int(sc.get("id_offset", 0))
    rows: list[dict[str, Any]] = []

    def add(day: dt.date, vendor: str, invoice: Any, amount: float, currency: str = "USD", status: str = "paid") -> str:
        nonlocal next_id
        pid = f"PMT-{next_id}"
        next_id += int(rng.integers(1, 4))
        rows.append(
            {
                "payment_id": pid,
                "date": _iso(day),
                "vendor": vendor,
                "invoice_no": "" if invoice is None else str(invoice),
                "amount": round(float(amount), 2),
                "currency": currency,
                "status": status,
            }
        )
        return pid

    designated: list[list[str]] = []
    bg_invoice = 7000 + int(sc.get("id_offset", 0)) * 10

    # --- Group A: fuzzy vendor + missing invoice pair --------------------------
    for k in range(int(sc.get("n_fuzzy", 1))):
        name = pool.pop()
        amt1 = round(float(rng.uniform(700, 5200)), 2)
        delta = float(rng.choice([0.0018, 0.0031, 0.0042]))
        amt2 = round(amt1 * (1.0 + delta), 2)
        v1 = name + ", Inc."
        v2 = _typo(name) + " LLC"
        d1 = date_cursor + dt.timedelta(days=int(rng.integers(0, 9)))
        d2 = d1 + dt.timedelta(days=int(rng.integers(1, 5)))
        inv1 = str(rng.choice(["", "N/A", "TBD"]))
        inv2: Any = "" if k % 2 == 0 else f"INV-{int(rng.integers(4000, 4999))}"
        p1 = add(d1, v1, inv1, amt1)
        p2 = add(d2, v2, inv2, amt2, status="paid")
        designated.append([p1, p2])

    # --- Group B: same invoice re-keyed variant --------------------------------
    for k in range(int(sc.get("n_same_invoice", 1))):
        name = pool.pop()
        amt1 = round(float(rng.uniform(400, 4200)), 2)
        if sc.get("exact_invoice_trap", True) and k == 0:
            amt2 = amt1
            v1, v2 = name + " Ltd.", name.upper() + ", Inc."
        else:
            amt2 = round(amt1 * (1.0 + float(rng.choice([0.0019, 0.0038]))), 2)
            v1, v2 = name + " Corp.", _typo(name) + " Company"
        inv_num = int(rng.integers(5000, 6999))
        inv_a = f"INV-{inv_num}"
        inv_b = f"inv {inv_num}" if k % 2 == 0 else f"INV{inv_num}"
        d1 = date_cursor + dt.timedelta(days=int(rng.integers(0, 12)))
        d2 = d1 + dt.timedelta(days=int(rng.integers(0, 5)))
        p1 = add(d1, v1, inv_a, amt1)
        p2 = add(d2, v2, inv_b, amt2, status="approved")
        designated.append([p1, p2])

    # --- Group C: transitive missing-invoice chain ----------------------------
    for k in range(int(sc.get("n_chain", 1))):
        name = pool.pop()
        m = round(float(rng.uniform(1400, 6200)), 2)
        a1 = round(m * 1.0042, 2)
        a2 = m
        a3 = round(m * 0.9958, 2)
        d1 = date_cursor + dt.timedelta(days=int(rng.integers(0, 8)))
        d2 = d1 + dt.timedelta(days=2)
        d3 = d1 + dt.timedelta(days=4)
        variants = [name + ", Inc.", _typo(name), name + " LLC"]
        placeholders = ["", "N/A", ""]
        p1 = add(d1, variants[0], placeholders[0], a1)
        p2 = add(d2, variants[1], placeholders[1], a2)
        p3 = add(d3, variants[2], placeholders[2], a3)
        designated.append([p1, p2, p3])

    # --- Group D: same invoice, amount just inside tolerance -------------------
    for k in range(int(sc.get("n_inexact_invoice", 0))):
        name = pool.pop()
        amt1 = round(float(rng.uniform(900, 7800)), 2)
        amt2 = round(amt1 * 1.0031, 2)
        inv = f"INV-{int(rng.integers(7000, 7999))}"
        d1 = date_cursor + dt.timedelta(days=int(rng.integers(0, 14)))
        d2 = d1 + dt.timedelta(days=int(rng.integers(1, 6)))
        p1 = add(d1, name + " Company", inv, amt1)
        p2 = add(d2, _typo(name) + " Inc.", inv.lower(), amt2)
        designated.append([p1, p2])

    # --- Distractors -----------------------------------------------------------
    # (1) recurring same-amount vendor, invoices present & distinct, 30 days apart
    name = pool.pop()
    rec_day = date_cursor + dt.timedelta(days=int(rng.integers(0, 5)))
    rec_amt = round(float(rng.uniform(600, 3400)), 2)
    add(rec_day, name + ", Inc.", f"INV-{int(rng.integers(8000, 8999))}", rec_amt)
    add(rec_day + dt.timedelta(days=30), name + " LLC", f"INV-{int(rng.integers(9000, 9999))}", rec_amt)

    # (2) same invoice & amount, but vendor names clearly different (similarity < 0.84)
    v_a, v_b = pool.pop(), pool.pop()
    inv_fp = f"INV-{int(rng.integers(1000, 1999))}"
    fp_day = date_cursor + dt.timedelta(days=int(rng.integers(0, 10)))
    fp_amt = round(float(rng.uniform(500, 2500)), 2)
    add(fp_day, v_a, inv_fp, fp_amt)
    add(fp_day + dt.timedelta(days=1), v_b, inv_fp, fp_amt)

    # (3) missing invoice, amount just outside tolerance (0.8%)
    name = pool.pop()
    big_amt = round(float(rng.uniform(1200, 4800)), 2)
    d0 = date_cursor + dt.timedelta(days=int(rng.integers(0, 10)))
    add(d0, name + " Inc.", "", big_amt)
    add(d0 + dt.timedelta(days=2), name + " LLC", "N/A", round(big_amt * 1.008, 2))

    # (4) missing invoice, amount inside tolerance, but 12–14 days apart (> window 10)
    name = pool.pop()
    late_amt = round(float(rng.uniform(900, 3900)), 2)
    d0 = date_cursor + dt.timedelta(days=int(rng.integers(0, 8)))
    add(d0, name, "TBD", late_amt)
    add(d0 + dt.timedelta(days=12), name.upper() + " Inc.", "", round(late_amt * 1.002, 2))

    # (5) same vendor/invoice/amount, different currency
    name = pool.pop()
    fx_amt = round(float(rng.uniform(700, 2800)), 2)
    inv_fx = f"INV-{int(rng.integers(2000, 2999))}"
    d0 = date_cursor + dt.timedelta(days=int(rng.integers(0, 10)))
    add(d0, name + " Inc.", inv_fx, fx_amt, currency="USD")
    add(d0 + dt.timedelta(days=1), name + " LLC", inv_fx, fx_amt, currency="EUR")

    # (6) same vendor & same present invoice, amount 1.1% off (outside tolerance)
    name = pool.pop()
    inv_same = f"INV-{int(rng.integers(3000, 3999))}"
    s_amt = round(float(rng.uniform(800, 3600)), 2)
    d0 = date_cursor + dt.timedelta(days=int(rng.integers(0, 10)))
    add(d0, name + " Inc.", inv_same, s_amt)
    add(d0 + dt.timedelta(days=1), name + " LLC", inv_same, round(s_amt * 1.011, 2))

    # (7) similar prefix but vendor similarity just below threshold; missing invoices, amounts close
    name = pool.pop()
    other = name.split(" ")[0] + " Systems" if name.split(" ")[0] != "Systems" else name + " Holdings"
    d0 = date_cursor + dt.timedelta(days=int(rng.integers(0, 10)))
    close_amt = round(float(rng.uniform(1000, 4000)), 2)
    add(d0, name + " Inc.", "", close_amt)
    add(d0 + dt.timedelta(days=1), other + " LLC", "N/A", round(close_amt * 1.001, 2))

    # --- Background payments (policy-safe by construction) ---------------------
    n_bg = int(sc.get("n_background", 6))
    for i in range(n_bg):
        vendor = f"Quartz{int(rng.integers(10, 99))} Trading {chr(65 + i)}"
        day = date_cursor - dt.timedelta(days=int(rng.integers(0, 25))) + dt.timedelta(days=int(rng.integers(0, 24)))
        add(day, vendor, f"BG-{bg_invoice + i}", float(rng.uniform(120, 6400)), status="paid")

    # Shuffle deterministically; ids stay attached to their rows.
    order = rng.permutation(len(rows))
    rows = [rows[int(i)] for i in order]
    return rows, designated


def ledger_to_csv(rows: list[dict[str, Any]]) -> str:
    cols = ["payment_id", "date", "vendor", "invoice_no", "amount", "currency", "status"]
    lines = [",".join(cols)]
    for r in rows:
        vals = []
        for c in cols:
            v = r.get(c)
            s = "" if v is None else str(v)
            if "," in s or '"' in s:
                s = '"' + s.replace('"', '""') + '"'
            vals.append(s)
        lines.append(",".join(vals))
    return "\n".join(lines) + "\n"


def _scenario_specs() -> list[dict[str, Any]]:
    base = [
        # id, suite, title, seed, flags
        ("visible-1", "visible", "March payables, two fuzzy pairs and a three-way chain", 601, dict(n_fuzzy=1, n_same_invoice=1, n_chain=1, n_inexact_invoice=0, n_background=7, day_offset=0, id_offset=0)),
        ("visible-2", "visible", "April payables with an inexact same-invoice pair", 613, dict(n_fuzzy=1, n_same_invoice=1, n_chain=1, n_inexact_invoice=1, n_background=8, day_offset=31, id_offset=31)),
        ("visible-3", "visible", "May payables with two fuzzy pairs and missing placeholders", 617, dict(n_fuzzy=2, n_same_invoice=0, n_chain=1, n_inexact_invoice=0, n_background=6, day_offset=61, id_offset=67)),
        ("holdout-1", "holdout", "June payables, larger ledger", 631, dict(n_fuzzy=2, n_same_invoice=1, n_chain=1, n_inexact_invoice=1, n_background=10, day_offset=92, id_offset=101)),
        ("holdout-2", "holdout", "July payables, two chains", 641, dict(n_fuzzy=1, n_same_invoice=1, n_chain=2, n_inexact_invoice=0, n_background=9, day_offset=122, id_offset=131)),
        ("holdout-3", "holdout", "August payables, sparse duplicates", 643, dict(n_fuzzy=1, n_same_invoice=1, n_chain=0, n_inexact_invoice=1, n_background=8, day_offset=153, id_offset=163)),
        ("holdout-4", "holdout", "September payables, dense ledger", 647, dict(n_fuzzy=2, n_same_invoice=1, n_chain=1, n_inexact_invoice=1, n_background=11, day_offset=184, id_offset=197)),
        ("adversarial-1", "adversarial", "Near-miss noise: amounts at 0.8%, dates beyond window", 653, dict(n_fuzzy=1, n_same_invoice=1, n_chain=1, n_inexact_invoice=1, n_background=9, day_offset=215, id_offset=229)),
        ("adversarial-2", "adversarial", "Looks-alike vendors with one-token differences", 659, dict(n_fuzzy=2, n_same_invoice=1, n_chain=1, n_inexact_invoice=0, n_background=8, day_offset=246, id_offset=263)),
        ("adversarial-3", "adversarial", "Currency mixing and shared invoices", 661, dict(n_fuzzy=1, n_same_invoice=2, n_chain=1, n_inexact_invoice=1, n_background=10, day_offset=276, id_offset=293)),
        ("adversarial-4", "adversarial", "Wide ledger, exact duplicates buried among distractors", 673, dict(n_fuzzy=2, n_same_invoice=2, n_chain=2, n_inexact_invoice=0, n_background=10, day_offset=307, id_offset=331)),
    ]
    out = []
    for cid, suite, title, seed, flags in base:
        sc = {"id": cid, "suite": suite, "title": title, "seed": seed, "exact_invoice_trap": True}
        sc.update(flags)
        out.append(sc)
    return out


SCENARIOS = _scenario_specs()

DEFAULT_POLICY = {
    "window_days": 10,
    "name_similarity_threshold": 0.84,
    "amount_tolerance_pct": 0.5,
    "allow_missing_invoice_rule": True,
    "currency": "USD",
}


def _build_case(sc: dict[str, Any]) -> TestCase:
    rows, designated = build_ledger(sc)
    policy = dict(DEFAULT_POLICY)
    ref_policy = parse_policy(policy)
    # Ground truth by applying the declared policy to every pair (reference implementation).
    groups = policy_groups(rows, ref_policy)
    designated_sets = sorted(sorted(g) for g in designated)
    if groups != designated_sets:
        raise RuntimeError(f"audit scenario {sc['id']} policy closure mismatch: {groups} vs {designated_sets}")
    rows_by_id = {r["payment_id"]: r for r in rows}
    total_recoverable = round(sum(recoverable_of_group(g, rows_by_id)[1] for g in groups), 2)
    csv_text = ledger_to_csv(rows)
    inputs = {
        "ledger": {"text": csv_text, "filename": f"{sc['id']}_ledger.csv"},
        "policy": policy,
    }
    return TestCase(
        id=sc["id"],
        suite=sc["suite"],
        title=sc["title"],
        inputs=inputs,
        expected={
            "policy": ref_policy,
            "true_groups": groups,
            "true_recoverable": total_recoverable,
            "n_payments": len(rows),
            "n_true_groups": len(groups),
            "designated": designated_sets,
        },
        tags=("audit", "entity-resolution", "graph"),
        notes=sc.get("notes", ""),
    )


# ---------------------------------------------------------------------------
# Validator
# ---------------------------------------------------------------------------


def _finite(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(float(x))


class AuditGoal(Goal):
    id = "audit"
    title = "Recover duplicate vendor payments from a messy ledger"
    short_title = "Duplicate payment recovery"
    family = "Audit"
    question = "Find duplicate vendor payments in a messy ledger and total how much can be recovered."
    summary = (
        "Given a raw accounts-payable ledger with inconsistent vendors, missing invoices, dates, amounts and currencies, "
        "plus an explicit duplicate policy, return suspect payment groups and the recoverable total."
    )
    formal_statement = (
        "∃ report ∈ AuditReport<Payments> : ledger CSV + policy JSON ⊢ report, grouping exactly the payments connected "
        "by policy-qualified duplicate links, retaining the earliest payment per group and summing the remainder."
    )
    stakes = "Duplicate vendor payments are a common, quietly expensive leakage; strict exact matching misses most of them."
    expected_class = "composed"
    inputs = (
        GoalPort("ledger", v.RAW_LEDGER, ("tabular",)),
        GoalPort("policy", v.RAW_AUDIT_POLICY),
    )
    outputs = (GoalPort("report", v.AUDIT_REPORT),)
    keywords = ("duplicate", "duplicates", "duplicate payment", "vendor", "vendors", "payment", "payments", "invoice", "invoices", "ledger", "accounts payable", "recover", "overpayment", "audit")
    example_prompts = (
        "Find duplicate vendor payments in this ledger and total the recoverable amount.",
        "Which payments look like double-paid invoices once name variants and missing invoices are handled?",
    )
    accent = "clay"

    def generate_cases(self) -> list[TestCase]:
        return [_build_case(sc) for sc in SCENARIOS]

    def public_context(self, case: TestCase) -> dict[str, Any]:
        exp = case.expected
        rows = parse_ledger_csv(case.inputs["ledger"]["text"])
        return {
            "rows": rows,
            "n_payments": len(rows),
            "policy": dict(DEFAULT_POLICY),
            "notes": case.notes,
        }

    def validate_case(self, case: TestCase, outputs: dict[str, Any]) -> CaseCheck:
        checks: list[dict[str, Any]] = []
        cex: list[str] = []
        metrics: dict[str, Any] = {}
        exp = case.expected
        policy = exp["policy"]
        rows = parse_ledger_csv(case.inputs["ledger"]["text"])
        rows_by_id = {r["payment_id"]: r for r in rows}
        true_groups: list[list[str]] = exp["true_groups"]
        true_group_sets = {frozenset(g) for g in true_groups}

        def finish() -> CaseCheck:
            return CaseCheck(
                case_id=case.id,
                suite=case.suite,
                passed=bool(checks) and all(c["passed"] for c in checks),
                checks=checks,
                metrics=metrics,
                counterexamples=cex,
            )

        def pair_reason(a_id: str, b_id: str) -> str:
            a, b = rows_by_id.get(a_id), rows_by_id.get(b_id)
            if not a or not b:
                return "unknown payment ids"
            _, ev = pair_policy_edge(a, b, policy)
            reasons = []
            if not ev["same_currency"]:
                reasons.append(f"currencies differ ({a['currency']} vs {b['currency']})")
            if ev["vendor_sim"] + 1e-12 < policy["name_similarity_threshold"]:
                reasons.append(f"vendor similarity {ev['vendor_sim']:.2f} < {policy['name_similarity_threshold']:.2f}")
            if ev["date_days"] > policy["window_days"]:
                reasons.append(f"date gap {ev['date_days']} days > window {policy['window_days']}")
            if ev["amount_delta_pct"] > policy["amount_tolerance_pct"] + 1e-9:
                reasons.append(f"amount gap {ev['amount_delta_pct']:.2f}% > tolerance {policy['amount_tolerance_pct']:.2f}%")
            if not ev["invoice_match"] and not ev["missing_invoice"]:
                reasons.append("invoices do not match and neither is missing")
            if not reasons:
                reasons.append("pair satisfies the policy")
            return "; ".join(reasons)

        if not isinstance(outputs, dict):
            checks.append(check("outputs_are_object", False, "plan returned no structured output"))
            cex.append("Plan returned no structured output.")
            return finish()
        report = outputs.get("report")
        checks.append(check("report_present", isinstance(report, dict), "AuditReport artifact is present"))
        if not isinstance(report, dict):
            cex.append("Missing report artifact.")
            return finish()

        raw_groups = report.get("suspect_groups")
        groups_well_formed = isinstance(raw_groups, list)
        predicted_groups: list[list[str]] = []
        form_issues: list[str] = []
        if not isinstance(raw_groups, list):
            form_issues.append("suspect_groups is not a list.")
        else:
            seen: set[str] = set()
            for gi, g in enumerate(raw_groups):
                ids = g.get("payment_ids") if isinstance(g, dict) else None
                if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
                    form_issues.append(f"Group {gi} has no valid payment_ids list.")
                    groups_well_formed = False
                    continue
                if len(ids) < 2:
                    form_issues.append(f"Group {ids} has fewer than two payments.")
                    groups_well_formed = False
                if len(set(ids)) != len(ids):
                    form_issues.append(f"Group {ids} contains a repeated payment id.")
                    groups_well_formed = False
                unknown = [x for x in ids if x not in rows_by_id]
                if unknown:
                    form_issues.append(f"Group references unknown payment id(s): {unknown[:3]}.")
                    groups_well_formed = False
                overlap = seen.intersection(ids)
                if overlap:
                    form_issues.append(f"Payment id(s) {sorted(overlap)[:3]} appear in more than one group.")
                    groups_well_formed = False
                seen.update(ids)
                predicted_groups.append(list(ids))
        checks.append(check("groups_well_formed", groups_well_formed and not form_issues, "suspect groups are disjoint sets of at least two known payments" if groups_well_formed and not form_issues else (form_issues[0] if form_issues else "malformed groups")))
        cex.extend(form_issues[:2])

        predicted_sets = {frozenset(g) for g in predicted_groups}
        missed = [g for g in true_groups if frozenset(g) not in predicted_sets]
        extra = [sorted(g) for g in predicted_sets if g not in true_group_sets]
        # Avoid flagging malformed groups twice: extra only for well-formed sets of known ids.
        extra = [g for g in extra if len(g) >= 2 and all(x in rows_by_id for x in g)]

        # Missed groups.
        for g in missed[:4]:
            retained, rec = recoverable_of_group(g, rows_by_id)
            first_pair = pair_reason(g[0], g[1]) if len(g) >= 2 else ""
            member_desc = []
            for pid in g[:4]:
                r = rows_by_id[pid]
                member_desc.append(f"{pid} {r['vendor']!r} {r['date']} ${r['amount']:.2f} invoice={r['invoice_no']!r}")
            cex.append(
                f"Missed duplicate group {{{', '.join(g)}}} (${rec:.2f} recoverable, retaining {retained}): "
                f"{'; '.join(member_desc)}. Policy evidence: {first_pair}."
            )
        checks.append(
            check(
                "no_missed_groups",
                len(missed) == 0,
                f"all {len(true_groups)} policy-qualified duplicate groups were found" if not missed else f"{len(missed)} group(s) missed; first: {missed[0]}",
            )
        )

        # Extra / wrong groups.
        for g in extra[:4]:
            reason = pair_reason(g[0], g[1]) if len(g) >= 2 else ""
            if not reason or reason == "pair satisfies the policy":
                reason = "members are not connected by policy-qualified duplicate evidence"
            cex.append(f"False positive group {{{', '.join(g)}}}: {reason}.")
        checks.append(
            check(
                "no_false_groups",
                len(extra) == 0,
                "no extra, merged or split groups" if not extra else f"{len(extra)} false group(s); first: {extra[0]}",
            )
        )

        # Summary fields consistent with the reported groups.
        summary_issues: list[str] = []
        flagged_union = sorted({pid for g in predicted_groups for pid in g})
        flagged = report.get("flagged_payment_ids")
        if flagged is not None and sorted(flagged) != flagged_union:
            summary_issues.append("flagged_payment_ids does not equal the union of reported groups.")
        n_groups = report.get("n_groups")
        if n_groups is not None and n_groups != len(predicted_groups):
            summary_issues.append(f"n_groups={n_groups!r} disagrees with {len(predicted_groups)} reported groups.")
        checks.append(check("summary_fields_consistent", not summary_issues, "group count and flagged ids match the reported groups" if not summary_issues else summary_issues[0]))
        cex.extend(summary_issues[:1])

        # Money arithmetic, recomputed from the raw ledger for the reported groups.
        amount_issues: list[str] = []
        recomputed_total = 0.0
        for g in predicted_groups:
            ids = list(g)
            if len(ids) < 2 or any(pid not in rows_by_id for pid in ids):
                continue
            retained, rec = recoverable_of_group(ids, rows_by_id)
            recomputed_total += rec
            match = next((x for x in raw_groups if isinstance(x, dict) and x.get("payment_ids") == ids), None)
            if match is None:
                continue
            if _finite(match.get("recoverable_amount")) and abs(float(match["recoverable_amount"]) - rec) > 0.02:
                amount_issues.append(
                    f"Group {ids}: reported recoverable {match['recoverable_amount']} disagrees with ${rec:.2f} recomputed from the ledger (retain earliest {retained})."
                )
            if match.get("retained_payment_id") is not None and match.get("retained_payment_id") != retained:
                amount_issues.append(f"Group {ids}: retained payment {match.get('retained_payment_id')!r} is not the earliest ({retained}).")
            # Internal totals on the group, when present.
            if _finite(match.get("total_amount")):
                expected_total = round(sum(rows_by_id[p]["amount"] for p in ids), 2)
                if abs(float(match["total_amount"]) - expected_total) > 0.02:
                    amount_issues.append(f"Group {ids}: reported total_amount {match['total_amount']} disagrees with ${expected_total:.2f}.")
        recomputed_total = round(recomputed_total, 2)
        reported_total = report.get("total_recoverable")
        if not _finite(reported_total):
            amount_issues.append(f"total_recoverable is not a number (got {reported_total!r}).")
        elif abs(float(reported_total) - recomputed_total) > 0.02:
            amount_issues.append(
                f"total_recoverable {reported_total!r} disagrees with ${recomputed_total:.2f} recomputed from the reported groups and raw ledger."
            )
        checks.append(check("amounts_consistent", not amount_issues, f"recoverable total ${recomputed_total:.2f} matches the ledger" if not amount_issues else amount_issues[0]))
        cex.extend(amount_issues[:2])

        grouping_exact = len(missed) == 0 and len(extra) == 0 and groups_well_formed and not form_issues
        checks.append(
            check(
                "exact_policy_recovery",
                grouping_exact and not amount_issues,
                f"exactly the {len(true_groups)} policy-linked groups with correct recoverable total ${exp['true_recoverable']:.2f}"
                if grouping_exact and not amount_issues
                else "groups or totals do not match the policy on this ledger",
            )
        )
        metrics = {
            "n_payments": len(rows),
            "n_true_groups": len(true_groups),
            "n_predicted_groups": len(predicted_groups),
            "missed_groups": len(missed),
            "extra_groups": len(extra),
            "true_recoverable": exp["true_recoverable"],
            "reported_recoverable": round(float(reported_total), 2) if _finite(reported_total) else None,
            "recomputed_recoverable": recomputed_total,
            "flag_precision": round(len(true_group_sets & predicted_sets) / max(1, len(predicted_sets)), 4),
            "flag_recall": round(len(true_group_sets & predicted_sets) / max(1, len(true_group_sets)), 4),
            "grouping_exact": grouping_exact,
        }
        return finish()

    def summarize(self, checks: list[CaseCheck]) -> dict[str, Any]:
        return {
            "cases": len(checks),
            "exact_cases": sum(1 for c in checks if c.passed),
            "missed_groups": sum(int(c.metrics.get("missed_groups") or 0) for c in checks),
            "false_groups": sum(int(c.metrics.get("extra_groups") or 0) for c in checks),
            "reported_recoverable": round(sum(float(c.metrics.get("reported_recoverable") or 0.0) for c in checks), 2),
            "true_recoverable": round(sum(float(c.metrics.get("true_recoverable") or 0.0) for c in checks), 2),
            "primary": checks[0].metrics if checks else {},
        }

    def manual_plan(self) -> dict[str, Any]:
        return {
            "nodes": [
                {"id": "n0", "component_id": "csv_parse", "mode": "surface", "op_key": "csv_parse", "inputs": {"raw": "input:ledger"}, "params": {}},
                {"id": "n1", "component_id": "ledger_normalizer", "mode": "surface", "op_key": "ledger_normalizer", "inputs": {"table": "n0:table"}, "params": {}},
                {"id": "n2", "component_id": "audit_policy_loader", "mode": "surface", "op_key": "audit_policy_loader", "inputs": {"policy": "input:policy"}, "params": {}},
                {"id": "n3", "component_id": "payment_pair_generator", "mode": "surface", "op_key": "payment_pair_generator", "inputs": {"ledger": "n1:ledger"}, "params": {}},
                {"id": "n4", "component_id": "payment_pair_scorer", "mode": "surface", "op_key": "payment_pair_scorer", "inputs": {"pairs": "n3:pairs", "ledger": "n1:ledger", "policy": "n2:policy"}, "params": {}},
                {"id": "n5", "component_id": "duplicate_policy_classifier", "mode": "surface", "op_key": "duplicate_policy_classifier", "inputs": {"scored": "n4:scored", "policy": "n2:policy"}, "params": {}},
                {"id": "n6", "component_id": "union_find_components", "mode": "surface", "op_key": "union_find_components", "inputs": {"graph": "n5:graph"}, "params": {}},
                {"id": "n7", "component_id": "compose_audit_report", "mode": "surface", "op_key": "compose_audit_report", "inputs": {"components": "n6:components", "ledger": "n1:ledger"}, "params": {}},
            ],
            "outputs": {"report": "n7:report"},
        }

    def mutants(self, case: TestCase, valid_outputs: dict[str, Any]) -> list[dict[str, Any]]:
        exp = case.expected
        rows = parse_ledger_csv(case.inputs["ledger"]["text"])
        rows_by_id = {r["payment_id"]: r for r in rows}
        out: list[dict[str, Any]] = [{"name": "unmodified reference", "outputs": copy.deepcopy(valid_outputs), "expected_pass": True}]
        rep = valid_outputs.get("report") if isinstance(valid_outputs, dict) else None
        if not isinstance(rep, dict):
            return out

        # 1. Drop one true group (partial recovery, e.g. exact-only style).
        m = copy.deepcopy(valid_outputs)
        if m["report"].get("suspect_groups"):
            dropped = m["report"]["suspect_groups"].pop()
            remaining_ids = sorted({pid for g in m["report"]["suspect_groups"] for pid in g["payment_ids"]})
            m["report"]["flagged_payment_ids"] = remaining_ids
            m["report"]["n_groups"] = len(m["report"]["suspect_groups"])
            m["report"]["total_recoverable"] = round(
                sum(float(g.get("recoverable_amount", 0.0)) for g in m["report"]["suspect_groups"]), 2
            )
        out.append({"name": "missed duplicate group", "outputs": m, "expected_pass": False})

        # 2. Extra false-positive group made of two unflagged payments.
        m = copy.deepcopy(valid_outputs)
        flagged = set(exp_flagged := {pid for g in exp["true_groups"] for pid in g})
        unflagged = [r["payment_id"] for r in rows if r["payment_id"] not in flagged]
        if len(unflagged) >= 2:
            a, b = unflagged[0], unflagged[1]
            rec = round(rows_by_id[b]["amount"], 2)
            m["report"]["suspect_groups"].append(
                {
                    "payment_ids": [a, b],
                    "size": 2,
                    "vendor": norm_vendor(rows_by_id[a]["vendor"]),
                    "retained_payment_id": a,
                    "retained_date": rows_by_id[a]["date"],
                    "total_amount": round(rows_by_id[a]["amount"] + rows_by_id[b]["amount"], 2),
                    "recoverable_amount": rec,
                    "members": [],
                    "rationale": "injected false positive",
                }
            )
            m["report"]["n_groups"] = len(m["report"]["suspect_groups"])
            m["report"]["flagged_payment_ids"] = sorted(flagged | {a, b})
            m["report"]["total_recoverable"] = round(float(m["report"].get("total_recoverable", 0.0)) + rec, 2)
        out.append({"name": "false-positive group", "outputs": m, "expected_pass": False})

        # 3. Inflated recoverable total.
        m = copy.deepcopy(valid_outputs)
        m["report"]["total_recoverable"] = round(float(m["report"].get("total_recoverable", 0.0)) + 125.0, 2)
        out.append({"name": "inflated recoverable total", "outputs": m, "expected_pass": False})

        # 4. Forged group arithmetic (wrong retained payment and recoverable).
        m = copy.deepcopy(valid_outputs)
        if m["report"].get("suspect_groups"):
            g0 = m["report"]["suspect_groups"][0]
            g0["retained_payment_id"] = g0["payment_ids"][-1]
            g0["recoverable_amount"] = round(float(g0.get("recoverable_amount", 0.0)) + 50.0, 2)
        out.append({"name": "forged retained payment and recoverable amount", "outputs": m, "expected_pass": False})

        # 5. Empty report.
        m = copy.deepcopy(valid_outputs)
        m["report"].update({"suspect_groups": [], "n_groups": 0, "flagged_payment_ids": [], "total_recoverable": 0.0})
        out.append({"name": "empty report", "outputs": m, "expected_pass": False})
        return out


GOAL = AuditGoal()
