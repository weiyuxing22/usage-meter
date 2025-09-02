from __future__ import annotations
import sqlite3
import threading
from typing import Iterable, Tuple, Optional

DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS usage_events (
    user_id    TEXT NOT NULL,
    ts         INTEGER NOT NULL,
    tokens     INTEGER NOT NULL,
    request_id TEXT NOT NULL UNIQUE,
    model      TEXT,
    latency_ms INTEGER
);
CREATE INDEX IF NOT EXISTS idx_usage_user_ts ON usage_events(user_id, ts);
CREATE INDEX IF NOT EXISTS idx_usage_ts ON usage_events(ts);
"""

class UsageStore:
    """Tiny durable usage store with idempotency on request_id."""
    def __init__(self, path: str = "usage.db"):
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            for stmt in DDL.strip().split(";"):
                s = stmt.strip()
                if s:
                    self._conn.execute(s)

    def add_event(
        self,
        user_id: str,
        ts: int,
        tokens: int,
        request_id: str,
        model: Optional[str] = None,
        latency_ms: Optional[int] = None,
    ) -> bool:
        """True if inserted, False if duplicate request_id (idempotent)."""
        with self._lock, self._conn:
            try:
                self._conn.execute(
                    "INSERT INTO usage_events (user_id, ts, tokens, request_id, model, latency_ms) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, ts, tokens, request_id, model, latency_ms),
                )
                return True
            except sqlite3.IntegrityError:
                return False

    def add_batch(self, events: Iterable[Tuple[str, int, int, str, Optional[str], Optional[int]]]) -> int:
        ok = 0
        with self._lock, self._conn:
            for e in events:
                try:
                    self._conn.execute(
                        "INSERT INTO usage_events (user_id, ts, tokens, request_id, model, latency_ms) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        e,
                    )
                    ok += 1
                except sqlite3.IntegrityError:
                    pass
        return ok

    def total(self, user_id: str) -> int:
        cur = self._conn.execute(
            "SELECT COALESCE(SUM(tokens),0) AS t FROM usage_events WHERE user_id=?",
            (user_id,),
        )
        return int(cur.fetchone()["t"])

    def range_total(self, user_id: str, start_ts: int, end_ts: int) -> int:
        cur = self._conn.execute(
            "SELECT COALESCE(SUM(tokens),0) AS t FROM usage_events WHERE user_id=? AND ts BETWEEN ? AND ?",
            (user_id, start_ts, end_ts),
        )
        return int(cur.fetchone()["t"])

    def top_k(self, k: int, start_ts: int, end_ts: int):
        cur = self._conn.execute(
            "SELECT user_id, SUM(tokens) AS t FROM usage_events "
            "WHERE ts BETWEEN ? AND ? GROUP BY user_id ORDER BY t DESC LIMIT ?",
            (start_ts, end_ts, k),
        )
        return [(row["user_id"], int(row["t"])) for row in cur.fetchall()]