"""batterywatch.py: pure functions for drone-battery-fleet, a study of how drone battery packs age in service,
measured from public PX4 flight logs (PX4 Flight Review, https://review.px4.io).

Standard library only, so the tests run anywhere. The network and ULog parts live in run_pilot.py.

Pack resistance is estimated from the voltage sag when the motors spin up: over a window around the first
load step of a log we fit  V = a + b*(t - t0) - R*I  by ordinary least squares (the b term absorbs the slow
fall of open-circuit voltage as charge is used). A simpler two-point step estimate and PX4's own online
estimate (battery_status.internal_resistance_estimate, per cell, newer firmware) are recorded next to it.

By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents. Apache-2.0.
"""

from __future__ import annotations

import hashlib
import math
import re

__version__ = "0.1.0"

DATE_FROM = "2019-01-01"
DATE_TO = "2026-12-31"
MIN_DURATION_S = 60
PILOT_PREFIX = "f"            # vehicles whose sha256(vehicle_uuid) starts with this are the pilot partition
R_MIN_OHM = 0.002             # plausible pack resistance range
R_MAX_OHM = 1.0
STEP_A = 3.0                  # a load step is the current rising this far above idle
MIN_I_RANGE_A = 4.0           # the fit window must span at least this much current (p90 - p10)
MIN_FIT_SAMPLES = 25
PRE_S = 10.0                  # fit window: PRE_S before the step to POST_S after it
POST_S = 60.0


def sha(x):
    return hashlib.sha256(str(x if x is not None else "").encode("utf-8")).hexdigest()


def placeholder_uuid(u):
    s = str(u if u is not None else "").strip().lower()
    if not s or s in ("none", "null", "unknown"):
        return True
    return set(s) <= set("0-")


def in_pilot(vehicle_uuid, prefix=PILOT_PREFIX):
    return sha(vehicle_uuid).startswith(prefix)


def eligible(entry):
    """The fields kept of one Flight Review dbinfo entry, or None if the log is outside the study."""
    if not isinstance(entry, dict):
        return None
    if "SITL" in str(entry.get("sys_hw") or "").upper():
        return None
    if "simul" in str(entry.get("type") or "").lower():
        return None
    if str(entry.get("source") or "").upper() == "CI":
        return None
    if not entry.get("log_id") or placeholder_uuid(entry.get("vehicle_uuid")):
        return None
    try:
        duration = float(entry.get("duration_s") or 0)
    except (TypeError, ValueError):
        return None
    if not duration >= MIN_DURATION_S:
        return None
    date = str(entry.get("log_date") or "")[:10]
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date) or not DATE_FROM <= date <= DATE_TO:
        return None
    vu = str(entry.get("vehicle_uuid"))
    return {"log_id": str(entry["log_id"]), "v": sha(vu)[:12], "pilot": in_pilot(vu), "date": date,
            "rel": str(entry.get("ver_sw_release") or ""), "hw": str(entry.get("sys_hw") or ""),
            "mav": str(entry.get("mav_type") or ""), "dur": int(duration)}


