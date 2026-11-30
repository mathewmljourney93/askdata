"""Read-only SQLite access, bounded execution and compact schema text."""
from __future__ import annotations

import sqlite3
import time
from pathlib import Path

_ALLOWED_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


class QueryTimeout(Exception):
    pass


_SAFE_PRAGMAS = {"table_info", "table_xinfo", "foreign_key_list"}


def _authorizer(action, arg1, arg2, dbname, source):
    if action == sqlite3.SQLITE_PRAGMA:  # introspection only; the guard rejects PRAGMA statements from users
        return sqlite3.SQLITE_OK if (arg1 or "").lower() in _SAFE_PRAGMAS else sqlite3.SQLITE_DENY
    if action in _ALLOWED_ACTIONS:
        if action == sqlite3.SQLITE_FUNCTION and (arg2 or "").lower() in {"load_extension", "readfile", "writefile"}:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def connect_readonly(path: str) -> sqlite3.Connection:
    """Open the database read-only (URI mode=ro) with query_only and an authorizer as extra layers."""
    uri = f"file:{Path(path).resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")
    conn.set_authorizer(_authorizer)
    return conn


def run_query(conn: sqlite3.Connection, sql: str, max_rows: int, timeout_s: float):
    """Execute with a wall-clock timeout. Returns (columns, rows)."""
    deadline = time.monotonic() + timeout_s
    conn.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        cur = conn.execute(sql)
        cols = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(max_rows)
        return cols, [tuple(r) for r in rows]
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
