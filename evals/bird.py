"""BIRD mini-dev runner (public text-to-SQL benchmark, 500 questions over 11 SQLite databases).

  python -m evals.bird --bird-dir path/to/MINIDEV --model qwen2.5-coder:7b --backend ollama --mode agent

--bird-dir is the unzipped folder that holds mini_dev_sqlite.json and dev_databases/<db_id>/<db_id>.sqlite.
Scoring follows BIRD's execution accuracy: the predicted and gold result sets are compared as sets.
BIRD's "evidence" hint is given to the model with the question, as in the official setup.
Personal-data masking is switched off for the benchmark, so masking cannot change the answers.
Progress goes to a .jsonl file after every question, so an interrupted run continues with --resume.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import time
from collections import defaultdict
from pathlib import Path

from askdata import db
from askdata.agent import Agent
from askdata.config import ROOT, Settings
from askdata.guard import Guard
from askdata.models import StubModel, build_model
from evals.run import percentile

GOLD_TIMEOUT_S = 60
MAX_ROWS = 10_000


def find_questions(bird_dir: Path) -> Path:
    for name in ("mini_dev_sqlite.json", "mini_dev_sqlite_gold.json", "dev.json"):
        hits = sorted(bird_dir.rglob(name))
        if hits:
            return hits[0]
    raise SystemExit(f"no mini_dev_sqlite.json under {bird_dir}")


def find_db(bird_dir: Path, db_id: str) -> Path:
    hits = sorted(bird_dir.rglob(f"{db_id}.sqlite"))
    if not hits:
        raise SystemExit(f"database {db_id}.sqlite not found under {bird_dir}")
    return hits[0]


def result_set(rows) -> set:
    """BIRD compares raw result sets: set(pred) == set(gold), no rounding."""
    return {tuple(r) for r in rows}


def prompt_for(q: dict) -> str:
    ev = (q.get("evidence") or "").strip()
    return f"{q['question']}\nHint: {ev}" if ev else q["question"]


def gold_stub(questions: list[dict]) -> StubModel:
    gold = {prompt_for(q): q["SQL"] for q in questions}
    m = StubModel(lambda question, call_idx, messages: f"```sql\n{gold[question]}\n```")
    m.name = "stub"
    return m


def summarise(rows: list[dict]) -> dict:
    """Headline accuracy is over ALL questions (a gold error counts as not correct), as BIRD reports it.
    The accuracy over questions whose gold query ran is reported separately."""
    scored = [r for r in rows if not r.get("gold_error")]
    by_diff = defaultdict(list)
    for r in rows:  # all questions; a gold error counts as not correct, as in the headline
        by_diff[r["difficulty"]].append(bool(r["correct"]))
    lat = [r["latency_ms"] for r in scored]
    acc = lambda xs: round(sum(xs) / len(xs), 4) if xs else None
    return {
        "n_questions": len(rows), "n_scored": len(scored), "n_gold_errors": len(rows) - len(scored),
        "execution_accuracy": acc([bool(r["correct"]) for r in rows]),
        "execution_accuracy_excl_gold_errors": acc([r["correct"] for r in scored]),
        "by_difficulty": {d: {"n": len(v), "accuracy": acc(v)} for d, v in sorted(by_diff.items())},
        "latency_p50_ms": round(statistics.median(lat), 1) if lat else None,
        "latency_p95_ms": round(percentile(lat, 95), 1) if lat else None,
        "avg_attempts": round(statistics.mean(r["attempts"] for r in scored), 3) if scored else None,
        "status_counts": {s: sum(r["status"] == s for r in scored) for s in ("ok", "failed", "refused")},
    }


def markdown(meta: dict, m: dict) -> str:
    pct = lambda x: "n/a" if x is None else f"{x*100:.1f}%"
    lines = [f"**BIRD mini-dev** **Model:** `{meta['model']}` **Mode:** {meta['mode']} **Date:** {meta['date']}"]
    if meta["dry_run"]:
        lines.append("\n> DRY RUN with a stub model that returns the gold SQL. NOT a benchmark result.")
    lines += ["", "| Metric | Value |", "|---|---|",
              f"| Execution accuracy | {pct(m['execution_accuracy'])} ({m['n_questions']} questions) |",
              f"| Excluding gold errors | {pct(m['execution_accuracy_excl_gold_errors'])} ({m['n_scored']} questions) |"]
    for d, v in m["by_difficulty"].items():
        lines.append(f"| {d} | {pct(v['accuracy'])} ({v['n']}) |")
    lines += [f"| Latency p50 / p95 | {m['latency_p50_ms']} ms / {m['latency_p95_ms']} ms |",
              f"| Avg attempts | {m['avg_attempts']} |",
              f"| Gold queries that failed to run (excluded) | {m['n_gold_errors']} |"]
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bird-dir", required=True)
    ap.add_argument("--model", default="stub")
    ap.add_argument("--backend", default=None)
    ap.add_argument("--mode", choices=["agent", "oneshot"], default="agent")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "results"))
    a = ap.parse_args(argv)

    bird = Path(a.bird_dir)
    questions = json.loads(find_questions(bird).read_text(encoding="utf-8"))
    if a.limit:
        questions = questions[: a.limit]
    s = Settings()
    dry = a.model == "stub"
    model = gold_stub(questions) if dry else build_model(a.backend or s.backend, a.model)
    attempts = 1 if a.mode == "oneshot" else s.max_attempts
    date = time.strftime("%Y-%m-%d")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    stem = f"bird-minidev-{re.sub(r'[^A-Za-z0-9._-]+', '_', model.name)}-{a.mode}"  # no date: runs cross midnight
    progress = out / f"{stem}.jsonl"
    if progress.exists() and not a.resume:
        raise SystemExit(f"{progress} exists: pass --resume to continue it, or move it away to start over")
    done = {}
    if a.resume and progress.exists():
        for line in progress.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[r["question_id"]] = r
    agents, gold_conns = {}, {}
    with progress.open("a", encoding="utf-8") as fh:
        for i, q in enumerate(questions):
            qid = q.get("question_id", i)
            if qid in done:
                continue
            dbid = q["db_id"]
            if dbid not in agents:
                path = str(find_db(bird, dbid))
                # one row over the cap, so an overflow is detected instead of silently truncated
                agents[dbid] = Agent(db.connect_readonly(path), model, Guard(MAX_ROWS + 1), max_rows=MAX_ROWS + 1,
                                     timeout_s=s.timeout_s, max_attempts=s.max_attempts)
                gold_conns[dbid] = db.connect_readonly(path)
            rec = {"question_id": qid, "db_id": dbid, "difficulty": q.get("difficulty", "unknown")}
            try:
                _, gold_rows = db.run_query(gold_conns[dbid], q["SQL"], MAX_ROWS + 1, GOLD_TIMEOUT_S)
                if len(gold_rows) > MAX_ROWS:
                    raise ValueError(f"gold result has more than {MAX_ROWS} rows")
            except Exception as e:  # gold too large or too slow under the safety limits
                rec.update(gold_error=str(e)[:200], correct=False, status="skipped", attempts=0, latency_ms=0)
            else:
                r = agents[dbid].ask(prompt_for(q), max_attempts=attempts)
                overflow = len(r.rows) > MAX_ROWS
                rec.update(correct=r.status == "ok" and not overflow and result_set(r.rows) == result_set(gold_rows),
                           status=r.status, attempts=r.attempts, latency_ms=r.latency_ms, sql=r.sql, error=r.error)
            done[qid] = rec
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            if (len(done)) % 25 == 0:
                print(f"{len(done)}/{len(questions)} done", flush=True)
    ids = [q.get("question_id", i) for i, q in enumerate(questions)]
    m = summarise([done[i] for i in ids if i in done])
    meta = {"model": model.name, "mode": a.mode, "date": date, "dry_run": dry, "dataset": "bird-minidev-sqlite",
            "max_attempts": attempts, "pii_masking": False, "max_rows": MAX_ROWS}
    (out / f"{stem}.json").write_text(json.dumps({**meta, **m}, indent=1))
    md = markdown(meta, m)
    (out / f"{stem}.md").write_text(md)
    print(md)
    return {**meta, **m}


if __name__ == "__main__":
    main()
