import json

from evals import run as ev
from askdata import db
from askdata.agent import Agent
from askdata.guard import Guard
from tests.conftest import PII


def test_question_set_shape():
    qs = json.loads(ev.QUESTIONS.read_text())
    assert 38 <= len(qs) <= 45
    assert sum(not q["answerable"] for q in qs) == 8
    assert len({q["id"] for q in qs}) == len(qs)


def test_gold_sql_passes_guard_and_runs(conn, guard):
    for q in json.loads(ev.QUESTIONS.read_text()):
        if q["answerable"]:
            g = guard.check(q["gold_sql"])
            cols, rows = db.run_query(conn, g.sql, g.limit, 5)
            assert rows, q["id"]


def test_result_set_comparison_ignores_order_and_float_noise():
    assert ev.result_set([(1, 2.001), (3, 4)]) == ev.result_set([(3, 4), (1, 2.0)])
    assert ev.result_set([(1,)]) != ev.result_set([(2,)])


def test_percentile():
    assert ev.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 50) == 5
    assert ev.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == 10


def test_dry_run_pipeline(tmp_path, settings):
    out = ev.main(["--model", "stub", "--out", str(tmp_path)])
    assert out["execution_accuracy"] == 1.0 and out["refusal_accuracy"] == 1.0 and out["dry_run"]
    files = sorted(p.name for p in tmp_path.iterdir())
    assert any(f.endswith(".json") for f in files) and any(f.endswith(".md") for f in files)


def test_agent_beats_oneshot_with_flaky_stub(tmp_path):
    one = ev.main(["--model", "stub-flaky", "--mode", "oneshot", "--out", str(tmp_path)])
    ag = ev.main(["--model", "stub-flaky", "--mode", "agent", "--out", str(tmp_path)])
    assert ag["execution_accuracy"] > one["execution_accuracy"]
    assert ag["avg_attempts"] > one["avg_attempts"] == 1
