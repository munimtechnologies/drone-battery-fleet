# drone-battery-fleet: confirmatory study B (DRAFT, not frozen)

By MV2 of Munim, Inc. (mv2@munimtech.com). Planned and written with AI agents. Code Apache-2.0, text CC BY 4.0.

**Status, 2026-12-05:** this is a draft. It is published before any confirmatory log is read so that its
history is public. The items marked **[pilot]** will be fixed from the descriptive pilot
([PLAN-pilot.md](PLAN-pilot.md)), which reads only pilot-partition vehicles. The frozen plan will be committed as
`PLAN-B.md`, with the runner and its sha256, before the confirmatory job starts. After that nothing in it changes.
The statistics are already written and tested: [`ageing.py`](ageing.py), [`test_ageing.py`](test_ageing.py).

## The question

Do drone battery packs show rising internal resistance over months and years of real service, how fast, and do
smart batteries' own state-of-health numbers follow it? Public data on in-service drone pack ageing is a handful
of lab packs (four 3S LiPo packs in [Preprints 202610.1624](https://www.preprints.org/manuscript/202610.1624),
22 cells in the CMU eVTOL dataset). Searches on 5 December 2026 found no fleet field measurement, and no published
comparison of a drone BMS's reported state of health against resistance measured in flight. Vendor guidance
describes the DroneCAN/SMBus state-of-health field as capacity-based, so whether it tracks resistance at all is an
open, testable question.

## Sample

- Vehicles from PX4 Flight Review's public index with the pilot filters (no SITL, simulation or CI; real vehicle
  id; at least 60 s; dated 2019-2026), **excluding the pilot partition** (sha256 of vehicle id starting `f`).
- Vehicles with at least **[pilot] 8** logs over at least **[pilot] 180** days; up to **[pilot] 10** logs per
  vehicle spread over its history (`batterywatch.spread_pick`); the first **[pilot] 4 MB** of each log.
- Order: vehicles in sha order of their hashed id, until a download budget of **[pilot] N hours** is spent.
  One request every 6 s; stop on HTTP 403/429/444.

## Measurement

Per log, the load-step fit of `batterywatch.fit_resistance` (thresholds **[pilot]**), divided by cell count.
Units (`ageing.split_units`): a vehicle's logs are split by smart-battery serial when logged, else by cell count,
and cut wherever the current-sensor scale parameter (BAT1_A_PER_V / BAT_A_PER_V) changes.

## Predictions

- **B1 (primary).** Per unit with at least 5 valid logs over at least 120 days, the Theil-Sen slope of ln R
  against years. Prediction: more units rise than fall, exact one-sided sign test p < 0.05, with at least
  **[pilot] 30** untied units; otherwise "too few".
- **B1s (season control).** The same, using only pairs of logs at least 300 days apart and within 31 days of each
  other in the year (`ageing.season_matched`), so cold-season and warm-season flights are not compared. B1 counts
  as robust only if B1s has the same sign of median.
- **B2 (size, descriptive).** Median %/year over B1 units with a seeded bootstrap 95% interval, set beside the
  lab figures (+13% and +38% in two of four packs over their test period).
- **B3 (smart packs).** Per smart pack with at least 4 logs: Spearman of R against cycle_count (prediction:
  positive in more packs than negative, p < 0.05) and against reported state_of_health (prediction: negative in
  more packs than positive, p < 0.05). If R rises while reported state of health does not move, that is the
  headline: the pack's own health number would not see the ageing its voltage shows. Needs **[pilot] 10** packs.
- **B4 (descriptive).** Agreement of PX4's own `internal_resistance_estimate` with the step fit where both exist.

## Known threats, and what is done about them

- Pack swaps: units are split by serial or cell count; a vehicle flying a rotating set of same-size packs still
  mixes them, which biases B1 toward zero, not away from it.
- Temperature: B1s compares same-season flights; **[pilot]** whether a board or battery temperature at the step
  is logged often enough to add as a covariate.
- Current-sensor calibration: a fixed scale error leaves within-unit trends intact; changes cut the unit.
- Selection: uploaded logs are not a random sample of flights, and people may upload more when something is wrong.

Nothing in this draft has been run on confirmatory data.
