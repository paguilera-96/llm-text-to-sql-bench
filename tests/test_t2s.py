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
    assert run([{"label": "o", "provider": "oracle", "model": "-"}], str(out), db=db) == 90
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


def fake_model(monkeypatch, replies):
    """Replace the API with a fixed list of replies; returns the prompts and temperatures it was sent."""
    from t2s import run as runner
    from t2s.llm import Completion

    seen = []

    def complete(provider, model, system, user, temperature=0.0, **k):
        seen.append((user, temperature))
        reply = replies[min(len(seen), len(replies)) - 1]
        if isinstance(reply, Exception):
            raise reply
        return Completion(reply, 10, 5, 0.1)

    monkeypatch.setattr(runner, "complete", complete)
    return seen


M = {"label": "x", "provider": "fake", "model": "x"}


def test_repair_keeps_the_first_verdict_and_sends_only_the_error(tmp_path, db, monkeypatch):
    seen = fake_model(monkeypatch, ["SELECT COUNT(* FROM products", Q["q01"].gold])
    out = tmp_path / "r.jsonl"
    run([M], str(out), only=["q01"], conditions=["schema"], db=db, repair=True)
    rec = json.loads(open(out).readline())
    assert rec["correct"] is False and rec["valid_sql"] is False      # first attempt stays as it was
    assert rec["repaired"] and rec["correct_final"]
    assert len(seen) == 2 and rec["sql_error"] in seen[1][0]


def test_a_query_that_runs_is_never_repaired_even_if_wrong(tmp_path, db, monkeypatch):
    seen = fake_model(monkeypatch, ["SELECT -1"])
    out = tmp_path / "w.jsonl"
    run([M], str(out), only=["q01"], conditions=["schema"], db=db, repair=True)
    rec = json.loads(open(out).readline())
    assert len(seen) == 1 and rec["correct_final"] is False and rec["repaired"] is False


def test_model_can_leave_temperature_out(tmp_path, db, monkeypatch):
    seen = fake_model(monkeypatch, [Q["q01"].gold])
    run([M | {"temperature": None}, M | {"label": "y"}], str(tmp_path / "t.jsonl"), only=["q01"],
        conditions=["schema"], db=db)
    assert [t for _, t in seen] == [None, 0.0]


def test_run_stops_after_repeated_api_errors_and_resume_retries_them(tmp_path, db, monkeypatch):
    from t2s.llm import LLMError
    from t2s.report import summarise

    out = tmp_path / "s.jsonl"
    seen = fake_model(monkeypatch, [LLMError("429: quota")])
    with pytest.raises(SystemExit):
        run([M], str(out), conditions=["schema"], db=db)
    assert len(seen) == 3
    fake_model(monkeypatch, ["SELECT -1"])
    assert run([M], str(out), conditions=["schema"], db=db) == 30     # the 3 failed cells are tried again
    assert " 30 calls " in summarise(str(out))                        # and counted once


def test_paid_models_only_run_when_named():
    import yaml

    from t2s.run import select_models

    models = yaml.safe_load(open("config/models.yaml", encoding="utf-8"))["models"]
    assert {m["provider"] for m in select_models(models, None)} == {"gemini"}
    assert [m["label"] for m in select_models(models, ["claude-haiku"])] == ["claude-haiku"]


def test_views_match_the_official_definitions(db):
    y25 = "order_date BETWEEN '2025-01-01' AND '2025-12-31'"
    through_views = {
        "q16": f"SELECT ROUND(SUM(revenue_chf), 2) FROM sales_lines WHERE {y25}",
        "q17": f"SELECT COUNT(*) FROM counted_orders WHERE {y25}",
        "q20": f"SELECT ROUND(SUM(revenue_chf) / COUNT(DISTINCT order_id), 2) FROM sales_lines WHERE {y25}",
        "q21": "SELECT SUM(units_sold) FROM sales_lines WHERE product = 'Espresso beans 1kg'",
        "q25": "SELECT category, ROUND(100.0 * SUM(units_returned) / SUM(units_ordered), 1) p FROM sales_lines "
               "GROUP BY category ORDER BY p DESC",
        "q26": "SELECT customer_id, ROUND(SUM(revenue_chf), 2) r FROM sales_lines GROUP BY 1 ORDER BY 2 DESC LIMIT 5",
        "q27": f"SELECT ROUND(SUM(revenue_chf), 2) FROM sales_lines WHERE currency = 'EUR' AND {y25}",
    }
    for qid, sql in through_views.items():
        res, err = run_readonly(db, sql)
        assert err is None and same_result(res, gold(db, qid), Q[qid].ordered), (qid, err)


def test_only_the_views_condition_mentions_the_views():
    from t2s.prompts import user_prompt

    assert [("sales_lines" in user_prompt("q", c)) for c in ("schema", "schema+definitions", "schema+definitions+views")
            ] == [False, False, True]
