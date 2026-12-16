"""Accounts-payable pack: duplicate vendor payment recovery."""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

from ..algorithms import normalized_levenshtein
from ..core import REGISTRY, ComponentSpec, Port, PreconditionError
from ..vocab import (
    AUDIT_POLICY,
    AUDIT_REPORT,
    NORMALIZED_LEDGER,
    PAYMENT_COMPONENTS,
    PAYMENT_GRAPH,
    PAYMENT_PAIRS,
    RAW_AUDIT_POLICY,
    RAW_LEDGER,
    SCORED_PAIRS,
    TABLE_LEDGER,
)
from ._util import ensure_dict, ensure_number, require

_SUFFIXES = {
    "inc",
    "incorporated",
    "llc",
    "ltd",
    "limited",
    "co",
    "company",
    "corp",
    "corporation",
    "plc",
    "gmbh",
    "sa",
    "ag",
    "pllc",
    "lp",
    "llp",
}
_PLACEHOLDER_INVOICES = {"", "NA", "NONE", "NULL", "TBD", "UNKNOWN", "NIL"}


def _pick(columns: list[str], options: tuple[str, ...], label: str) -> str:
    lookup = {str(c).strip().lower(): c for c in columns}
    for opt in options:
        if opt in lookup:
            return lookup[opt]
    raise PreconditionError(f"missing required column {label} (accepted: {', '.join(options)})")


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


def _parse_date(raw: Any) -> _dt.date:
    if isinstance(raw, str):
        s = raw.strip().replace("/", "-")
        try:
            return _dt.date.fromisoformat(s)
        except ValueError as exc:
            raise PreconditionError(f"invalid payment date {raw!r}; expected YYYY-MM-DD") from exc
    raise PreconditionError("payment date must be a string")


