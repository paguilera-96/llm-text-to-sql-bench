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
