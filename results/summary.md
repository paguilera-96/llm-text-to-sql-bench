Run file: `2026-12-v2.jsonl` · 180 calls · 3 repeat(s) per cell · prices checked on: not set

| Model | Condition | All 30 | Explicit (15) | Business (15) | Valid SQL | Median latency | Tokens in/out per call | Cost per 100 questions |
|---|---|---|---|---|---|---|---|---|
| gemini-flash-lite | schema | 53% | 100% | 7% | 97% | 2.59 s | 433 / 59 | – |
| gemini-flash-lite | schema+definitions | 89% | 93% | 84% | 92% | 2.57 s | 651 / 125 | – |

**Consistency** (share of questions where all repeats agree on right/wrong):

- gemini-flash-lite, schema: 100%
- gemini-flash-lite, schema+definitions: 87%
