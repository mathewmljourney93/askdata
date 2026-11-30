from __future__ import annotations

from fastapi import FastAPI
from pydantic import BaseModel, Field

from . import __version__, db
from .agent import Agent
from .config import Settings
from .guard import Guard
from .models import build_model
from .traces import TraceStore


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    mode: str = Field("agent", pattern="^(agent|oneshot)$")


def build_agent(settings: Settings | None = None, model=None) -> Agent:
    s = settings or Settings()
    pii = s.pii_columns
    conn = db.connect_readonly(s.db_path, pii)
    return Agent(conn, model or build_model(s.backend, s.model), Guard(s.max_rows, pii), max_rows=s.max_rows,
                 timeout_s=s.timeout_s, max_attempts=s.max_attempts, traces=TraceStore(s.traces_db),
                 price_in=s.price_in, price_out=s.price_out, pii=pii)


def create_app(agent: Agent | None = None) -> FastAPI:
    app = FastAPI(title="askdata", version=__version__)
    holder = {"agent": agent}

    def get_agent() -> Agent:
        if holder["agent"] is None:
            holder["agent"] = build_agent()
        return holder["agent"]

    @app.get("/health")
    def health():
        a = holder["agent"]
        return {"status": "ok", "version": __version__, "tables": len(a.schema) if a else None,
                "model": a.model.name if a else None}

    @app.post("/ask")
    def ask(req: AskRequest):
        a = get_agent()
        r = a.ask(req.question, max_attempts=1 if req.mode == "oneshot" else None)
        return {"status": r.status, "answer": r.answer, "sql": r.sql, "columns": r.columns,
                "rows": [list(x) for x in r.rows], "attempts": r.attempts, "error": r.error,
                "refusal_reason": r.refusal_reason, "latency_ms": r.latency_ms,
                "tokens": r.input_tokens + r.output_tokens, "cost_usd": r.cost_usd}

    return app


def app_factory() -> FastAPI:
    return create_app(build_agent())
