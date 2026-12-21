"""Execution-based scoring: run the predicted SQL read-only and compare result sets."""

from __future__ import annotations

import re
import sqlite3
import time
from collections import Counter

FENCE = re.compile(r"```(?:sql|sqlite)?\s*(.*?)```", re.S | re.I)


def extract_sql(text: str) -> str:
    m = FENCE.findall(text)
    sql = (m[-1] if m else text).strip()
    return sql.rstrip(";").strip()


def _norm(v):
    if isinstance(v, float):
        return round(v, 2)
    if isinstance(v, int):
        return float(v)
    if isinstance(v, str):
        try:
            return round(float(v), 2)
        except ValueError:
            return v.strip()
    return v


def _rows(rs: list[tuple]) -> list[tuple]:
    return [tuple(_norm(v) for v in r) for r in rs]


def _close(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return abs(a - b) <= max(0.011, 1e-4 * abs(b))
    return a == b


def same_result(pred: list[tuple], gold: list[tuple], ordered: bool) -> bool:
    p, g = _rows(pred), _rows(gold)
    if len(p) != len(g):
        return False
    if p and g and len(p[0]) != len(g[0]):
        # allow extra columns only if the gold columns appear, in order, as a subset (e.g. id + name)
        if len(p[0]) < len(g[0]):
            return False
        idx = _match_columns(p, g)
        if idx is None:
            return False
        p = [tuple(r[i] for i in idx) for r in p]
    if ordered:
        return all(all(_close(a, b) for a, b in zip(rp, rg)) for rp, rg in zip(p, g))
    if Counter(p) == Counter(g):
        return True
    ps, gs = sorted(p, key=repr), sorted(g, key=repr)
    return all(all(_close(a, b) for a, b in zip(rp, rg)) for rp, rg in zip(ps, gs))


def _match_columns(p: list[tuple], g: list[tuple]) -> list[int] | None:
    cols = list(zip(*p))
    gcols = list(zip(*g))
    chosen, start = [], 0
    for gc in gcols:
        for i in range(start, len(cols)):
            if sorted(map(repr, cols[i])) == sorted(map(repr, gc)) or all(
                    _close(a, b) for a, b in zip(sorted(cols[i], key=repr), sorted(gc, key=repr))):
                chosen.append(i)
                start = i + 1
                break
        else:
            return None
    return chosen


def run_readonly(db_path: str, sql: str, timeout_s: float = 5.0) -> tuple[list[tuple] | None, str | None]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.execute("PRAGMA query_only = ON")
    deadline = time.monotonic() + timeout_s
    con.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10_000)
    try:
        return con.execute(sql).fetchall(), None
    except sqlite3.Error as e:
        return None, f"{type(e).__name__}: {e}"
    finally:
        con.close()
