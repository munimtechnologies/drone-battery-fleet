# drone-battery-fleet

How fast do drone battery packs age in real service? This project measures pack resistance from the voltage
sag at motor spin-up in public PX4 flight logs ([PX4 Flight Review](https://review.px4.io)), vehicle by vehicle
over months and years, to give the first fleet-scale field measurement of drone battery ageing.

By MV2 of Munim, Inc. (mv2@munimtech.com). The work is made with AI agents working in his name; no human expert
has checked it yet.

## Status

- 2026-12-05: descriptive feasibility pilot declared, [PLAN-pilot.md](PLAN-pilot.md). No hypothesis is tested
  in it, and its vehicles (sha256 of the vehicle id starting with `f`) are excluded from the later confirmatory
  study, whose plan will be published before it runs.
- 2026-12-05 (later): draft of the confirmatory study, [DRAFT-PLAN-B.md](DRAFT-PLAN-B.md), and its statistics
  module `ageing.py` with tests. Items marked [pilot] are fixed from the pilot; the frozen plan will be
  `PLAN-B.md`.

## Files

- `batterywatch.py`: pure functions (index filter, vehicle tables, the load-step resistance fit, statistics).
  Standard library only.
- `ageing.py`: the confirmatory statistics (units split by pack and calibration, Theil-Sen %/year,
  season-matched pairs, exact sign test, seeded bootstrap, smart-pack resistance against cycle count and state
  of health). Standard library only.
- `run_pilot.py`: the pilot job (needs `pyulog`, `ijson`, `numpy`).
- `test_batterywatch.py`, `test_ageing.py`: tests (`python -m unittest -v`).

## Data use

Flight Review logs are public uploads. Requests are spaced at least 6 s apart with a contact user agent; the
job stops on any rate-limit answer. Vehicle ids are published only as truncated hashes.

## Licence

Code: Apache-2.0. Text and result files: CC BY 4.0. PX4 is BSD-3-Clause; pyulog is BSD-3-Clause.
