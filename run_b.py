"""run_b.py: the confirmatory runner of drone-battery-fleet (study B; DRAFT-PLAN-B.md until PLAN-B.md is frozen).

What it does, in order:
1. Streams PX4 Flight Review's public log index (https://review.px4.io/dbinfo) through the pilot's filters
   (batterywatch.eligible: no SITL, simulation or CI logs, a real vehicle id, at least 60 s, dated 2019-2026).
2. Keeps only vehicles OUTSIDE the pilot partition (sha256 of the vehicle id not starting with 'f') with at
   least --min-logs logs over at least --min-span days, in sha order of their hashed id, and takes up to
   --per-vehicle logs of each spread over its history (batterywatch.spread_pick).
3. Reads the first --read-bytes of each log (one request every --delay seconds; stops on HTTP 403/429/444 and
   when --budget-min is spent) and extracts battery_status with run_pilot.battery_from_ulog: the load-step
   resistance fit per cell, cell count, calibration parameters, smart-battery fields and PX4's own estimate.
4. Appends one row per log to out/rows_b.jsonl as it goes (ageing.py's row format plus provenance), then writes
   out/index_counts_b.json and out/summary_b.json (ageing.summarise over the rows, the B4 agreement and read
   counts). Grading against the plan is grade_b.py's job; nothing here decides anything.

The default values marked [pilot] are the draft's; the frozen plan fixes them and pins this file's sha256.

    python run_b.py --out-dir /out

By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents. Apache-2.0.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback

import ageing as ag
import batterywatch as bw
import run_pilot as rp

__version__ = "0.1.0"
MIN_LOGS = 8          # [pilot] logs a vehicle needs to be sampled
MIN_SPAN_DAYS = 180   # [pilot] first to last of them
PER_VEHICLE = 10      # [pilot] logs read per vehicle, spread over its history
READ_BYTES = 4000000  # [pilot] bytes read per log
BUDGET_MIN = 600      # [pilot] download budget in minutes
FIT_KEYS = ("ok", "reason", "r_ohm", "n", "i_range_a", "i_mean_a", "rms_v", "step_t_s")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def pick_confirmatory(entries, table, min_logs=MIN_LOGS, min_span=MIN_SPAN_DAYS, per_vehicle=PER_VEHICLE,
                      max_vehicles=None):
    """[(v, [spread logs])] for non-pilot vehicles with enough history, in sha order of the hashed id."""
    by_v = {}
    for e in entries:
        if not e.get("pilot"):
            by_v.setdefault(e["v"], []).append(e)
    cands = sorted(v for v, r in table.items()
                   if not r.get("pilot") and r["n"] >= min_logs and r["span_days"] >= min_span)
    if max_vehicles:
        cands = cands[:max_vehicles]
    return [(v, bw.spread_pick(by_v.get(v, []), per_vehicle)) for v in cands]


def row_of(v, entry, status, batt=None):
    """One output row: ageing.py's fields (v, date, r_cell_ohm, cells, params, smart) plus provenance."""
    b = batt or {}
    fit = b.get("fit")
    return {
        "log_id": entry["log_id"], "v": v, "date": entry["date"], "rel": entry.get("rel", ""),
        "hw": entry.get("hw", ""), "mav": entry.get("mav", ""), "dur": entry.get("dur"), "status": status,
        "r_cell_ohm": b.get("r_cell_ohm"), "cells": b.get("cells"), "cells_from": b.get("cells_from"),
        "params": b.get("params") or {}, "smart": b.get("smart") or {},
        "fit": {k: fit.get(k) for k in FIT_KEYS if k in fit} if isinstance(fit, dict) else None,
        "step_r_ohm": b.get("step_r_ohm"), "px4_r_cell_median_ohm": b.get("px4_r_cell_median_ohm"),
        "samples": b.get("samples"), "rate_hz": b.get("rate_hz"), "reason": b.get("reason"),
    }


def read_counts(rows):
    """How the reads went: attempted, read, with a valid fit, with smart fields, and why fits failed."""
    read = [r for r in rows if r.get("status") == "ok"]
    fit_ok = [r for r in read if (r.get("fit") or {}).get("ok")]
    reasons = {}
    for r in read:
        f = r.get("fit") or {}
        if not f.get("ok"):
            k = f.get("reason") or r.get("reason") or "unknown"
            reasons[k] = reasons.get(k, 0) + 1
    smart = [r for r in read if any((r.get("smart") or {}).get(k) for k in ("cycle_count", "state_of_health"))]
    return {"logs_attempted": len(rows), "logs_read": len(read), "logs_with_valid_fit": len(fit_ok),
            "logs_with_r_cell": sum(1 for r in read if r.get("r_cell_ohm")),
            "logs_with_smart_fields": len(smart), "fit_failure_reasons": reasons,
            "vehicles_attempted": len({r["v"] for r in rows})}


