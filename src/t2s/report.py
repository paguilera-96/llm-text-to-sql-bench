"""Summarise a run file into tables and write them into the README.

    python -m t2s.report results/runs/2026-12-21.jsonl
"""

from __future__ import annotations

import json
import re
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

import yaml


def summarise(path: str, config: str = "config/models.yaml") -> str:
    cells = {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        cells[(r["label"], r["condition"], r["qid"], r["repeat"])] = r  # a resumed cell replaces its failed call
    recs = list(cells.values())
    cfg = yaml.safe_load(open(config, encoding="utf-8"))
    price = {m["label"]: (m.get("price_in"), m.get("price_out")) for m in cfg["models"]}
    groups = defaultdict(list)
    for r in recs:
        groups[(r["label"], r["condition"])].append(r)
    labels = list(dict.fromkeys(r["label"] for r in recs))
    reps = max(r["repeat"] for r in recs) + 1
    acc = lambda rs: 100 * sum(r["correct"] for r in rs) / max(1, len(rs))  # noqa: E731
    lines = [f"Run file: `{Path(path).name}` · {len(recs)} calls · {reps} repeat(s) per cell · "
             f"prices checked on: {cfg.get('prices_checked_on') or 'not set'}", "",
             "| Model | Condition | All 30 | Explicit (15) | Business (15) | Valid SQL | Median latency | "
             "Tokens in/out per call | Cost per 100 questions |",
             "|---|---|---|---|---|---|---|---|---|"]
    for lab in labels:
        for cond in ("schema", "schema+definitions"):
            rs = groups.get((lab, cond))
            if not rs:
                continue
            ok = [r for r in rs if "error" not in r]
            explicit = [r for r in rs if not r["definitions"]]
            business = [r for r in rs if r["definitions"]]
            tin = st.mean(r["input_tokens"] for r in ok) if ok else 0
            tout = st.mean(r["output_tokens"] for r in ok) if ok else 0
            pin, pout = price.get(lab, (None, None))
            cost = f"${100 * (tin * pin + tout * pout) / 1e6:.3f}" if pin is not None and pout is not None else "–"
            lat = f"{st.median(r['latency_s'] for r in ok):.2f} s" if ok else "–"
            lines.append(f"| {lab} | {cond} | {acc(rs):.0f}% | {acc(explicit):.0f}% | {acc(business):.0f}% | "
                         f"{100 * sum(r['valid_sql'] for r in rs) / len(rs):.0f}% | {lat} | {tin:.0f} / {tout:.0f} | {cost} |")
    errs = sum("error" in r for r in recs)
    if errs:
        lines += ["", f"{errs} calls failed at the API and count as wrong."]
    lines += ["", "**Where business questions fail** (first attempt; the last column needs a run with `--repair`):", "",
              "| Model | Condition | Right | Ran, wrong answer | Did not run | Right after one repair |",
              "|---|---|---|---|---|---|"]
    for lab in labels:
        for cond in ("schema", "schema+definitions"):
            rs = [r for r in groups.get((lab, cond), []) if r["definitions"] and "error" not in r]
            if not rs:
                continue
            right, invalid = sum(r["correct"] for r in rs), sum(not r["valid_sql"] for r in rs)
            fixed = (f"{sum(r['correct_final'] for r in rs)} / {len(rs)}"
                     if all("correct_final" in r for r in rs) else "–")
            lines.append(f"| {lab} | {cond} | {right} / {len(rs)} | {len(rs) - right - invalid} | {invalid} | {fixed} |")
    if reps > 1:
        lines += ["", "**Consistency** (share of questions where all repeats agree on right/wrong):", ""]
        for lab in labels:
            for cond in ("schema", "schema+definitions"):
                by_q = defaultdict(set)
                for r in groups.get((lab, cond), []):
                    by_q[r["qid"]].add(r["correct"])
                if by_q:
                    lines.append(f"- {lab}, {cond}: {100 * sum(len(v) == 1 for v in by_q.values()) / len(by_q):.0f}%")
    return "\n".join(lines)


def main() -> None:
    path = sys.argv[1]
    table = summarise(path)
    print(table)
    Path("results/summary.md").write_text(table + "\n", encoding="utf-8")
    readme = Path("README.md")
    s = readme.read_text(encoding="utf-8")
    s = re.sub(r"(<!-- results:start -->\n).*?(\n<!-- results:end -->)", lambda m: m[1] + table + m[2], s, flags=re.S)
    readme.write_text(s, encoding="utf-8")


if __name__ == "__main__":
    main()
