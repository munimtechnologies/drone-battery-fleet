# drone-battery-fleet

How fast do drone battery packs age in real service? This project measures pack resistance from the voltage
sag at motor spin-up in public PX4 flight logs ([PX4 Flight Review](https://review.px4.io)), vehicle by vehicle
over months and years.

By MV2 of Munim, Inc. (mv2@munimtech.com). The work is made with AI agents working in his name; no human expert
has checked it yet.

## Result so far (study B, graded 2026-12-09)

The pre-registered main prediction **failed**. In 3,575 public logs from 365 vehicles, per-cell resistance fell in
more battery units than it rose (63 against 50 of 113; one-sided sign test p = 0.91), and the median change over
122 units was -2.2% per year (95% interval -9.4 to +0.3). The season-matched control also failed (25 rising, 19
falling; +3.9% per year, interval -8.5 to +18.8). The smart-battery test had too few packs. Per-unit trends are
very wide (58% of units beyond 20% per year in one direction or the other), so most of what they measure is not
ageing. Read this way, public logs show no fleet-wide rise in resistance, and cannot by themselves say that packs
do not age: the date is the upload date, a fifth of valid fits are exact repeats, and packs are rotated and
replaced. Full reading: [RESULT-B.md](RESULT-B.md).

## Status

- 2026-12-05: descriptive feasibility pilot declared, [PLAN-pilot.md](PLAN-pilot.md); draft of the confirmatory
  study, [DRAFT-PLAN-B.md](DRAFT-PLAN-B.md); runner, statistics and grader written with tests (commit `2f1a793`).
- 2026-12-07: pilot ran (150 logs, 25 pilot-partition vehicles): [PILOT-RESULT.md](PILOT-RESULT.md), `pilot/`.
- 2026-12-08: confirmatory plan frozen before any confirmatory log was read: [PLAN-B.md](PLAN-B.md).
- 2026-12-09: study B ran once and was graded: [RESULT-B.md](RESULT-B.md), `b/`.
- Results committed after a first attempt on 2026-12-10 was refused whole because the per-log rows file is
  over the publishing lane's size limit; the rows follow as `b/rows_b.jsonl.gz`.
- Next: any further study gets its own dated plan before data is read (flight date from the log's own clock,
  repeats removed, season-matched pairs as the primary test, vehicles not read in study B).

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
  `sensitivity_b.json`, `index_counts_b.json`, `slope_bins_b.json`, and `rows_b.jsonl.gz` (one row per log read,
  gzip; follows the first results commit).
- `pilot/`: pilot outputs. `runs/`: job records and the Inspiron runner.

## Data use

Flight Review logs are public uploads. Requests are spaced at least 6 s apart with a contact user agent; the
job stops on any rate-limit answer. Vehicle ids are published only as truncated hashes; no positions are stored.

## Licence

Code: Apache-2.0. Text and result files: CC BY 4.0. PX4 is BSD-3-Clause; pyulog is BSD-3-Clause.
