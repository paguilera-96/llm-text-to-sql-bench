Run file: `2026-12.jsonl` · 180 calls · 3 repeat(s) per cell · prices checked on: not set

| Model | Condition | All 30 | Explicit (15) | Business (15) | Valid SQL | Median latency | Tokens in/out per call | Cost per 100 questions |
|---|---|---|---|---|---|---|---|---|
| gemini-flash-lite | schema | 53% | 100% | 7% | 98% | 1.45 s | 431 / 60 | – |
| gemini-flash-lite | schema+definitions | 82% | 80% | 84% | 92% | 1.75 s | 649 / 135 | – |

**Consistency** (share of questions where all repeats agree on right/wrong):

- gemini-flash-lite, schema: 100%
- gemini-flash-lite, schema+definitions: 83%
