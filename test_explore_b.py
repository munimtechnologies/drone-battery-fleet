# Copyright 2026 MV2, Munim, Inc. Licensed under the Apache License, Version 2.0 (Apache-2.0).
"""Tests for explore_b.py (standard library only; no network)."""

import json
import os
import tempfile
import unittest

import explore_b as ex


def row(v, date, r, cells=6, scale=36.0, mav="Quadrotor", dur=100, n=50):
    return {"v": v, "date": date, "r_cell_ohm": r, "cells": cells, "mav": mav, "dur": dur,
            "params": {"BAT1_A_PER_V": scale}, "smart": {"serial_number": None},
            "fit": {"ok": r is not None, "n": n}}


# Five fits 50 days apart, R rising 10, 11, 12, 13, 14 mOhm: every pairwise slope of ln R lies between
# ln(14/13)/(50/365.25) = 0.54 and ln(11/10)/(50/365.25) = 0.70 per year, so the trend is +72% to +101% a year.
RISING = [row("aa", d, r) for d, r in (("2025-01-01", 0.010), ("2025-02-20", 0.011), ("2025-04-11", 0.012),
                                       ("2025-05-31", 0.013), ("2025-07-20", 0.014))]


class Helpers(unittest.TestCase):
    def test_median_and_quantile(self):
        self.assertEqual(ex.median([3, 1, 2]), 2)
        self.assertEqual(ex.median([4, 1, 2, 3]), 2.5)
        self.assertIsNone(ex.median([]))
        self.assertEqual(ex.quantile([0, 10], 0.5), 5)
        self.assertIsNone(ex.quantile([], 0.5))

    def test_pct(self):
        self.assertIsNone(ex.pct(None))
        self.assertEqual(ex.pct(0.0), 0.0)
        self.assertAlmostEqual(ex.pct(0.6931471805599453), 100.0, places=2)     # ln 2 is +100%

    def test_mode(self):
        self.assertEqual(ex.mode(["a", "b", "b"]), "b")
        self.assertIsNone(ex.mode([]))

    def test_bin_name(self):
        self.assertEqual(ex.bin_name(0, ex.LAG_BINS), "same day")
        self.assertEqual(ex.bin_name(1, ex.LAG_BINS), "1-29 d")
        self.assertEqual(ex.bin_name(29, ex.LAG_BINS), "1-29 d")
        self.assertEqual(ex.bin_name(30, ex.LAG_BINS), "30-119 d")
        self.assertEqual(ex.bin_name(300, ex.LAG_BINS), "300-499 d")
        self.assertEqual(ex.bin_name(5000, ex.LAG_BINS), "500 d or more")
        self.assertEqual(ex.bin_name(120, ex.SPAN_BINS), "120-239 d")
        self.assertEqual(ex.bin_name(365, ex.SPAN_BINS), "365-729 d")

    def test_slope_label_edges(self):
        want = [(-60, "-50 or below"), (-50, "-50 to -20"), (-20, "-20 to -5"), (-5, "-5 to 0"),
                (-0.001, "-5 to 0"), (0, "exactly 0"), (0.001, "0 to +5"), (5, "+5 to +20"),
                (20, "+20 to +50"), (50, "+50 or above"), (800, "+50 or above")]
        for v, label in want:
            self.assertEqual(ex.slope_label(v), label, v)

    def test_cells_bucket(self):
        self.assertEqual(ex.cells_bucket(None), "unknown")
        self.assertEqual(ex.cells_bucket(1), "1-2")
        self.assertEqual(ex.cells_bucket(4), "3-4")
        self.assertEqual(ex.cells_bucket(6), "5-6")
        self.assertEqual(ex.cells_bucket(12), "7-12")
        self.assertEqual(ex.cells_bucket(14), "13 or more")


