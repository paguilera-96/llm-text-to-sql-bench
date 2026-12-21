import json

import pytest

from t2s.evaluate import extract_sql, run_readonly, same_result
from t2s.questions import QUESTIONS
from t2s.run import database, run

Q = {q.id: q for q in QUESTIONS}


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    return database(str(tmp_path_factory.mktemp("d") / "shop.db"))


def gold(db, qid):
    return run_readonly(db, Q[qid].gold)[0]


def test_every_gold_query_runs_and_returns_rows(db):
    for q in QUESTIONS:
        res, err = run_readonly(db, q.gold)
        assert err is None and res, q.id


def test_extract_sql():
    assert extract_sql("Here:\n```sql\nSELECT 1;\n```") == "SELECT 1"
    assert extract_sql("SELECT 2") == "SELECT 2"
    assert extract_sql("```\nSELECT 3\n```") == "SELECT 3"


def test_comparison_rules():
    assert same_result([(1, "a"), (2, "b")], [(2, "b"), (1, "a")], ordered=False)
    assert not same_result([(1, "a"), (2, "b")], [(2, "b"), (1, "a")], ordered=True)
    assert same_result([(30187.324,)], [(30187.32,)], ordered=False)
    assert not same_result([(30200.0,)], [(30187.32,)], ordered=False)
    assert same_result([(7, "Ana", 12.5)], [(7, 12.5)], ordered=True)        # extra column tolerated
    assert not same_result([(1,), (2,)], [(1,)], ordered=False)


def test_readonly_blocks_writes(db):
    res, err = run_readonly(db, "DELETE FROM orders")
    assert res is None and err
    assert run_readonly(db, "SELECT COUNT(*) FROM orders")[0][0][0] > 0


def test_naive_business_answers_are_marked_wrong(db):
    naive = {
        "q16": "SELECT ROUND(SUM(oi.quantity * oi.unit_price_cents) / 100.0, 2) FROM orders o JOIN order_items oi "
               "ON oi.order_id = o.order_id WHERE o.order_date LIKE '2025-%'",
        "q17": "SELECT COUNT(*) FROM orders WHERE order_date LIKE '2025-%'",
        "q18": "SELECT COUNT(DISTINCT customer_id) FROM orders WHERE order_date >= '2026-01-01'",
    }
    for qid, sql in naive.items():
        res, err = run_readonly(db, sql)
        assert err is None
        assert not same_result(res, gold(db, qid), Q[qid].ordered), qid


def test_oracle_scores_100(tmp_path, db):
    out = tmp_path / "o.jsonl"
    assert run([{"label": "o", "provider": "oracle", "model": "-"}], str(out), db=db) == 60
    recs = [json.loads(line) for line in open(out)]
    assert all(r["correct"] for r in recs)
    assert run([{"label": "o", "provider": "oracle", "model": "-"}], str(out), db=db) == 0   # resume skips done


def test_missing_key_is_recorded_not_crashing(tmp_path, db, monkeypatch):
    monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
    out = tmp_path / "m.jsonl"
    run([{"label": "m", "provider": "mistral", "model": "x"}], str(out), only=["q01"], conditions=["schema"], db=db)
    rec = json.loads(open(out).readline())
    assert rec["correct"] is False and "MISTRAL_API_KEY" in rec["error"]


def test_timeout_is_retried_then_recorded_not_crashing(tmp_path, db, monkeypatch):
    import requests

    from t2s import llm

    calls = []

    def slow(*a, **k):
        calls.append(1)
        raise requests.exceptions.ReadTimeout("read timed out")

    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setattr(llm.requests, "post", slow)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    out = tmp_path / "t.jsonl"
    run([{"label": "g", "provider": "gemini", "model": "x"}], str(out), only=["q01"], conditions=["schema"], db=db)
    rec = json.loads(open(out, encoding="utf-8").readline())
    assert len(calls) == 5
    assert rec["correct"] is False and "ReadTimeout" in rec["error"]
