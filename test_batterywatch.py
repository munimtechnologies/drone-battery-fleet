"""Tests for batterywatch.py (standard library only). Apache-2.0. MV2 of Munim, Inc.; written with AI agents."""

import random
import unittest

import batterywatch as bw


def synthetic(r_pack=0.06, ocv=16.4, sag_per_s=-0.004, idle=0.8, load=18.0, step_at=12.0, hz=10, secs=70,
              noise=0.0, seed=1):
    rnd = random.Random(seed)
    t_us, v, i = [], [], []
    for k in range(int(secs * hz)):
        t = k / hz
        cur = idle if t < step_at else load + 4.0 * ((k % 37) / 37.0 - 0.5)
        volt = ocv + sag_per_s * t - r_pack * cur + rnd.gauss(0, noise)
        t_us.append(int(1e6 * (100.0 + t)))
        v.append(volt)
        i.append(cur)
    return t_us, v, i


class EligibleTests(unittest.TestCase):
    def entry(self, **kw):
        e = {"log_id": "abc", "vehicle_uuid": "0123456789abcdef", "duration_s": 300, "log_date": "2025-06-01",
             "sys_hw": "PX4_FMU_V6C", "type": "personal", "source": "webui", "ver_sw_release": "v1.15.0",
             "mav_type": "Quadrotor"}
        e.update(kw)
        return e

    def test_keeps_real_log(self):
        e = bw.eligible(self.entry())
        self.assertIsNotNone(e)
        self.assertEqual(e["date"], "2025-06-01")
        self.assertEqual(len(e["v"]), 12)

    def test_drops_sim_ci_placeholder_short(self):
        self.assertIsNone(bw.eligible(self.entry(sys_hw="PX4_SITL")))
        self.assertIsNone(bw.eligible(self.entry(type="simulation")))
        self.assertIsNone(bw.eligible(self.entry(source="CI")))
        self.assertIsNone(bw.eligible(self.entry(vehicle_uuid="000000000000")))
        self.assertIsNone(bw.eligible(self.entry(vehicle_uuid="")))
        self.assertIsNone(bw.eligible(self.entry(duration_s=10)))
        self.assertIsNone(bw.eligible(self.entry(log_date="garbage")))
        self.assertIsNone(bw.eligible("not a dict"))

    def test_pilot_partition_is_one_sixteenth(self):
        n = sum(bw.in_pilot("vehicle-%d" % k) for k in range(16000))
        self.assertTrue(800 < n < 1200, n)


class DateAndTableTests(unittest.TestCase):
    def test_day_number(self):
        self.assertEqual(bw.day_number("1970-01-01"), 0)
        self.assertEqual(bw.day_number("2000-03-01") - bw.day_number("2000-02-28"), 2)
        self.assertEqual(bw.day_number("2025-01-01") - bw.day_number("2024-01-01"), 366)

    def test_table_and_pick(self):
        entries = []
        for k in range(12):
            entries.append({"log_id": "L%d" % k, "v": "veh1", "pilot": True, "date": "2025-%02d-01" % (k + 1),
                            "mav": "Quadrotor"})
        entries.append({"log_id": "X", "v": "veh2", "pilot": False, "date": "2025-01-01", "mav": "Fixed"})
        tab = bw.vehicle_table(entries)
        self.assertEqual(tab["veh1"]["n"], 12)
        self.assertEqual(tab["veh1"]["span_days"], bw.day_number("2025-12-01") - bw.day_number("2025-01-01"))
        counts = bw.longitudinal_counts(tab)
        self.assertEqual(counts["n>=10,span>=180d"]["vehicles"], 1)
        self.assertEqual(counts["n>=10,span>=180d"]["outside_pilot"], 0)
        picks = bw.pick_pilot(entries, tab, 5, 4)
        self.assertEqual(len(picks), 1)
        v, logs = picks[0]
        self.assertEqual(v, "veh1")
        self.assertEqual(len(logs), 4)
        self.assertEqual(logs[0]["date"], "2025-01-01")
        self.assertEqual(logs[-1]["date"], "2025-12-01")


class FitTests(unittest.TestCase):
    def test_recovers_resistance_clean(self):
        t_us, v, i = synthetic(r_pack=0.06)
        t, v2, i2 = bw.clean_series(t_us, v, i)
        f = bw.fit_resistance(t, v2, i2)
        self.assertTrue(f["ok"], f)
        self.assertAlmostEqual(f["r_ohm"], 0.06, places=4)
        self.assertAlmostEqual(f["slope_v_per_s"], -0.004, places=4)

    def test_recovers_resistance_noisy(self):
        t_us, v, i = synthetic(r_pack=0.025, noise=0.02, seed=7)
        t, v2, i2 = bw.clean_series(t_us, v, i)
        f = bw.fit_resistance(t, v2, i2)
        self.assertTrue(f["ok"], f)
        self.assertAlmostEqual(f["r_ohm"], 0.025, delta=0.004)
        sr = bw.step_resistance(t, v2, i2)
        self.assertIsNotNone(sr)
        self.assertAlmostEqual(sr, 0.025, delta=0.01)

    def test_no_step(self):
        t_us, v, i = synthetic(load=0.8)
        t, v2, i2 = bw.clean_series(t_us, v, i)
        f = bw.fit_resistance(t, v2, i2)
        self.assertFalse(f["ok"])
        self.assertEqual(f["reason"], "no load step")

    def test_clean_drops_invalid(self):
        t, v, i = bw.clean_series([0, 1e6, 2e6, 3e6], [16.0, 0.0, float("nan"), 15.9], [1.0, 1.0, 1.0, -1.0])
        self.assertEqual(t, [0.0])

    def test_cells(self):
        self.assertEqual(bw.infer_cells(16.4, 4), (4, "field"))
        self.assertEqual(bw.infer_cells(23.0, 0), (6, "voltage"))
        self.assertEqual(bw.infer_cells(None, None), (None, "unknown"))


class StatsTests(unittest.TestCase):
    def test_spearman_and_theil_sen(self):
        self.assertAlmostEqual(bw.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1.0)
        self.assertAlmostEqual(bw.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1.0)
        self.assertIsNone(bw.spearman([1, 1, 1], [1, 2, 3]))
        self.assertAlmostEqual(bw.theil_sen([0, 1, 2, 3, 4], [0, 2, 4, 6, 100]), 2.0)

    def test_median_quantile(self):
        self.assertEqual(bw.median([3, 1, 2]), 2)
        self.assertEqual(bw.median([4, 1, 2, 3]), 2.5)
        self.assertIsNone(bw.median([]))
        self.assertEqual(bw.quantile([0, 10], 0.5), 5)

    def test_vehicle_trend(self):
        rows = [{"date": "2025-01-01", "r_cell_ohm": 0.010}, {"date": "2025-07-02", "r_cell_ohm": 0.012},
                {"date": "2026-01-01", "r_cell_ohm": 0.014}]
        tr = bw.vehicle_trend(rows)
        self.assertEqual(tr["logs_with_r"], 3)
        self.assertAlmostEqual(tr["spearman_r_vs_day"], 1.0)
        self.assertGreater(tr["theil_sen_pct_per_year"], 30)


if __name__ == "__main__":
    unittest.main()
