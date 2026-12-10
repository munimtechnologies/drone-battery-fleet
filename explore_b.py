# Copyright 2026 MV2, Munim, Inc. Licensed under the Apache License, Version 2.0 (Apache-2.0).
"""explore_b.py: an EXPLORATORY description of study B's rows (drone-battery-fleet), written after the grade.

Nothing here is a test and nothing here can change a grade. Study B (PLAN-B.md) was graded on 2026-12-09: its
main prediction failed. This script only describes the published rows (b/rows_b.jsonl) so that a later study can
be planned from measured numbers. It reads no flight log and talks to no server except the one file it is told to
fetch. Standard library only.

It writes explore_b.json with:

  check         the B1 sign counts recomputed here (they must equal the grade's, or the rest is not trusted)
  slope_bins    the per-unit trend bins, counted by machine (a cross-check of b/slope_bins_b.json)
  repeats       exact repeats of a fit within a unit: how many, and how far apart their upload dates are
  upload_days   how many of a vehicle's logs share their upload date with another of its logs
  lag           for every within-unit pair of fits (repeats removed), by the gap between upload dates: the size
                of the change and its direction
  by_span, by_type, by_cells   the B1 trend counts split by a unit's time span, vehicle type and cell count
  season        the season-matched estimate recomputed after removing repeats
  design        counts a later plan needs (units with a season pair, vehicles with a year of history, fit yield)

    python explore_b.py --url <raw URL of b/rows_b.jsonl> --out-dir /out --wait-min 170 \
        --expect-rows 3575 --expect-rising 50 --expect-falling 63

By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents. Apache-2.0.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import sys
import time
import urllib.request

__version__ = "0.1.0"
SCALE_PARAMS = ("BAT1_A_PER_V", "BAT_A_PER_V")
MIN_LOGS = 5             # as ageing.py 0.1.0
MIN_SPAN_DAYS = 120
MIN_GAP_DAYS = 300
MAX_DOY_DIFF = 31
SLOPE_LABELS = ("-50 or below", "-50 to -20", "-20 to -5", "-5 to 0", "exactly 0", "0 to +5", "+5 to +20",
                "+20 to +50", "+50 or above")
LAG_BINS = (("same day", 0, 0), ("1-29 d", 1, 29), ("30-119 d", 30, 119), ("120-299 d", 120, 299),
            ("300-499 d", 300, 499), ("500 d or more", 500, None))
SPAN_BINS = (("120-239 d", 120, 239), ("240-364 d", 240, 364), ("365-729 d", 365, 729),
             ("730 d or more", 730, None))
USER_AGENT = "python-urllib (explore_b job)"


# ---------------------------------------------------------------- small helpers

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


def quantile(xs, q):
    s = sorted(xs)
    if not s:
        return None
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def pct(log_ratio):
    """A natural-log ratio as a percentage change, 2 decimals; None stays None."""
    return None if log_ratio is None else round(100 * (math.exp(log_ratio) - 1), 2)


def mode(xs):
    c = {}
    for x in xs:
        c[x] = c.get(x, 0) + 1
    if not c:
        return None
    return sorted(c.items(), key=lambda kv: (-kv[1], str(kv[0])))[0][0]


def bin_name(value, bins):
    for name, lo, hi in bins:
        if value >= lo and (hi is None or value <= hi):
            return name
    return None


# ---------------------------------------------------------------- units and trends (rules of ageing.py 0.1.0)

def scale_of(row):
    p = row.get("params") or {}
    for k in SCALE_PARAMS:
        x = num(p.get(k))
        if x is not None:
            return round(x, 4)
    return None


def split_units(rows):
    """Same rule as ageing.split_units 0.1.0: {unit key: rows sorted by date}."""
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


def valid(rows):
    """The rows of one unit that carry a per-cell resistance, as small dicts sorted by (day, R)."""
    out = []
    for r in rows:
        x = num(r.get("r_cell_ohm"))
        if x is not None and x > 0:
            fit = r.get("fit") or {}
            out.append({"day": day(r["date"]), "r": x, "dur": r.get("dur"), "n": fit.get("n")})
    out.sort(key=lambda p: (p["day"], p["r"]))
    return out


def rkey(x):
    return float("%.6g" % x)


def dedup(ps):
    """Keep the earliest of fits whose per-cell R is identical to 6 significant digits (as sensitivity_b.py)."""
    seen, out = set(), []
    for p in ps:
        k = rkey(p["r"])
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
    return out


def theil_sen(x, y):
    slopes = [(y[j] - y[i]) / (x[j] - x[i]) for i in range(len(x)) for j in range(i + 1, len(x)) if x[j] != x[i]]
    return median(slopes)


def trend(ps, min_logs=MIN_LOGS, min_span=MIN_SPAN_DAYS):
    """%/year from the Theil-Sen slope of ln R on years (rounded to 3 decimals as ageing.py), or None."""
    if len(ps) < min_logs:
        return None
    d0 = ps[0]["day"]
    if ps[-1]["day"] - d0 < min_span:
        return None
    s = theil_sen([(p["day"] - d0) / 365.25 for p in ps], [math.log(p["r"]) for p in ps])
    return None if s is None else round(100 * (math.exp(s) - 1), 3)


def doy_diff(d1, d2):
    a = (d1 - d2) % 365.25
    return min(a, 365.25 - a)


def season_rate(ps, min_gap=MIN_GAP_DAYS, max_doy=MAX_DOY_DIFF):
    """(number of same-season pairs, median annualised %/year or None), as ageing.season_matched."""
    rates = []
    for a in range(len(ps)):
        for b in range(a + 1, len(ps)):
            gap = ps[b]["day"] - ps[a]["day"]
            if gap >= min_gap and doy_diff(ps[a]["day"], ps[b]["day"]) <= max_doy:
                rates.append(math.log(ps[b]["r"] / ps[a]["r"]) / (gap / 365.25))
    if not rates:
        return 0, None
    return len(rates), round(100 * (math.exp(median(rates)) - 1), 3)


def signs(values):
    pos = sum(1 for v in values if v > 0)
    neg = sum(1 for v in values if v < 0)
    return {"units": len(values), "rising": pos, "falling": neg, "flat": len(values) - pos - neg,
            "median_pct_per_year": None if not values else round(median(values), 3)}


def slope_label(v):
    if v == 0:
        return "exactly 0"
    if v < -50:
        return SLOPE_LABELS[0]
    if v < -20:
        return SLOPE_LABELS[1]
    if v < -5:
        return SLOPE_LABELS[2]
    if v < 0:
        return SLOPE_LABELS[3]
    if v < 5:
        return SLOPE_LABELS[5]
    if v < 20:
        return SLOPE_LABELS[6]
    if v < 50:
        return SLOPE_LABELS[7]
    return SLOPE_LABELS[8]


# ---------------------------------------------------------------- the descriptions

def describe_repeats(units):
    groups = reps = same_day = later = sig_known = sig_same = 0
    gaps = []
    for rs in units.values():
        seen = {}
        for p in valid(rs):
            seen.setdefault(rkey(p["r"]), []).append(p)
        for ps in seen.values():
            if len(ps) < 2:
                continue
            groups += 1
            first = ps[0]
            for q in ps[1:]:
                reps += 1
                gap = q["day"] - first["day"]
                gaps.append(gap)
                if gap == 0:
                    same_day += 1
                else:
                    later += 1
                if None not in (first["dur"], q["dur"], first["n"], q["n"]):
                    sig_known += 1
                    if first["dur"] == q["dur"] and first["n"] == q["n"]:
                        sig_same += 1
    return {"groups": groups, "repeat_rows": reps, "same_upload_date": same_day, "later_upload_date": later,
            "gap_30_days_or_more": sum(1 for g in gaps if g >= 30),
            "gap_180_days_or_more": sum(1 for g in gaps if g >= 180),
            "gap_days_median": median(gaps), "gap_days_p90": quantile(gaps, 0.9),
            "gap_days_max": max(gaps) if gaps else None,
            "with_duration_and_sample_count": sig_known, "same_duration_and_sample_count": sig_same}


def describe_upload_days(rows):
    by_v = {}
    for r in rows:
        by_v.setdefault(r.get("v"), []).append(str(r.get("date"))[:10])
    logs = shared = big = half = 0
    distinct, per_v, spans = [], [], []
    for ds in by_v.values():
        c = {}
        for d in ds:
            c[d] = c.get(d, 0) + 1
        logs += len(ds)
        per_v.append(len(ds))
        shared += sum(k for k in c.values() if k >= 2)
        distinct.append(len(c))
        days = [day(d) for d in c]
        spans.append(max(days) - min(days))
        if len(ds) >= 4:
            big += 1
            if max(c.values()) * 2 >= len(ds):
                half += 1
    return {"vehicles": len(by_v), "logs": logs, "logs_sharing_their_date": shared,
            "share": None if not logs else round(shared / logs, 4),
            "vehicles_with_4_or_more_logs": big, "of_those_half_or_more_on_one_date": half,
            "distinct_dates_per_vehicle_median": median(distinct),
            "logs_per_vehicle_min_median_max": [min(per_v), median(per_v), max(per_v)] if per_v else None,
            "vehicles_spanning_365_days_or_more": sum(1 for s in spans if s >= 365)}


def describe_lag(units):
    acc = {name: {"signed": [], "abs": [], "per_unit": {}} for name, _, _ in LAG_BINS}
    for key, rs in units.items():
        ps = dedup(valid(rs))
        for a in range(len(ps)):
            for b in range(a + 1, len(ps)):
                name = bin_name(ps[b]["day"] - ps[a]["day"], LAG_BINS)
                lr = math.log(ps[b]["r"] / ps[a]["r"])
                acc[name]["signed"].append(lr)
                acc[name]["abs"].append(abs(lr))
                acc[name]["per_unit"].setdefault(key, []).append(lr)
    out = []
    for name, lo, hi in LAG_BINS:
        a = acc[name]
        row = {"gap": name, "pairs": len(a["abs"]), "units": len(a["per_unit"]),
               "median_abs_change_pct": pct(median(a["abs"])),
               "median_signed_change_pct": None, "units_rising": None, "units_falling": None}
        if not (lo == 0 and hi == 0):                 # on the same day the order of two fits means nothing
            meds = [median(v) for v in a["per_unit"].values()]
            row["median_signed_change_pct"] = pct(median(a["signed"]))
            row["units_rising"] = sum(1 for m in meds if m > 0)
            row["units_falling"] = sum(1 for m in meds if m < 0)
        out.append(row)
    return out


def cells_bucket(c):
    c = num(c)
    if c is None:
        return "unknown"
    if c <= 2:
        return "1-2"
    if c <= 4:
        return "3-4"
    if c <= 6:
        return "5-6"
    if c <= 12:
        return "7-12"
    return "13 or more"


def describe_groups(units):
    """B1 trend counts split by span, vehicle type and cell count; fit yield by vehicle type."""
    span, typ, cel, yield_rows, yield_valid = {}, {}, {}, {}, {}
    for rs in units.values():
        mav = mode([str(r.get("mav") or "unknown") for r in rs])
        yield_rows[mav] = yield_rows.get(mav, 0) + len(rs)
        ps = valid(rs)
        yield_valid[mav] = yield_valid.get(mav, 0) + len(ps)
        t = trend(ps)
        if t is None:
            continue
        span.setdefault(bin_name(ps[-1]["day"] - ps[0]["day"], SPAN_BINS), []).append(t)
        typ.setdefault(mav, []).append(t)
        cel.setdefault(cells_bucket(mode([r.get("cells") for r in rs])), []).append(t)
    by_span = [dict(span=name, **signs(span.get(name, []))) for name, _, _ in SPAN_BINS]
    by_type = [dict(type=k, **signs(v)) for k, v in sorted(typ.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    by_cells = [dict(cells=k, **signs(v)) for k, v in sorted(cel.items(), key=lambda kv: (-len(kv[1]), kv[0]))]
    fit_yield = [{"type": k, "logs": yield_rows[k], "valid_fits": yield_valid[k]}
                 for k in sorted(yield_rows, key=lambda k: (-yield_rows[k], k))]
    return by_span, by_type, by_cells, fit_yield


def analyse(rows, expect_rising=None, expect_falling=None):
    units = split_units(rows)
    trends = [t for t in (trend(valid(rs)) for rs in units.values()) if t is not None]
    check = signs(trends)
    check["expected_rising"] = expect_rising
    check["expected_falling"] = expect_falling
    check["matches_grade"] = (None if expect_rising is None or expect_falling is None else
                              (check["rising"] == expect_rising and check["falling"] == expect_falling))
    bins = {name: 0 for name in SLOPE_LABELS}
    for t in trends:
        bins[slope_label(t)] += 1
    dd = [t for t in (trend(dedup(valid(rs))) for rs in units.values()) if t is not None]
    s_plain, s_dedup, pairs_plain = [], [], []
    for rs in units.values():
        n, r = season_rate(valid(rs))
        if r is not None:
            s_plain.append(r)
            pairs_plain.append(n)
        n, r = season_rate(dedup(valid(rs)))
        if r is not None:
            s_dedup.append(r)
    by_span, by_type, by_cells, fit_yield = describe_groups(units)
    n_valid = sum(len(valid(rs)) for rs in units.values())
    return {
        "explore_b": __version__, "exploratory": True,
        "note": "Description of study B's published rows, made after the grade. Not a test; changes no grade.",
        "rows": len(rows), "units": len(units), "valid_fits": n_valid,
        "check": check,
        "slope_bins": [{"label": name, "units": bins[name]} for name in SLOPE_LABELS],
        "trend_after_dedup": signs(dd),
        "repeats": describe_repeats(units),
        "upload_days": describe_upload_days(rows),
        "lag": describe_lag(units),
        "by_span": by_span, "by_type": by_type, "by_cells": by_cells,
        "season": {"plain": signs(s_plain), "after_dedup": signs(s_dedup),
                   "pairs_per_unit_median": median(pairs_plain)},
        "design": {"units_with_a_season_pair": len(s_plain),
                   "units_with_a_season_pair_after_dedup": len(s_dedup),
                   "units_with_2_or_more_fits_after_dedup":
                       sum(1 for rs in units.values() if len(dedup(valid(rs))) >= 2),
                   "fit_yield_by_type": fit_yield},
    }


# ---------------------------------------------------------------- input and output

def load(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def fetch(url, dest, wait_min, every_s=120):
    """Poll url until it answers with a non-empty body (the file is published right after this job is filed)."""
    deadline = time.time() + wait_min * 60
    last = None
    while True:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=180) as r:
                data = r.read()
            if data.strip():
                with open(dest, "wb") as f:
                    f.write(data)
                return len(data)
            last = "empty body"
        except Exception as e:                        # not published yet, or a network error: wait and retry
            last = repr(e)
        if time.time() >= deadline:
            raise RuntimeError("could not fetch %s within %s min: %s" % (url, wait_min, last))
        print(json.dumps({"waiting_for": url, "last": last}), flush=True)
        time.sleep(every_s)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", default="")
    ap.add_argument("--url", default="")
    ap.add_argument("--out-dir", default="/out")
    ap.add_argument("--wait-min", type=float, default=170.0)
    ap.add_argument("--expect-rows", type=int, default=None)
    ap.add_argument("--expect-rising", type=int, default=None)
    ap.add_argument("--expect-falling", type=int, default=None)
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    out_path = os.path.join(a.out_dir, "explore_b.json")
    res = {"explore_b": __version__, "exploratory": True, "ok": False}
    rc = 1
    try:
        path = a.rows
        if not path:
            if not a.url.startswith("https://"):
                raise ValueError("give --rows <file> or --url https://...")
            path = os.path.join(a.out_dir, "rows_b.fetched.jsonl")
            res["fetched_bytes"] = fetch(a.url, path, a.wait_min)
            res["url"] = a.url
        rows = load(path)
        res.update(analyse(rows, a.expect_rising, a.expect_falling))
        res["rows_as_expected"] = None if a.expect_rows is None else (len(rows) == a.expect_rows)
        res["ok"] = (res["rows_as_expected"] is not False) and (res["check"]["matches_grade"] is not False)
        rc = 0 if res["ok"] else 2
    except Exception as e:                            # write the report even on failure
        res["error"] = repr(e)
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1)
        f.write("\n")
    short = {k: res.get(k) for k in ("ok", "rows", "units", "valid_fits", "check", "error")}
    print(json.dumps(short), flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main())
