# Runbook

## Start
- Local: `make install && make serve`, then `curl -s localhost:8000/health`.
- Docker: `make up`, then `curl -s localhost:8080/health`. Ollama must be running on the host (`ollama serve`).

## Ask a question
`curl -s -X POST localhost:8080/ask -H 'content-type: application/json' -d '{"question":"Top 5 customers by total spend"}'`
The answer includes the SQL it ran and the rows it used.

## When something is wrong
| Symptom | Check | Fix |
|---|---|---|
| `/health` fails | container logs: `docker compose logs askdata` | rebuild with `make up` |
| Model errors or timeouts | `curl $OLLAMA_URL/api/tags` lists the model | `ollama pull <model>`; raise `ASKDATA_TIMEOUT_S` |
| "Query rejected" answers | traces table: `sqlite3 data/traces.sqlite 'select question, sql, attempts from traces order by rowid desc limit 5'` | expected for writes or multi-statement SQL; the guard is working |
| Wrong answers | run `make eval` and compare with the last results file | adjust the prompt or model, then re-run evals before merging |
| Slow answers | p95 in the latest results file | smaller model, lower `ASKDATA_MAX_ATTEMPTS` |

## Data safety
The database is opened read-only. Only single SELECT/WITH statements run, with a row limit and timeout. Columns listed in `config/pii.json` are masked.
