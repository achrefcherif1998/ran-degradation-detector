# Milestone 4: how the pass marks are computed

Written and committed before any separation result was computed. The thresholds are the ones
approved with the plan. This file fixes the choices that the thresholds leave open.

## Data

`config/scenarios/m4_mixed.yaml`, development seeds 1 to 5. Features from
`ran_detect.features.build_feature_table`, one row per cell and window end.

## Unit of analysis

One value per event and feature: the median of the feature over the event's ground-truth
`cell_names` at the chosen window. Spill cells are not included. A public holiday is one event
per technology, so it contributes one value from all cells of that technology.

## Which window

- **Event age a** (6h, 24h, 72h): the first window end at or after `onset + a`. Window ends are
  6 hours apart, so the real age is between `a` and `a + 6h`.
- **Mature**: the last window end at or before the event's end.

## Pairs and pass marks

| # | Pair (positive class first) | Window for the pass mark | Feature, expected direction | Pass |
|---|---|---|---|---|
| 1 | congestion vs interference drift | mature | `dev_peak_hour` higher for congestion, **and** `corr_prb` higher for congestion | AUC >= 0.90 on both |
| 2 | step-shaped (step change, coverage hole, handover cluster) vs gradual (drift, congestion) | age 72h | `step_sharpness` higher for step-shaped | AUC >= 0.85 |
| 3 | degradation (the five fault types) vs benign (stadium, holiday) | age 72h | `duration_h` higher for degradation, **or** `recovered` higher for benign | AUC >= 0.85 on either |
| 4 | placebo labels on healthy cells | each of the above | all numeric non-static features | see below |

AUCs for the pass marks use the direction in the table: a feature that separates the wrong way
round scores below 0.5 and fails. All four windows (6h, 24h, 72h, mature) are reported for every
pair, whatever the pass-mark window.

## Tables

- AUC per feature for every pair and window, with the direction shown.
- Static features (`static__*`) are reported separately and are not eligible for any headline,
  because scenario targeting is tied to them (drift is only injected on coastal TDD cells).
- A missing value is replaced by the median of that feature over both classes of the comparison.
- 95% intervals: 1000 bootstrap resamples of events within class. Events do not share cells
  within a seed, so this is a resample by cell group.
- Handover clusters against the other step-shaped faults, with and without `pci_confusion_ho`.

## Criterion 4

For each of pairs 1 to 3: every event is replaced by a cell that no event of its seed touches
(neither `cell_names` nor spill), read at the same window end, keeping the event's class label.
If the features only respond to faults, these labels carry no information.

For each feature the 95% band is taken from 1000 permutations of the labels. The number of
features outside their band is compared with the distribution of that same count under
permutation, which accounts for features being correlated. The criterion passes for a pair if
the observed count is at or below the 95th percentile of that distribution.

Public holidays affect every cell, so they are left out of the placebo for pair 3.