def audit_policy_loader(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    raw = ensure_dict(inputs["policy"], "audit policy")
    window = raw.get("window_days", 10)
    require(isinstance(window, int) and not isinstance(window, bool) and window >= 0, "window_days must be a non-negative integer")
    threshold = ensure_number(raw.get("name_similarity_threshold", 0.84), "name_similarity_threshold")
    tol = ensure_number(raw.get("amount_tolerance_pct", 0.5), "amount_tolerance_pct")
    require(0 < threshold <= 1, "name_similarity_threshold must be in (0, 1]")
    require(0 <= tol <= 5, "amount_tolerance_pct must be in [0, 5]")
    return {
        "policy": {
            "window_days": int(window),
            "name_similarity_threshold": threshold,
            "amount_tolerance_pct": tol,
            "allow_missing_invoice_rule": bool(raw.get("allow_missing_invoice_rule", True)),
            "currency": (raw.get("currency") or "USD").upper(),
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="audit_policy_loader",
        name="Audit Policy Loader",
        family="Audit",
        stage="ingest",
        summary="Validate duplicate-payment policy: date window, fuzzy vendor threshold and amount tolerance.",
        inputs=(Port("policy", RAW_AUDIT_POLICY, "RawJSON<AuditPolicyRaw>"),),
        outputs=(
            Port(
                "policy",
                AUDIT_POLICY,
                "Validated accounts-payable audit policy",
                provides=("audit_policy",),
            ),
        ),
        effects=("validated_audit_policy",),
        contribution="fixes the operational definition of a suspected duplicate payment",
        preconditions=("non-negative window", "threshold in (0, 1]", "tolerance in [0, 5]%"),
        postconditions=("policy thresholds ready for deterministic application",),
        constraints=("same-currency pairs only", "policy is explicit and inspectable",),
        cost_units=0.4,
        latency_ms=0.2,
        failure_modes=("out-of-range thresholds",),
        verification=("boundary tests",),
        callable=audit_policy_loader,
        tags=("audit", "ingest"),
    )
)


def ledger_normalizer(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    table = ensure_dict(inputs["table"], "ledger table")
    columns = [str(c) for c in table.get("columns") or []]
    rows = list(table.get("rows") or [])
    require(len(rows) > 0, "ledger is empty")
    c_id = _pick(columns, ("payment_id", "id", "payment"), "payment_id")
    c_date = _pick(columns, ("date", "payment_date"), "date")
    c_vendor = _pick(columns, ("vendor", "supplier", "payee"), "vendor")
    c_invoice = _pick(columns, ("invoice_no", "invoice", "invoice_number"), "invoice_no")
    c_amount = _pick(columns, ("amount", "amount_usd", "value"), "amount")
    c_currency = _pick(columns, ("currency", "ccy"), "currency")
    c_status = _pick(columns, ("status", "payment_status"), "status")
    payments: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for row in rows:
        pid = str(row.get(c_id)).strip()
        require(pid and pid != "None", "payment_id is required")
        require(pid not in seen_ids, f"duplicate payment_id {pid!r} in ledger")
        seen_ids.add(pid)
        d = _parse_date(row.get(c_date))
        vendor_raw = str(row.get(c_vendor) or "").strip()
        require(vendor_raw != "", f"payment {pid}: vendor is empty")
        amount = ensure_number(row.get(c_amount), f"payment {pid} amount")
        require(amount > 0, f"payment {pid}: amount must be positive")
        currency = str(row.get(c_currency) or "").strip().upper()
        require(len(currency) == 3 and currency.isalpha(), f"payment {pid}: currency must be a 3-letter code")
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
        "ledger": {
            "payments": payments,
            "n": len(payments),
            "missing_invoice_ids": missing,
            "normalization": "lowercase/punctuation-stripped vendor with legal suffixes removed; uppercase alphanumeric invoice; placeholder invoices -> null",
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="ledger_normalizer",
        name="Payment Ledger Normalizer",
        family="Audit",
        stage="shape",
        summary="Canonicalise vendor names, invoice numbers, dates, amounts and currencies while keeping raw values.",
        inputs=(Port("table", TABLE_LEDGER, "Table<LedgerRow> with payment_id, date, vendor, invoice_no, amount, currency, status"),),
        outputs=(
            Port(
                "ledger",
                NORMALIZED_LEDGER,
                "NormalizedLedger: canonical fields, date ordinals and missing-invoice flags",
                provides=("normalized_payments",),
            ),
        ),
        effects=("normalized_payment_ledger",),
        contribution="normalizes messy payment rows into comparable vendor, invoice, amount and date fields",
        preconditions=("unique payment ids", "positive amounts", "3-letter currency codes", "ISO-style dates"),
        postconditions=("every payment has a canonical vendor string", "placeholder invoices become null", "raw values are preserved for audit",),
        constraints=("legal suffix list is English/US-centric", "does not correct spelling automatically"),
        side_effects=("none",),
        cost_units=1.1,
        latency_ms=0.7,
        reliability=0.996,
        failure_modes=("unrecognised legal suffix remains in vendor name", "non-ISO date formats rejected"),
        verification=("normalization unit tests for suffixes, placeholders and punctuation",),
        callable=ledger_normalizer,
        tags=("audit", "shape", "entity-resolution"),
    )
)


def payment_pair_generator(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    ledger = ensure_dict(inputs["ledger"], "normalized ledger")
    payments = list(ledger.get("payments") or [])
    require(len(payments) >= 2, "need at least two payments to form pairs")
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
    return {"pairs": {"pairs": pairs, "n_pairs": len(pairs), "n_payments": n}}


REGISTRY.register(
    ComponentSpec(
        id="payment_pair_generator",
        name="Payment Pair Blocker",
        family="Audit",
        stage="shape",
        summary="Generate candidate payment pairs cheaply using vendor-prefix, shared-invoice and near-amount blocking keys.",
        inputs=(Port("ledger", NORMALIZED_LEDGER, "Normalized payment ledger", requires=("normalized_payments",)),),
        outputs=(
            Port(
                "pairs",
                PAYMENT_PAIRS,
                "Candidate unordered payment pairs",
                provides=("blocked_pairs",),
            ),
        ),
        effects=("candidate_payment_pairs",),
        contribution="reduces the quadratic comparison space to plausible duplicate candidates",
        preconditions=("at least two normalized payments",),
        postconditions=("every pair has i < j and both payments exist",),
        constraints=("recall depends on blocking keys; pairs without vendor prefix, invoice or near-amount overlap are skipped", "no labels consulted"),
        cost_units=0.9,
        latency_ms=0.5,
        reliability=0.97,
        failure_modes=("true duplicates with unrelated vendor spellings and different invoice/amount could be missed by blocking",),
        verification=("completeness test against all-pairs ground truth for true duplicates in scenarios",),
        callable=payment_pair_generator,
        tags=("audit", "blocking"),
    )
)


def payment_pair_scorer(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    pairs = ensure_dict(inputs["pairs"], "payment pairs")
    ledger = ensure_dict(inputs["ledger"], "normalized ledger")
    policy = ensure_dict(inputs["policy"], "audit policy")
    payments = list(ledger.get("payments") or [])
    scored: list[dict[str, Any]] = []
    for pair in pairs.get("pairs") or []:
        i, j = int(pair["i"]), int(pair["j"])
        require(0 <= i < j < len(payments), "pair index out of range")
        a, b = payments[i], payments[j]
        v_sim = normalized_levenshtein(a["vendor_norm"], b["vendor_norm"])
        date_delta = abs(a["date_ordinal"] - b["date_ordinal"])
        amt_delta_pct = abs(a["amount"] - b["amount"]) / max(a["amount"], b["amount"]) * 100.0 if max(a["amount"], b["amount"]) > 0 else 0.0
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
    return {
        "scored": {
            "pairs": scored,
            "n_scored": len(scored),
            "nodes": [p["payment_id"] for p in payments],
        }
    }


REGISTRY.register(
    ComponentSpec(
        id="payment_pair_scorer",
        name="Payment Pair Scorer",
        family="Audit",
        stage="infer",
        summary="Score each candidate pair on edit-distance vendor similarity, date gap, amount gap and invoice relation.",
        inputs=(
            Port("pairs", PAYMENT_PAIRS, "Blocked candidate pairs", requires=("blocked_pairs",)),
            Port("ledger", NORMALIZED_LEDGER, "Normalized ledger", requires=("normalized_payments",)),
            Port("policy", AUDIT_POLICY, "Audit thresholds"),
        ),
        outputs=(
            Port(
                "scored",
                SCORED_PAIRS,
                "ScoredPaymentPairs: per-pair evidence metrics",
                provides=("pair_evidence",),
            ),
        ),
        effects=("scored_payment_pairs",),
        contribution="computes the evidence for each candidate pair: name similarity, amount and date deltas, invoice relation",
        preconditions=("valid pairs and normalized ledger",),
        postconditions=("every metric is computed from ledger values and policy thresholds",),
        constraints=("normalized Levenshtein similarity", "relative amount difference against the larger amount",),
        cost_units=1.0,
        latency_ms=0.7,
        reliability=0.998,
        failure_modes=("very large pair sets may be slow",),
        verification=("hand-computed metric tests",),
        callable=payment_pair_scorer,
        tags=("audit", "entity-resolution", "scoring"),
    )
)


def duplicate_policy_classifier(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    scored = ensure_dict(inputs["scored"], "scored pairs")
    policy = ensure_dict(inputs["policy"], "audit policy")
    if "allow_missing_invoice_rule" not in policy:
        # Policy is an input artifact supplied by the user; when a plan omits the
        # policy loader the classifier cannot know whether the rule is enabled.
        raise PreconditionError("audit policy artifact missing; pair scores alone are insufficient to apply the policy")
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
    graph = {"nodes": nodes, "edges": edges, "evidence": evidence, "n_edges": len(edges)}
    return {"graph": graph}


REGISTRY.register(
    ComponentSpec(
        id="duplicate_policy_classifier",
        name="Duplicate Policy Classifier",
        family="Audit",
        stage="infer",
        summary="Link payments when vendor similarity passes policy and either invoice numbers match or an invoice is missing within the date and amount window.",
        inputs=(
            Port("scored", SCORED_PAIRS, "Per-pair evidence metrics", requires=("pair_evidence",)),
            Port("policy", AUDIT_POLICY, "Audit policy thresholds and enabled rules", requires=("audit_policy",)),
        ),
        outputs=(
            Port(
                "graph",
                PAYMENT_GRAPH,
                "UndirectedGraph<Payment>: nodes are payments, edges are policy-qualified duplicate links",
                provides=("duplicate_link_graph",),
            ),
        ),
        effects=("duplicate_evidence_graph",),
        contribution="applies the explicit duplicate-payment policy to pair evidence and builds a link graph",
        preconditions=("scored pairs and an audit policy artifact",),
        postconditions=("every edge has a recorded rule and evidence", "no edge links different currencies",),
        constraints=("deterministic policy predicate", "no access to ground-truth labels"),
        cost_units=0.8,
        latency_ms=0.3,
        reliability=0.999,
        failure_modes=("policy misspecification directly changes links",),
        verification=("unit tests for each policy branch and currency mismatch",),
        callable=duplicate_policy_classifier,
        tags=("audit", "rules"),
    )
)


def exact_duplicate_checker(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    ledger = ensure_dict(inputs["ledger"], "normalized ledger")
    payments = list(ledger.get("payments") or [])
    nodes = [p["payment_id"] for p in payments]
    edges: list[list[str]] = []
    evidence: list[dict[str, Any]] = []
    for i in range(len(payments)):
        a = payments[i]
        if a["invoice_norm"] is None:
            continue
        for j in range(i + 1, len(payments)):
            b = payments[j]
            if (
                a["vendor_norm"] == b["vendor_norm"]
                and b["invoice_norm"] is not None
                and a["invoice_norm"] == b["invoice_norm"]
                and a["currency"] == b["currency"]
                and abs(a["amount"] - b["amount"]) <= 0.01 + 1e-9
            ):
                edges.append([a["payment_id"], b["payment_id"]])
                evidence.append({"a": a["payment_id"], "b": b["payment_id"], "rule": "exact_vendor_invoice_amount"})
    graph = {"nodes": nodes, "edges": edges, "evidence": evidence, "n_edges": len(edges)}
    return {"graph": graph}


REGISTRY.register(
    ComponentSpec(
        id="exact_duplicate_checker",
        name="Exact Duplicate Checker",
        family="Audit",
        stage="infer",
        summary="Flag only pairs with identical canonical vendor, non-empty matching invoice number, same currency and equal amount.",
        inputs=(Port("ledger", NORMALIZED_LEDGER, "Normalized ledger", requires=("normalized_payments",)),),
        outputs=(
            Port(
                "graph",
                PAYMENT_GRAPH,
                "UndirectedGraph<Payment> of exact invoice duplicates",
                provides=("duplicate_link_graph", "heuristic"),
            ),
        ),
        effects=("duplicate_evidence_graph",),
        contribution="applies a strict exact-match rule that misses re-keyed and placeholder-invoice duplicates",
        preconditions=("normalized ledger",),
        postconditions=("only exact vendor + invoice + amount + currency pairs are linked",),
        constraints=("ignores missing-invoice and fuzzy-vendor duplicates by design",),
        cost_units=0.6,
        latency_ms=0.3,
        reliability=0.85,
        failure_modes=("misses re-keyed duplicates", "misses vendor spelling variants", "misses blank-invoice resubmissions"),
        verification=("expected to fail proof lab recall checks",),
        callable=exact_duplicate_checker,
        tags=("audit", "heuristic"),
    )
)


def compose_audit_report(inputs: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    comps = ensure_dict(inputs["components"], "components")
    ledger = ensure_dict(inputs["ledger"], "normalized ledger")
    by_id = {p["payment_id"]: p for p in ledger.get("payments") or []}
    groups_out: list[dict[str, Any]] = []
    total_recoverable = 0.0
    for group in comps.get("groups") or []:
        if len(group) < 2:
            continue
        rows = []
        for pid in group:
            require(pid in by_id, f"component references unknown payment {pid!r}")
            rows.append(by_id[pid])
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
    return {"report": report}


REGISTRY.register(
    ComponentSpec(
        id="compose_audit_report",
        name="Audit Report Composer",
        family="Audit",
        stage="report",
        summary="Turn connected suspect groups into a ranked recovery report, retaining the earliest payment in each group.",
        inputs=(
            Port("components", PAYMENT_COMPONENTS, "Components<Payment> from duplicate links", requires=("relation_closure",)),
            Port("ledger", NORMALIZED_LEDGER, "Normalized ledger with raw values", requires=("normalized_payments",)),
        ),
        outputs=(
            Port(
                "report",
                AUDIT_REPORT,
                "AuditReport<Payments>: suspect groups, flagged ids, recoverable amount and limitations",
                provides=("audit_report",),
            ),
        ),
        effects=("duplicate_payment_audit_report",),
        contribution="turns linked payment groups into a concrete recovery report with retained payment and recoverable amount",
        preconditions=("component ids exist in the ledger",),
        postconditions=("singleton groups are omitted", "recoverable = sum of group amounts after keeping the earliest payment",),
        constraints=("earliest payment assumed legitimate", "flags suspicious clusters, not proven fraud",),
        cost_units=0.9,
        latency_ms=0.3,
        reliability=0.997,
        failure_modes=("recoverable assumption fails if earliest payment is also fraudulent",),
        verification=("report total recomputed independently by the goal validator",),
        callable=compose_audit_report,
        tags=("audit", "report"),
    )
)
