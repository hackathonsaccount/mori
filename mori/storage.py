"""SQLite persistence for discovery runs."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .json_safe import sanitize_json

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "mori.sqlite3"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    goal_id TEXT NOT NULL,
    request TEXT,
    classification TEXT,
    mode TEXT,
    total_ms REAL,
    payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_created ON runs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_goal ON runs(goal_id, created_at DESC);
CREATE TABLE IF NOT EXISTS run_notes (
    run_id TEXT PRIMARY KEY,
    starred INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS component_registrations (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    executable INTEGER NOT NULL DEFAULT 0,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS records (
    namespace TEXT NOT NULL,
    id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    payload TEXT NOT NULL,
    PRIMARY KEY (namespace, id)
);
CREATE INDEX IF NOT EXISTS idx_records_ns_created ON records(namespace, created_at DESC);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    subject TEXT NOT NULL,
    detail TEXT NOT NULL
);
"""


class RunStore:
    def __init__(self, path: str | os.PathLike[str] | None = None) -> None:
        env_path = os.environ.get("MORI_DB")
        self.path = Path(path) if path is not None else (Path(env_path) if env_path else DEFAULT_DB)
        self._lock = threading.Lock()
        self._initialised = False

    def _connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    def init(self) -> None:
        with self._lock:
            if self._initialised:
                return
            with self._connect() as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(_SCHEMA)
            self._initialised = True

    def save_run(self, run: dict[str, Any]) -> str:
        self.init()
        clean = sanitize_json(run)
        payload = json.dumps(clean, ensure_ascii=False, allow_nan=False)
        row = (
            clean["id"],
            clean.get("created_at") or "",
            clean.get("goal_id") or "",
            clean.get("request") or "",
            clean.get("classification") or "",
            clean.get("mode") or "discovery",
            float((clean.get("timings") or {}).get("total_ms") or 0.0),
            payload,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runs (id, created_at, goal_id, request, classification, mode, total_ms, payload) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                row,
            )
        return clean["id"]

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        self.init()
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return json.loads(row["payload"])

    def list_runs(self, limit: int = 20, goal_id: str | None = None) -> list[dict[str, Any]]:
        self.init()
        limit = max(1, min(100, int(limit)))
        with self._connect() as conn:
            if goal_id:
                rows = conn.execute(
                    "SELECT payload FROM runs WHERE goal_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (goal_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            run = json.loads(row["payload"])
            cert = run.get("certificate") or {}
            out.append(
                {
                    "id": run.get("id"),
                    "created_at": run.get("created_at"),
                    "goal_id": run.get("goal_id"),
                    "goal_short_title": run.get("goal_short_title"),
                    "family": run.get("family"),
                    "accent": run.get("accent"),
                    "request": run.get("request"),
                    "mode": run.get("mode"),
                    "excluded_components": run.get("excluded_components", []),
                    "classification": run.get("classification"),
                    "candidates": len(run.get("candidates") or []),
                    "verified": (cert.get("counts") or {}).get("verified", 0),
                    "all_passed": cert.get("all_passed"),
                    "total_ms": (run.get("timings") or {}).get("total_ms"),
                }
            )
        return out

    def list_full_runs(self, limit: int = 200, goal_id: str | None = None) -> list[dict[str, Any]]:
        self.init()
        limit = max(1, min(500, int(limit)))
        with self._connect() as conn:
            if goal_id:
                rows = conn.execute(
                    "SELECT payload FROM runs WHERE goal_id = ? ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (goal_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT payload FROM runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def get_annotation(self, run_id: str) -> dict[str, Any] | None:
        self.init()
        with self._connect() as conn:
            row = conn.execute("SELECT run_id, starred, note, tags, updated_at FROM run_notes WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        tags = [t for t in (row["tags"] or "").split(",") if t]
        return {"run_id": row["run_id"], "starred": bool(row["starred"]), "note": row["note"] or "", "tags": tags, "updated_at": row["updated_at"]}

    def all_annotations(self) -> dict[str, dict[str, Any]]:
        self.init()
        with self._connect() as conn:
            rows = conn.execute("SELECT run_id, starred, note, tags, updated_at FROM run_notes").fetchall()
        out: dict[str, dict[str, Any]] = {}
        for row in rows:
            out[row["run_id"]] = {
                "run_id": row["run_id"],
                "starred": bool(row["starred"]),
                "note": row["note"] or "",
                "tags": [t for t in (row["tags"] or "").split(",") if t],
                "updated_at": row["updated_at"],
            }
        return out

    def set_annotation(self, run_id: str, *, starred: bool | None = None, note: str | None = None, tags: list[str] | None = None) -> dict[str, Any]:
        self.init()
        current = self.get_annotation(run_id) or {"run_id": run_id, "starred": False, "note": "", "tags": [], "updated_at": ""}
        new_starred = current["starred"] if starred is None else bool(starred)
        new_note = current["note"] if note is None else str(note)
        new_tags = current["tags"] if tags is None else [str(t).strip() for t in tags if str(t).strip()]
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO run_notes (run_id, starred, note, tags, updated_at) VALUES (?, ?, ?, ?, ?)",
                (run_id, 1 if new_starred else 0, new_note, ",".join(new_tags), now),
            )
        return {"run_id": run_id, "starred": new_starred, "note": new_note, "tags": new_tags, "updated_at": now}

    # ------------------------------------------------------------------
    # Open Studio component registrations (additive table)
    # ------------------------------------------------------------------

    def save_component_registration(self, record: dict[str, Any]) -> str:
        self.init()
        clean = sanitize_json(record)
        rid = str(clean.get("registration_id") or clean.get("id") or "")
        if not rid:
            raise ValueError("component registration record requires an id")
        payload = json.dumps(clean, ensure_ascii=False, allow_nan=False)
        now = str(clean.get("updated_at") or clean.get("created_at") or datetime.now(timezone.utc).isoformat())
        created = str(clean.get("created_at") or now)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO component_registrations (id, status, executable, payload, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (rid, str(clean.get("status") or "unregistered_not_executable"), 1 if clean.get("executable") else 0, payload, created, now),
            )
        return rid

    def get_component_registration(self, registration_id: str) -> dict[str, Any] | None:
        self.init()
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM component_registrations WHERE id = ?", (str(registration_id),)).fetchone()
        if row is None:
            return None
        return json.loads(row["payload"])

    def list_component_registrations(self) -> list[dict[str, Any]]:
        self.init()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT payload FROM component_registrations ORDER BY created_at ASC, id ASC"
            ).fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def delete_component_registration(self, registration_id: str) -> bool:
        self.init()
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM component_registrations WHERE id = ?", (str(registration_id),))
            return cur.rowcount > 0

    def count(self) -> int:
        self.init()
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0])

    # ------------------------------------------------------------------
    # MORI 3.0 generic durable records + audit log (additive; no existing
    # table semantics change).
    # ------------------------------------------------------------------

    def put_record(self, namespace: str, record_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.init()
        clean = sanitize_json(payload)
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        created = str(clean.get("created_at") or now)
        clean.setdefault("created_at", created)
        clean["updated_at"] = now
        raw = json.dumps(clean, ensure_ascii=False, allow_nan=False)
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO records (namespace, id, created_at, updated_at, payload) VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(namespace, id) DO UPDATE SET updated_at = excluded.updated_at, payload = excluded.payload",
                (str(namespace), str(record_id), created, now, raw),
            )
        return clean

    def get_record(self, namespace: str, record_id: str) -> dict[str, Any] | None:
        self.init()
        with self._connect() as conn:
            row = conn.execute("SELECT payload FROM records WHERE namespace = ? AND id = ?", (str(namespace), str(record_id))).fetchone()
        return json.loads(row["payload"]) if row is not None else None

    def list_records(self, namespace: str, limit: int = 100, newest_first: bool = True) -> list[dict[str, Any]]:
        self.init()
        limit = max(1, min(500, int(limit)))
        order = "DESC" if newest_first else "ASC"
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT payload FROM records WHERE namespace = ? ORDER BY created_at {order}, rowid {order} LIMIT ?",
                (str(namespace), limit),
            ).fetchall()
        return [json.loads(r["payload"]) for r in rows]

    def delete_record(self, namespace: str, record_id: str) -> bool:
        self.init()
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM records WHERE namespace = ? AND id = ?", (str(namespace), str(record_id)))
            return cur.rowcount > 0

    def add_audit_event(self, *, actor: str, action: str, subject: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        self.init()
        ts = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        detail_text = json.dumps(sanitize_json(detail or {}), ensure_ascii=False, sort_keys=True, allow_nan=False)
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO audit_log (ts, actor, action, subject, detail) VALUES (?, ?, ?, ?, ?)",
                (ts, str(actor)[:120], str(action)[:120], str(subject)[:200], detail_text[:8000]),
            )
            event_id = cur.lastrowid
        return {"id": event_id, "ts": ts, "actor": actor, "action": action, "subject": subject, "detail": detail or {}}

    def list_audit_events(self, limit: int = 100) -> list[dict[str, Any]]:
        self.init()
        limit = max(1, min(500, int(limit)))
        with self._connect() as conn:
            rows = conn.execute("SELECT id, ts, actor, action, subject, detail FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        out = []
        for r in rows:
            try:
                detail = json.loads(r["detail"] or "{}")
            except Exception:  # noqa: BLE001
                detail = {}
            out.append({"id": r["id"], "ts": r["ts"], "actor": r["actor"], "action": r["action"], "subject": r["subject"], "detail": detail})
        return out


_DEFAULT_STORE: RunStore | None = None
_DEFAULT_LOCK = threading.Lock()


def default_store() -> RunStore:
    global _DEFAULT_STORE
    with _DEFAULT_LOCK:
        if _DEFAULT_STORE is None:
            _DEFAULT_STORE = RunStore()
        return _DEFAULT_STORE


def reset_default_store() -> None:
    global _DEFAULT_STORE
    with _DEFAULT_LOCK:
        _DEFAULT_STORE = None
