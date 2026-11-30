from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

DDL = """CREATE TABLE IF NOT EXISTS traces (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  model TEXT,
  question TEXT NOT NULL,
  sql TEXT,
  status TEXT NOT NULL,
  error TEXT,
  attempts INTEGER NOT NULL,
  latency_ms REAL NOT NULL,
  input_tokens INTEGER DEFAULT 0,
  output_tokens INTEGER DEFAULT 0,
  tokens INTEGER DEFAULT 0,
  cost_usd REAL DEFAULT 0
)"""


class TraceStore:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._conn.execute(DDL)
        self._conn.commit()

    def log(self, *, model, question, sql, status, error, attempts, latency_ms, input_tokens, output_tokens, cost_usd) -> int:
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO traces (ts, model, question, sql, status, error, attempts, latency_ms, input_tokens,"
                " output_tokens, tokens, cost_usd) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (time.strftime("%Y-%m-%dT%H:%M:%S"), model, question, sql, status, error, attempts, latency_ms,
                 input_tokens, output_tokens, input_tokens + output_tokens, cost_usd))
            self._conn.commit()
            return cur.lastrowid

    def recent(self, n: int = 50) -> list[dict]:
        with self._lock:
            cur = self._conn.execute("SELECT * FROM traces ORDER BY id DESC LIMIT ?", (n,))
            cols = [d[0] for d in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]
