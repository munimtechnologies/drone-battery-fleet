"""grade_b.py: grades drone-battery-fleet study B by the rules of its plan (DRAFT-PLAN-B.md until frozen).

Pure: reads the summary_b.json written by run_b.py, applies the thresholds below, and writes grade_b.json and
GRADE-B.md. It never reads a log. The thresholds marked [pilot] are the draft's; the frozen plan fixes them and
pins this file's sha256. After that nothing here changes.

    python grade_b.py --summary /out/summary_b.json --out-dir /out

By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents. Apache-2.0.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

__version__ = "0.1.0"
ALPHA = 0.05
B1_MIN_UNITS = 30    # [pilot] untied units needed before B1 is graded
B1S_MIN_UNITS = 10   # [pilot] units with a season-matched pair needed before B1s is graded
B3_MIN_PACKS = 10    # [pilot] smart packs needed before each B3 arm is graded
LAB_REFERENCE = "+13% and +38% over the test period in two of four lab packs (Preprints 202610.1624)"


def verdict(sign, min_n, alpha=ALPHA):
    """'held' if more positive than negative with exact one-sided p < alpha; 'too few' under min_n; else 'failed'."""
    sign = sign or {}
    n = int(sign.get("n") or 0)
    if n < min_n:
        return "too few"
    pos, neg = int(sign.get("positive") or 0), int(sign.get("negative") or 0)
    p = sign.get("p_one_sided")
    return "held" if pos > neg and p is not None and p < alpha else "failed"


def _arm(block, min_n, alpha):
    sg = block.get("sign") or {}
    return {"result": verdict(sg, min_n, alpha), "units": int(sg.get("n") or 0),
            "rising": int(sg.get("positive") or 0), "falling": int(sg.get("negative") or 0),
            "p_one_sided": sg.get("p_one_sided"), "median_pct_per_year": block.get("median_pct_per_year"),
            "ci95": block.get("ci95")}


def grade(summary, b1_min=B1_MIN_UNITS, b1s_min=B1S_MIN_UNITS, b3_min=B3_MIN_PACKS, alpha=ALPHA):
    """The grade of one summary (the whole summary_b.json, or just its ageing.summarise part)."""
    s = summary.get("summary") if isinstance(summary.get("summary"), dict) else summary
    b1, b1s, b3 = s.get("B1") or {}, s.get("B1s") or {}, s.get("B3") or {}
    cyc, soh = b3.get("r_vs_cycles") or {}, b3.get("r_vs_soh") or {}
    g = {"grade_b": __version__, "ageing": s.get("ageing"),
         "thresholds": {"alpha": alpha, "B1_min_units": b1_min, "B1s_min_units": b1s_min,
                        "B3_min_packs": b3_min},
         "vehicles": s.get("vehicles"), "units": s.get("units")}
    g["B1"] = _arm(b1, b1_min, alpha)
    g["B1s"] = _arm(b1s, b1s_min, alpha)
    m1, m1s = g["B1"]["median_pct_per_year"], g["B1s"]["median_pct_per_year"]
    if g["B1"]["result"] != "held":
        robust = "n/a"
    elif g["B1s"]["result"] == "too few" or m1 is None or m1s is None:
        robust = "too few"
    else:
        robust = "yes" if (m1 > 0) == (m1s > 0) else "no"
    g["B1_robust"] = robust
    g["B2"] = {"descriptive": True, "median_pct_per_year": m1, "ci95": g["B1"]["ci95"],
               "units": g["B1"]["units"], "lab_reference": LAB_REFERENCE}
    csg, ssg = cyc.get("sign") or {}, soh.get("sign") or {}
    g["B3_cycles"] = {"result": verdict(csg, b3_min, alpha), "packs": int(csg.get("n") or 0),
                      "positive_corr": int(csg.get("positive") or 0), "negative_corr": int(csg.get("negative") or 0),
                      "p_one_sided": csg.get("p_one_sided")}
    # ageing.summarise sign-tests MINUS the R-vs-state_of_health correlation, so its "positive" count is the
    # packs where R rises as the reported health falls (the predicted direction).
    g["B3_soh"] = {"result": verdict(ssg, b3_min, alpha), "packs": int(ssg.get("n") or 0),
                   "negative_corr": int(ssg.get("positive") or 0), "positive_corr": int(ssg.get("negative") or 0),
                   "p_one_sided": ssg.get("p_one_sided")}
    rc, rs = g["B3_cycles"]["result"], g["B3_soh"]["result"]
    g["B3_headline"] = "too few" if "too few" in (rc, rs) else ("yes" if rc == "held" and rs == "failed" else "no")
    g["B4"] = summary.get("B4") if isinstance(summary, dict) else None
    g["read"] = summary.get("read") if isinstance(summary, dict) else None
    return g


def _f(x, nd=3):
    if x is None:
        return "n/a"
    if isinstance(x, (list, tuple)):
        return "[" + ", ".join(_f(y, nd) for y in x) + "]"
    if isinstance(x, float):
        return ("%%.%dg" % nd) % x
    return str(x)


def markdown(g):
    t = g["thresholds"]
    b1, b1s, bc, bs = g["B1"], g["B1s"], g["B3_cycles"], g["B3_soh"]
    L = ["# drone-battery-fleet: study B grade", "",
         "Graded by grade_b.py %s with the plan's thresholds (alpha %s; B1 needs %d untied units, B1s %d, each B3 "
         "arm %d packs). Nothing here was chosen after seeing the data." % (
             g["grade_b"], _f(t["alpha"]), t["B1_min_units"], t["B1s_min_units"], t["B3_min_packs"]), "",
         "Vehicles: %s; units (vehicle x pack x calibration segment): %s." % (_f(g.get("vehicles")), _f(g.get("units"))),
         "", "| Prediction | Data | Result |", "|---|---|---|",
         "| B1: per-cell resistance rises in more units than it falls (Theil-Sen ln R, one-sided sign test) | "
         "%d units: %d rising, %d falling; p = %s; median %s %%/yr, 95%% CI %s | %s |" % (
             b1["units"], b1["rising"], b1["falling"], _f(b1["p_one_sided"]), _f(b1["median_pct_per_year"]),
             _f(b1["ci95"]), b1["result"]),
         "| B1s: the same over season-matched pairs (>= 300 d apart, within 31 d of the year) | "
         "%d units: %d rising, %d falling; p = %s; median %s %%/yr, 95%% CI %s | %s; B1 robust: %s |" % (
             b1s["units"], b1s["rising"], b1s["falling"], _f(b1s["p_one_sided"]), _f(b1s["median_pct_per_year"]),
             _f(b1s["ci95"]), b1s["result"], g["B1_robust"]),
         "| B2 (descriptive): size of the yearly change | median %s %%/yr, 95%% CI %s over %d units; lab reference: %s | described |" % (
             _f(g["B2"]["median_pct_per_year"]), _f(g["B2"]["ci95"]), g["B2"]["units"], g["B2"]["lab_reference"]),
         "| B3 cycles: R rises with cycle_count in more smart packs than it falls | %d packs: %d positive, %d negative; p = %s | %s |" % (
             bc["packs"], bc["positive_corr"], bc["negative_corr"], _f(bc["p_one_sided"]), bc["result"]),
         "| B3 health: R falls as reported state_of_health falls, in more packs than not | %d packs: %d negative, %d positive; p = %s | %s |" % (
             bs["packs"], bs["negative_corr"], bs["positive_corr"], _f(bs["p_one_sided"]), bs["result"]),
         "| B3 headline: resistance tracks cycles but reported health does not track resistance | B3 cycles %s, B3 health %s | %s |" % (
             bc["result"], bs["result"], g["B3_headline"])]
    b4 = g.get("B4") or {}
    L.append("| B4 (descriptive): PX4's own estimate against the step fit | n = %s, Spearman %s, median ratio PX4/fit %s | described |" % (
        _f(b4.get("n")), _f(b4.get("spearman")), _f(b4.get("median_ratio_px4_over_fit"))))
    rd = g.get("read") or {}
    if rd:
        L += ["", "Reads: %s logs attempted, %s read, %s with a valid fit, %s with smart-battery fields, over %s vehicles. "
              "Fit failures: %s." % (_f(rd.get("logs_attempted")), _f(rd.get("logs_read")), _f(rd.get("logs_with_valid_fit")),
                                     _f(rd.get("logs_with_smart_fields")), _f(rd.get("vehicles_attempted")),
                                     json.dumps(rd.get("fit_failure_reasons") or {}))]
    L += ["", "By MV2 of Munim, Inc.; the work is made with AI agents, and no human expert has checked it yet. CC BY 4.0.", ""]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--summary", default="/out/summary_b.json")
    ap.add_argument("--out-dir", default="/out")
    a = ap.parse_args(argv)
    with open(a.summary, encoding="utf-8") as f:
        summary = json.load(f)
    g = grade(summary)
    os.makedirs(a.out_dir, exist_ok=True)
    with open(os.path.join(a.out_dir, "grade_b.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(g, f, indent=1)
        f.write("\n")
    with open(os.path.join(a.out_dir, "GRADE-B.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(markdown(g))
    print(json.dumps({k: g[k]["result"] if isinstance(g[k], dict) and "result" in g[k] else g[k]
                      for k in ("B1", "B1s", "B1_robust", "B3_cycles", "B3_soh", "B3_headline")}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