def b4_agreement(rows):
    """B4 (descriptive): PX4's own per-cell estimate against the step fit, where both exist."""
    pairs = [(r["px4_r_cell_median_ohm"], r["r_cell_ohm"]) for r in rows
             if r.get("px4_r_cell_median_ohm") and r.get("r_cell_ohm")]
    out = {"n": len(pairs), "spearman": None, "median_ratio_px4_over_fit": None}
    if len(pairs) >= 3:
        sp = bw.spearman([a for a, _ in pairs], [b for _, b in pairs])
        out["spearman"] = None if sp is None else round(sp, 3)
    if pairs:
        out["median_ratio_px4_over_fit"] = round(bw.median([a / b for a, b in pairs]), 3)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="/out")
    ap.add_argument("--min-logs", type=int, default=MIN_LOGS)
    ap.add_argument("--min-span", type=int, default=MIN_SPAN_DAYS)
    ap.add_argument("--per-vehicle", type=int, default=PER_VEHICLE)
    ap.add_argument("--max-vehicles", type=int, default=0, help="0 = every eligible vehicle, budget permitting")
    ap.add_argument("--read-bytes", type=int, default=READ_BYTES)
    ap.add_argument("--delay", type=float, default=6.0)
    ap.add_argument("--budget-min", type=float, default=BUDGET_MIN)
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    res = {"run_b": __version__, "run_pilot": rp.__version__, "batterywatch": bw.__version__,
           "ageing": ag.__version__, "started": now(), "args": vars(a), "ok": False}
    rows = []
    rows_path = os.path.join(a.out_dir, "rows_b.jsonl")
    try:
        entries = rp.read_index(res)
        table = bw.vehicle_table(entries)
        res["vehicles"] = len(table)
        picks = pick_confirmatory(entries, table, a.min_logs, a.min_span, a.per_vehicle, a.max_vehicles or None)
        del entries
        res["vehicles_eligible"] = len(picks)
        res["logs_planned"] = sum(len(logs) for _, logs in picks)
        rp.write_json(os.path.join(a.out_dir, "index_counts_b.json"),
                      {"dbinfo": res["dbinfo"], "vehicles": len(table),
                       "longitudinal": bw.longitudinal_counts(table),
                       "eligible_vehicles": len(picks), "logs_planned": res["logs_planned"],
                       "rule": {"min_logs": a.min_logs, "min_span_days": a.min_span,
                                "per_vehicle": a.per_vehicle, "pilot_partition_excluded": True}})
        print(json.dumps({"index": res["dbinfo"], "eligible_vehicles": len(picks),
                          "logs_planned": res["logs_planned"]}), flush=True)
        t0 = time.time()
        first, stopped = True, None
        with open(rows_path, "w", encoding="utf-8", newline="\n") as f:
            for v, logs in picks:
                for e in logs:
                    if time.time() - t0 > a.budget_min * 60:
                        stopped = "budget"
                        break
                    if not first:
                        time.sleep(a.delay)
                    first = False
                    try:
                        status, data = rp.fetch_head(e["log_id"], a.read_bytes)
                    except rp.Blocked as exc:
                        stopped = "blocked: %s" % exc
                        break
                    batt = None
                    if data is not None:
                        try:
                            batt = rp.battery_from_ulog(data)
                        except Exception as exc:              # noqa: BLE001
                            status = "parse error: %s" % type(exc).__name__
                    row = row_of(v, e, status, batt)
                    rows.append(row)
                    f.write(json.dumps(row, default=str) + "\n")
                    f.flush()
                    print(json.dumps({"n": len(rows), "v": v, "status": status,
                                      "r_cell": row["r_cell_ohm"]}), flush=True)
                if stopped:
                    break
        res["stopped"] = stopped
        res["ok"] = True
    except Exception:                                      # noqa: BLE001
        res["error"] = traceback.format_exc()[-3000:]
        print(res["error"], flush=True)
    try:
        res["read"] = read_counts(rows)
        res["B4"] = b4_agreement(rows)
        res["summary"] = ag.summarise(rows)
    except Exception:                                      # noqa: BLE001
        res["summary_error"] = traceback.format_exc()[-2000:]
    res["finished"] = now()
    rp.write_json(os.path.join(a.out_dir, "summary_b.json"), res)
    s = res.get("summary") or {}
    print(json.dumps({"ok": res["ok"], "read": res.get("read"), "units": s.get("units"),
                      "B1_units": (s.get("B1") or {}).get("units"), "stopped": res.get("stopped")}), flush=True)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
