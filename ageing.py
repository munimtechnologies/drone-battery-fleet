"""ageing.py: the statistics for drone-battery-fleet's confirmatory study (DRAFT-PLAN-B.md).

Standard library only. Input rows are one per log, as written by the study runners:
    {"v": hashed vehicle id, "date": "YYYY-MM-DD", "r_cell_ohm": float or None,
     "params": {"BAT1_A_PER_V": ...}, "cells": int or None,
     "smart": {"serial_number": hash or None, "cycle_count": ..., "state_of_health": ...}}

What it computes (nothing here reads the network):
  * unit splitting: a vehicle's logs are split into "units" that plausibly share one battery set-up: by smart
    battery serial when logged, otherwise by cell count, and a unit whose current-sensor scale parameter
    changes is cut at each change (a scale change fakes a resistance trend);
  * B1 trend per unit: Theil-Sen slope of ln(R per cell) against years, reported as %/year;
  * B1s season-matched estimate per unit: pairs of logs at least MIN_GAP_DAYS apart whose day of year is within
    MAX_DOY_DIFF days (so both flights are in the same season), annualised log ratio, median per unit;
  * an exact sign test over units and a seeded bootstrap interval for the median %/year;
  * B3 per smart pack: Spearman of R against cycle_count and against reported state_of_health.

By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents. Apache-2.0.
"""

from __future__ import annotations

import math
import random

import batterywatch as bw

__version__ = "0.1.0"

SCALE_PARAMS = ("BAT1_A_PER_V", "BAT_A_PER_V")
MIN_LOGS = 5             # logs with a valid R needed for a unit's trend
MIN_SPAN_DAYS = 120      # first to last of those logs
MIN_GAP_DAYS = 300       # season-matched pairs: at least this far apart ...
MAX_DOY_DIFF = 31        # ... and within this many days of each other in the year (circular)


def _num(x):
    try:
        fx = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(fx) else fx


def scale_of(row):
    """The current-sensor scale of a log (first scale parameter present), rounded, or None."""
    p = row.get("params") or {}
    for k in SCALE_PARAMS:
        x = _num(p.get(k))
        if x is not None:
            return round(x, 4)
    return None


def split_units(rows):
    """{unit_key: [rows sorted by date]} for one vehicle's rows.

    Key: (vehicle, pack) where pack is the smart serial hash if logged, else "cells=<n>". Within a key, the
    sorted rows are cut wherever the known current scale changes (rows without a known scale stay with the
    current segment); segments get suffix "#0", "#1", ...
    """
    groups = {}
    for r in rows:
        smart = r.get("smart") or {}
        pack = smart.get("serial_number")
        pack = ("sn=%s" % pack) if pack else ("cells=%s" % (r.get("cells") or "?"))
        groups.setdefault((r.get("v"), pack), []).append(r)
    units = {}
    for (v, pack), rs in groups.items():
        rs = sorted(rs, key=lambda r: r["date"])
        seg, cur, last_scale = 0, [], None
        for r in rs:
            s = scale_of(r)
            if s is not None and last_scale is not None and s != last_scale and cur:
                units["%s|%s#%d" % (v, pack, seg)] = cur
                seg, cur = seg + 1, []
            if s is not None:
                last_scale = s
            cur.append(r)
        if cur:
            units["%s|%s#%d" % (v, pack, seg)] = cur
    return units


def _valid(rows):
    out = []
    for r in rows:
        x = _num(r.get("r_cell_ohm"))
        if x is not None and x > 0:
            out.append((bw.day_number(r["date"]), x))
    return out


def unit_trend(rows, min_logs=MIN_LOGS, min_span=MIN_SPAN_DAYS):
    """Theil-Sen slope of ln R against years, as %/year; None-valued fields if the unit is too thin."""
    pts = _valid(rows)
    out = {"logs_with_r": len(pts), "pct_per_year": None}
    if len(pts) < min_logs:
        out["reason"] = "too few logs"
        return out
    d0 = min(d for d, _ in pts)
    span = max(d for d, _ in pts) - d0
    out["span_days"] = span
    if span < min_span:
        out["reason"] = "span too short"
        return out
    x = [(d - d0) / 365.25 for d, _ in pts]
    y = [math.log(r) for _, r in pts]
    s = bw.theil_sen(x, y)
    if s is None:
        out["reason"] = "no slope"
        return out
    out["pct_per_year"] = round(100 * (math.exp(s) - 1), 3)
    return out


def doy_diff(d1, d2):
    """Circular difference in day of year between two day numbers (0-182)."""
    a = (d1 - d2) % 365.25
    return min(a, 365.25 - a)


