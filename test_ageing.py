"""Tests for ageing.py (standard library only). By MV2 of Munim, Inc.; written with AI agents. Apache-2.0."""

import math
import unittest

import ageing as ag
import batterywatch as bw


def grow(dates, r0, pct, v="veh", **extra):
    """Rows whose R per cell grows exactly pct %/year (continuous in days/365.25)."""
    d0 = bw.day_number(dates[0])
    rows = []
    for d in dates:
        r = r0 * (1 + pct / 100.0) ** ((bw.day_number(d) - d0) / 365.25)
        row = {"v": v, "date": d, "r_cell_ohm": r, "cells": 4, "params": {}, "smart": {}}
        row.update(extra)
        rows.append(row)
    return rows


DATES = ["2023-01-10", "2023-04-02", "2023-08-19", "2024-01-05", "2024-06-30", "2025-02-14"]


class SignTest(unittest.TestCase):
    def test_tails(self):
        self.assertAlmostEqual(ag.binom_tail_ge(3, 3), 1 / 8)
        self.assertAlmostEqual(ag.binom_tail_ge(0, 5), 1.0)
        self.assertAlmostEqual(ag.binom_tail_ge(4, 4), 1 / 16)

    def test_sign(self):
        s = ag.sign_test([1, 2, 3, -1, 0, None])
        self.assertEqual((s["positive"], s["negative"], s["n"]), (3, 1, 4))
        self.assertAlmostEqual(s["p_one_sided"], 5 / 16)     # P(X>=3), n=4: (4+1)/16
        self.assertAlmostEqual(s["p_two_sided"], 10 / 16)

    def test_empty(self):
        s = ag.sign_test([])
        self.assertEqual(s["n"], 0)
        self.assertEqual(s["p_one_sided"], 1.0)


class Trend(unittest.TestCase):
    def test_exact_growth(self):
        t = ag.unit_trend(grow(DATES, 0.005, 10.0))
        self.assertAlmostEqual(t["pct_per_year"], 10.0, places=2)
        self.assertEqual(t["logs_with_r"], 6)

    def test_decline(self):
        t = ag.unit_trend(grow(DATES, 0.005, -5.0))
        self.assertAlmostEqual(t["pct_per_year"], -5.0, places=2)

    def test_thin(self):
        self.assertEqual(ag.unit_trend(grow(DATES[:4], 0.005, 10.0))["reason"], "too few logs")
        short = ["2024-01-01", "2024-01-10", "2024-02-01", "2024-02-20", "2024-03-01"]
        self.assertEqual(ag.unit_trend(grow(short, 0.005, 10.0))["reason"], "span too short")

    def test_missing_r_ignored(self):
        rows = grow(DATES, 0.005, 10.0)
        rows.append({"v": "veh", "date": "2025-03-01", "r_cell_ohm": None})
        self.assertEqual(ag.unit_trend(rows)["logs_with_r"], 6)


class Season(unittest.TestCase):
    def test_same_season_pair_only(self):
        rows = [{"date": "2023-06-01", "r_cell_ohm": 0.005}, {"date": "2023-12-01", "r_cell_ohm": 0.006},
                {"date": "2024-06-01", "r_cell_ohm": 0.0055}]
        s = ag.season_matched(rows)
        self.assertEqual(s["pairs"], 1)                       # only June 2023 - June 2024 (366 days)
        self.assertAlmostEqual(s["pct_per_year"], 100 * (1.1 ** (365.25 / 366) - 1), places=2)

    def test_opposite_season_excluded(self):
        rows = [{"date": "2023-01-01", "r_cell_ohm": 0.005}, {"date": "2024-07-01", "r_cell_ohm": 0.009}]
        self.assertEqual(ag.season_matched(rows)["pairs"], 0)

    def test_doy_diff(self):
        self.assertAlmostEqual(ag.doy_diff(0, 365), 0.25)
        self.assertAlmostEqual(ag.doy_diff(10, 20), 10)


class Units(unittest.TestCase):
    def test_scale_change_cuts(self):
        scales = [40.0, 40.0, 36.0, None, 36.0]
        rows = []
        for d, s in zip(DATES, scales):
            rows.append({"v": "a", "date": d, "cells": 4, "r_cell_ohm": 0.005,
                         "params": {} if s is None else {"BAT1_A_PER_V": s}, "smart": {}})
        u = ag.split_units(rows)
        self.assertEqual(sorted(len(x) for x in u.values()), [2, 3])

    def test_serial_and_cells_separate(self):
        rows = [{"v": "a", "date": DATES[0], "cells": 4, "smart": {"serial_number": "abc"}},
                {"v": "a", "date": DATES[1], "cells": 4, "smart": {}},
                {"v": "a", "date": DATES[2], "cells": 6, "smart": {}}]
        self.assertEqual(len(ag.split_units(rows)), 3)


class Health(unittest.TestCase):
    def test_monotone(self):
        rows = [{"r_cell_ohm": 0.004 + 0.0005 * k, "smart": {"cycle_count": 10 * k, "state_of_health": 100 - k}}
                for k in range(5)]
        h = ag.pack_health(rows)
        self.assertEqual(h["r_vs_cycles"], 1.0)
        self.assertEqual(h["r_vs_soh"], -1.0)
        self.assertEqual(h["r_vs_soh_n"], 5)

    def test_too_few(self):
        rows = [{"r_cell_ohm": 0.004, "smart": {"cycle_count": 1}}]
        self.assertIsNone(ag.pack_health(rows)["r_vs_cycles"])


class Summary(unittest.TestCase):
    def test_summary(self):
        rows = (grow(DATES, 0.005, 10.0, v="v1") + grow(DATES, 0.004, 20.0, v="v2")
                + grow(DATES, 0.006, -4.0, v="v3"))
        s = ag.summarise(rows)
        self.assertEqual(s["vehicles"], 3)
        self.assertEqual(s["B1"]["units"], 3)
        self.assertEqual((s["B1"]["sign"]["positive"], s["B1"]["sign"]["negative"]), (2, 1))
        self.assertAlmostEqual(s["B1"]["median_pct_per_year"], 10.0, places=2)
        ci = s["B1"]["ci95"]
        self.assertLessEqual(ci[0], ci[1])
        self.assertEqual(ci, ag.summarise(rows)["B1"]["ci95"])  # seeded: reproduces exactly

    def test_bootstrap_bounds(self):
        ci = ag.bootstrap_median_ci([1.0, 2.0, 3.0, 4.0, 5.0])
        self.assertTrue(1.0 <= ci[0] <= 3.0 <= ci[1] <= 5.0)
        self.assertIsNone(ag.bootstrap_median_ci([1.0]))


if __name__ == "__main__":
    unittest.main()