class Units(unittest.TestCase):
    def test_scale_change_cuts_a_unit(self):
        rows = [row("aa", "2025-01-01", 0.01, scale=36.0), row("aa", "2025-02-01", 0.01, scale=36.0),
                row("aa", "2025-03-01", 0.01, scale=50.0)]
        units = ex.split_units(rows)
        self.assertEqual(sorted(units), ["aa|cells=6#0", "aa|cells=6#1"])
        self.assertEqual(len(units["aa|cells=6#0"]), 2)

    def test_cell_count_and_serial_split(self):
        rows = [row("aa", "2025-01-01", 0.01, cells=6), row("aa", "2025-01-02", 0.01, cells=12)]
        rows.append(dict(row("aa", "2025-01-03", 0.01), smart={"serial_number": "abc"}))
        self.assertEqual(sorted(ex.split_units(rows)), ["aa|cells=12#0", "aa|cells=6#0", "aa|sn=abc#0"])

    def test_valid_drops_missing_resistance(self):
        ps = ex.valid([row("aa", "2025-01-02", None), row("aa", "2025-01-01", 0.02), row("aa", "2025-01-01", 0.01)])
        self.assertEqual([p["r"] for p in ps], [0.01, 0.02])

    def test_trend_rising(self):
        t = ex.trend(ex.valid(RISING))
        self.assertTrue(72 < t < 101, t)
        self.assertEqual(ex.slope_label(t), "+50 or above")

    def test_trend_needs_logs_and_span(self):
        self.assertIsNone(ex.trend(ex.valid(RISING[:4])))                    # 4 fits
        short = [row("aa", "2025-01-0%d" % k, 0.01 + k / 1000) for k in range(1, 6)]
        self.assertIsNone(ex.trend(ex.valid(short)))                         # 4 days

    def test_flat_unit_is_zero_and_dedup_removes_it(self):
        flat = [row("bb", r["date"], 0.02) for r in RISING]
        self.assertEqual(ex.trend(ex.valid(flat)), 0.0)
        self.assertEqual(len(ex.dedup(ex.valid(flat))), 1)
        self.assertIsNone(ex.trend(ex.dedup(ex.valid(flat))))

    def test_season_rate(self):
        # days 0, 10 and 400: only the pair 10 -> 400 (390 days, 24.75 days apart in the year) is same-season;
        # ln(12/11) / (390/365.25) = 0.0815 a year, +8.5%
        rows = [row("cc", "2025-01-01", 0.010), row("cc", "2025-01-11", 0.011), row("cc", "2026-02-05", 0.012)]
        n, rate = ex.season_rate(ex.valid(rows))
        self.assertEqual(n, 1)
        self.assertTrue(8 < rate < 9, rate)
        self.assertEqual(ex.season_rate(ex.valid(rows[:2])), (0, None))


