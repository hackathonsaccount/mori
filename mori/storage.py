"""SQLite persistence for discovery runs."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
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

    def count(self) -> int:
        self.init()
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0])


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
