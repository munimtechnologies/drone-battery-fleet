# Copyright 2026 MV2, Munim, Inc. Licensed under the Apache License, Version 2.0 (Apache-2.0).
"""sensitivity_b.py: the declared, EXPLORATORY sensitivity checks of drone-battery-fleet study B (PLAN-B.md, "B1d").

Not graded and never used to change a grade. It reads the rows_b.jsonl that run_b.py writes and recomputes the B1
sign test three ways with its own independent, standard-library code (so it also cross-checks ageing.py):

  plain      every row, units split as in ageing.split_units (pack = smart serial or cell count, cut at each
             current-scale change); must reproduce ageing's B1 counts up to Theil-Sen tie handling;
  dedup      within a unit, rows whose per-cell resistance is identical to 6 significant digits are one flight
             (the pilot found such repeats on different upload dates: re-uploads or coarse sensors); keep the
             earliest;
  day        after dedup, rows of one unit on one date are replaced by one row with their median R (the pilot
             found same-day spreads up to 2.3x, as when several packs of the same size are rotated).

Each variant then needs >= MIN_LOGS rows with R over >= MIN_SPAN_DAYS days, as in ageing.py.

    python sensitivity_b.py --rows /out/rows_b.jsonl --out /out/sensitivity_b.json

By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents. Apache-2.0.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import sys

__version__ = "0.1.0"
SCALE_PARAMS = ("BAT1_A_PER_V", "BAT_A_PER_V")
MIN_LOGS = 5
MIN_SPAN_DAYS = 120


def num(x):
    try:
        fx = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(fx) or math.isinf(fx) else fx


def day(date):
    return datetime.date.fromisoformat(str(date)[:10]).toordinal()


def median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    k = len(xs) // 2
    return xs[k] if len(xs) % 2 else (xs[k - 1] + xs[k]) / 2


def scale_of(row):
    p = row.get("params") or {}
    for k in SCALE_PARAMS:
        x = num(p.get(k))
        if x is not None:
            return round(x, 4)
    return None


def split_units(rows):
    """Same rule as ageing.split_units (0.1.0): {unit key: rows sorted by date}."""
    groups = {}
    for r in rows:
        sn = (r.get("smart") or {}).get("serial_number")
        pack = ("sn=%s" % sn) if sn else ("cells=%s" % (r.get("cells") or "?"))
        groups.setdefault((r.get("v"), pack), []).append(r)
    units = {}
    for (v, pack), rs in groups.items():
        rs = sorted(rs, key=lambda r: r["date"])
        seg, cur, last = 0, [], None
        for r in rs:
            s = scale_of(r)
            if s is not None and last is not None and s != last and cur:
                units["%s|%s#%d" % (v, pack, seg)] = cur
                seg, cur = seg + 1, []
            if s is not None:
                last = s
            cur.append(r)
        if cur:
            units["%s|%s#%d" % (v, pack, seg)] = cur
    return units


def points(rows):
    out = []
    for r in rows:
        x = num(r.get("r_cell_ohm"))
        if x is not None and x > 0:
            out.append((day(r["date"]), x))
    return sorted(out)


def dedup(pts):
    seen, out = set(), []
    for d, x in pts:                       # pts are date-sorted, so the earliest copy is kept
        key = float("%.6g" % x)
        if key in seen:
            continue
        seen.add(key)
        out.append((d, x))
    return out


def by_day(pts):
    days = {}
    for d, x in pts:
        days.setdefault(d, []).append(x)
    return sorted((d, median(xs)) for d, xs in days.items())


def theil_sen(x, y):
    slopes = [(y[j] - y[i]) / (x[j] - x[i]) for i in range(len(x)) for j in range(i + 1, len(x)) if x[j] != x[i]]
    return median(slopes)


def trend(pts, min_logs=MIN_LOGS, min_span=MIN_SPAN_DAYS):
    """%/year from the Theil-Sen slope of ln R on years, or None if the unit is too thin."""
    if len(pts) < min_logs:
        return None
    d0 = pts[0][0]
    if pts[-1][0] - d0 < min_span:
        return None
    s = theil_sen([(d - d0) / 365.25 for d, _ in pts], [math.log(x) for _, x in pts])
    return None if s is None else 100 * (math.exp(s) - 1)


def sign(values):
    pos = sum(1 for v in values if v > 0)
    neg = sum(1 for v in values if v < 0)
    n = pos + neg
    p = sum(math.comb(n, j) for j in range(pos, n + 1)) / 2 ** n if n else 1.0
    return {"units": len(values), "rising": pos, "falling": neg, "p_one_sided": round(p, 6),
            "median_pct_per_year": None if not values else round(median(values), 3)}


def analyse(rows):
    units = split_units(rows)
    variants = {"plain": lambda p: p, "dedup": dedup, "day": lambda p: by_day(dedup(p))}
    out = {"sensitivity_b": __version__, "rows": len(rows), "units": len(units), "exploratory": True}
    for name, f in variants.items():
        vals, dropped = [], 0
        for rs in units.values():
            pts = points(rs)
            q = f(pts)
            dropped += len(pts) - len(q)
            t = trend(q)
            if t is not None:
                vals.append(t)
        out[name] = dict(sign(vals), rows_collapsed=dropped)
    return out


def load(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", default="/out/rows_b.jsonl")
    ap.add_argument("--out", default="/out/sensitivity_b.json")
    a = ap.parse_args(argv)
    res = analyse(load(a.rows))
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    print(json.dumps(res), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
