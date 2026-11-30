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


def test_set_comparison():
    assert bird.result_set([(1,), (1,)]) == bird.result_set([(1,)])
