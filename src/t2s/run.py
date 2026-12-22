"""Run the benchmark: every model x condition x question x repeat, appended to a JSONL file.

    python -m t2s.run --config config/models.yaml --repeats 3 --out results/runs/2026-12-21.jsonl

Re-running with the same --out resumes: finished (model, condition, question, repeat)
cells are skipped and cells that failed at the API are tried again. The run stops after
MAX_API_ERRORS failed calls in a row (missing key, daily quota), so nothing is wasted.

With --repair, a query that does not run is sent back once with the database error. The
first attempt is always kept, so one run gives both scores.
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

import yaml

from .evaluate import extract_sql, run_readonly, same_result
from .llm import LLMError, complete
from .prompts import SYSTEM, repair_prompt, user_prompt
from .questions import QUESTIONS
from .shopdb import build

CONDITIONS = ["schema", "schema+definitions", "schema+definitions+views"]
MAX_API_ERRORS = 3


def database(path: str | None = None) -> str:
    path = path or os.path.join(tempfile.gettempdir(), "t2s_shop_2026_views.db")
    if not os.path.exists(path):
        build(path).close()
    return path


def run(models: list[dict], out: str, repeats: int = 1, conditions: list[str] = CONDITIONS,
        only: list[str] | None = None, db: str | None = None, temperature: float | None = 0.0,
        repair: bool = False) -> int:
    db = database(db)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if os.path.exists(out):
        for line in open(out, encoding="utf-8"):
            r = json.loads(line)
            if "error" not in r:
                done.add((r["label"], r["condition"], r["qid"], r["repeat"]))
    gold = {q.id: run_readonly(db, q.gold)[0] for q in QUESTIONS}
    n = failed_in_a_row = 0
    with open(out, "a", encoding="utf-8") as f:
        for m in models:
            temp = m.get("temperature", temperature)
            for cond in conditions:
                for q in QUESTIONS:
                    if only and q.id not in only:
                        continue
                    for rep in range(repeats):
                        if (m["label"], cond, q.id, rep) in done:
                            continue
                        rec = {"label": m["label"], "provider": m["provider"], "model": m["model"],
                               "condition": cond, "qid": q.id, "category": q.category,
                               "definitions": q.definitions, "repeat": rep}
                        try:
                            c = complete(m["provider"], m["model"], SYSTEM, user_prompt(q.question, cond),
                                         temperature=temp, oracle_answer=f"```sql\n{q.gold}\n```")
                        except LLMError as e:
                            rec.update(error=str(e)[:300], correct=False, valid_sql=False)
                            failed_in_a_row += 1
                        else:
                            failed_in_a_row = 0
                            sql = extract_sql(c.text)
                            res, err = run_readonly(db, sql)
                            rec.update(sql=sql, valid_sql=err is None, sql_error=err,
                                       correct=err is None and same_result(res, gold[q.id], q.ordered),
                                       input_tokens=c.input_tokens, output_tokens=c.output_tokens,
                                       latency_s=round(c.latency_s, 3))
                            if repair:
                                rec.update(_repair(m, q, cond, temp, db, gold[q.id], rec))
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        n += 1
                        print(f"{m['label']:<18} {cond:<25} {q.id} r{rep} "
                              f"{'ok ' if rec['correct'] else 'BAD'} {rec.get('error') or rec.get('sql_error') or ''}"[:160])
                        if failed_in_a_row >= MAX_API_ERRORS:
                            raise SystemExit(f"Stopped: {failed_in_a_row} API errors in a row. Last one: "
                                             f"{rec['error']}\nRun the same command again to resume.")
    return n


def _repair(m: dict, q, cond: str, temp: float | None, db: str, gold: list[tuple], rec: dict) -> dict:
    """One more attempt for a query that did not run. Queries that ran are left alone, right or wrong."""
    if rec["sql_error"] is None:
        return {"repaired": False, "correct_final": rec["correct"], "valid_final": True}
    try:
        c = complete(m["provider"], m["model"], SYSTEM, repair_prompt(q.question, cond, rec["sql"], rec["sql_error"]),
                     temperature=temp, oracle_answer=f"```sql\n{q.gold}\n```")
    except LLMError as e:
        return {"repaired": True, "correct_final": False, "valid_final": False, "repair_error": str(e)[:300]}
    sql = extract_sql(c.text)
    res, err = run_readonly(db, sql)
    return {"repaired": True, "repair_sql": sql, "repair_sql_error": err, "valid_final": err is None,
            "correct_final": err is None and same_result(res, gold, q.ordered),
            "repair_input_tokens": c.input_tokens, "repair_output_tokens": c.output_tokens}


def select_models(models: list[dict], labels: list[str] | None) -> list[dict]:
    """The models named on the command line, or every model not marked `optional` in the config."""
    if labels:
        return [m for m in models if m["label"] in labels]
    return [m for m in models if not m.get("optional")]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/models.yaml")
    ap.add_argument("--out", default="results/runs/run.jsonl")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--models", nargs="*", help="labels to run (default: all not marked optional)")
    ap.add_argument("--conditions", nargs="*", choices=CONDITIONS, default=CONDITIONS)
    ap.add_argument("--only", nargs="*", help="question ids, for a quick smoke test")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--repair", action="store_true", help="send a query that fails to run back once, with the error")
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    models = select_models(cfg["models"], a.models)
    print(f"{run(models, a.out, a.repeats, a.conditions, only=a.only, temperature=a.temperature, repair=a.repair)} calls written to {a.out}")


if __name__ == "__main__":
    main()
