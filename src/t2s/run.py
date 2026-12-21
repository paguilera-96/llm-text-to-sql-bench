"""Run the benchmark: every model x condition x question x repeat, appended to a JSONL file.

    python -m t2s.run --config config/models.yaml --repeats 3 --out results/runs/2026-12-21.jsonl

Re-running with the same --out resumes: finished (model, condition, question, repeat)
cells are skipped, so an interrupted run or a rate limit costs nothing.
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
from .prompts import SYSTEM, user_prompt
from .questions import QUESTIONS
from .shopdb import build

CONDITIONS = ["schema", "schema+definitions"]


def database(path: str | None = None) -> str:
    path = path or os.path.join(tempfile.gettempdir(), "t2s_shop_2026.db")
    if not os.path.exists(path):
        build(path).close()
    return path


def run(models: list[dict], out: str, repeats: int = 1, conditions: list[str] = CONDITIONS,
        only: list[str] | None = None, db: str | None = None, temperature: float | None = 0.0) -> int:
    db = database(db)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if os.path.exists(out):
        for line in open(out, encoding="utf-8"):
            r = json.loads(line)
            done.add((r["label"], r["condition"], r["qid"], r["repeat"]))
    gold = {q.id: run_readonly(db, q.gold)[0] for q in QUESTIONS}
    n = 0
    with open(out, "a", encoding="utf-8") as f:
        for m in models:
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
                                         temperature=temperature, oracle_answer=f"```sql\n{q.gold}\n```")
                        except LLMError as e:
                            rec.update(error=str(e)[:300], correct=False, valid_sql=False)
                        else:
                            sql = extract_sql(c.text)
                            res, err = run_readonly(db, sql)
                            rec.update(sql=sql, valid_sql=err is None, sql_error=err,
                                       correct=err is None and same_result(res, gold[q.id], q.ordered),
                                       input_tokens=c.input_tokens, output_tokens=c.output_tokens,
                                       latency_s=round(c.latency_s, 3))
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        f.flush()
                        n += 1
                        print(f"{m['label']:<18} {cond:<19} {q.id} r{rep} "
                              f"{'ok ' if rec['correct'] else 'BAD'} {rec.get('error') or rec.get('sql_error') or ''}"[:160])
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config/models.yaml")
    ap.add_argument("--out", default="results/runs/run.jsonl")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--models", nargs="*", help="labels to run (default: all in the config)")
    ap.add_argument("--only", nargs="*", help="question ids, for a quick smoke test")
    ap.add_argument("--temperature", type=float, default=0.0)
    a = ap.parse_args()
    cfg = yaml.safe_load(open(a.config, encoding="utf-8"))
    models = [m for m in cfg["models"] if not a.models or m["label"] in a.models]
    print(f"{run(models, a.out, a.repeats, only=a.only, temperature=a.temperature)} calls written to {a.out}")


if __name__ == "__main__":
    main()
