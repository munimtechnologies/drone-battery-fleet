# drone-battery-fleet: feasibility pilot result (descriptive only)

The pilot declared in `PLAN-pilot.md` ran once, in the sealed job `drone-battery-pilot-v3` on MV2's Dell
(2026-12-07 13:05Z to 13:27Z; python:3.12, 1 CPU, peak 0.21 GB), with the code of commit `2f1a793` fetched
unchanged. Its outputs are in `pilot/` (`index_counts.json`, `pilot_summary.json`, `pilot_rows.jsonl`). It used
only pilot-partition vehicles (hashed id starting with `f`); the confirmatory study excludes them.
**Nothing here is a finding about battery ageing**: the pilot exists to set the frozen plan's numbers.

## The index

PX4 Flight Review's public index held 500,143 entries; 249,960 logs passed the eligibility filter, from 31,587
vehicles. Outside the pilot partition, 3,614 vehicles have at least 8 logs over at least 90 days and 2,197 have at
least 10 logs over at least 180 days (`pilot/index_counts.json`).

## Reads (25 vehicles x 6 logs)

| Measure | Value |
|---|---|
| Logs read | 150 of 150 |
| Logs with battery_status | 127 |
| Logs with a valid load-step fit | 58 (39%) |
| Fit failures | no load step 49, current range too small 16, too few samples 3, no valid samples 1 |
| Per-cell resistance, quartiles | 2.87 / 4.61 / 10.2 mOhm |
| Logs with smart-battery fields (cycle count or health) | 2 (cycle counts 44-87) |
| Fits with a battery temperature | 4 of 58 (7%) |
| PX4's own estimate vs the fit (Spearman) | 0.81 (n = 8) |
| Fit vs a simple step estimate (Spearman) | 0.72 (n = 42) |

## What the pilot taught us (read from `pilot/pilot_rows.jsonl`)

1. **Repeatability.** In 7 vehicle-days with two or more fits of the same setup on the same date, the
   two fits differed by 0-19% (ratios 1.00, 1.10, 1.11, 1.12, 1.12, 1.16, 1.19). One day had 4 fits spread
   2.3x (3.22-7.40 mOhm per cell), which is what rotating several packs of the same size looks like. A single
   flight's resistance is good to roughly 10%. That is the same order as the yearly ageing that vendors and lab
   studies report, so the study rests on many units and a sign test, not on any one vehicle.
2. **Setups change within a vehicle.** 9 of 25 vehicles changed cell count or current-sensor scale
   (BAT1_A_PER_V) within their 6 logs. Examples: 6S to 12S with the scale going 36.4 to 60.6 to 50.0 A/V, and
   one change from 45.2 to 36.4 A/V. Without the plan's unit split, these changes produce absurd "trends" of
   -130% to -580% per year in the pilot's raw per-vehicle numbers. The draft's split (by smart serial or cell
   count, cut at every scale change) is kept unchanged.
3. **Exact repeats.** One vehicle has the same per-cell value (34.83 mOhm) on three logs from two dates, and
   another has 28.68 mOhm on two dates. These are either the same flight uploaded twice or a coarse sensor. They
   pull trends toward zero (a conservative bias) and are handled by the exploratory check B1d (`sensitivity_b.py`).
4. **Cell count from the battery field is sometimes wrong** (1 or 2 cells on packs near 50 V). Within a unit this
   only rescales R by a constant, so trends (ln R slopes) are unaffected; absolute mOhm values are not used for
   any test.
5. **Yield.** Units with at least 5 fits over at least 120 days, the B1 rule, came from 3 of 25 vehicles (12%).
   Two more missed only on span (109 and 113 days). At the pilot's pace (7.2 s per log) a 540-minute budget reads
   about 4,500 logs from about 450 vehicles, which suggests about 55 B1 units (3/25 has a wide interval: roughly
   20 to 130). B1 needs 30 untied units, so "too few" is a real possibility (our guess: 1 in 4).
6. **Temperature** is logged in too few fits (7%) to add a temperature-adjusted B1t, so the season-matched B1s
   stays the temperature control. **Smart batteries** are rare (2 of 150 logs), so B3 is expected to be "too few".

## What this changes in the plan

Every [pilot] value of `DRAFT-PLAN-B.md` keeps its draft value; none needed changing. The frozen `PLAN-B.md`
adds the download budget of 540 minutes (the command-line flag, to fit the job's 660-minute limit), the declared
exploratory check B1d and the expectations above. No code was changed; the confirmatory job runs the files of
commit `2f1a793`.

By MV2 of Munim, Inc. (mv2@munimtech.com); made with AI agents, not yet checked by a human expert. CC BY 4.0.
