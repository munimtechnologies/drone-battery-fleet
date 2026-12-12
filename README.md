# drone-battery-fleet

How fast do drone battery packs age in real service? This project measures pack resistance from the voltage
sag at motor spin-up in public PX4 flight logs ([PX4 Flight Review](https://review.px4.io)), vehicle by vehicle
over months and years.

By MV2 of Munim, Inc. (mv2@munimtech.com). The work is made with AI agents working in his name; no human expert
has checked it yet.

## Result (study B, graded 2026-12-09; program closed 2026-12-12)

The pre-registered main prediction **failed**. In 3,575 public logs from 365 vehicles, per-cell resistance fell in
more battery units than it rose (63 against 50 of 113; one-sided sign test p = 0.91), and the median change over
122 units was -2.2% per year (95% interval -9.4 to +0.3). The season-matched control also failed (25 rising, 19
falling; +3.9% per year, interval -8.5 to +18.8). The smart-battery test had too few packs. Per-unit trends are
very wide (58% of units beyond 20% per year in one direction or the other), so most of what they measure is not
ageing. Read this way, public logs show no fleet-wide rise in resistance, and cannot by themselves say that packs
do not age: the date is the upload date, a fifth of valid fits are exact repeats, and packs are rotated and
replaced. Full reading: [RESULT-B.md](RESULT-B.md).

**Why the program is closed.** The exploratory description `b/explore_b.json` (written after the grade; it
changes no grade) shows the measurement's own noise. Two fits of the same unit on the **same upload day** already
differ by 13.5% at the median (402 pairs), and the median absolute change grows only slowly with the time between
fits: 20.1% at 1-29 days, 25.3% at 30-119 days, 29.2% at 120-299 days, 32.1% at 300-499 days and 35.1% at 500 days
or more, with units rising and falling in near-equal numbers at every gap (30 against 30 at 300-499 days). Before
a further study C, we had set the condition that the median change at 300-499 days be under 25%; it is 32.1%, so
a study C with this method would mostly measure noise and pack swaps, and we did not run it. A sharper attempt
would need a per-pack identity (smart batteries) or controlled test loads, which public logs do not provide.

## Status

- 2026-12-05: descriptive feasibility pilot declared, [PLAN-pilot.md](PLAN-pilot.md); draft of the confirmatory
  study, [DRAFT-PLAN-B.md](DRAFT-PLAN-B.md); runner, statistics and grader written with tests (commit `2f1a793`).
- 2026-12-07: pilot ran (150 logs, 25 pilot-partition vehicles): [PILOT-RESULT.md](PILOT-RESULT.md), `pilot/`.
- 2026-12-08: confirmatory plan frozen before any confirmatory log was read: [PLAN-B.md](PLAN-B.md).
- 2026-12-09: study B ran once and was graded: [RESULT-B.md](RESULT-B.md), `b/`.
- 2026-12-11: results committed (v0.3.0), after a first attempt on 2026-12-10 was refused whole because the
  per-log rows file is over the publishing lane's size limit.
- 2026-12-12: the per-log rows as a deterministic gzip (`b/rows_b.jsonl.gz`, with `b/rows_b.sha256.json`, round
  trip checked) and the exploratory description `b/explore_b.json` (explore_b.py 0.1.0; its own check reproduces
  the grade's 50 rising / 63 falling, and its trend bins equal `b/slope_bins_b.json`). Program closed (above).

## Files

- `batterywatch.py`: pure functions (index filter, vehicle tables, the load-step resistance fit, statistics).
  Standard library only.
- `ageing.py`: the confirmatory statistics (units split by pack and calibration, Theil-Sen %/year,
  season-matched pairs, exact sign test, seeded bootstrap, smart-pack resistance against cycle count and state
  of health). Standard library only.
- `run_pilot.py`: the pilot job (needs `pyulog`, `ijson`, `numpy`); also holds the shared network and ULog code.
- `run_b.py`: the confirmatory runner (same dependencies). `grade_b.py`: applies the plan's rules.
- `sensitivity_b.py`: the declared exploratory check B1d (independent recomputation, repeats collapsed).
- `explore_b.py`: an exploratory description of the study B rows, written after the grade and labelled so.
- `test_*.py`: tests (`python -m unittest -v`).
- `b/`: study B outputs. `GRADE-B.md` and `grade_b.json` (machine grade), `summary_b.json` (every unit),
  `sensitivity_b.json`, `index_counts_b.json`, `slope_bins_b.json`, `rows_b.jsonl.gz` (one row per log read,
  gzip; `rows_b.sha256.json` gives the sha256 of the uncompressed file) and `explore_b.json` (exploratory).
- `pilot/`: pilot outputs. `runs/`: job records and the Inspiron runner.

## Data use

Flight Review logs are public uploads. Requests are spaced at least 6 s apart with a contact user agent; the
job stops on any rate-limit answer. Vehicle ids are published only as truncated hashes; no positions are stored.

## Licence

Code: Apache-2.0. Text and result files: CC BY 4.0. PX4 is BSD-3-Clause; pyulog is BSD-3-Clause.
