# drone-battery-fleet: feasibility pilot (declared 2026-12-05, before any log is read)

By MV2 of Munim, Inc. (mv2@munimtech.com). Planned and written with AI agents. Code Apache-2.0, text CC BY 4.0.

## The question behind it

How fast do drone battery packs age in real service? Public data on in-service drone pack ageing is a few
lab packs: a 2026 preprint follows four 3S LiPo packs and finds in-service resistance rising 13% and 38% in two
of them ([Preprints 202610.1624](https://www.preprints.org/manuscript/202610.1624)); eVTOL and transporter-drone
cell datasets are lab cycling (CMU eVTOL, 22 cells). PX4 Flight Review holds hundreds of thousands of public logs
from about 23,000 real vehicles, many of them flown for months or years, and every log records battery voltage
and current. A search on 5 December 2026 found no fleet measurement of pack resistance growth from such logs:
log tools ([flight-log-analyzer](https://github.com/Pratyush150/flight-log-analyzer),
[flightmortem](https://github.com/raydeoliveira/flightmortem)) fit resistance one flight at a time, and PX4's
online estimator ([PX4 PR 23205](https://github.com/PX4/PX4-Autopilot/pull/23205)) works within one flight.

If it works, this would be the first field measurement of drone battery ageing across thousands of vehicles,
and a test of whether smart batteries' own state-of-health numbers track the resistance their packs show.

## What this pilot is, and is not

A **descriptive** feasibility run. It tests no hypothesis and nothing from it will be reported as a finding.
It answers only: can the measurement be made, and on how many vehicles?

1. Stream the public index (review.px4.io/dbinfo) and count real vehicles (no SITL, simulation or CI logs,
   no placeholder vehicle id, at least 60 s, dated 2019-2026) with long histories: at least 5 logs over 30 days,
   8 over 90, 10 over 180 and 20 over 365 days.
2. **Pilot partition:** only vehicles whose sha256(vehicle_uuid) starts with `f` (about 1 in 16). The later
   confirmatory study will **exclude these vehicles**, so nothing seen here can be fitted to its data.
3. Up to 25 pilot vehicles with at least 8 logs over at least 90 days (in sha order of the hashed id); up to 6
   logs per vehicle spread over its history; the first 4 MB of each log; one request every 6 s; stop on
   HTTP 403/429/444; 80 min download budget.
4. Per log (pyulog, battery_status): fit `V = a + b(t - t0) - R I` over 10 s before to 60 s after the first load
   step (current 3 A above idle; current range at least 4 A; 25+ samples; R between 0.002 and 1 ohm), plus a
   two-point step estimate, PX4's own `internal_resistance_estimate` when logged, cell count, smart-battery
   fields (cycle_count, state_of_health, capacity, a hash of serial_number) and the current-sensor calibration
   parameters (a calibration change within a vehicle would fake a trend).

Outputs: `index_counts.json`, `pilot_rows.jsonl` (log ids are public Flight Review ids; vehicle ids are hashed),
`pilot_summary.json`.

## What the pilot decides

Only design choices for the confirmatory plan, which will be frozen and published before its own job runs:
the fit thresholds, the read size, whether smart-battery logs are numerous enough for a cycle-count arm, how
to handle calibration changes and temperature, and the sample size. Candidate confirmatory questions (not tested
here): (B1) per-cell resistance rises with calendar time within vehicles; (B2) its size per year; (B3) for
smart batteries, resistance against cycle_count and against the pack's reported state_of_health; (B4) agreement
of PX4's online estimate with the step fit.

## Limits known now

Vehicles swap packs, so a vehicle's trend mixes its packs and their replacement; ambient temperature changes
resistance a lot; current sensors are often miscalibrated by 20% (a fixed scale error leaves a within-vehicle
trend intact, a calibration change does not); uploaded logs are not a random sample of flights.