class Descriptions(unittest.TestCase):
    def test_repeats(self):
        rows = [row("dd", "2025-01-01", 0.01), row("dd", "2025-03-02", 0.01),            # same flight, 60 days on
                row("dd", "2025-01-01", 0.02), row("dd", "2025-01-01", 0.02, dur=200)]   # same value, other flight
        rep = ex.describe_repeats(ex.split_units(rows))
        self.assertEqual(rep["groups"], 2)
        self.assertEqual(rep["repeat_rows"], 2)
        self.assertEqual(rep["same_upload_date"], 1)
        self.assertEqual(rep["later_upload_date"], 1)
        self.assertEqual(rep["gap_30_days_or_more"], 1)
        self.assertEqual(rep["gap_180_days_or_more"], 0)
        self.assertEqual(rep["gap_days_max"], 60)
        self.assertEqual(rep["with_duration_and_sample_count"], 2)
        self.assertEqual(rep["same_duration_and_sample_count"], 1)

    def test_upload_days(self):
        rows = [row("ee", "2025-01-01", 0.01), row("ee", "2025-01-01", 0.02), row("ee", "2025-02-01", 0.01),
                row("ee", "2026-03-01", 0.01), row("ff", "2025-05-05", 0.01)]
        up = ex.describe_upload_days(rows)
        self.assertEqual(up["vehicles"], 2)
        self.assertEqual(up["logs"], 5)
        self.assertEqual(up["logs_sharing_their_date"], 2)
        self.assertEqual(up["share"], 0.4)
        self.assertEqual(up["vehicles_with_4_or_more_logs"], 1)
        self.assertEqual(up["of_those_half_or_more_on_one_date"], 1)
        self.assertEqual(up["logs_per_vehicle_min_median_max"], [1, 2.5, 4])
        self.assertEqual(up["vehicles_spanning_365_days_or_more"], 1)

    def test_lag(self):
        rows = [row("cc", "2025-01-01", 0.010), row("cc", "2025-01-11", 0.011), row("cc", "2026-02-05", 0.012)]
        lag = {r["gap"]: r for r in ex.describe_lag(ex.split_units(rows))}
        self.assertEqual(lag["1-29 d"]["pairs"], 1)
        self.assertEqual(lag["1-29 d"]["units"], 1)
        self.assertEqual(lag["1-29 d"]["units_rising"], 1)
        self.assertAlmostEqual(lag["1-29 d"]["median_abs_change_pct"], 10.0, places=1)
        self.assertEqual(lag["300-499 d"]["pairs"], 2)
        self.assertEqual(lag["300-499 d"]["units_falling"], 0)
        self.assertEqual(lag["same day"]["pairs"], 0)
        self.assertIsNone(lag["same day"]["median_signed_change_pct"])
        self.assertEqual(lag["500 d or more"]["pairs"], 0)

    def test_lag_same_day_has_no_direction(self):
        rows = [row("gg", "2025-01-01", 0.010), row("gg", "2025-01-01", 0.012)]
        lag = {r["gap"]: r for r in ex.describe_lag(ex.split_units(rows))}
        self.assertEqual(lag["same day"]["pairs"], 1)
        self.assertAlmostEqual(lag["same day"]["median_abs_change_pct"], 20.0, places=1)
        self.assertIsNone(lag["same day"]["units_rising"])

    def test_analyse(self):
        flat = [row("bb", r["date"], 0.02, mav="Fixed Wing", cells=4) for r in RISING]
        falling = [row("hh", r["date"], 0.03 - k * 0.002) for k, r in enumerate(RISING)]
        res = ex.analyse(RISING + flat + falling, expect_rising=1, expect_falling=1)
        self.assertEqual(res["rows"], 15)
        self.assertEqual(res["units"], 3)
        self.assertEqual(res["valid_fits"], 15)
        self.assertEqual(res["check"]["rising"], 1)
        self.assertEqual(res["check"]["falling"], 1)
        self.assertEqual(res["check"]["flat"], 1)
        self.assertTrue(res["check"]["matches_grade"])
        self.assertEqual(sum(b["units"] for b in res["slope_bins"]), 3)
        self.assertEqual({b["label"]: b["units"] for b in res["slope_bins"]}["exactly 0"], 1)
        self.assertEqual(res["trend_after_dedup"]["units"], 2)               # the flat unit collapses to one fit
        self.assertEqual(res["repeats"]["repeat_rows"], 4)
        self.assertEqual([s["units"] for s in res["by_span"]], [3, 0, 0, 0])  # all span 200 days
        self.assertEqual({t["type"]: t["units"] for t in res["by_type"]}, {"Quadrotor": 2, "Fixed Wing": 1})
        self.assertEqual({c["cells"]: c["units"] for c in res["by_cells"]}, {"5-6": 2, "3-4": 1})
        self.assertEqual(res["design"]["units_with_a_season_pair"], 0)
        self.assertEqual(res["design"]["units_with_2_or_more_fits_after_dedup"], 2)
        self.assertFalse(ex.analyse(RISING, expect_rising=0, expect_falling=1)["check"]["matches_grade"])
        self.assertIsNone(ex.analyse(RISING)["check"]["matches_grade"])


class Main(unittest.TestCase):
    def test_main_writes_report(self):
        with tempfile.TemporaryDirectory(prefix="mv2-explore-b-test-") as d:
            path = os.path.join(d, "rows.jsonl")
            with open(path, "w", encoding="utf-8") as f:
                for r in RISING:
                    f.write(json.dumps(r) + "\n")
            rc = ex.main(["--rows", path, "--out-dir", d, "--expect-rows", "5", "--expect-rising", "1",
                          "--expect-falling", "0"])
            self.assertEqual(rc, 0)
            with open(os.path.join(d, "explore_b.json"), encoding="utf-8") as f:
                res = json.load(f)
            self.assertTrue(res["ok"])
            self.assertTrue(res["rows_as_expected"])
            rc = ex.main(["--rows", path, "--out-dir", d, "--expect-rows", "6"])
            self.assertEqual(rc, 2)

    def test_main_reports_a_missing_file(self):
        with tempfile.TemporaryDirectory(prefix="mv2-explore-b-test-") as d:
            rc = ex.main(["--rows", os.path.join(d, "nope.jsonl"), "--out-dir", d])
            self.assertEqual(rc, 1)
            with open(os.path.join(d, "explore_b.json"), encoding="utf-8") as f:
                res = json.load(f)
            self.assertFalse(res["ok"])
            self.assertIn("error", res)


if __name__ == "__main__":
    unittest.main()
