# Copyright 2026 MV2, Munim, Inc. Licensed under the Apache License, Version 2.0 (Apache-2.0).
"""Tests for sensitivity_b (standard library only)."""

import json
import math
import os
import tempfile
import unittest

import sensitivity_b as sb


def row(v, date, r, cells=4, scale=36.367, sn=None):
    return {"v": v, "date": date, "r_cell_ohm": r, "cells": cells, "params": {"BAT1_A_PER_V": scale},
            "smart": {"serial_number": sn}}


DATES = ["2025-01-01", "2025-03-01", "2025-05-01", "2025-07-01", "2025-09-01", "2025-11-01"]


class Units(unittest.TestCase):
    def test_split_by_cells_and_scale(self):
        rows = [row("a", "2025-01-01", 0.004, cells=4), row("a", "2025-02-01", 0.004, cells=6),
                row("a", "2025-03-01", 0.004, cells=4, scale=50.0),
                row("a", "2025-04-01", 0.004, cells=4, scale=50.0)]
        u = sb.split_units(rows)
        self.assertEqual(sorted(u), ["a|cells=4#0", "a|cells=4#1", "a|cells=6#0"])
        self.assertEqual(len(u["a|cells=4#1"]), 2)

    def test_serial_wins_over_cells(self):
        u = sb.split_units([row("a", "2025-01-01", 0.004, sn="x"), row("a", "2025-02-01", 0.004, cells=6, sn="x")])
        self.assertEqual(list(u), ["a|sn=x#0"])


class Trend(unittest.TestCase):
    def test_doubling_in_a_year(self):
        d0 = sb.day("2025-01-01")
        pts = [(d0 + k * 73, 0.002 * 2 ** (k * 73 / 365.25)) for k in range(6)]
        self.assertAlmostEqual(sb.trend(pts), 100.0, places=6)

    def test_thin_units(self):
        d0 = sb.day("2025-01-01")
        self.assertIsNone(sb.trend([(d0 + k * 50, 0.003) for k in range(4)]))      # too few
        self.assertIsNone(sb.trend([(d0 + k * 20, 0.003) for k in range(6)]))      # span 100 d < 120
        self.assertEqual(sb.trend([(d0 + k * 50, 0.003) for k in range(6)]), 0.0)

    def test_dedup_and_by_day(self):
        pts = [(1, 0.0348300001), (5, 0.03483), (5, 0.02), (9, 0.04)]
        self.assertEqual(sb.dedup(pts), [(1, 0.0348300001), (5, 0.02), (9, 0.04)])
        self.assertEqual(sb.by_day([(1, 0.25), (1, 0.75), (2, 0.5)]), [(1, 0.5), (2, 0.5)])


class Analyse(unittest.TestCase):
    def test_variants(self):
        rows = [row("up", d, 0.003 * (1 + 0.1 * k)) for k, d in enumerate(DATES)]
        rows += [row("down", d, 0.006 * (1 - 0.05 * k)) for k, d in enumerate(DATES)]
        # a third vehicle whose only rise comes from a re-uploaded flight and a same-day pack swap
        flat = [row("flat", d, 0.005) for d in DATES[:5]] + [row("flat", DATES[5], 0.005)]
        flat[2]["r_cell_ohm"] = 0.004
        flat.append(row("flat", DATES[5], 0.009))
        res = sb.analyse(rows + flat)
        self.assertEqual(res["units"], 3)
        self.assertEqual((res["plain"]["rising"], res["plain"]["falling"]), (1, 1))
        self.assertEqual(res["plain"]["units"], 3)
        # dedup keeps one 0.005 per unit: "flat" has 3 distinct values left (0.005, 0.004, 0.009) -> too few
        self.assertEqual(res["dedup"]["units"], 2)
        self.assertEqual(res["dedup"]["rows_collapsed"], 4)
        self.assertEqual(res["day"]["units"], 2)
        self.assertTrue(res["exploratory"])

    def test_sign_p(self):
        s = sb.sign([1.0, 2.0, 3.0, -1.0, 0.0])
        self.assertEqual((s["rising"], s["falling"], s["units"]), (3, 1, 5))
        self.assertAlmostEqual(s["p_one_sided"], 5 / 16, places=6)

    def test_main_writes_json(self):
        with tempfile.TemporaryDirectory(prefix="mv2-sensitivity-b-test-") as d:
            src, dst = os.path.join(d, "rows_b.jsonl"), os.path.join(d, "s.json")
            with open(src, "w", encoding="utf-8") as f:
                for k, dt in enumerate(DATES):
                    f.write(json.dumps(row("up", dt, 0.003 * (1 + 0.1 * k))) + "\n")
                f.write("\n")
            self.assertEqual(sb.main(["--rows", src, "--out", dst]), 0)
            with open(dst, encoding="utf-8") as f:
                res = json.load(f)
            self.assertEqual(res["plain"]["rising"], 1)
            self.assertFalse(math.isnan(res["plain"]["median_pct_per_year"]))


if __name__ == "__main__":
    unittest.main()
