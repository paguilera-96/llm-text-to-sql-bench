# llm-text-to-sql-bench

How well do current LLMs turn business questions into SQL, and how much does a written
layer of **business definitions** change the answer?

Each model gets 30 questions about a small online-shop database. Every generated query is
**executed** (read-only) and its result compared with the result of a gold query, not with
the SQL text. Each question runs in three conditions:

- **schema**: the model sees only the `CREATE TABLE` statements;
- **schema+definitions**: the model also sees the company's definitions. Revenue is net of
  cancellations and returns and converted to CHF, test accounts are excluded, and so on;
- **schema+definitions+views**: the model also gets two database views (`counted_orders`, `sales_lines`)
  that already apply those definitions, so it no longer has to rebuild them in every query.

The questions come in two kinds. 15 are **explicit** (*"How many rows in orders have status
'cancelled'?"*). 15 are **business** questions whose correct answer depends on the
definitions (*"What was the total revenue in 2025?"*). It is a small-scale version of
the question in my paper *The Semantic Layer as a Computation Contract*.

## Why the definitions matter, before any LLM is involved

The database has the traps a real warehouse has: cancelled orders stay in `orders`, internal
test accounts place orders, returns live in their own table, and orders are in CHF and EUR.
These are the answers a reasonable query that ignores them returns, against the official ones
(computed by `tests/`, no model involved):

| Question | Naive query | Official definition | Off by |
|---|---|---|---|
| Total revenue 2025 | 41,266.45 | 30,187.32 CHF | +36.7 % |
| Orders in 2025 | 239 | 198 | +20.7 % |
| Customers who ordered in 2026 | 166 | 148 | +12.2 % |
| Average order value 2025 | 172.66 | 152.46 CHF | +13.2 % |
| Customers with more than 3 orders | 72 | 42 | +71.4 % |

Every one of those naive queries is valid SQL. A model can be "right" about SQL and still
wrong about the business.

## Results

<!-- results:start -->
Run file: `2026-12-v2.jsonl` · 180 calls · 3 repeat(s) per cell · prices checked on: 2026-12-22

| Model | Condition | All 30 | Explicit (15) | Business (15) | Valid SQL | Median latency | Tokens in/out per call | Cost per 100 questions |
|---|---|---|---|---|---|---|---|---|
| gemini-flash-lite | schema | 53% | 100% | 7% | 97% | 2.59 s | 433 / 59 | $0.028 |
| gemini-flash-lite | schema+definitions | 89% | 93% | 84% | 92% | 2.57 s | 651 / 125 | $0.051 |

**Where business questions fail** (first attempt; the last column needs a run with `--repair`):

| Model | Condition | Right | Ran, wrong answer | Did not run | Right after one repair |
|---|---|---|---|---|---|
| gemini-flash-lite | schema | 3 / 45 | 39 | 3 | – |
| gemini-flash-lite | schema+definitions | 38 / 45 | 0 | 7 | – |

**Consistency** (share of questions where all repeats agree on right/wrong):

- gemini-flash-lite, schema: 100%
- gemini-flash-lite, schema+definitions: 87%
<!-- results:end -->

### What this first run says

One small model so far (Gemini 3.5 Flash-Lite), so read it as a first data point, not a ranking.

- **Without the definitions, 7 % of business answers are right**, although 42 of the 45 queries ran.
  Valid SQL says very little about whether the number is correct.
- **With the definitions, every business query that ran was right (38 of 38).** The 7 misses are all
  queries that did not run: 5 syntax errors and 2 ambiguous column names. For this model, what is left to fix is
  the SQL, not the business meaning.
- **Definitions are not free.** They add about 220 input tokens per call, and one explicit question
  (`q14`, busiest month *of 2025*) went from right to wrong in all three repeats because the
  model dropped the year filter.

The `--repair` step and the views condition were added after this run and have no results yet.

Limits: 15 business questions, one schema, and three repeats that are not independent, so a
difference of a few points between models means nothing here.

## Run it

```bash
pip install -e ".[dev]"
pytest -q                                   # offline: evaluator, gold queries, resume logic

export GEMINI_API_KEY=...                   # free tier; Claude and Mistral are optional and paid
# 1. check model names and prices in config/models.yaml (they change often)
# 2. smoke test: 2 questions, 1 model
python -m t2s.run --models gemini-flash-lite --only q01 q16 --out results/runs/smoke.jsonl
# 3. full run: 30 questions x 3 conditions x 3 repeats per model
python -m t2s.run --repeats 3 --repair --out results/runs/2026-12.jsonl
python -m t2s.report results/runs/2026-12.jsonl    # writes results/summary.md and the table above
```

A full run is 270 calls per model (30 questions x 3 conditions x 3 repeats). `--conditions` runs a subset. An interrupted run resumes
where it stopped and tries again the calls that failed at the API. Three API errors in a row stop
the run. A call that still has no answer in the final file counts as wrong.

`--repair` sends a query that does not run back to the model once, with the database error and
nothing else. The first attempt is kept, so the main table never includes repaired answers.

## How answers are scored

- The SQL is taken from the model's ```` ```sql ```` block and run against a read-only
  connection (`mode=ro`, `PRAGMA query_only`) with a 5-second limit.
- The result counts as correct if it equals the gold result as a multiset of rows. Order
  matters only where the question asks for it. Numbers match within 0.01. Extra columns
  are tolerated when the expected columns are all present (e.g. `customer_id, name, revenue`
  for "customer_id and revenue").
- Temperature 0, except for models that do not accept it (`temperature: null` in the config). With `--repeats 3` the report also shows how often a model gives
  the same right or wrong verdict on a question across repeats.

## Layout

```
src/t2s/shopdb.py     schema, business definitions, deterministic data generator (seed 2026)
src/t2s/questions.py  30 questions with gold SQL
src/t2s/llm.py        Anthropic, Mistral and Gemini over HTTPS (no SDKs), plus an offline oracle
src/t2s/evaluate.py   SQL extraction, read-only execution, result comparison
src/t2s/run.py        the benchmark loop (resumable JSONL)
src/t2s/report.py     summary tables
config/models.yaml    models and prices
```

## Licence

MIT
