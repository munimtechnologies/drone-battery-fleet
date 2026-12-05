"""Tests for grade_b.py (standard library only). By MV2 of Munim, Inc.; written with AI agents. Apache-2.0."""

import json
import os
import tempfile
import unittest

import ageing as ag
import grade_b as gb


def block(pos, neg, median, ci=(1.0, 2.0)):
    """A B1/B1s-style block whose sign test has pos positive and neg negative values."""
    return {"units": pos + neg, "sign": ag.sign_test([1.0] * pos + [-1.0] * neg),
            "median_pct_per_year": median, "ci95": list(ci)}


def summary(b1, b1s, cyc, soh, b4=None):
    return {"summary": {"ageing": "0.1.0", "vehicles": 50, "units": 60, "B1": b1, "B1s": b1s,
                        "B3": {"packs": 12,
                               "r_vs_cycles": {"packs": cyc["units"], "sign": cyc["sign"]},
                               "r_vs_soh": {"packs": soh["units"], "sign": soh["sign"]}}},
            "B4": b4 or {"n": 0, "spearman": None, "median_ratio_px4_over_fit": None},
            "read": {"logs_attempted": 10, "logs_read": 9, "logs_with_valid_fit": 7, "logs_with_smart_fields": 2,
                     "vehicles_attempted": 3, "fit_failure_reasons": {"no load step": 2}}}


class Verdict(unittest.TestCase):
    def test_held(self):
        # P(X >= 25 | n = 30, 1/2) = 174437 / 2^30, about 1.6e-4
        self.assertEqual(gb.verdict(ag.sign_test([1] * 25 + [-1] * 5), 30), "held")

    def test_failed(self):
        # P(X >= 16 | 30) is about 0.43
        self.assertEqual(gb.verdict(ag.sign_test([1] * 16 + [-1] * 14), 30), "failed")

    def test_too_few(self):
        self.assertEqual(gb.verdict(ag.sign_test([1] * 20), 30), "too few")

    def test_wrong_direction_never_holds(self):
        self.assertEqual(gb.verdict(ag.sign_test([-1] * 30), 30), "failed")
        self.assertEqual(gb.verdict({}, 0), "failed")


class Grade(unittest.TestCase):
    def test_headline_case(self):
        # B1s 10 of 12: P(X >= 10 | 12) = 79/4096 = 0.019; B3 health 4 of 12 in the predicted direction: fails
        s = summary(block(25, 5, 8.0), block(10, 2, 6.0), block(10, 2, None), block(4, 8, None))
        g = gb.grade(s)
        self.assertEqual(g["B1"]["result"], "held")
        self.assertEqual(g["B1s"]["result"], "held")
        self.assertEqual(g["B1_robust"], "yes")
        self.assertEqual(g["B2"]["median_pct_per_year"], 8.0)
        self.assertEqual(g["B3_cycles"]["result"], "held")
        self.assertEqual(g["B3_soh"]["result"], "failed")
        self.assertEqual((g["B3_soh"]["negative_corr"], g["B3_soh"]["positive_corr"]), (4, 8))
        self.assertEqual(g["B3_headline"], "yes")
        self.assertEqual(g["read"]["logs_read"], 9)

    def test_not_robust_and_too_few_packs(self):
        s = summary(block(25, 5, 8.0), block(3, 9, -2.0), block(2, 2, None), block(2, 2, None))
        g = gb.grade(s)
        self.assertEqual(g["B1"]["result"], "held")
        self.assertEqual(g["B1s"]["result"], "failed")
        self.assertEqual(g["B1_robust"], "no")
        self.assertEqual(g["B3_cycles"]["result"], "too few")
        self.assertEqual(g["B3_headline"], "too few")

    def test_b1_failed(self):
        s = summary(block(16, 14, 0.5), block(6, 6, 0.1), block(10, 2, None), block(10, 2, None))
        g = gb.grade(s)
        self.assertEqual(g["B1"]["result"], "failed")
        self.assertEqual(g["B1_robust"], "n/a")
        self.assertEqual(g["B3_headline"], "no")

    def test_b1s_too_few(self):
        g = gb.grade(summary(block(25, 5, 8.0), block(5, 1, 6.0), block(10, 2, None), block(10, 2, None)))
        self.assertEqual(g["B1s"]["result"], "too few")
        self.assertEqual(g["B1_robust"], "too few")

    def test_accepts_bare_ageing_summary(self):
        g = gb.grade(summary(block(25, 5, 8.0), block(10, 2, 6.0), block(10, 2, None), block(4, 8, None))["summary"])
        self.assertEqual(g["B1"]["result"], "held")
        self.assertIsNone(g["B4"])

    def test_markdown_and_files(self):
        s = summary(block(25, 5, 8.0), block(10, 2, 6.0), block(10, 2, None), block(4, 8, None),
                    b4={"n": 40, "spearman": 0.71, "median_ratio_px4_over_fit": 0.93})
        with tempfile.TemporaryDirectory(prefix="mv2-gradeb-test-") as d:
            p = os.path.join(d, "summary_b.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(s, f)
            self.assertEqual(gb.main(["--summary", p, "--out-dir", d]), 0)
            with open(os.path.join(d, "grade_b.json"), encoding="utf-8") as f:
                g = json.load(f)
            with open(os.path.join(d, "GRADE-B.md"), encoding="utf-8") as f:
                md = f.read()
        self.assertEqual(g["B1"]["result"], "held")
        self.assertIn("| B1:", md)
        self.assertIn("| held |", md)
        self.assertIn("B1 robust: yes", md)
        self.assertIn("Spearman 0.71", md)
        self.assertIn("10 logs attempted", md)


if __name__ == "__main__":
    unittest.main()
