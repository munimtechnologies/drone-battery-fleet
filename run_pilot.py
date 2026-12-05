"""run_pilot.py: the descriptive feasibility pilot of drone-battery-fleet (see PLAN-pilot.md).

1. Streams Flight Review's public log index (https://review.px4.io/dbinfo, gzip without Content-Encoding)
   and counts how many real vehicles have long histories of uploaded logs (the power of a later study).
2. In the pilot partition only (vehicles whose sha256(vehicle_uuid) starts with 'f', about 1/16, which the
   confirmatory study will exclude), picks up to --vehicles vehicles with >= 8 logs over >= 90 days, and up to
   --per-vehicle logs of each spread over time.
3. Reads the first --read-bytes of each log (polite: one request every --delay seconds, stops on 403/429/444)
   and with pyulog extracts battery_status: the load-step resistance fit, PX4's own estimate, and which
   smart-battery fields (cycle_count, state_of_health, capacity, serial) are filled in.
4. Writes out/pilot_summary.json, out/pilot_rows.jsonl and out/index_counts.json. No hypothesis is tested.

    python run_pilot.py --out-dir /out

By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents. Apache-2.0.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
import zlib

import batterywatch as bw

__version__ = "0.1.0"
DBINFO = "https://review.px4.io/dbinfo"
DOWNLOAD = "https://review.px4.io/download?log=%s"
UA = "drone-battery-fleet/%s (MV2 of Munim, Inc.; mv2@munimtech.com; research on public logs)" % __version__
ULOG_MAGIC = b"ULog\x01\x12\x35"
SMART_FIELDS = ("cycle_count", "state_of_health", "capacity", "serial_number", "manufacture_date",
                "full_charge_capacity_wh", "temperature")
# Calibration and battery parameters; a change of current-sensor scale within a vehicle would fake a trend.
PARAMS = ("BAT1_A_PER_V", "BAT_A_PER_V", "BAT1_V_DIV", "BAT_V_DIV", "BAT1_N_CELLS", "BAT_N_CELLS",
          "BAT1_CAPACITY", "BAT1_R_INTERNAL", "BAT_R_INTERNAL", "BAT1_SOURCE", "BAT1_I_OVERWRITE")


class Blocked(Exception):
    pass


class Prefixed:
    def __init__(self, head, f):
        self.head, self.f = bytes(head), f

    def read(self, n=-1):
        if n is None or n < 0:
            out, self.head = self.head + self.f.read(), b""
            return out
        if self.head:
            out, self.head = self.head[:n], self.head[n:]
            if len(out) < n:
                out += self.f.read(n - len(out))
            return out
        return self.f.read(n)


def open_stream(f):
    head = f.read(2)
    rest = Prefixed(head, f)
    return gzip.GzipFile(fileobj=rest, mode="rb") if head == b"\x1f\x8b" else rest


def write_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1, default=str)
        f.write("\n")


def read_index(res):
    import ijson
    req = urllib.request.Request(DBINFO, headers={"User-Agent": UA})
    kept, seen = [], 0
    with urllib.request.urlopen(req, timeout=900) as resp:
        for entry in ijson.items(open_stream(resp), "item"):
            seen += 1
            e = bw.eligible(entry)
            if e:
                kept.append(e)
    res["dbinfo"] = {"entries": seen, "eligible_logs": len(kept)}
    return kept


def fetch_head(log_id, read_bytes):
    req = urllib.request.Request(DOWNLOAD % log_id, headers={"User-Agent": UA,
                                                              "Range": "bytes=0-%d" % (read_bytes - 1)})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                parts, n = [], 0
                while n < read_bytes:
                    chunk = resp.read(min(1 << 20, read_bytes - n))
                    if not chunk:
                        break
                    parts.append(chunk)
                    n += len(chunk)
                data = b"".join(parts)
            if data[:2] == b"\x1f\x8b":
                data = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(data, read_bytes)
            if data[:7] != ULOG_MAGIC:
                return "not a ULog", None
            return "ok", data
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429, 444):
                raise Blocked("HTTP %d" % exc.code)
            if 400 <= exc.code < 500:
                return "http %d" % exc.code, None
            time.sleep(min(30 * 2 ** attempt, 120))
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError):
            time.sleep(15)
    return "failed", None


def as_list(arr):
    try:
        return arr.tolist()
    except AttributeError:
        return list(arr)


def first_valid(values):
    for x in values:
        try:
            fx = float(x)
        except (TypeError, ValueError):
            continue
        if not math.isnan(fx) and fx > 0:
            return fx
    return None


def battery_from_ulog(data):
    """battery_status facts of one (possibly truncated) log, via pyulog."""
    from pyulog import ULog
    out = {}
    with tempfile.TemporaryDirectory(prefix="mv2-batt-") as d:
        p = os.path.join(d, "log.ulg")
        with open(p, "wb") as f:
            f.write(data)
        u = ULog(p, ["battery_status"], True)
    try:
        params = getattr(u, "initial_parameters", {}) or {}
        out["params"] = {k: params[k] for k in PARAMS if k in params}
    except Exception:                                      # noqa: BLE001
        out["params"] = {}
    insts = [x for x in u.data_list if x.name == "battery_status"]
    out["instances"] = len(insts)
    if not insts:
        out["reason"] = "no battery_status"
        return out
    inst = max(insts, key=lambda x: len(x.data.get("timestamp", [])))
    dd = inst.data
    out["fields"] = sorted(k for k in dd if "[" not in k)
    vk = "voltage_v" if "voltage_v" in dd else ("voltage_filtered_v" if "voltage_filtered_v" in dd else None)
    ik = "current_a" if "current_a" in dd else ("current_filtered_a" if "current_filtered_a" in dd else None)
    if vk is None or ik is None:
        out["reason"] = "no voltage/current field"
        return out
    t, v, i = bw.clean_series(as_list(dd["timestamp"]), as_list(dd[vk]), as_list(dd[ik]))
    out["samples"] = len(t)
    out["rate_hz"] = round((len(t) - 1) / (t[-1] - t[0]), 2) if len(t) > 1 and t[-1] > t[0] else None
    if not t:
        out["reason"] = "no valid samples"
        return out
    out["i_max_a"] = round(max(i), 2)
    fit = bw.fit_resistance(t, v, i)
    out["fit"] = fit
    out["step_r_ohm"] = bw.step_resistance(t, v, i)
    v_rest = bw.median(v[:20])
    cc = as_list(dd["cell_count"])[0] if "cell_count" in dd and len(dd["cell_count"]) else None
    cells, how = bw.infer_cells(v_rest, cc)
    out["cells"], out["cells_from"], out["v_rest"] = cells, how, (round(v_rest, 3) if v_rest else None)
    if fit.get("ok") and cells:
        out["r_cell_ohm"] = round(fit["r_ohm"] / cells, 5)
    if "internal_resistance_estimate" in dd:
        est = [x for x in as_list(dd["internal_resistance_estimate"]) if x and x > 0 and not math.isnan(x)]
        out["px4_r_cell_median_ohm"] = round(bw.median(est), 5) if est else None
        out["px4_r_nonzero_share"] = round(len(est) / max(1, len(dd["internal_resistance_estimate"])), 3)
    smart = {}
    for k in SMART_FIELDS:
        if k in dd:
            smart[k] = first_valid(as_list(dd[k]))
    if smart.get("serial_number") is not None:
        smart["serial_number"] = bw.sha(int(smart["serial_number"]))[:10]
    out["smart"] = smart
    return out


def pilot_summary(rows, picks):
    read = [r for r in rows if r.get("status") == "ok"]
    has_batt = [r for r in read if r.get("battery", {}).get("instances")]
    fit_ok = [r for r in has_batt if r["battery"].get("fit", {}).get("ok")]
    reasons = {}
    for r in has_batt:
        f = r["battery"].get("fit", {})
        if not f.get("ok"):
            k = f.get("reason") or r["battery"].get("reason") or "unknown"
            reasons[k] = reasons.get(k, 0) + 1
    smart_any = [r for r in has_batt if any(v for k, v in r["battery"].get("smart", {}).items()
                                           if k in ("cycle_count", "state_of_health"))]
    px4_est = [r for r in has_batt if r["battery"].get("px4_r_cell_median_ohm")]
    pairs = [(r["battery"]["px4_r_cell_median_ohm"], r["battery"]["r_cell_ohm"]) for r in fit_ok
             if r["battery"].get("px4_r_cell_median_ohm") and r["battery"].get("r_cell_ohm")]
    step_pairs = [(r["battery"]["fit"]["r_ohm"], r["battery"]["step_r_ohm"]) for r in fit_ok
                  if r["battery"].get("step_r_ohm")]
    per_v = {}
    for v, _logs in picks:
        vr = [{"date": r["date"], "r_cell_ohm": r.get("battery", {}).get("r_cell_ohm")}
              for r in read if r["v"] == v]
        per_v[v] = bw.vehicle_trend(vr)
    trends = [t for t in per_v.values() if t.get("spearman_r_vs_day") is not None]
    rc = [r["battery"]["r_cell_ohm"] for r in fit_ok if r["battery"].get("r_cell_ohm")]
    cycles = [r["battery"]["smart"].get("cycle_count") for r in smart_any
              if r["battery"]["smart"].get("cycle_count")]
    return {
        "vehicles_picked": len(picks), "logs_attempted": len(rows), "logs_read": len(read),
        "logs_with_battery_status": len(has_batt), "logs_with_valid_fit": len(fit_ok),
        "fit_failure_reasons": reasons,
        "r_cell_mohm_quartiles": [round(1000 * bw.quantile(rc, q), 2) for q in (0.25, 0.5, 0.75)] if rc else None,
        "logs_with_smart_battery_fields": len(smart_any),
        "cycle_count_range": [min(cycles), max(cycles)] if cycles else None,
        "logs_with_px4_estimate": len(px4_est),
        "px4_vs_fit_spearman": (round(bw.spearman([a for a, _ in pairs], [b for _, b in pairs]), 3)
                                if len(pairs) >= 3 and bw.spearman([a for a, _ in pairs], [b for _, b in pairs])
                                is not None else None),
        "px4_vs_fit_n": len(pairs),
        "fit_vs_step_spearman": (round(bw.spearman([a for a, _ in step_pairs], [b for _, b in step_pairs]), 3)
                                 if len(step_pairs) >= 3 and bw.spearman([a for a, _ in step_pairs],
                                                                         [b for _, b in step_pairs]) is not None
                                 else None),
        "fit_vs_step_n": len(step_pairs),
        "vehicles_with_trend": len(trends),
        "vehicles_trend_positive": sum(1 for t in trends if t["spearman_r_vs_day"] > 0),
        "per_vehicle": per_v,
    }


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="/out")
    ap.add_argument("--vehicles", type=int, default=25)
    ap.add_argument("--per-vehicle", type=int, default=6)
    ap.add_argument("--read-bytes", type=int, default=4000000)
    ap.add_argument("--delay", type=float, default=6.0)
    ap.add_argument("--budget-min", type=float, default=80)
    a = ap.parse_args(argv)
    os.makedirs(a.out_dir, exist_ok=True)
    res = {"run_pilot": __version__, "batterywatch": bw.__version__, "started":
           time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "args": vars(a), "ok": False}
    rows, picks = [], []
    try:
        entries = read_index(res)
        table = bw.vehicle_table(entries)
        res["vehicles"] = len(table)
        res["pilot_vehicles"] = sum(1 for r in table.values() if r["pilot"])
        counts = bw.longitudinal_counts(table)
        mav = {}
        for r in table.values():
            if r["n"] >= 8 and r["span_days"] >= 90:
                mav[r["mav"]] = mav.get(r["mav"], 0) + 1
        write_json(os.path.join(a.out_dir, "index_counts.json"),
                   {"dbinfo": res["dbinfo"], "vehicles": len(table), "longitudinal": counts,
                    "mav_type_of_vehicles_n>=8_span>=90d": mav})
        print(json.dumps({"index": res["dbinfo"], "longitudinal": counts}), flush=True)
        picks = bw.pick_pilot(entries, table, a.vehicles, a.per_vehicle)
        del entries
        t0 = time.time()
        first = True
        for v, logs in picks:
            for e in logs:
                if time.time() - t0 > a.budget_min * 60:
                    res["stopped"] = "budget"
                    raise StopIteration
                if not first:
                    time.sleep(a.delay)
                first = False
                row = {"log_id": e["log_id"], "v": v, "date": e["date"], "rel": e["rel"], "hw": e["hw"],
                       "mav": e["mav"], "dur": e["dur"]}
                status, data = fetch_head(e["log_id"], a.read_bytes)
                row["status"] = status
                if data is not None:
                    try:
                        row["battery"] = battery_from_ulog(data)
                    except Exception as exc:              # noqa: BLE001
                        row["status"] = "parse error: %s" % type(exc).__name__
                        row["error"] = str(exc)[:300]
                rows.append(row)
                b = row.get("battery", {})
                print(json.dumps({"n": len(rows), "status": row["status"], "fit": b.get("fit", {}).get("ok"),
                                  "r_cell": b.get("r_cell_ohm")}), flush=True)
        res["ok"] = True
    except StopIteration:
        res["ok"] = True
    except Blocked as exc:
        res["stopped"] = "blocked: %s" % exc
        res["ok"] = True
    except Exception:                                      # noqa: BLE001
        res["error"] = traceback.format_exc()[-3000:]
        print(res["error"], flush=True)
    with open(os.path.join(a.out_dir, "pilot_rows.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, default=str) + "\n")
    try:
        res["summary"] = pilot_summary(rows, picks)
    except Exception:                                      # noqa: BLE001
        res["summary_error"] = traceback.format_exc()[-2000:]
    res["finished"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    write_json(os.path.join(a.out_dir, "pilot_summary.json"), res)
    s = res.get("summary", {})
    print(json.dumps({"ok": res["ok"], "logs_read": s.get("logs_read"), "valid_fit": s.get("logs_with_valid_fit"),
                      "smart": s.get("logs_with_smart_battery_fields"), "stopped": res.get("stopped")}), flush=True)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
