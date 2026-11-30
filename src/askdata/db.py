"""Read-only SQLite access, bounded execution and compact schema text."""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path

_ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


class QueryTimeout(Exception):
    pass


class ResultTooLarge(Exception):
    pass


_SAFE_PRAGMAS = {"table_info", "table_xinfo", "foreign_key_list"}


MAX_VALUE_BYTES = 100_000  # caps any single string/blob value (stops randomblob/printf memory blow-ups)
MAX_COLUMNS = 64  # caps result width (SQLITE_LIMIT_COLUMN)
MAX_RESULT_BYTES = 2_000_000  # caps the whole result set
PROGRESS_STEPS = 1_000  # how often (VM steps) the timeout is checked
_LOCKS: dict[int, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def _lock_for(conn: sqlite3.Connection) -> threading.Lock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(id(conn), threading.Lock())


def _make_authorizer(pii: frozenset[str]):
    def authorizer(action, arg1, arg2, dbname, source):
        # Personal-data columns read back as NULL however the query is written (aliases, CTEs, UNION, *).
        if action == sqlite3.SQLITE_READ and (arg2 or "").lower() in pii:
            return sqlite3.SQLITE_IGNORE
        return _authorizer(action, arg1, arg2, dbname, source)
    return authorizer


def _authorizer(action, arg1, arg2, dbname, source):
    if action == sqlite3.SQLITE_PRAGMA:  # introspection only; the guard rejects PRAGMA statements from users
        return sqlite3.SQLITE_OK if (arg1 or "").lower() in _SAFE_PRAGMAS else sqlite3.SQLITE_DENY
    if action in _ALLOWED_ACTIONS:
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in {"load_extension", "readfile", "writefile"}:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect_readonly(path: str, pii: frozenset[str] = frozenset()) -> sqlite3.Connection:
    """Open the database read-only (URI mode=ro) with query_only, a value-size limit and an authorizer
    that blocks writes and reads personal-data columns as NULL."""
    uri = f"file:{Path(path).resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    conn.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)
    conn.setlimit(sqlite3.SQLITE_LIMIT_COLUMN, MAX_COLUMNS)
    conn.set_authorizer(_make_authorizer(frozenset(c.lower() for c in pii)) if pii else _authorizer)
    return conn


def run_query(conn: sqlite3.Connection, sql: str, max_rows: int, timeout_s: float):
    """Execute with a wall-clock timeout. Returns (columns, rows).
    Queries on one connection are serialised so each keeps its own timeout."""
    with _lock_for(conn):
        return _run_locked(conn, sql, max_rows, timeout_s)


def _run_locked(conn: sqlite3.Connection, sql: str, max_rows: int, timeout_s: float):
    deadline = time.monotonic() + timeout_s
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, PROGRESS_STEPS)
    try:
        cur = conn.execute(sql)
        cols = [d[0] for d in cur.description or []]
        rows, size = [], 0
        for r in cur:
            size += sum(len(v) if isinstance(v, (str, bytes)) else 8 for v in r)
            if size > MAX_RESULT_BYTES:
                raise ResultTooLarge(f"result is larger than {MAX_RESULT_BYTES} bytes; select fewer rows or columns")
            rows.append(tuple(r))
            if len(rows) >= max_rows:
                break
            if time.monotonic() > deadline:
                raise QueryTimeout(f"query exceeded {timeout_s}s")
        return cols, rows
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e).lower():
            raise QueryTimeout(f"query exceeded {timeout_s}s") from e
        raise
    finally:
        conn.set_progress_handler(None, 0)


def introspect(conn: sqlite3.Connection) -> dict[str, dict]:
    """{table: {"columns": [(name, type, pk)], "fks": [(col, ref_table, ref_col)]}}"""
    out: dict[str, dict] = {}
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    for t in tables:
        cols = [(r[1], r[2] or "", bool(r[5])) for r in conn.execute(f'PRAGMA table_info("{t}")')]
        fks = [(r[3], r[2], r[4]) for r in conn.execute(f'PRAGMA foreign_key_list("{t}")')]
        out[t] = {"columns": cols, "fks": fks}
    return out


def schema_text(schema: dict[str, dict], pii: frozenset[str] = frozenset()) -> str:
    """Compact prompt-ready schema. PII columns are listed as masked so the model does not rely on them."""
    lines = []
    for t, info in schema.items():
        parts = []
        for name, typ, pk in info["columns"]:
            s = f"{name} {typ}".strip()
            if pk:
                s += " PK"
            if name.lower() in pii:
                s += " [MASKED]"
            parts.append(s)
        lines.append(f"{t}({', '.join(parts)})")
        for col, rt, rc in info["fks"]:
            lines.append(f"  FK {t}.{col} -> {rt}.{rc}")
    return "\n".join(lines)
