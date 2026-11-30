# askdata

An agent that answers business questions over a company database. It writes read-only SQL, checks it against guardrails, runs it, fixes its own errors, and returns the answer with the exact query and rows it used. When the data cannot answer the question, it says so.

## Why
Most "chat with your data" demos skip the hard parts: unsafe SQL, silent wrong answers, and no way to measure quality. askdata is built around those parts.

## Features
- **Guardrails**: SQL parsed with sqlglot; single SELECT/WITH only; writes, PRAGMA, ATTACH and multi-statement input rejected; row limit, per-query timeout and value-size limit; personal-data columns read back as NULL at the database layer (SQLite authorizer), whatever the query shape, with masking in the guard on top.
- **Self-correcting agent loop**: on a SQL error the error is fed back and the agent retries, up to a set number of attempts.
- **Refusals**: questions the data cannot answer are refused, and the refusal is scored.
- **Pluggable models**: local Ollama models by default (free); Anthropic or OpenAI when a key is set in the environment.
- **Traces**: every question is logged with SQL, attempts, latency, tokens and cost.
- **API**: `POST /ask`, `GET /health` (FastAPI).
- **Deploy**: Docker and Docker Compose, bound to localhost by default (the API has no auth yet: put one in front before exposing it). See `docs/runbook.md`.

## Evaluation
`evals/` holds 42 business questions over the Chinook sample database (34 answerable with gold SQL, 8 that should be refused). The runner scores execution accuracy, refusal accuracy, p50/p95 latency and average attempts, in two modes: `oneshot` and `agent`.

```
OLLAMA_URL=http://localhost:11434 MODEL=qwen2.5-coder:7b make eval
```

### Public benchmark: BIRD mini-dev
`evals/bird.py` runs the 500-question BIRD mini-dev (SQLite) set with BIRD-style execution accuracy (exact set comparison of result rows, headline over all questions), per difficulty, in both modes. It is resumable for long local runs:

```
BIRD_DIR=path/to/MINIDEV MODEL=qwen2.5-coder:7b make eval-bird
```

### Results
First real run, on a laptop CPU with a small local model. The sample is small (42 questions), so the difference between modes is 1 question and is not meaningful on its own. Raw files are in `results/chinook/`.

| Model | Set | Mode | Execution accuracy | Refusal accuracy | False refusals | p50 / p95 latency | Avg attempts | Cost |
|---|---|---|---|---|---|---|---|---|
| qwen2.5:3b (Ollama, CPU) | Chinook business, 34 + 8 | oneshot | 67.6% (23/34) | 87.5% (7/8) | 5.9% | 5.4 s / 16.0 s | 1.00 | $0 |
| qwen2.5:3b (Ollama, CPU) | Chinook business, 34 + 8 | agent | 70.6% (24/34) | 87.5% (7/8) | 8.8% | 5.6 s / 14.9 s | 1.10 | $0 |

Run on 2026-12-01. The generated `oneshot` report in `results/chinook/` shows 67.7% because the report rounds the value twice; 23/34 is 67.6%. BIRD mini-dev results and larger models are next.

## Quick start
```
make install
make test
make serve      # http://localhost:8000
```

## Roadmap
- MCP server, so any MCP client can use askdata as a tool
- Documents plus SQL in one agent, with citations verified against the source
- Cloud Run deploy script

Sample data: [Chinook database](https://github.com/lerocha/chinook-database) (MIT licence).
