# Milestone 4 follow-up: confirmation on seeds 6 to 10

Written and committed before any feature or separation value was computed on seeds 6 to 10. The
results come from `notebooks/05_feature_confirmation.ipynb`, committed unexecuted together with
this file.

## Why

Milestone 4 missed two of its pass marks (`docs/M4_PROTOCOL.md`). Looking at seeds 1 to 5 after
that suggested `dev_evening` for drift vs congestion, and suggested how the two misses might be
fixed. Anything chosen that way has to be tested on seeds that played no part in choosing it.

## Features under test, frozen

As implemented in `src/ran_detect/features.py` at commit `c015f00`. They will not be changed in
response to the results on seeds 6 to 10.

- `dev_evening`: unchanged from Milestone 4.
- `corr_load_within_hour`: rank correlation of the deviation with DL PRB load across the days of
  the span, after subtracting from each series its own median for that hour of day.
- `step_sharpness_hourly`: the largest median change between each hour and the same hour 24 hours
  earlier, over a full day after a candidate change point, divided by the large shift in
  same-hour levels between up to 3 days before and up to 3 days after; capped at 1.

## Pass marks

Same thresholds, unit of analysis, window definitions, missing-value rule and bootstrap as
`docs/M4_PROTOCOL.md`. Data: `config/scenarios/m4_mixed.yaml`, seeds 6, 7, 8, 9 and 10, pooled.

| Mark | Pair (positive class first) | Window | Feature, higher for the positive class | Pass |
|---|---|---|---|---|
| a1 | congestion vs interference drift | mature | `dev_evening` | AUC >= 0.90 |
| a2 | congestion vs interference drift | mature | `corr_load_within_hour` | AUC >= 0.90 |
| b | step-shaped (step change, coverage hole, handover cluster) vs gradual (drift, congestion) | age 72h | `step_sharpness_hourly` | AUC >= 0.85 |

Criterion **a** passes only if a1 and a2 both pass, as criterion 1 required both of its features.
The point estimate decides. The 95% interval is reported next to it and does not change the
verdict. A feature that separates the wrong way round scores below 0.5 and fails.

All three features are reported with intervals at 6h, 24h, 72h and mature, on the pair they are
for. Only the window in the table decides.

The placebo criterion is repeated unchanged: all non-static features including the two new ones,
pairs 1 to 3, all four windows, healthy cells, same permutation limit.

## Values on seeds 1 to 5, where the features were developed

Computed before this file was written. They are in-sample and are not evidence.

| Feature | 6h | 24h | 72h | mature |
|---|---|---|---|---|
| `dev_evening` (congestion vs drift) | 0.501 | 0.805 | **0.993** | **0.993** |
| `corr_load_within_hour` (congestion vs drift) | 0.561 | 0.838 | 0.943 | **0.971** |
| `step_sharpness_hourly` (step vs gradual) | 0.124 | 0.810 | **0.891** | 0.911 |

The two new features were each run once on seeds 1 to 5, as first written, and not adjusted
afterwards. `step_sharpness_hourly` needs a full day of data after the change point, so at 6h it
cannot see the event it is meant to score; a poor or reversed 6h value is expected.

## What seeds 6 to 10 had been used for before this

No KPI features, deviations or separation statistics. They were not untouched in every sense:
existing unit tests generate change logs for them (`test_change_log.py`) and topologies for them
(`test_geography.py`), and a few tests use 7 as an arbitrary noise or day seed. None of those
tests reads anything that informed the features above.

## After the run

Misses are reported as misses. No feature, window, threshold or direction is changed and rerun on
seeds 6 to 10. Anything new suggested by the results needs seeds that are neither 1 to 10 nor held
out.