def season_matched(rows, min_gap=MIN_GAP_DAYS, max_doy=MAX_DOY_DIFF):
    """Median annualised change (%/year) over same-season pairs of logs; None if no pair."""
    pts = sorted(_valid(rows))
    rates = []
    for a in range(len(pts)):
        for b in range(a + 1, len(pts)):
            gap = pts[b][0] - pts[a][0]
            if gap >= min_gap and doy_diff(pts[a][0], pts[b][0]) <= max_doy:
                rates.append(math.log(pts[b][1] / pts[a][1]) / (gap / 365.25))
    out = {"pairs": len(rates), "pct_per_year": None}
    if rates:
        out["pct_per_year"] = round(100 * (math.exp(bw.median(rates)) - 1), 3)
    return out


def binom_tail_ge(k, n):
    """P(X >= k) for X ~ Binomial(n, 1/2), exact."""
    if n <= 0:
        return 1.0
    k = max(0, k)
    return sum(math.comb(n, j) for j in range(k, n + 1)) / 2 ** n


def sign_test(values):
    """Exact sign test of values against 0 (zeros dropped): counts, one-sided p for 'more positive', two-sided."""
    pos = sum(1 for x in values if x is not None and x > 0)
    neg = sum(1 for x in values if x is not None and x < 0)
    n = pos + neg
    p1 = binom_tail_ge(pos, n)
    p2 = min(1.0, 2 * min(binom_tail_ge(pos, n), binom_tail_ge(neg, n)))
    return {"positive": pos, "negative": neg, "n": n, "p_one_sided": p1, "p_two_sided": p2}


def bootstrap_median_ci(values, reps=2000, seed=20261205, level=0.95):
    """Percentile bootstrap interval of the median, seeded so it reproduces exactly."""
    vals = [x for x in values if x is not None]
    if len(vals) < 2:
        return None
    rng = random.Random(seed)
    meds = sorted(bw.median([vals[rng.randrange(len(vals))] for _ in vals]) for _ in range(reps))
    lo = meds[int(math.floor((1 - level) / 2 * (reps - 1)))]
    hi = meds[int(math.ceil((1 + level) / 2 * (reps - 1)))]
    return [round(lo, 3), round(hi, 3)]


def pack_health(rows, min_logs=4):
    """B3 for one smart pack: Spearman of R per cell against cycle_count and against state_of_health."""
    pts = []
    for r in rows:
        x = _num(r.get("r_cell_ohm"))
        sm = r.get("smart") or {}
        if x is not None and x > 0:
            pts.append((x, _num(sm.get("cycle_count")), _num(sm.get("state_of_health"))))
    out = {"logs_with_r": len(pts)}
    for name, k in (("r_vs_cycles", 1), ("r_vs_soh", 2)):
        sel = [(p[0], p[k]) for p in pts if p[k] is not None]
        sp = bw.spearman([a for a, _ in sel], [b for _, b in sel]) if len(sel) >= min_logs else None
        out[name] = None if sp is None else round(sp, 3)
        out[name + "_n"] = len(sel)
    return out


def summarise(rows):
    """The whole B1/B1s/B3 summary over all rows (any number of vehicles)."""
    by_v = {}
    for r in rows:
        by_v.setdefault(r.get("v"), []).append(r)
    units = {}
    for rs in by_v.values():
        units.update(split_units(rs))
    trend, season, health = {}, {}, {}
    for k, rs in units.items():
        trend[k] = unit_trend(rs)
        season[k] = season_matched(rs)
        if "|sn=" in k:
            health[k] = pack_health(rs)
    t_vals = [t["pct_per_year"] for t in trend.values() if t["pct_per_year"] is not None]
    s_vals = [s["pct_per_year"] for s in season.values() if s["pct_per_year"] is not None]
    soh = [h["r_vs_soh"] for h in health.values() if h["r_vs_soh"] is not None]
    cyc = [h["r_vs_cycles"] for h in health.values() if h["r_vs_cycles"] is not None]
    return {
        "ageing": __version__, "vehicles": len(by_v), "units": len(units),
        "B1": {"units": len(t_vals), "sign": sign_test(t_vals),
               "median_pct_per_year": None if not t_vals else round(bw.median(t_vals), 3),
               "ci95": bootstrap_median_ci(t_vals)},
        "B1s": {"units": len(s_vals), "sign": sign_test(s_vals),
                "median_pct_per_year": None if not s_vals else round(bw.median(s_vals), 3),
                "ci95": bootstrap_median_ci(s_vals)},
        "B3": {"packs": len(health),
               "r_vs_cycles": {"packs": len(cyc), "sign": sign_test(cyc)},
               "r_vs_soh": {"packs": len(soh), "sign": sign_test([-x for x in soh])}},
        "per_unit": {k: {"trend": trend[k], "season": season[k], "health": health.get(k)} for k in units},
    }
