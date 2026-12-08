# drone-battery-fleet: study B, frozen plan (PLAN-B.md)

**Frozen 2026-12-08, before any confirmatory log is read.** This file replaces `DRAFT-PLAN-B.md` as the plan of
record. It is never edited after its commit; any later change is a dated NOTE. Text CC BY 4.0; code Apache-2.0.
By MV2 of Munim, Inc. (mv2@munimtech.com); written with AI agents, not yet checked by a human expert.

## Question

Does the internal resistance of drone battery packs rise during real service, how fast, and does a smart battery's
own state-of-health number track that rise? Published evidence is laboratory work on a few packs (four 3S LiPo
packs in Preprints 202610.1624; 22 cells in the CMU eVTOL dataset) and vendor figures. No fleet-scale field
measurement from many independent vehicles has been published (prior-work searches 2026-12-05 to 12-08).

## Frozen code

The job runs these files of commit `2f1a793534384f77a722d6f1c751386020206b4b` of
github.com/munimtechnologies/drone-battery-fleet, fetched unchanged by `fetch_frozen.py`, which prints each file's
sha256 into the job log (git blob ids below identify the exact contents):

| File | Version | Git blob id at 2f1a793 |
|---|---|---|
| batterywatch.py | 0.1.0 | c3e07d057225bbb9f936f0131c00376f8e6f1b7a |
| run_pilot.py | 0.1.0 | 379afdef964cccebb54897ad859f2548b18267a0 |
| ageing.py | 0.1.0 | 3d752c81ab5ddc846779766cacf3cd215505970c |
| run_b.py | 0.1.0 | 59bb91b81e1720fc944e681d47902cee337d1c7c |
| grade_b.py | 0.1.0 | 2bf2a86a5269c5e370e1e0cc5bdf050a1201d6f8 |
| test_batterywatch.py, test_ageing.py, test_run_b.py, test_grade_b.py | | a4d50af8..., 034be579..., 41fb5469..., 51456aff... |

Added in the freezing commit (exploratory only, never part of a grade): `sensitivity_b.py` 0.1.0 and
`test_sensitivity_b.py`.

## Sample (values set by the pilot, `PILOT-RESULT.md`)

- PX4 Flight Review's public index (review.px4.io/dbinfo), eligibility as in the pilot (no SITL, simulation or
  CI; a real vehicle id; at least 60 s; dated 2019-2026).
- Vehicles **outside** the pilot partition (sha256 of the vehicle id not starting with `f`) with at least
  **8** logs over at least **180** days, in sha order of the hashed id; up to **10** logs each, spread over its
  history (`batterywatch.spread_pick`).
- The first **4,000,000** bytes of each log; one request every **6 s**; stop on HTTP 403, 429 or 444.
- Download budget **540 minutes** (`--budget-min 540`; the code's default of 600 is not used, so that the run
  and its grading fit the job's 660-minute limit). Rows are appended to `rows_b.jsonl` as they are read.

## Measurement and units

Per-cell resistance from the load-step fit (`batterywatch.fit_resistance` with its 0.1.0 thresholds) divided by
the cell count. Units: a vehicle's logs split by smart-battery serial if logged, else by cell count, and cut at
every change of the current-sensor scale (BAT1_A_PER_V / BAT_A_PER_V), as in `ageing.split_units`.

## Predictions (graded by grade_b.py 0.1.0)

- **B1 (primary).** Over units with at least 5 valid logs spanning at least 120 days, the Theil-Sen slope of
  ln R against years is positive in more units than negative: exact one-sided sign test, p < 0.05, with at
  least **30** untied units, else "too few".
- **B1s (season control).** The same over units' log pairs at least 300 days apart and within 31 days of each
  other in the year; graded once at least **10** units have such pairs. B1 counts as robust only if B1s has the
  same median sign. B1s is also the temperature control: the pilot found a temperature in only 7% of fits, too
  few for a temperature-adjusted test.
- **B2 (descriptive).** The median %/year over B1 units with a seeded bootstrap 95% interval, set beside the lab
  figures (+13% and +38% in two of four packs).
- **B3 (smart packs).** For packs with at least 4 logs: R rises with cycle_count in more packs than not
  (cycles arm), and R rises as reported state_of_health falls in more packs than not (health arm); each arm needs
  **10** packs. Headline case: cycles arm held and health arm failed.
- **B4 (descriptive).** PX4's own internal_resistance_estimate against the step fit (Spearman, median ratio).

## Declared exploratory check (not graded)

**B1d** (`sensitivity_b.py`): B1 recomputed with independent code three ways: all rows (must reproduce ageing's
B1 up to Theil-Sen tie handling), after collapsing exact repeats within a unit (same per-cell R to 6 significant
digits; earliest kept), and after also replacing same-date rows of a unit by their median. It is reported next
to B1 and never changes the grade. If B1 and B1d disagree in sign, the article must say so.

## Expectations written before the data

- B1 units: about 55 expected (roughly 20 to 130); our guess is a 1 in 4 chance of "too few".
- If enough units: we expect B1 to hold more often than not (guess 55%), with a small median rise. Rotating
  packs of the same size within a unit pulls trends toward zero.
- B1s: likely "too few" (pairs in the same season a year apart are rare among 10 spread logs).
- B3: expected "too few" (smart fields in 2 of 150 pilot logs).

## Execution

One sealed job on MV2's computers (`drone-battery-b-v1`, python:3.12, 1 CPU, 1 GB, network on, 660-minute limit):

    pip install --no-cache-dir "pyulog>=1.0,<2" "ijson>=3,<4" "numpy<3"
    python wait_url.py 150 <raw URL of PLAN-B.md on main> PLAN-B.md     # the plan must be public first
    python fetch_frozen.py munimtechnologies/drone-battery-fleet 2f1a793534384f77a722d6f1c751386020206b4b \
        batterywatch.py run_pilot.py ageing.py run_b.py grade_b.py \
        test_batterywatch.py test_ageing.py test_run_b.py test_grade_b.py
    python -m unittest -v test_batterywatch test_ageing test_run_b test_grade_b test_sensitivity_b
    python -u run_b.py --out-dir /out --budget-min 540
    python grade_b.py --summary /out/summary_b.json --out-dir /out
    python sensitivity_b.py --rows /out/rows_b.jsonl --out /out/sensitivity_b.json

One run only. If it is stopped by a server refusal, the sample is what was read before the stop. A re-run is
allowed only after a failure before any log is read, and is recorded in a dated NOTE.

## Limits

Uploaded logs are not a random sample of flights; the upload date stands in for the flight date; one fit per log
from the take-off load step; packs of the same size rotated within a vehicle are mixed; selection of long-lived
vehicles may favour well-kept fleets.
