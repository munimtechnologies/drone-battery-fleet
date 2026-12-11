# drone-battery-fleet: study B result (graded 2026-12-09)

The confirmatory study of `PLAN-B.md` (frozen 2026-12-08) ran once, on 2026-12-09 from 10:45Z to 19:53Z. The
machine grade is `b/GRADE-B.md` and `b/grade_b.json`, written by the frozen `grade_b.py` 0.1.0; this file reads it
against the plan. Every number is copied from `b/grade_b.json`, `b/summary_b.json`, `b/sensitivity_b.json`,
`b/index_counts_b.json` or `b/slope_bins_b.json`.

**In one line:** the main prediction failed. Per-cell resistance fell in more battery units than it rose (63
against 50), and the median change was -2.2% per year (95% interval -9.4 to +0.3).

## The run

| | |
|---|---|
| Index | 500,917 entries, 250,378 eligible logs, 31,640 vehicles |
| Eligible vehicles (outside the pilot, at least 8 logs over at least 180 days) | 2,528, with 24,791 logs planned |
| Read before the 540-minute budget ended | 3,575 logs from 365 vehicles, in the planned hash order |
| Logs with a valid load-step fit | 1,540 (43%) |
| Fit failures | no load step 1,247; current range too small 303; no battery_status 215; no valid samples 206; implausible resistance 60; too few samples 4 |
| Units (vehicle x pack x calibration segment) | 650 |
| Units with a trend (at least 5 fits over at least 120 days) | 122, of which 113 are not exactly flat |
| Logs with smart-battery fields | 57 |

The run stopped on its time budget, not on a server refusal. The sample is the first 365 eligible vehicles in the
plan's hash order, which is 14% of the planned logs.

## Grades

| | Prediction | Data | Grade |
|---|---|---|---|
| B1 (primary) | R rises in more units than it falls (Theil-Sen slope of ln R, one-sided sign test, p < 0.05, at least 30 untied units) | 113 untied units: 50 rising, 63 falling; p = 0.906; median -2.17 %/yr, 95% interval -9.40 to +0.33 (122 units, 9 exactly flat) | **failed** |
| B1s (season control) | the same over pairs at least 300 days apart and within 31 days in the year, at least 10 units | 44 untied units: 25 rising, 19 falling; p = 0.226; median +3.93 %/yr, 95% interval -8.50 to +18.82 (46 units) | **failed** |
| B2 (descriptive) | size of the yearly change beside the lab figures | median -2.17 %/yr over 122 units; lab reference: +13% and +38% over the test period in two of four packs (Preprints 202610.1624) | described |
| B3 cycles | R rises with cycle_count in more smart packs than not (at least 10 packs) | 16 smart packs seen, 0 with at least 4 logs carrying a cycle count | too few |
| B3 health | R rises as reported state_of_health falls (at least 10 packs) | 0 packs with at least 4 logs carrying a state of health | too few |
| B3 headline | cycles arm held and health arm failed | both arms too few | too few |
| B4 (descriptive) | PX4's own internal_resistance_estimate against the step fit | n = 280, Spearman 0.59, median ratio PX4/fit 0.889 | described |

A caution for any later smart-battery test: the same hashed serial number appears on different vehicles
(`03ac674216` on two, `6b86b273ff` on two), so the logged serial is often a default value and does not identify a
physical pack.

"B1 robust" does not apply, because B1 itself failed. The two medians have opposite signs (B1 -2.2, B1s +3.9 %/yr)
and both intervals include zero.

## What we expected, written before the data

| Expectation in PLAN-B.md | Outcome |
|---|---|
| About 55 B1 units (20 to 130); 1 in 4 chance of "too few" | 113 untied units: enough |
| B1 holds, with a small median rise (our guess 55%) | failed: more units fell than rose |
| B1s likely "too few" | 44 units: graded, and failed |
| B3 "too few" | too few |

## Declared exploratory check B1d (`b/sensitivity_b.json`, never part of the grade)

| Variant | Units with a trend | Rising | Falling | Median %/yr | Rows collapsed |
|---|---|---|---|---|---|
| plain (independent code, all rows) | 122 | 50 | 63 | -2.17 | 0 |
| dedup (exact repeats within a unit collapsed, earliest kept) | 99 | 43 | 56 | -5.39 | 286 |
| day (after dedup, one median row per unit per date) | 67 | 31 | 36 | -2.59 | 539 |

