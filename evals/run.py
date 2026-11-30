"""Eval runner: execution accuracy, refusal accuracy, latency percentiles, attempts.

  python -m evals.run --model qwen2.5-coder:7b --backend ollama --mode agent
  python -m evals.run --model stub            # deterministic dry run, proves the pipeline
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import time
from collections import Counter
from pathlib import Path

from askdata import db
from askdata.agent import Agent
from askdata.config import ROOT, Settings
from askdata.guard import Guard
from askdata.models import StubModel, build_model

QUESTIONS = Path(__file__).with_name("questions.json")


def norm(v):
    if isinstance(v, float):
        return round(v, 2)
    return v


def result_set(rows) -> Counter:
    """Order-insensitive multiset of normalised rows (column names ignored)."""
    return Counter(tuple(norm(v) for v in r) for r in rows)


def percentile(xs: list[float], p: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    k = max(0, math.ceil(p / 100 * len(xs)) - 1)
    return xs[k]


def make_stub(questions: list[dict], flaky: bool) -> StubModel:
    """Stub that 'knows' the gold SQL. flaky=True emits a broken query first on every third question."""
    gold = {q["question"]: (i, q) for i, q in enumerate(questions)}

    def respond(question, call_idx, messages):
        i, q = gold[question]
        if not q["answerable"]:
            return "REFUSE: the schema has no data for this"
        if flaky and i % 3 == 0 and call_idx == 0:
            return "```sql\nSELECT * FROM NoSuchTable\n```"
        return f"```sql\n{q['gold_sql']}\n```"

    m = StubModel(respond)
    m.name = "stub-flaky" if flaky else "stub"
    return m


def evaluate(agent: Agent, questions: list[dict], mode: str, gold_conn) -> dict:
    attempts = 1 if mode == "oneshot" else None
    rows_out, lat, att = [], [], []
    ok_ans = ok_ref = n_ans = n_ref = false_ref = 0
    cost = tokens = 0.0
    for q in questions:
        r = agent.ask(q["question"], max_attempts=attempts)
        lat.append(r.latency_ms)
        att.append(r.attempts)
        cost += r.cost_usd
        tokens += r.input_tokens + r.output_tokens
        if q["answerable"]:
            n_ans += 1
            _, gold_rows = db.run_query(gold_conn, q["gold_sql"], 10_000, 30)
            correct = r.status == "ok" and result_set(r.rows) == result_set(gold_rows)
            ok_ans += correct
            false_ref += r.status == "refused"
        else:
            n_ref += 1
            correct = r.status == "refused"
            ok_ref += correct
        rows_out.append({"id": q["id"], "answerable": q["answerable"], "difficulty": q["difficulty"],
                         "correct": bool(correct), "status": r.status, "attempts": r.attempts,
                         "latency_ms": r.latency_ms, "sql": r.sql, "error": r.error})
    n = len(questions)
    return {
        "n_questions": n, "n_answerable": n_ans, "n_unanswerable": n_ref,
        "execution_accuracy": round(ok_ans / n_ans, 4) if n_ans else None,
        "refusal_accuracy": round(ok_ref / n_ref, 4) if n_ref else None,
        "false_refusal_rate": round(false_ref / n_ans, 4) if n_ans else None,
        "latency_p50_ms": round(statistics.median(lat), 1), "latency_p95_ms": round(percentile(lat, 95), 1),
        "avg_attempts": round(statistics.mean(att), 3),
        "total_tokens": int(tokens), "cost_per_question_usd": round(cost / n, 6),
        "per_question": rows_out,
    }


def markdown(meta: dict, m: dict) -> str:
    pct = lambda x: "n/a" if x is None else f"{x*100:.1f}%"
    head = f"**Model:** `{meta['model']}`  **Mode:** {meta['mode']}  **Date:** {meta['date']}  **Set:** {meta['dataset']}"
    if meta["dry_run"]:
        head += "\n\n> DRY RUN with a stub model. These numbers prove the pipeline only. They are NOT a benchmark."
    return f"""{head}

| Metric | Value |
|---|---|
| Execution accuracy (answerable) | {pct(m['execution_accuracy'])} ({m['n_answerable']} questions) |
| Refusal accuracy (unanswerable) | {pct(m['refusal_accuracy'])} ({m['n_unanswerable']} questions) |
| False refusal rate | {pct(m['false_refusal_rate'])} |
| Latency p50 / p95 | {m['latency_p50_ms']} ms / {m['latency_p95_ms']} ms |
| Avg attempts | {m['avg_attempts']} |
| Cost per question | ${m['cost_per_question_usd']} |
"""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="stub", help="model name; 'stub' or 'stub-flaky' for dry runs")
    ap.add_argument("--backend", default=None, help="ollama | anthropic | openai (default from env)")
    ap.add_argument("--mode", choices=["agent", "oneshot"], default="agent")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "results"))
    a = ap.parse_args(argv)

    s = Settings()
    questions = json.loads(QUESTIONS.read_text())
    if a.limit:
        questions = questions[: a.limit]
    dry = a.model in ("stub", "stub-flaky")
    model = make_stub(questions, a.model == "stub-flaky") if dry else build_model(a.backend or s.backend, a.model)
    conn = db.connect_readonly(s.db_path, s.pii_columns)
    pii = s.pii_columns
    agent = Agent(conn, model, Guard(s.max_rows, pii), max_rows=s.max_rows, timeout_s=s.timeout_s,
                  max_attempts=s.max_attempts, price_in=s.price_in, price_out=s.price_out, pii=pii)
    m = evaluate(agent, questions, a.mode, db.connect_readonly(s.db_path))
    meta = {"model": model.name, "mode": a.mode, "date": time.strftime("%Y-%m-%d"), "dry_run": dry,
            "dataset": "chinook-business-v1", "max_attempts": 1 if a.mode == "oneshot" else s.max_attempts}
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"{re.sub(r'[^A-Za-z0-9._-]+', '_', model.name)}-{a.mode}-{meta['date']}"
    (out / f"{stem}.json").write_text(json.dumps({**meta, **m}, indent=1))
    md = markdown(meta, m)
    (out / f"{stem}.md").write_text(md)
    print(md)
    print(f"wrote {out / (stem + '.json')}")
    return {**meta, **m}


if __name__ == "__main__":
    main()
