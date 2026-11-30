import json
import sqlite3

from evals import bird


def make_bird(tmp_path):
    root = tmp_path / "MINIDEV"
    dbdir = root / "dev_databases" / "shop"
    dbdir.mkdir(parents=True)
    c = sqlite3.connect(dbdir / "shop.sqlite")
    c.executescript("CREATE TABLE item(id INTEGER PRIMARY KEY, name TEXT, price REAL);"
                    "INSERT INTO item VALUES (1,'a',2.5),(2,'b',4.0),(3,'c',9.0);")
    c.commit()
    c.close()
    qs = [
        {"question_id": 0, "db_id": "shop", "question": "How many items?", "evidence": "",
         "SQL": "SELECT COUNT(*) FROM item", "difficulty": "simple"},
        {"question_id": 1, "db_id": "shop", "question": "Expensive item names", "evidence": "expensive means price > 3",
         "SQL": "SELECT name FROM item WHERE price > 3", "difficulty": "moderate"},
    ]
    (root / "mini_dev_sqlite.json").write_text(json.dumps(qs))
    return root


def test_dry_run_scores_gold_as_correct(tmp_path):
    root = make_bird(tmp_path)
    out = tmp_path / "out"
    m = bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(out)])
    assert m["execution_accuracy"] == 1.0
    assert m["by_difficulty"]["moderate"]["accuracy"] == 1.0
    assert m["dry_run"] is True and m["pii_masking"] is False
    assert list(out.glob("*.jsonl"))


def test_resume_skips_done_questions(tmp_path):
    root = make_bird(tmp_path)
    out = tmp_path / "out"
    bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(out), "--limit", "1"])
    m = bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(out), "--resume"])
    assert m["n_questions"] == 2
    lines = next(out.glob("*.jsonl")).read_text().splitlines()
    assert len(lines) == 2


def test_evidence_goes_into_prompt():
    assert "Hint: price > 3" in bird.prompt_for({"question": "q", "evidence": "price > 3"})
    assert bird.prompt_for({"question": "q", "evidence": ""}) == "q"


def test_set_comparison_is_exact():
    assert bird.result_set([(1,), (1,)]) == bird.result_set([(1,)])
    assert bird.result_set([(0.121,)]) != bird.result_set([(0.124,)])


def wrong_stub(sql):
    from askdata.models import StubModel
    m = StubModel(lambda question, call_idx, messages: f"```sql\n{sql}\n```")
    m.name = "wrong"
    return m


def test_wrong_answer_scores_zero_and_gold_errors_count_against(tmp_path, monkeypatch):
    root = make_bird(tmp_path)
    monkeypatch.setattr(bird, "build_model", lambda backend, name: wrong_stub("SELECT 42"))
    m = bird.main(["--bird-dir", str(root), "--model", "x", "--backend", "ollama", "--out", str(tmp_path / "o")])
    assert m["execution_accuracy"] == 0.0


def test_row_overflow_is_not_correct(tmp_path, monkeypatch):
    root = make_bird(tmp_path)
    monkeypatch.setattr(bird, "MAX_ROWS", 1)
    m = bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(tmp_path / "o")])
    # q0 returns 1 row (fine); q1 gold returns 2 rows > cap -> gold error, counted as not correct
    assert m["n_gold_errors"] == 1
    assert m["execution_accuracy"] == 0.5
    assert m["execution_accuracy_excl_gold_errors"] == 1.0
    assert m["by_difficulty"]["moderate"] == {"n": 1, "accuracy": 0.0}


def test_existing_progress_needs_resume(tmp_path):
    import pytest
    root = make_bird(tmp_path)
    out = tmp_path / "o"
    bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(out)])
    with pytest.raises(SystemExit):
        bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(out)])


def test_resume_with_limit_reports_only_current(tmp_path):
    root = make_bird(tmp_path)
    out = tmp_path / "o"
    bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(out)])
    m = bird.main(["--bird-dir", str(root), "--model", "stub", "--out", str(out), "--resume", "--limit", "1"])
    assert m["n_questions"] == 1
