# drone-battery-fleet: study B grade

Graded by grade_b.py 0.1.0 with the plan's thresholds (alpha 0.05; B1 needs 30 untied units, B1s 10, each B3 arm 10 packs). Nothing here was chosen after seeing the data.

Vehicles: 365; units (vehicle x pack x calibration segment): 650.

| Prediction | Data | Result |
|---|---|---|
| B1: per-cell resistance rises in more units than it falls (Theil-Sen ln R, one-sided sign test) | 113 units: 50 rising, 63 falling; p = 0.906; median -2.17 %/yr, 95% CI [-9.4, 0.332] | failed |
| B1s: the same over season-matched pairs (>= 300 d apart, within 31 d of the year) | 44 units: 25 rising, 19 falling; p = 0.226; median 3.92 %/yr, 95% CI [-8.5, 18.8] | failed; B1 robust: n/a |
| B2 (descriptive): size of the yearly change | median -2.17 %/yr, 95% CI [-9.4, 0.332] over 113 units; lab reference: +13% and +38% over the test period in two of four lab packs (Preprints 202610.1624) | described |
| B3 cycles: R rises with cycle_count in more smart packs than it falls | 0 packs: 0 positive, 0 negative; p = 1 | too few |
| B3 health: R falls as reported state_of_health falls, in more packs than not | 0 packs: 0 negative, 0 positive; p = 1 | too few |
| B3 headline: resistance tracks cycles but reported health does not track resistance | B3 cycles too few, B3 health too few | too few |
| B4 (descriptive): PX4's own estimate against the step fit | n = 280, Spearman 0.59, median ratio PX4/fit 0.889 | described |

Reads: 3575 logs attempted, 3575 read, 1540 with a valid fit, 57 with smart-battery fields, over 365 vehicles. Fit failures: {"no load step": 1247, "no valid samples": 206, "current range too small": 303, "implausible resistance": 60, "no battery_status": 215, "too few samples": 4}.

By MV2 of Munim, Inc.; the work is made with AI agents, and no human expert has checked it yet. CC BY 4.0.