def day_number(date):
    """Days since 1970-01-01 for 'YYYY-MM-DD' (proleptic Gregorian), no datetime needed."""
    y, m, d = (int(p) for p in date[:10].split("-"))
    y2 = y - (1 if m <= 2 else 0)
    era = y2 // 400
    yoe = y2 - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def vehicle_table(entries):
    """{v: {"n": logs, "first": date, "last": date, "span_days": int, "pilot": bool, "mav": most common}}"""
    out = {}
    for e in entries:
        r = out.setdefault(e["v"], {"n": 0, "first": e["date"], "last": e["date"], "pilot": e["pilot"],
                                    "mavs": {}})
        r["n"] += 1
        r["first"] = min(r["first"], e["date"])
        r["last"] = max(r["last"], e["date"])
        r["mavs"][e["mav"]] = r["mavs"].get(e["mav"], 0) + 1
    for r in out.values():
        r["span_days"] = day_number(r["last"]) - day_number(r["first"])
        mavs = r.pop("mavs")
        r["mav"] = sorted(mavs.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if mavs else ""
    return out


def longitudinal_counts(table, thresholds=((5, 30), (8, 90), (10, 180), (20, 365))):
    """How many vehicles have at least n logs spanning at least d days, all and outside the pilot."""
    res = {}
    for n, d in thresholds:
        key = "n>=%d,span>=%dd" % (n, d)
        sel = [r for r in table.values() if r["n"] >= n and r["span_days"] >= d]
        res[key] = {"vehicles": len(sel), "outside_pilot": sum(1 for r in sel if not r["pilot"]),
                    "logs": sum(r["n"] for r in sel)}
    return res


def spread_pick(logs, k):
    """k logs spread evenly over a vehicle's history (sorted by date, then sha of log id); all if fewer."""
    s = sorted(logs, key=lambda e: (e["date"], sha(e["log_id"])))
    if len(s) <= k:
        return s
    if k == 1:
        return [s[0]]
    idx = sorted({round(i * (len(s) - 1) / (k - 1)) for i in range(k)})
    return [s[i] for i in idx]


def pick_pilot(entries, table, n_vehicles, per_vehicle, min_logs=8, min_span=90):
    """Pilot vehicles (in sha order of their hashed id) with enough history, and spread logs of each."""
    by_v = {}
    for e in entries:
        if e["pilot"]:
            by_v.setdefault(e["v"], []).append(e)
    cands = sorted(v for v, r in table.items()
                   if r["pilot"] and r["n"] >= min_logs and r["span_days"] >= min_span)
    chosen = cands[:n_vehicles]
    return [(v, spread_pick(by_v.get(v, []), per_vehicle)) for v in chosen]


# ---------------------------------------------------------------- statistics

def median(xs):
    s = sorted(x for x in xs if x is not None and not (isinstance(x, float) and math.isnan(x)))
    if not s:
        return None
    m = len(s) // 2
    return s[m] if len(s) % 2 else 0.5 * (s[m - 1] + s[m])


def quantile(xs, q):
    s = sorted(xs)
    if not s:
        return None
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def solve3(a, b):
    """Solve a 3x3 linear system by Gaussian elimination with pivoting; None if singular."""
    m = [list(a[i]) + [b[i]] for i in range(3)]
    for c in range(3):
        p = max(range(c, 3), key=lambda r: abs(m[r][c]))
        if abs(m[p][c]) < 1e-12:
            return None
        m[c], m[p] = m[p], m[c]
        for r in range(3):
            if r != c:
                f = m[r][c] / m[c][c]
                for k in range(c, 4):
                    m[r][k] -= f * m[c][k]
    return [m[i][3] / m[i][i] for i in range(3)]


def ols_vti(t, v, i):
    """Fit v = a + b*t - R*i. Returns (a, b, R, rms residual) or None."""
    n = len(t)
    if n < 3:
        return None
    cols = [[1.0] * n, list(t), [-x for x in i]]
    ata = [[sum(cols[r][k] * cols[c][k] for k in range(n)) for c in range(3)] for r in range(3)]
    atb = [sum(cols[r][k] * v[k] for k in range(n)) for r in range(3)]
    sol = solve3(ata, atb)
    if sol is None:
        return None
    a, b, r = sol
    res = [v[k] - (a + b * t[k] - r * i[k]) for k in range(n)]
    rms = math.sqrt(sum(x * x for x in res) / n)
    return a, b, r, rms


def clean_series(t_us, volt, curr):
    """(t seconds, V, I) with invalid samples dropped (V <= 0, I < 0, NaN)."""
    out_t, out_v, out_i = [], [], []
    for ts, vv, ii in zip(t_us, volt, curr):
        try:
            ts, vv, ii = float(ts), float(vv), float(ii)
        except (TypeError, ValueError):
            continue
        if math.isnan(vv) or math.isnan(ii) or vv <= 0 or ii < 0:
            continue
        out_t.append(ts * 1e-6)
        out_v.append(vv)
        out_i.append(ii)
    return out_t, out_v, out_i


def find_step(t, i, step_a=STEP_A):
    """Index of the first sample where current rises step_a above the idle level (median of the first
    samples, up to 20 or the first 5 s), or None."""
    if len(i) < 10:
        return None
    head = [x for tt, x in zip(t, i) if tt - t[0] <= 5.0][:20] or i[:10]
    idle = median(head)
    for k, x in enumerate(i):
        if x >= idle + step_a:
            return k
    return None


def fit_resistance(t, v, i, pre_s=PRE_S, post_s=POST_S):
    """The load-step resistance fit of one log. Returns a dict (always) with 'ok' and the reason if not."""
    out = {"ok": False}
    k = find_step(t, i)
    if k is None:
        out["reason"] = "no load step"
        return out
    t0 = t[k]
    idx = [j for j in range(len(t)) if t0 - pre_s <= t[j] <= t0 + post_s]
    tw = [t[j] - t0 for j in idx]
    vw = [v[j] for j in idx]
    iw = [i[j] for j in idx]
    out["n"] = len(idx)
    out["step_t_s"] = round(t0 - t[0], 2)
    if len(idx) < MIN_FIT_SAMPLES:
        out["reason"] = "too few samples"
        return out
    irange = quantile(iw, 0.9) - quantile(iw, 0.1)
    out["i_range_a"] = round(irange, 2)
    out["i_mean_a"] = round(sum(iw) / len(iw), 2)
    if irange < MIN_I_RANGE_A:
        out["reason"] = "current range too small"
        return out
    fit = ols_vti(tw, vw, iw)
    if fit is None:
        out["reason"] = "singular fit"
        return out
    a, b, r, rms = fit
    out.update({"r_ohm": round(r, 5), "ocv_v": round(a, 3), "slope_v_per_s": round(b, 5),
                "rms_v": round(rms, 4)})
    if not R_MIN_OHM <= r <= R_MAX_OHM:
        out["reason"] = "implausible resistance"
        return out
    out["ok"] = True
    return out


def step_resistance(t, v, i):
    """Two-point estimate: medians over 3 s before the step and 3-8 s after it. None if not available."""
    k = find_step(t, i)
    if k is None:
        return None
    t0 = t[k]
    pre = [(v[j], i[j]) for j in range(len(t)) if t0 - 3.0 <= t[j] < t0]
    post = [(v[j], i[j]) for j in range(len(t)) if t0 + 3.0 <= t[j] <= t0 + 8.0]
    if len(pre) < 3 or len(post) < 3:
        return None
    dv = median([p[0] for p in pre]) - median([p[0] for p in post])
    di = median([p[1] for p in post]) - median([p[1] for p in pre])
    if di < STEP_A:
        return None
    return round(dv / di, 5)


def infer_cells(v_rest, cell_count_field):
    try:
        c = int(cell_count_field)
    except (TypeError, ValueError):
        c = 0
    if 1 <= c <= 14:
        return c, "field"
    if v_rest and v_rest > 0:
        c = int(round(v_rest / 3.85))
        if 1 <= c <= 14:
            return c, "voltage"
    return None, "unknown"


def ranks(xs):
    order = sorted(range(len(xs)), key=lambda k: xs[k])
    r = [0.0] * len(xs)
    j = 0
    while j < len(order):
        k = j
        while k + 1 < len(order) and xs[order[k + 1]] == xs[order[j]]:
            k += 1
        avg = (j + k) / 2.0 + 1
        for m in range(j, k + 1):
            r[order[m]] = avg
        j = k + 1
    return r


def spearman(x, y):
    if len(x) != len(y) or len(x) < 3:
        return None
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    if sxx == 0 or syy == 0:
        return None
    return sxy / math.sqrt(sxx * syy)


def theil_sen(x, y):
    """Median of pairwise slopes; None if fewer than 2 distinct x."""
    sl = [(y[b] - y[a]) / (x[b] - x[a]) for a in range(len(x)) for b in range(a + 1, len(x)) if x[b] != x[a]]
    return median(sl)


def vehicle_trend(rows):
    """Within-vehicle trend of per-cell resistance against days since the first read log."""
    ok = [r for r in rows if r.get("r_cell_ohm") is not None]
    out = {"logs_read": len(rows), "logs_with_r": len(ok)}
    if len(ok) < 3:
        return out
    d0 = min(day_number(r["date"]) for r in ok)
    x = [day_number(r["date"]) - d0 for r in ok]
    y = [r["r_cell_ohm"] for r in ok]
    out["r_cell_median_mohm"] = round(1000 * median(y), 2)
    out["span_days"] = max(x)
    sp = spearman(x, y)
    out["spearman_r_vs_day"] = None if sp is None else round(sp, 3)
    ts = theil_sen(x, y)
    if ts is not None and median(y):
        out["theil_sen_pct_per_year"] = round(100 * 365 * ts / median(y), 1)
    return out