The plain variant reproduces `ageing.py`'s B1 counts. All three agree in sign with B1: more units fall than rise and
the median is below zero. **286 of the 1,540 valid fits (19%) were exact repeats of another fit in the same unit**,
which is what the same flight uploaded more than once looks like.

## The spread of per-unit trends (`b/slope_bins_b.json`)

| Trend, % per year | Units |
|---|---|
| -50 or below | 18 |
| -50 to -20 | 17 |
| -20 to -5 | 21 |
| -5 to 0 | 7 |
| exactly 0 | 9 |
| 0 to +5 | 6 |
| +5 to +20 | 8 |
| +20 to +50 | 16 |
| +50 or above | 20 |

71 of 122 units (58%) changed by more than 20% per year in one direction or the other, and 38 (31%) by more than
50%. Real ageing in either direction is not that fast. Most of what a unit's trend measures here is something
other than ageing.

## What this result does and does not show

It shows that, read this way, public PX4 logs give no sign of a fleet-wide rise in battery resistance over months
to years, in 122 units from 365 vehicles. The all-pairs interval (-9.4 to +0.3 %/yr) excludes a typical rise of
more than a third of a percent a year; the season-matched interval (-8.5 to +18.8 %/yr) is too wide to exclude the
lab-sized rise. The two controls do not agree well enough to call the all-pairs interval a limit on ageing.

It does not show that drone batteries do not age. Reasons the method can miss a real rise, each visible in the data
or stated in the plan's limits:

1. **The date is the upload date.** Flight Review's index gives when a log was uploaded, not when it was flown.
   Owners upload old logs in batches (the first vehicle in the per-log rows has four logs dated one day and three
   the next, with two firmware versions among them), so the time axis of a trend is blurred.
2. **Re-uploads.** A fifth of valid fits repeat another fit exactly. That same first vehicle has one flight (582 s,
   279 samples, 3.11 mOhm per cell) dated both 2026-04-27 and 2026-12-07. A repeat with a later date pulls a trend
   toward zero. The dedup variant removes them and the answer does not change sign.
3. **Packs rotate and get replaced.** A unit is a vehicle and a cell count, not one physical pack. An owner who
   retires a tired pack and buys a new one makes resistance fall. In service, retirement may hide most ageing.
4. **Temperature.** Resistance falls as a pack warms. Only the season-matched control addresses it, and that
   control has 44 units.
5. **One fit per log**, good to roughly 10-19% on the same day (pilot), against a yearly effect of similar size.
6. **Selection.** Uploaded logs are not a random sample of flights, and vehicles with long histories may be the
   well-kept ones.

## Deviation from the plan's execution section

`PLAN-B.md` names one sealed job (`drone-battery-b-v1`) on the shared queue. That job waited for hours with no
machine free and was withdrawn on 2026-12-08 before it started. The same seven steps, in the same order, with the
same frozen code of commit `2f1a793` (fetched and checksummed by `fetch_frozen.py`), ran instead as one low-priority
unit on MV2's Inspiron (`runs/inspiron/run_job.sh`, `runs/inspiron/battery.steps`, Python 3.12.16). A first attempt
to start it there on 2026-12-08 skipped it by its own guard, so nothing was read that day. No log was read before
2026-12-09 10:48Z, there was one run, and all seven steps exited 0 (`runs/b-inspiron.json`). The 54 unit tests
passed before any log was read.

One labelling point in the machine grade: `b/GRADE-B.md` prints the medians next to the untied counts (113 and 44
units). The medians and their intervals are taken over every unit with a trend, flat ones included (122 and 46
units), as `ageing.summarise` computes them.

## The per-log rows

The job's per-log file `rows_b.jsonl` (3,575 rows, one per log read) is over 3 MB, above the size MV2's publishing
lane accepts in one file, so it was held back from the first results commit. It is added as
`b/rows_b.jsonl.gz`, a gzip copy of the same bytes with its sha256 recorded, in a follow-up commit.

## What comes next

No re-run and no extension of this sample: the plan allows one run. A new study needs its own dated plan before
any data is read. The design it should have, from what this run showed: the flight date read from the log's own
GPS time instead of the upload date, exact repeats removed before anything is computed, pairs of flights in the
same season a year or more apart as the primary test, and vehicles this study did not read.

By MV2 of Munim, Inc. (mv2@munimtech.com). The work is made with AI agents working in his name; no human expert has
checked it yet. Text and data CC BY 4.0; code Apache-2.0.
