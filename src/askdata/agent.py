"""question -> schema-aware prompt -> SQL -> guard -> execute -> (error feedback, retry) -> answer."""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from . import db
from .guard import Guard, GuardError
from .models import ModelClient
from .traces import TraceStore

SYSTEM = """You are a careful data analyst. Answer the user's question by writing ONE read-only SQLite query.

Database schema:
{schema}

Rules:
- Output exactly one SQL query inside a ```sql code block, and nothing else.
- Only SELECT (optionally with WITH). Never modify data. No PRAGMA, ATTACH or multiple statements.
- Columns marked [MASKED] are personal data and are hidden; do not select them.
- Use only tables and columns in the schema above.
- If the question cannot be answered from this schema (for example it asks about data that does not exist, about the future, or for opinions), reply with a single line: REFUSE: <short reason>
"""

_SQL_BLOCK = re.compile(r"```(?:sql|sqlite)?\s*(.*?)```", re.S | re.I)


def parse_model_output(text: str) -> tuple[str, str]:
    """Returns ('refuse', reason) or ('sql', query)."""
    t = text.strip()
    m = re.search(r"^\s*REFUSE\s*:\s*(.*)$", t, re.M | re.I)
    block = _SQL_BLOCK.search(t)
    if m and not block:
        return "refuse", m.group(1).strip() or "cannot be answered from the data"
    if block:
        return "sql", block.group(1).strip()
    if m:
        return "refuse", m.group(1).strip()
    return "sql", t


@dataclass
class AgentResult:
    status: str                      # ok | refused | failed
    question: str
    sql: str | None = None
    columns: list[str] = field(default_factory=list)
    rows: list[tuple] = field(default_factory=list)
    answer: str = ""
    attempts: int = 0
    error: str | None = None
    refusal_reason: str | None = None
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    history: list[dict] = field(default_factory=list)


class Agent:
    def __init__(self, conn, model: ModelClient, guard: Guard, *, max_rows=200, timeout_s=5.0, max_attempts=3,
                 traces: TraceStore | None = None, price_in=0.0, price_out=0.0, pii=frozenset()):
        self.conn, self.model, self.guard = conn, model, guard
        self.max_rows, self.timeout_s, self.max_attempts = max_rows, timeout_s, max_attempts
        self.traces, self.price_in, self.price_out = traces, price_in, price_out
        self.schema = db.introspect(conn)
        self.system = SYSTEM.format(schema=db.schema_text(self.schema, pii))

    def ask(self, question: str, max_attempts: int | None = None) -> AgentResult:
        n = max_attempts or self.max_attempts
        t0 = time.perf_counter()
        res = AgentResult(status="failed", question=question)
        messages = [{"role": "user", "content": question}]
        for attempt in range(1, n + 1):
            res.attempts = attempt
            out = self.model.complete(self.system, messages)
            res.input_tokens += out.input_tokens
            res.output_tokens += out.output_tokens
            kind, payload = parse_model_output(out.text)
            if kind == "refuse":
                res.status, res.refusal_reason = "refused", payload
                res.answer = f"I can't answer that from this database: {payload}"
                res.error = None
                break
            res.sql = payload
            err = None
            try:
                g = self.guard.check(payload)
                cols, rows = db.run_query(self.conn, g.sql, g.limit, self.timeout_s)
                rows = self.guard.mask_result(cols, rows)
                res.sql, res.columns, res.rows = g.sql, cols, rows
                res.status, res.error = "ok", None
                res.answer = f"Query returned {len(rows)} row(s)."
                break
            except GuardError as e:
                err = f"Rejected by SQL guard: {e}"
            except db.QueryTimeout as e:
                err = f"Timeout: {e}. Write a cheaper query."
            except Exception as e:  # sqlite3.Error etc.
                err = f"SQLite error: {e}"
            res.error = err
            res.history.append({"attempt": attempt, "sql": payload, "error": err})
            messages += [{"role": "assistant", "content": out.text},
                         {"role": "user", "content": f"That query failed.\nError: {err}\nReturn a corrected query."}]
        if res.status == "failed":
            res.answer = f"Could not produce a working query after {res.attempts} attempt(s)."
        res.latency_ms = round((time.perf_counter() - t0) * 1000, 2)
        res.cost_usd = (res.input_tokens * self.price_in + res.output_tokens * self.price_out) / 1e6
        if self.traces:
            self.traces.log(model=self.model.name, question=question, sql=res.sql, status=res.status,
                            error=res.error or res.refusal_reason, attempts=res.attempts, latency_ms=res.latency_ms,
                            input_tokens=res.input_tokens, output_tokens=res.output_tokens, cost_usd=res.cost_usd)
        return res
