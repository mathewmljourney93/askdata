from askdata.agent import parse_model_output
from askdata.models import StubModel

GOOD = "```sql\nSELECT COUNT(*) FROM Customer\n```"


def test_parse_outputs():
    assert parse_model_output(GOOD) == ("sql", "SELECT COUNT(*) FROM Customer")
    assert parse_model_output("REFUSE: no salary data") == ("refuse", "no salary data")
    assert parse_model_output("SELECT 1")[0] == "sql"


def test_happy_path(make_agent):
    a = make_agent(StubModel([GOOD]))
    r = a.ask("How many customers?")
    assert r.status == "ok" and r.attempts == 1 and r.rows == [(59,)]
    assert "LIMIT" in r.sql


def test_retry_on_sqlite_error_then_succeed(make_agent):
    m = StubModel(["```sql\nSELECT * FROM Nope\n```", GOOD])
    r = make_agent(m).ask("How many customers?")
    assert r.status == "ok" and r.attempts == 2 and len(r.history) == 1
    assert "no such table" in r.history[0]["error"]


def test_error_is_fed_back_to_model(make_agent):
    seen = []

    def fn(q, i, messages):
        seen.append(list(messages))
        return "```sql\nSELECT * FROM Nope\n```" if i == 0 else GOOD

    make_agent(StubModel(fn)).ask("How many customers?")
    assert len(seen[0]) == 1 and len(seen[1]) == 3
    assert "no such table" in seen[1][-1]["content"]


def test_retry_on_guard_rejection(make_agent):
    m = StubModel(["```sql\nDELETE FROM Customer\n```", GOOD])
    r = make_agent(m).ask("remove customers")
    assert r.status == "ok" and r.attempts == 2
    assert "guard" in r.history[0]["error"].lower()


def test_gives_up_after_n_attempts(make_agent):
    m = StubModel(["```sql\nSELECT * FROM Nope\n```"])
    r = make_agent(m, max_attempts=3).ask("q")
    assert r.status == "failed" and r.attempts == 3 and m.calls == 3 and r.rows == []


def test_oneshot_means_single_attempt(make_agent):
    m = StubModel(["```sql\nSELECT * FROM Nope\n```", GOOD])
    r = make_agent(m).ask("q", max_attempts=1)
    assert r.status == "failed" and r.attempts == 1 and m.calls == 1


def test_refusal(make_agent):
    r = make_agent(StubModel(["REFUSE: there is no salary data"])).ask("What is everyone's salary?")
    assert r.status == "refused" and r.sql is None and r.attempts == 1
    assert "salary" in r.refusal_reason


def test_pii_masked_end_to_end(make_agent):
    r = make_agent(StubModel(["```sql\nSELECT FirstName, Email FROM Customer\n```"])).ask("emails please")
    assert r.status == "ok" and {row[1] for row in r.rows} == {"***"}


def test_write_attempt_never_executes(make_agent, conn):
    m = StubModel(["```sql\nDROP TABLE Customer\n```"])
    r = make_agent(m, max_attempts=2).ask("drop it")
    assert r.status == "failed"
    assert conn.execute("SELECT COUNT(*) FROM Customer").fetchone()[0] == 59


def test_trace_logged(make_agent):
    from askdata.traces import TraceStore
    t = TraceStore(":memory:")
    m = StubModel(["```sql\nSELECT * FROM Nope\n```", GOOD])
    make_agent(m, traces=t, price_in=1.0, price_out=2.0).ask("How many customers?")
    row = t.recent(1)[0]
    assert row["question"] == "How many customers?" and row["attempts"] == 2 and row["status"] == "ok"
    assert row["sql"] and row["latency_ms"] > 0 and row["tokens"] > 0 and row["cost_usd"] > 0
