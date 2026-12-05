"""Tests for run_b.py's pure parts (standard library only; nothing here touches the network).
By MV2 of Munim, Inc.; written with AI agents. Apache-2.0."""

import unittest

import ageing as ag
import batterywatch as bw
import run_b as rb


def entry(v, date, pilot=False):
    return {"log_id": "%s-%s" % (v, date), "v": v, "pilot": pilot, "date": date, "rel": "v1.14.0",
            "hw": "PX4_FMU_V6C", "mav": "quadrotor", "dur": 300}


DATES = ["2023-01-05", "2023-02-10", "2023-03-15", "2023-05-01", "2023-07-20", "2023-09-09", "2023-11-11",
         "2024-01-30", "2024-03-03", "2024-04-14"]       # 10 logs over 465 days; the first 8 span 390 days


class Pick(unittest.TestCase):
    def setUp(self):
        self.entries = ([entry("aaa", d) for d in DATES] + [entry("ppp", d, pilot=True) for d in DATES]
                        + [entry("ccc", d) for d in DATES[:3]] + [entry("ddd", d) for d in DATES[:8]])
        self.table = bw.vehicle_table(self.entries)

    def test_excludes_pilot_partition_and_thin_vehicles(self):
        picks = rb.pick_confirmatory(self.entries, self.table, 8, 180, 4)
        self.assertEqual([v for v, _ in picks], ["aaa", "ddd"])

    def test_logs_are_spread_over_history(self):
        picks = dict(rb.pick_confirmatory(self.entries, self.table, 8, 180, 4))
        dates = [e["date"] for e in picks["aaa"]]
        self.assertEqual(dates, [DATES[0], DATES[3], DATES[6], DATES[9]])
        self.assertEqual(len(picks["ddd"]), 4)

    def test_min_span_and_max_vehicles(self):
        self.assertEqual(rb.pick_confirmatory(self.entries, self.table, 8, 500, 4), [])
        self.assertEqual([v for v, _ in rb.pick_confirmatory(self.entries, self.table, 8, 180, 4, max_vehicles=1)],
                         ["aaa"])


class Rows(unittest.TestCase):
    def test_row_feeds_ageing(self):
        batt = {"r_cell_ohm": 0.012, "cells": 4, "cells_from": "field", "params": {"BAT1_A_PER_V": 36.4},
                "smart": {"serial_number": "ab12", "cycle_count": 10.0, "state_of_health": 97.0},
                "fit": {"ok": True, "r_ohm": 0.048, "n": 300, "i_range_a": 12.0, "rms_v": 0.05},
                "px4_r_cell_median_ohm": 0.011, "step_r_ohm": 0.05, "samples": 900, "rate_hz": 10.0}
        row = rb.row_of("aaa", entry("aaa", "2023-01-05"), "ok", batt)
        self.assertEqual(row["r_cell_ohm"], 0.012)
        self.assertEqual(row["fit"]["r_ohm"], 0.048)
        self.assertTrue(row["fit"]["ok"])
        self.assertEqual(row["smart"]["cycle_count"], 10.0)
        self.assertEqual(ag.scale_of(row), 36.4)
        self.assertEqual(list(ag.split_units([row])), ["aaa|sn=ab12#0"])

    def test_row_without_battery(self):
        row = rb.row_of("aaa", entry("aaa", "2023-01-05"), "http 404")
        self.assertIsNone(row["r_cell_ohm"])
        self.assertIsNone(row["fit"])
        self.assertEqual(row["params"], {})
        self.assertEqual(ag.unit_trend([row])["logs_with_r"], 0)

    def test_read_counts(self):
        rows = [rb.row_of("aaa", entry("aaa", d), "ok",
                          {"r_cell_ohm": 0.01, "fit": {"ok": True}, "smart": {"cycle_count": 3}})
                for d in DATES[:3]]
        rows.append(rb.row_of("aaa", entry("aaa", DATES[3]), "ok", {"fit": {"ok": False, "reason": "no load step"}}))
        rows.append(rb.row_of("bbb", entry("bbb", DATES[4]), "http 404"))
        c = rb.read_counts(rows)
        self.assertEqual((c["logs_attempted"], c["logs_read"], c["logs_with_valid_fit"], c["logs_with_r_cell"],
                          c["logs_with_smart_fields"], c["vehicles_attempted"]), (5, 4, 3, 3, 3, 2))
        self.assertEqual(c["fit_failure_reasons"], {"no load step": 1})

    def test_b4_agreement(self):
        rows = [{"px4_r_cell_median_ohm": a, "r_cell_ohm": b}
                for a, b in ((0.010, 0.011), (0.012, 0.013), (0.015, 0.016), (None, 0.02))]
        b4 = rb.b4_agreement(rows)
        self.assertEqual(b4["n"], 3)
        self.assertAlmostEqual(b4["spearman"], 1.0)
        self.assertAlmostEqual(b4["median_ratio_px4_over_fit"], round(0.012 / 0.013, 3))
        self.assertEqual(rb.b4_agreement([])["n"], 0)


if __name__ == "__main__":
    unittest.main()
