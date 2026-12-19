# Milestone 7, exploratory and in-sample: seeds 1-10

**Everything here is exploratory and in-sample.** The rules were tuned on seeds 1-10, the variants were chosen after the held-out result was known, and nothing carries a mark. It cannot change the result in [`M7_RESULTS.md`](M7_RESULTS.md). All data is synthetic. `rules_v2`, unchanged; 10 datasets per family; 95% bootstrap intervals over datasets. Numbers: [`m7/exploratory.json`](m7/exploratory.json).

## Each `v2` ingredient switched on alone

| Variant | Switched on | Healthy false episodes /100 cells/week | Low-density precision | Low-density false episodes |
|---|---|---|---|---|
| `v1` | first simulator (arm A) | 1.21 (1.00 to 1.45) | 0.514 (0.464 to 0.571) | 1.22 |
| `load_shape` | daily load shape and per-cell phase shift only | 1.18 (0.90 to 1.51) | 0.517 (0.457 to 0.582) | 1.18 |
| `t_noise` | Student-t hourly noise only | 1.48 (1.16 to 1.82) | 0.469 (0.421 to 0.524) | 1.45 |
| `ar1` | AR(1) load and UL noise floor only (Gaussian innovations) | 4.41 (3.95 to 4.90) | 0.229 (0.212 to 0.249) | 4.39 |
| `day_factor` | 6% shared day-to-day load factor only | 1.14 (0.93 to 1.37) | 0.526 (0.480 to 0.577) | 1.14 |
| `counted` | counted rates only | 21.08 (20.34 to 21.86) | 0.068 (0.061 to 0.075) | 20.69 |
| `wider_ranges` | wider event ranges only (healthy datasets have no events) | - | 0.494 (0.444 to 0.548) | 1.23 |
| `v2` | all of the above (arm B) | 38.47 (37.32 to 39.48) | 0.040 (0.037 to 0.044) | 38.39 |

A single ingredient is added to the first simulator. Effects need not add up: ingredients can matter only together. `ar1` alone uses Gaussian innovations; with `t_noise` also on they are Student-t, as in `v2`.

## Stress tests and ablations

| Variant | Change | Healthy false | Mixed false | Mixed precision | Precision@10 |
|---|---|---|---|---|---|
| `v1` | no stress (arm A) | 1.21 | 1.26 | 0.908 | 0.985 |
| `overlap` | events moved onto cells that already have one | - | 1.26 | 0.894 | 0.928 |
| `noise_2x` | hourly noise of load, RSRP, DL SINR and noise floor doubled | 1.01 | 1.08 | 0.917 | 0.988 |
| `missing_5pct` | 5% of hours missing instead of 0.5% | 1.37 | 1.23 | 0.910 | 0.977 |
| `warmup_14d` | first 7 days withheld: 14 days of history at the same window ends | 1.34 | 1.33 | 0.903 | 0.990 |
| `no_common_mode` | ablation: without common-mode removal | 1.26 | 1.14 | 0.916 | 0.990 |
| `no_part_of_day` | ablation: part-of-day features blank | 0.84 | 0.86 | 0.931 | 0.995 |

### Detected, per injected type (m4_mixed)

| Variant | step_change | coverage_hole | handover_cluster | congestion | interference_drift |
|---|---|---|---|---|---|
| `v1` | 1.000 | 1.000 | 1.000 | 1.000 | 0.825 |
| `overlap` | 0.988 | 1.000 | 1.000 | 1.000 | 1.000 |
| `noise_2x` | 0.688 | 0.900 | 1.000 | 1.000 | 0.725 |
| `missing_5pct` | 0.975 | 1.000 | 1.000 | 1.000 | 0.825 |
| `warmup_14d` | 0.988 | 0.988 | 1.000 | 1.000 | 0.812 |
| `no_common_mode` | 0.988 | 1.000 | 1.000 | 0.975 | 0.863 |
| `no_part_of_day` | 1.000 | 1.000 | 1.000 | 0.988 | 0.500 |

### Typed, per injected type (m4_mixed)

| Variant | step_change | coverage_hole | handover_cluster | congestion | interference_drift |
|---|---|---|---|---|---|
| `v1` | 0.800 | 0.850 | 0.963 | 0.912 | 0.537 |
| `overlap` | 0.787 | 0.863 | 0.175 | 0.613 | 0.300 |
| `noise_2x` | 0.275 | 0.475 | 0.963 | 0.925 | 0.362 |
| `missing_5pct` | 0.725 | 0.850 | 0.975 | 0.900 | 0.550 |
| `warmup_14d` | 0.713 | 0.800 | 0.963 | 0.887 | 0.525 |
| `no_common_mode` | 0.863 | 0.863 | 0.800 | 0.912 | 0.562 |
| `no_part_of_day` | 0.800 | 0.850 | 0.975 | 0.000 | 0.000 |

### Median delay, hours, per injected type (m4_mixed)

| Variant | step_change | coverage_hole | handover_cluster | congestion | interference_drift |
|---|---|---|---|---|---|
| `v1` | 22.0 | 13.0 | 9.0 | 72.5 | 81.5 |
| `overlap` | 22.0 | 13.5 | 9.0 | 52.0 | 61.0 |
| `noise_2x` | 68.0 | 41.0 | 9.0 | 75.0 | 127.0 |
| `missing_5pct` | 28.0 | 17.0 | 9.0 | 69.5 | 82.0 |
| `warmup_14d` | 21.0 | 13.0 | 9.0 | 75.0 | 83.0 |
| `no_common_mode` | 21.0 | 12.0 | 9.0 | 75.0 | 80.0 |
| `no_part_of_day` | 22.0 | 13.0 | 9.0 | 76.0 | 228.5 |

Drift columns cover every injected drift event. `no_part_of_day` blanks the features; the rule items that read them then take their value for a missing feature.

## Inland duct

Duct-shaped UL interference at full strength on eight inland TDD cells per dataset, on an otherwise healthy network: 80 events, **80 detected, 78 typed as interference drift**; 1.19 false episodes per 100 cells per week on the other cell-windows. The interference injected is a real uplink rise, and `rules_v2` has no static feature that tells an inland cell from a coastal one.
