# Milestone 8 results: validation on seeds 2001-2030

**arm A: `rules_v3` 39 of 41, `rules_v2` 39 of 41; arm A-counted: `rules_v3` 37 of 41, `rules_v2` 13 of 41; arm B: `rules_v3` 25 of 41, `rules_v2` 13 of 41.** The arms are never pooled. All data is synthetic.

- `rules_v3` is `rules_v2` plus a guard for low-volume rate KPIs. It was designed after `rules_v2` failed on arm B, so arm B's failure is not an unseen test of it.
- Marks and predictions were [committed before the run](M8_PROTOCOL.md). Output: [`m8/validate.json`](m8/validate.json), commit `4f43542`, 6 workers.
- **Seeds 2001-2030 are now spent.**
- A miss stays a miss: no retuning, rerun, changed definition or subset replaces a marked quantity.

## A1 and A2

**A1 passes**: the two rule sets give equal scored tables on all 120 arm A datasets.

A2 (not blocking) fails.

| Mark | Value | Committed interval | Why |
|---|---|---|---|
| `mixed/detected__step_change` | 0.979 | 0.988 to 1.000 | worse than the committed interval |
| `mixed/time_to_worklist__coverage_hole` | 29 | 28 to 28 | worse than the committed interval |

Every one of these marks still passes its threshold: `mixed/detected__step_change` 0.9792 (required >= 0.9), `mixed/time_to_worklist__coverage_hole` 29 (required <= 36). Read after the run as seed-to-seed variation: A1 shows that `rules_v3` detects exactly what `rules_v2` does on arm A, so the difference from Milestone 7 does not come from the guard.

## Predictions

Each is judged as written: every part must hold to be right.

| # | Predicted | Got | Judged |
|---|---|---|---|
| P-A1 | arm A passes 38 to 40 of 41 | 39 of 41 | **right** |
| P-AC1 | arm A-counted passes 35 to 39 of 41 | 37 of 41 | **right** |
| P-B1 | arm B passes 19 to 26 of 41 | 25 of 41 | **right** |
| P-AC2 | A-counted healthy false episodes 1.1 to 1.7, miss | 1.374 | **right** |
| P-AC3 | A-counted 5G coverage hole typed 0.45 to 0.70, miss, below arm A | 0.522 (arm A 0.939) | **right** |
| P-AC4 | events detected, A-counted within 3% of arm A (mixed and NR) | mixed 1127 of 1128, NR 358 of 358 | **right** |
| P-B2 | B healthy false episodes 4 to 6, miss | 4.498 | **right** |
| P-B3 | B low-density precision 0.15 to 0.27, miss | 0.214 | **right** |
| P-B4 | B mixed precision 0.63 to 0.77, miss | 0.744 | **right** |
| P-B5 | B step typed above 0.3 and coverage hole typed above 0.4, both miss | 0.517, 0.479 | **right** |
| P-B6 | B handover detected and typed pass; typed the closer of the two | 0.975, 0.933 | **right** |
| B1 | healthy false episodes at most half of rules_v2 | 4.498 against 36.35 | **right** |
| B2 | low-density precision at least double rules_v2 | 0.214 against 0.040 | **right** |
| B3 | every arm B mark rules_v2 passes, rules_v3 passes | holds | **right** |

The plan's earlier predictions, for comparison only: A-counted healthy false episodes 1 to 2.5 and at least 33 marks; B 17 to 24 marks, healthy false 4 to 8, low-density precision 0.15 to 0.35, mixed precision 0.5 to 0.75.

## What rules_v3 costs

Against `rules_v2` on the same data. `rules_v2` also lists far more cells with no fault there, so its shorter delays are partly chance.

- **Handover clusters reach the worklist later** (median): A-counted 28 h against 9 h, B 29 h against 8 h. First alert, 90th percentile: A-counted 33 h against 11 h, with 2 of 239 never alerted; B 41 h against 13 h, with 6 of 239 never alerted.
- **Less drift of at least 2 dB effective is detected:** A-counted 0.9422 against 0.9942, B 0.9497 against 0.9748. Time to worklist: A-counted 100 h against 86 h, B 104.5 h against 82 h.
- **Coverage holes are typed weakly on counted rates** (A-counted against exact rates in arm A): 4G 0.7333 against 0.8292 (required >= 0.8), 5G 0.5222 against 0.9389 (required >= 0.7). Both miss.

## What rules_v3 does not fix

- **Noise that is autocorrelated or heavy-tailed.** The guard allows for the counting noise of a rate with few attempts. It does nothing about noise that lasts from hour to hour or has heavy tails, both part of arm B.
- **Arm B still misses 16 of 41 marks:**

| Mark | Required | `rules_v3` |
|---|---|---|
| `healthy/false_per_100_cells_week` | <= 1.3 | 4.498 |
| `healthy/false_per_100_cells_week_nr` | <= 2 | 5.002 |
| `low/false_per_100_cells_week` | <= 1.3 | 4.480 |
| `low/precision` | >= 0.45 | 0.214 |
| `mixed/false_per_100_cells_week` | <= 1.5 | 3.838 |
| `mixed/precision` | >= 0.85 | 0.744 |
| `mixed/detected__step_change` | >= 0.9 | 0.758 |
| `mixed/typed__step_change` | >= 0.75 | 0.517 |
| `mixed/delay__step_change` | <= 24 | 34 |
| `mixed/time_to_worklist__step_change` | <= 42 | 50 |
| `mixed/detected__coverage_hole` | >= 0.95 | 0.942 |
| `mixed/typed__coverage_hole` | >= 0.8 | 0.479 |
| `mixed/typed__congestion` | >= 0.8 | 0.696 |
| `nr/detected__coverage_hole` | >= 0.9 | 0.889 |
| `nr/typed__coverage_hole` | >= 0.7 | 0.333 |
| `nr/fdd_listed` | <= 0.05 | 0.077 |

- **False episodes stay just above the 1.3 mark** on the first simulator: A 1.379 (healthy), 1.337 (low density); A-counted 1.374 (healthy), 1.332 (low density).

## Limits

- **Very high traffic volume is not tested.** The handover traffic thirds span 14.5 to 24.1 median users.
- **All data is synthetic**, from this repository's simulator, with faults and ground truth written by the author of the rules.
- **The guard was designed after arm B failed**, so arm B is not an unseen test of it.
- **COOPER (arm C) has not been run.** It has no fault labels, so it can only be described.

## Every mark

Pooled over the 30 datasets of a family, with 95% bootstrap intervals. *Narrow*: the interval contains the threshold. *Never*: at least half the events never reached that stage. The in-sample column is `rules_v3` on seeds 1-10.

### Arm A

| Mark | Required | In-sample | v2 | v2 interval | v2 result | v3 | v3 interval | v3 result |
|---|---|---|---|---|---|---|---|---|
| `healthy/false_per_100_cells_week` | <= 1.3 | 1.206 | 1.379 | 1.174 to 1.594 | miss, narrow | 1.379 | 1.174 to 1.594 | miss, narrow |
| `healthy/false_per_100_cells_week_nr` | <= 2 | 1.822 | 1.039 | 0.751 to 1.358 | pass | 1.039 | 0.751 to 1.358 | pass |
| `low/false_per_100_cells_week` | <= 1.3 | 1.221 | 1.337 | 1.150 to 1.524 | miss, narrow | 1.337 | 1.150 to 1.524 | miss, narrow |
| `low/precision` | >= 0.45 | 0.514 | 0.485 | 0.454 to 0.523 | pass | 0.485 | 0.454 to 0.523 | pass |
| `mixed/false_per_100_cells_week` | <= 1.5 | 1.262 | 1.279 | 1.093 to 1.473 | pass | 1.279 | 1.093 to 1.473 | pass |
| `mixed/precision` | >= 0.85 | 0.908 | 0.906 | 0.893 to 0.918 | pass | 0.906 | 0.893 to 0.918 | pass |
| `mixed/detected__step_change` | >= 0.9 | 1.000 | 0.979 | 0.963 to 0.996 | pass | 0.979 | 0.963 to 0.996 | pass |
| `mixed/typed__step_change` | >= 0.75 | 0.800 | 0.804 | 0.754 to 0.858 | pass | 0.804 | 0.754 to 0.858 | pass |
| `mixed/delay__step_change` | <= 24 | 22 | 23 | 21 to 27 | pass, narrow | 23 | 21 to 27 | pass, narrow |
| `mixed/time_to_worklist__step_change` | <= 42 | 39 | 38 | 33.5 to 40 | pass | 38 | 33.5 to 40 | pass |
| `mixed/detected__coverage_hole` | >= 0.95 | 1.000 | 0.996 | 0.988 to 1.000 | pass | 0.996 | 0.988 to 1.000 | pass |
| `mixed/typed__coverage_hole` | >= 0.8 | 0.850 | 0.829 | 0.779 to 0.879 | pass, narrow | 0.829 | 0.779 to 0.879 | pass, narrow |
| `mixed/delay__coverage_hole` | <= 24 | 13 | 14 | 11 to 17 | pass | 14 | 11 to 17 | pass |
| `mixed/time_to_worklist__coverage_hole` | <= 36 | 28 | 29 | 28 to 29 | pass | 29 | 28 to 29 | pass |
| `mixed/detected__handover_cluster` | >= 0.85 | 1.000 | 1.000 | 1.000 to 1.000 | pass | 1.000 | 1.000 to 1.000 | pass |
| `mixed/typed__handover_cluster` | >= 0.9 | 0.963 | 0.979 | 0.958 to 0.996 | pass | 0.979 | 0.958 to 0.996 | pass |
| `mixed/delay__handover_cluster` | <= 24 | 9.000 | 9.000 | 9.000 to 10 | pass | 9.000 | 9.000 to 10 | pass |
| `mixed/time_to_worklist__handover_cluster` | <= 36 | 27 | 27 | 26 to 27 | pass | 27 | 26 to 27 | pass |
| `mixed/detected__congestion` | >= 0.9 | 1.000 | 0.996 | 0.988 to 1.000 | pass | 0.996 | 0.988 to 1.000 | pass |
| `mixed/typed__congestion` | >= 0.8 | 0.912 | 0.896 | 0.858 to 0.933 | pass | 0.896 | 0.858 to 0.933 | pass |
| `mixed/delay__congestion` | <= 96 | 72.5 | 53 | 53 to 70 | pass | 53 | 53 to 70 | pass |
| `mixed/time_to_worklist__congestion` | <= 96 | 75 | 70 | 63 to 75 | pass | 70 | 63 to 75 | pass |
| `mixed/delay__interference_drift` | <= 96 | 81.5 | 81 | 80 to 85 | pass | 81 | 80 to 85 | pass |
| `mixed/time_to_worklist__interference_drift` | <= 132 | 102 | 100 | 98 to 117.5 | pass | 100 | 98 to 117.5 | pass |
| `mixed/detected__drift_2db` | >= 0.9 | 0.954 | 0.942 | 0.910 to 0.972 | pass | 0.942 | 0.910 to 0.972 | pass |
| `mixed/typed__drift_4db` | >= 0.75 | 0.837 | 0.890 | 0.830 to 0.942 | pass | 0.890 | 0.830 to 0.942 | pass |
| `mixed/precision_at_10` | >= 0.8 | 0.985 | 0.991 | 0.979 to 0.998 | pass | 0.991 | 0.979 to 0.998 | pass |
| `mixed/stadium_kept_off` | >= 0.9 | 0.988 | 0.988 | 0.971 to 1.000 | pass | 0.988 | 0.971 to 1.000 | pass |
| `mixed/holiday_share` | <= 0.01 | 0.003 | 0.002 | 0.001 to 0.003 | pass | 0.002 | 0.001 to 0.003 | pass |
| `mixed/placebo_over_limit` | <= 0 | 0.000 | -1.000 | none | pass | -1.000 | none | pass |
| `nr/detected__duct` | >= 0.85 | 1.000 | 0.994 | 0.983 to 1.000 | pass | 0.994 | 0.983 to 1.000 | pass |
| `nr/typed__duct` | >= 0.6 | 0.932 | 0.872 | 0.811 to 0.922 | pass | 0.872 | 0.811 to 0.922 | pass |
| `nr/delay__duct` | <= 120 | 53 | 55 | 53 to 56 | pass | 55 | 53 to 56 | pass |
| `nr/detected__coverage_hole` | >= 0.9 | 1.000 | 0.994 | 0.983 to 1.000 | pass | 0.994 | 0.983 to 1.000 | pass |
| `nr/typed__coverage_hole` | >= 0.7 | 0.967 | 0.939 | 0.906 to 0.967 | pass | 0.939 | 0.906 to 0.967 | pass |
| `nr/delay__coverage_hole` | <= 36 | 12 | 15 | 13 to 17 | pass | 15 | 13 to 17 | pass |
| `nr/cosited_linked` | >= 0.7 | 0.967 | 0.922 | 0.844 to 0.978 | pass | 0.922 | 0.844 to 0.978 | pass |
| `nr/anchor_listed` | <= 0.1 | 0.000 | 0.012 | 0.000 to 0.030 | pass | 0.012 | 0.000 to 0.030 | pass |
| `nr/fdd_listed` | <= 0.05 | 0.007 | 0.016 | 0.005 to 0.029 | pass | 0.016 | 0.005 to 0.029 | pass |
| `nr/decoys_typed` | <= 0.15 | 0.051 | 0.113 | 0.073 to 0.155 | pass, narrow | 0.113 | 0.073 to 0.155 | pass, narrow |
| `healthy/routine_pci_changes` | <= 0 | 0.000 | 0.000 | none | pass | 0.000 | none | pass |

### Arm A-counted

| Mark | Required | In-sample | v2 | v2 interval | v2 result | v3 | v3 interval | v3 result |
|---|---|---|---|---|---|---|---|---|
| `healthy/false_per_100_cells_week` | <= 1.3 | 1.219 | 20.74 | 20 to 21.53 | miss | 1.374 | 1.174 to 1.584 | miss, narrow |
| `healthy/false_per_100_cells_week_nr` | <= 2 | 1.822 | 18.41 | 17.32 to 19.51 | miss | 1.039 | 0.751 to 1.358 | pass |
| `low/false_per_100_cells_week` | <= 1.3 | 1.235 | 20.78 | 20.08 to 21.56 | miss | 1.332 | 1.151 to 1.520 | miss, narrow |
| `low/precision` | >= 0.45 | 0.514 | 0.064 | 0.060 to 0.068 | miss | 0.480 | 0.449 to 0.515 | pass, narrow |
| `mixed/false_per_100_cells_week` | <= 1.5 | 1.195 | 18.86 | 18.13 to 19.68 | miss | 1.239 | 1.082 to 1.415 | pass |
| `mixed/precision` | >= 0.85 | 0.912 | 0.419 | 0.407 to 0.431 | miss | 0.906 | 0.895 to 0.917 | pass |
| `mixed/detected__step_change` | >= 0.9 | 1.000 | 0.429 | 0.371 to 0.487 | miss | 0.979 | 0.963 to 0.996 | pass |
| `mixed/typed__step_change` | >= 0.75 | 0.812 | 0.008 | 0.000 to 0.021 | miss | 0.796 | 0.742 to 0.850 | pass, narrow |
| `mixed/delay__step_change` | <= 24 | 21 | never | 152 to never | miss | 23 | 21 to 27 | pass, narrow |
| `mixed/time_to_worklist__step_change` | <= 42 | 39 | never | never to never | miss | 38 | 34 to 41 | pass |
| `mixed/detected__coverage_hole` | >= 0.95 | 1.000 | 0.400 | 0.342 to 0.458 | miss | 0.996 | 0.988 to 1.000 | pass |
| `mixed/typed__coverage_hole` | >= 0.8 | 0.800 | 0.008 | 0.000 to 0.021 | miss | 0.733 | 0.675 to 0.783 | miss |
| `mixed/delay__coverage_hole` | <= 24 | 13 | never | never to never | miss | 14 | 11 to 17 | pass |
| `mixed/time_to_worklist__coverage_hole` | <= 36 | 28 | never | never to never | miss | 29 | 28 to 29 | pass |
| `mixed/detected__handover_cluster` | >= 0.85 | 1.000 | 1.000 | 1.000 to 1.000 | pass | 0.992 | 0.979 to 1.000 | pass |
| `mixed/typed__handover_cluster` | >= 0.9 | 0.975 | 0.975 | 0.950 to 0.996 | pass | 0.987 | 0.967 to 1.000 | pass |
| `mixed/delay__handover_cluster` | <= 24 | 11 | 8.000 | 8.000 to 8.000 | pass | 11 | 10 to 13 | pass |
| `mixed/time_to_worklist__handover_cluster` | <= 36 | 28 | 9.000 | 8.000 to 9.000 | pass | 28 | 28 to 29 | pass |
| `mixed/detected__congestion` | >= 0.9 | 1.000 | 0.675 | 0.613 to 0.738 | miss | 0.996 | 0.988 to 1.000 | pass |
| `mixed/typed__congestion` | >= 0.8 | 0.912 | 0.062 | 0.033 to 0.100 | miss | 0.896 | 0.858 to 0.933 | pass |
| `mixed/delay__congestion` | <= 96 | 72.5 | 148 | 118 to 173 | miss | 53 | 53 to 70 | pass |
| `mixed/time_to_worklist__congestion` | <= 96 | 75 | 155 | 124 to 195 | miss | 70 | 61 to 75 | pass |
| `mixed/delay__interference_drift` | <= 96 | 81.5 | 79 | 68 to 82 | pass | 81 | 80 to 85 | pass |
| `mixed/time_to_worklist__interference_drift` | <= 132 | 102 | 86 | 80 to 100 | pass | 100 | 98 to 117.5 | pass |
| `mixed/detected__drift_2db` | >= 0.9 | 0.954 | 0.994 | 0.982 to 1.000 | pass | 0.942 | 0.910 to 0.972 | pass |
| `mixed/typed__drift_4db` | >= 0.75 | 0.837 | 0.324 | 0.258 to 0.390 | miss | 0.897 | 0.836 to 0.948 | pass |
| `mixed/precision_at_10` | >= 0.8 | 0.985 | 0.926 | 0.883 to 0.962 | pass | 0.991 | 0.979 to 0.998 | pass |
| `mixed/stadium_kept_off` | >= 0.9 | 0.988 | 0.887 | 0.854 to 0.925 | miss, narrow | 0.988 | 0.971 to 1.000 | pass |
| `mixed/holiday_share` | <= 0.01 | 0.003 | 0.020 | 0.016 to 0.026 | miss | 0.002 | 0.001 to 0.003 | pass |
| `mixed/placebo_over_limit` | <= 0 | -1.000 | -1.000 | none | pass | -1.000 | none | pass |
| `nr/detected__duct` | >= 0.85 | 1.000 | 0.961 | 0.933 to 0.983 | pass | 0.994 | 0.983 to 1.000 | pass |
| `nr/typed__duct` | >= 0.6 | 0.932 | 0.294 | 0.222 to 0.367 | miss | 0.872 | 0.811 to 0.922 | pass |
| `nr/delay__duct` | <= 120 | 53 | 57 | 55 to 58 | pass | 55 | 53 to 56 | pass |
| `nr/detected__coverage_hole` | >= 0.9 | 1.000 | 0.517 | 0.456 to 0.578 | miss | 0.994 | 0.983 to 1.000 | pass |
| `nr/typed__coverage_hole` | >= 0.7 | 0.567 | 0.039 | 0.017 to 0.067 | miss | 0.522 | 0.444 to 0.600 | miss |
| `nr/delay__coverage_hole` | <= 36 | 12 | 157.5 | 125 to never | miss | 15 | 13 to 17 | pass |
| `nr/cosited_linked` | >= 0.7 | 0.967 | 0.844 | 0.778 to 0.900 | pass | 0.922 | 0.844 to 0.978 | pass |
| `nr/anchor_listed` | <= 0.1 | 0.000 | 0.296 | 0.246 to 0.352 | miss | 0.018 | 0.000 to 0.050 | pass |
| `nr/fdd_listed` | <= 0.05 | 0.007 | 0.330 | 0.283 to 0.373 | miss | 0.018 | 0.006 to 0.033 | pass |
| `nr/decoys_typed` | <= 0.15 | 0.051 | 0.173 | 0.112 to 0.228 | miss, narrow | 0.083 | 0.041 to 0.129 | pass |
| `healthy/routine_pci_changes` | <= 0 | 0.000 | 0.000 | none | pass | 0.000 | none | pass |

### Arm B

| Mark | Required | In-sample | v2 | v2 interval | v2 result | v3 | v3 interval | v3 result |
|---|---|---|---|---|---|---|---|---|
| `healthy/false_per_100_cells_week` | <= 1.3 | 4.671 | 36.35 | 35.48 to 37.08 | miss | 4.498 | 4.187 to 4.826 | miss |
| `healthy/false_per_100_cells_week_nr` | <= 2 | 4.795 | 32.3 | 30.51 to 33.96 | miss | 5.002 | 4.443 to 5.626 | miss |
| `low/false_per_100_cells_week` | <= 1.3 | 4.694 | 35.97 | 35.06 to 36.73 | miss | 4.480 | 4.134 to 4.842 | miss |
| `low/precision` | >= 0.45 | 0.204 | 0.040 | 0.037 to 0.044 | miss | 0.214 | 0.196 to 0.232 | miss |
| `mixed/false_per_100_cells_week` | <= 1.5 | 4.053 | 34.85 | 33.79 to 35.82 | miss | 3.838 | 3.595 to 4.084 | miss |
| `mixed/precision` | >= 0.85 | 0.738 | 0.283 | 0.276 to 0.290 | miss | 0.744 | 0.733 to 0.755 | miss |
| `mixed/detected__step_change` | >= 0.9 | 0.713 | 0.525 | 0.463 to 0.592 | miss | 0.758 | 0.700 to 0.808 | miss |
| `mixed/typed__step_change` | >= 0.75 | 0.475 | 0.058 | 0.037 to 0.087 | miss | 0.517 | 0.450 to 0.575 | miss |
| `mixed/delay__step_change` | <= 24 | 37.5 | 127 | 67.5 to never | miss | 34 | 28.5 to 40 | miss |
| `mixed/time_to_worklist__step_change` | <= 42 | 51 | 158 | 92 to never | miss | 50 | 45 to 56 | miss |
| `mixed/detected__coverage_hole` | >= 0.95 | 0.887 | 0.383 | 0.338 to 0.433 | miss | 0.942 | 0.908 to 0.971 | miss, narrow |
| `mixed/typed__coverage_hole` | >= 0.8 | 0.600 | 0.037 | 0.021 to 0.058 | miss | 0.479 | 0.421 to 0.542 | miss |
| `mixed/delay__coverage_hole` | <= 24 | 21 | never | never to never | miss | 22 | 17 to 25 | pass, narrow |
| `mixed/time_to_worklist__coverage_hole` | <= 36 | 34 | never | never to never | miss | 33.5 | 31 to 39 | pass, narrow |
| `mixed/detected__handover_cluster` | >= 0.85 | 0.988 | 1.000 | 1.000 to 1.000 | pass | 0.975 | 0.954 to 0.992 | pass |
| `mixed/typed__handover_cluster` | >= 0.9 | 0.938 | 0.958 | 0.933 to 0.979 | pass | 0.933 | 0.904 to 0.958 | pass |
| `mixed/delay__handover_cluster` | <= 24 | 14 | 8.000 | 7.000 to 8.000 | pass | 14 | 13 to 15 | pass |
| `mixed/time_to_worklist__handover_cluster` | <= 36 | 29 | 8.000 | 8.000 to 9.000 | pass | 29 | 28 to 31 | pass |
| `mixed/detected__congestion` | >= 0.9 | 0.950 | 0.662 | 0.608 to 0.717 | miss | 0.938 | 0.908 to 0.971 | pass |
| `mixed/typed__congestion` | >= 0.8 | 0.775 | 0.071 | 0.042 to 0.100 | miss | 0.696 | 0.625 to 0.767 | miss |
| `mixed/delay__congestion` | <= 96 | 76 | 125 | 105 to 148 | miss | 75 | 61 to 76 | pass |
| `mixed/time_to_worklist__congestion` | <= 96 | 76.5 | 130 | 111 to 151 | miss | 76 | 75 to 77 | pass |
| `mixed/delay__interference_drift` | <= 96 | 78.5 | 77 | 68 to 80 | pass | 80 | 76 to 99 | pass, narrow |
| `mixed/time_to_worklist__interference_drift` | <= 132 | 103 | 82 | 77 to 94 | pass | 104.5 | 98 to 123 | pass |
| `mixed/detected__drift_2db` | >= 0.9 | 0.948 | 0.975 | 0.948 to 0.994 | pass | 0.950 | 0.912 to 0.981 | pass |
| `mixed/typed__drift_4db` | >= 0.75 | 0.881 | 0.460 | 0.364 to 0.545 | miss | 0.887 | 0.837 to 0.940 | pass |
| `mixed/precision_at_10` | >= 0.8 | 0.917 | 0.841 | 0.803 to 0.878 | pass | 0.961 | 0.942 to 0.980 | pass |
| `mixed/stadium_kept_off` | >= 0.9 | 0.988 | 0.688 | 0.625 to 0.746 | miss | 0.975 | 0.958 to 0.992 | pass |
| `mixed/holiday_share` | <= 0.01 | 0.010 | 0.049 | 0.042 to 0.056 | miss | 0.008 | 0.005 to 0.011 | pass, narrow |
| `mixed/placebo_over_limit` | <= 0 | -1.000 | -1.000 | none | pass | -1.000 | none | pass |
| `nr/detected__duct` | >= 0.85 | 0.983 | 0.967 | 0.933 to 0.989 | pass | 0.994 | 0.983 to 1.000 | pass |
| `nr/typed__duct` | >= 0.6 | 0.864 | 0.328 | 0.272 to 0.383 | miss | 0.850 | 0.800 to 0.900 | pass |
| `nr/delay__duct` | <= 120 | 53 | 52 | 51 to 57 | pass | 54 | 52 to 56.5 | pass |
| `nr/detected__coverage_hole` | >= 0.9 | 0.967 | 0.511 | 0.439 to 0.589 | miss | 0.889 | 0.833 to 0.933 | miss, narrow |
| `nr/typed__coverage_hole` | >= 0.7 | 0.417 | 0.094 | 0.056 to 0.139 | miss | 0.333 | 0.261 to 0.411 | miss |
| `nr/delay__coverage_hole` | <= 36 | 15 | 137 | 95 to never | miss | 22.5 | 20 to 28.5 | pass |
| `nr/cosited_linked` | >= 0.7 | 0.800 | 0.878 | 0.789 to 0.944 | pass | 0.911 | 0.856 to 0.967 | pass |
| `nr/anchor_listed` | <= 0.1 | 0.019 | 0.311 | 0.258 to 0.364 | miss | 0.030 | 0.006 to 0.064 | pass |
| `nr/fdd_listed` | <= 0.05 | 0.079 | 0.519 | 0.461 to 0.577 | miss | 0.077 | 0.056 to 0.099 | miss |
| `nr/decoys_typed` | <= 0.15 | 0.068 | 0.165 | 0.114 to 0.214 | miss, narrow | 0.059 | 0.029 to 0.090 | pass |
| `healthy/routine_pci_changes` | <= 0 | 0.000 | 0.000 | none | pass | 0.000 | none | pass |

## The delay tail of handover clusters

Delay to first alert in hours, median / 90th percentile (nearest rank; never alerted counts as infinite), and the share never alerted. Traffic thirds are of the target cells' mean users. **The thirds span a narrow range of users, so very high volume is not tested.**

| Traffic | A rules_v2 | A rules_v3 | A-counted rules_v2 | A-counted rules_v3 | B rules_v2 | B rules_v3 |
|---|---|---|---|---|---|---|
| low | 9.000 / 15, 0.0% never (14.7 users) | 9.000 / 15, 0.0% never (14.7 users) | 8.000 / 11, 0.0% never (14.7 users) | 13 / 33, 1.2% never (14.7 users) | 7.000 / 11, 0.0% never (14.5 users) | 16 / 37, 1.2% never (14.5 users) |
| middle | 9.000 / 14, 0.0% never (19.7 users) | 9.000 / 14, 0.0% never (19.7 users) | 8.000 / 13, 0.0% never (19.7 users) | 11 / 40, 1.3% never (19.7 users) | 7.000 / 13, 0.0% never (19.5 users) | 14 / 47, 5.1% never (19.5 users) |
| high | 10 / 14, 0.0% never (24.1 users) | 10 / 14, 0.0% never (24.1 users) | 8.000 / 11, 0.0% never (24.1 users) | 10 / 25, 0.0% never (24.1 users) | 8.000 / 14, 0.0% never (24 users) | 10 / 28, 1.2% never (24 users) |
| all | 9.000 / 15, 0.0% never | 9.000 / 15, 0.0% never | 8.000 / 11, 0.0% never | 11 / 33, 0.8% never | 8.000 / 13, 0.0% never | 14 / 41, 2.5% never |

## Events the guard changes

Events one rule set lists and the other does not, per arm and type. `listed` is the share of the event's windows on the worklist; `healthy twin` the same cells and hours with no event.

### Arm A

mixed lost 0, mixed gained 0, nr lost 0, nr gained 0

### Arm A-counted

mixed lost 35, mixed gained 361, nr lost 2, nr gained 94

| Family | Change | Type | Seed | Event | listed | healthy twin |
|---|---|---|---|---|---|---|
| mixed | lost | interference_drift | 2001 | interference_drift_01 | 0.111 | 0.000 |
| mixed | lost | interference_drift | 2001 | interference_drift_04 | 0.139 | 0.111 |
| mixed | lost | interference_drift | 2002 | interference_drift_06 | 0.100 | 0.000 |
| mixed | lost | step_change | 2004 | step_change_08 | 0.188 | 0.062 |
| mixed | lost | interference_drift | 2005 | interference_drift_01 | 0.341 | 0.091 |
| mixed | lost | handover_cluster | 2005 | handover_cluster_07 | 0.500 | 0.000 |
| mixed | lost | interference_drift | 2006 | interference_drift_06 | 0.045 | 0.000 |
| mixed | lost | interference_drift | 2007 | interference_drift_01 | 0.306 | 0.361 |
| mixed | lost | interference_drift | 2007 | interference_drift_06 | 0.521 | 0.000 |
| mixed | lost | interference_drift | 2009 | interference_drift_04 | 0.021 | 0.083 |
| mixed | lost | interference_drift | 2009 | interference_drift_05 | 0.062 | 0.000 |
| mixed | lost | interference_drift | 2009 | interference_drift_08 | 0.208 | 0.000 |
| mixed | lost | interference_drift | 2010 | interference_drift_01 | 0.325 | 0.000 |
| mixed | lost | interference_drift | 2010 | interference_drift_05 | 0.056 | 0.000 |
| mixed | lost | interference_drift | 2011 | interference_drift_01 | 0.114 | 0.136 |
| mixed | lost | interference_drift | 2013 | interference_drift_07 | 0.100 | 0.000 |
| mixed | lost | interference_drift | 2015 | interference_drift_01 | 0.050 | 0.000 |
| mixed | lost | interference_drift | 2015 | interference_drift_08 | 0.111 | 0.111 |
| mixed | lost | handover_cluster | 2015 | handover_cluster_01 | 0.407 | 0.000 |
| mixed | lost | interference_drift | 2016 | interference_drift_08 | 0.188 | 0.000 |
| mixed | lost | interference_drift | 2017 | interference_drift_06 | 0.056 | 0.000 |
| mixed | lost | interference_drift | 2020 | interference_drift_01 | 0.292 | 0.000 |
| mixed | lost | interference_drift | 2021 | interference_drift_03 | 0.222 | 0.222 |
| mixed | lost | interference_drift | 2022 | interference_drift_03 | 0.500 | 0.000 |
| mixed | lost | interference_drift | 2022 | interference_drift_07 | 0.188 | 0.167 |
| mixed | lost | interference_drift | 2022 | interference_drift_08 | 0.295 | 0.000 |
| mixed | lost | interference_drift | 2023 | interference_drift_02 | 0.100 | 0.000 |
| mixed | lost | interference_drift | 2024 | interference_drift_01 | 0.389 | 0.000 |
| mixed | lost | interference_drift | 2024 | interference_drift_04 | 0.306 | 0.000 |
| mixed | lost | interference_drift | 2024 | interference_drift_05 | 0.021 | 0.000 |
| mixed | lost | interference_drift | 2025 | interference_drift_05 | 0.556 | 0.000 |
| mixed | lost | interference_drift | 2026 | interference_drift_07 | 0.042 | 0.000 |
| mixed | lost | interference_drift | 2027 | interference_drift_03 | 0.042 | 0.083 |
| mixed | lost | interference_drift | 2027 | interference_drift_07 | 0.050 | 0.000 |
| mixed | lost | step_change | 2027 | step_change_01 | 0.200 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_02 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_03 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_05 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_07 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2001 | congestion_07 | 0.667 | 0.000 |
| mixed | gained | step_change | 2001 | step_change_02 | 0.500 | 0.000 |
| mixed | gained | step_change | 2001 | step_change_03 | 0.300 | 0.000 |
| mixed | gained | step_change | 2001 | step_change_04 | 0.875 | 0.000 |
| mixed | gained | step_change | 2001 | step_change_06 | 0.833 | 0.000 |
| mixed | gained | step_change | 2001 | step_change_08 | 0.714 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_01 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_02 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_04 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_06 | 0.900 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_07 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2002 | congestion_02 | 0.818 | 0.000 |
| mixed | gained | congestion | 2002 | congestion_04 | 0.750 | 0.000 |
| mixed | gained | congestion | 2002 | congestion_05 | 0.750 | 0.000 |
| mixed | gained | congestion | 2002 | congestion_06 | 0.400 | 0.000 |
| mixed | gained | step_change | 2002 | step_change_03 | 0.406 | 0.000 |
| mixed | gained | step_change | 2002 | step_change_05 | 0.786 | 0.000 |
| mixed | gained | step_change | 2002 | step_change_08 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_01 | 0.600 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_02 | 0.812 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_03 | 0.708 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_06 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_08 | 0.667 | 0.000 |
| mixed | gained | congestion | 2003 | congestion_03 | 0.625 | 0.000 |
| mixed | gained | congestion | 2003 | congestion_05 | 0.818 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_01 | 0.875 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_03 | 0.750 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_04 | 0.857 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_05 | 0.679 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_07 | 0.700 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_08 | 0.208 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_01 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_05 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_06 | 0.812 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_01 | 0.583 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_02 | 0.775 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_03 | 0.556 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_04 | 0.833 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_06 | 0.175 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_08 | 0.778 | 0.000 |
| mixed | gained | step_change | 2004 | step_change_01 | 0.781 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_02 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_03 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_04 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_06 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_07 | 0.833 | 0.000 |
| mixed | gained | congestion | 2005 | congestion_01 | 0.833 | 0.000 |
| mixed | gained | congestion | 2005 | congestion_02 | 0.778 | 0.000 |
| mixed | gained | congestion | 2005 | congestion_07 | 0.700 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_01 | 0.857 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_02 | 0.857 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_06 | 0.833 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_08 | 0.643 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_01 | 0.719 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_02 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_03 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_04 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_05 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_07 | 0.875 | 0.000 |
| mixed | gained | congestion | 2006 | congestion_03 | 0.800 | 0.000 |
| mixed | gained | congestion | 2006 | congestion_05 | 0.625 | 0.000 |
| mixed | gained | congestion | 2006 | congestion_07 | 0.525 | 0.000 |
| mixed | gained | congestion | 2006 | congestion_08 | 0.800 | 0.000 |
| mixed | gained | step_change | 2006 | step_change_04 | 0.750 | 0.000 |
| mixed | gained | step_change | 2006 | step_change_05 | 0.179 | 0.000 |
| mixed | gained | step_change | 2006 | step_change_06 | 0.667 | 0.000 |
| mixed | gained | step_change | 2006 | step_change_08 | 0.750 | 0.000 |
| mixed | gained | interference_drift | 2007 | interference_drift_02 | 0.250 | 0.250 |
| mixed | gained | interference_drift | 2007 | interference_drift_04 | 0.204 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_02 | 0.714 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_03 | 0.850 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_04 | 0.143 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_05 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_06 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_07 | 0.800 | 0.000 |
| mixed | gained | congestion | 2007 | congestion_02 | 0.667 | 0.000 |
| mixed | gained | congestion | 2007 | congestion_05 | 0.417 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_03 | 0.800 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_04 | 0.800 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_05 | 0.875 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_06 | 0.550 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_07 | 0.844 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_08 | 0.400 | 0.000 |
| mixed | gained | coverage_hole | 2008 | coverage_hole_06 | 0.950 | 0.000 |
| mixed | gained | coverage_hole | 2008 | coverage_hole_08 | 0.812 | 0.000 |
| mixed | gained | congestion | 2008 | congestion_01 | 0.750 | 0.000 |
| mixed | gained | congestion | 2008 | congestion_04 | 0.778 | 0.000 |
| mixed | gained | congestion | 2008 | congestion_08 | 0.800 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_02 | 0.600 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_03 | 0.857 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_04 | 0.844 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_07 | 0.800 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_08 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_03 | 0.938 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_05 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_01 | 0.800 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_03 | 0.611 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_05 | 0.583 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_06 | 0.444 | 0.000 |
| mixed | gained | step_change | 2009 | step_change_02 | 0.429 | 0.000 |
| mixed | gained | step_change | 2009 | step_change_03 | 0.417 | 0.000 |
| mixed | gained | step_change | 2009 | step_change_06 | 0.667 | 0.000 |
| mixed | gained | step_change | 2009 | step_change_08 | 0.062 | 0.000 |
| mixed | gained | interference_drift | 2010 | interference_drift_08 | 0.025 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_05 | 0.714 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_06 | 0.844 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_07 | 0.800 | 0.000 |
| mixed | gained | congestion | 2010 | congestion_02 | 0.700 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_01 | 0.625 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_02 | 0.250 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_03 | 0.875 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_04 | 0.833 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_06 | 0.333 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_08 | 0.700 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_01 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_02 | 0.812 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_04 | 0.714 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_05 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_06 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2011 | congestion_05 | 0.667 | 0.000 |
| mixed | gained | step_change | 2011 | step_change_01 | 0.833 | 0.000 |
| mixed | gained | step_change | 2011 | step_change_02 | 0.833 | 0.000 |
| mixed | gained | step_change | 2011 | step_change_04 | 0.821 | 0.000 |
| mixed | gained | step_change | 2011 | step_change_06 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_03 | 0.656 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_04 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_05 | 0.786 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_06 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_07 | 0.833 | 0.000 |
| mixed | gained | congestion | 2012 | congestion_03 | 0.833 | 0.000 |
| mixed | gained | congestion | 2012 | congestion_04 | 0.800 | 0.000 |
| mixed | gained | congestion | 2012 | congestion_05 | 0.725 | 0.000 |
| mixed | gained | congestion | 2012 | congestion_07 | 0.818 | 0.000 |
| mixed | gained | step_change | 2012 | step_change_01 | 0.643 | 0.000 |
| mixed | gained | step_change | 2012 | step_change_03 | 0.969 | 0.000 |
| mixed | gained | step_change | 2012 | step_change_04 | 0.464 | 0.000 |
| mixed | gained | step_change | 2012 | step_change_07 | 0.583 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_01 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_02 | 0.600 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_03 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_04 | 0.700 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_06 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_07 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_08 | 0.857 | 0.000 |
| mixed | gained | congestion | 2013 | congestion_01 | 0.700 | 0.000 |
| mixed | gained | congestion | 2013 | congestion_02 | 0.500 | 0.000 |
| mixed | gained | congestion | 2013 | congestion_04 | 0.833 | 0.000 |
| mixed | gained | congestion | 2013 | congestion_05 | 0.556 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_01 | 0.688 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_03 | 0.800 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_04 | 0.833 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_06 | 0.594 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_07 | 0.600 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_08 | 0.833 | 0.000 |
| mixed | gained | interference_drift | 2014 | interference_drift_02 | 0.028 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_03 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_05 | 0.812 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_06 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_07 | 0.786 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_01 | 0.786 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_05 | 0.800 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_06 | 0.500 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_07 | 0.800 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_08 | 0.708 | 0.000 |
| mixed | gained | interference_drift | 2015 | interference_drift_03 | 0.725 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_01 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_02 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_03 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_04 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_06 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_07 | 0.600 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_08 | 0.875 | 0.000 |
| mixed | gained | congestion | 2015 | congestion_05 | 0.750 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_01 | 0.857 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_02 | 0.679 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_03 | 0.833 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_07 | 0.708 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_08 | 0.583 | 0.000 |
| mixed | gained | coverage_hole | 2016 | coverage_hole_03 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2016 | coverage_hole_06 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2016 | coverage_hole_07 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2016 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2016 | congestion_01 | 0.833 | 0.000 |
| mixed | gained | congestion | 2016 | congestion_08 | 0.800 | 0.000 |
| mixed | gained | step_change | 2016 | step_change_01 | 0.650 | 0.000 |
| mixed | gained | step_change | 2016 | step_change_03 | 0.750 | 0.000 |
| mixed | gained | step_change | 2016 | step_change_06 | 0.750 | 0.000 |
| mixed | gained | step_change | 2016 | step_change_07 | 0.844 | 0.000 |
| mixed | gained | coverage_hole | 2017 | coverage_hole_02 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2017 | coverage_hole_05 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2017 | coverage_hole_07 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2017 | coverage_hole_08 | 0.875 | 0.000 |
| mixed | gained | congestion | 2017 | congestion_06 | 0.818 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_03 | 0.607 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_04 | 0.875 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_05 | 0.583 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_06 | 0.714 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_07 | 0.600 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_08 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2018 | coverage_hole_04 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2018 | coverage_hole_07 | 0.700 | 0.000 |
| mixed | gained | coverage_hole | 2018 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2018 | congestion_03 | 0.778 | 0.000 |
| mixed | gained | congestion | 2018 | congestion_04 | 0.500 | 0.000 |
| mixed | gained | congestion | 2018 | congestion_06 | 0.667 | 0.000 |
| mixed | gained | step_change | 2018 | step_change_01 | 0.875 | 0.000 |
| mixed | gained | step_change | 2018 | step_change_02 | 0.875 | 0.000 |
| mixed | gained | step_change | 2018 | step_change_03 | 0.679 | 0.000 |
| mixed | gained | step_change | 2018 | step_change_07 | 0.281 | 0.000 |
| mixed | gained | step_change | 2018 | step_change_08 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_03 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_05 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_07 | 0.750 | 0.000 |
| mixed | gained | congestion | 2019 | congestion_06 | 0.667 | 0.000 |
| mixed | gained | step_change | 2019 | step_change_04 | 0.833 | 0.000 |
| mixed | gained | step_change | 2019 | step_change_05 | 0.812 | 0.000 |
| mixed | gained | step_change | 2019 | step_change_07 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_01 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_02 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_03 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_06 | 0.469 | 0.000 |
| mixed | gained | congestion | 2020 | congestion_04 | 0.778 | 0.000 |
| mixed | gained | congestion | 2020 | congestion_05 | 0.477 | 0.000 |
| mixed | gained | congestion | 2020 | congestion_07 | 0.771 | 0.000 |
| mixed | gained | step_change | 2020 | step_change_02 | 0.714 | 0.000 |
| mixed | gained | step_change | 2020 | step_change_04 | 0.875 | 0.031 |
| mixed | gained | step_change | 2020 | step_change_05 | 0.667 | 0.000 |
| mixed | gained | step_change | 2020 | step_change_07 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_01 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_03 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_05 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_06 | 0.875 | 0.000 |
| mixed | gained | congestion | 2021 | congestion_02 | 0.600 | 0.000 |
| mixed | gained | congestion | 2021 | congestion_05 | 0.778 | 0.000 |
| mixed | gained | congestion | 2021 | congestion_06 | 0.400 | 0.000 |
| mixed | gained | congestion | 2021 | congestion_08 | 0.667 | 0.000 |
| mixed | gained | step_change | 2021 | step_change_01 | 0.800 | 0.000 |
| mixed | gained | step_change | 2021 | step_change_06 | 0.094 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_01 | 0.844 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_02 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_03 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_04 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_07 | 0.812 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_08 | 0.875 | 0.000 |
| mixed | gained | congestion | 2022 | congestion_01 | 0.659 | 0.000 |
| mixed | gained | congestion | 2022 | congestion_06 | 0.659 | 0.000 |
| mixed | gained | step_change | 2022 | step_change_03 | 0.750 | 0.000 |
| mixed | gained | step_change | 2022 | step_change_05 | 0.750 | 0.000 |
| mixed | gained | step_change | 2022 | step_change_06 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_01 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_02 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_04 | 0.600 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_05 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_06 | 0.786 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_07 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_08 | 0.857 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_01 | 0.409 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_04 | 0.583 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_05 | 0.667 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_06 | 0.725 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_08 | 0.800 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_01 | 0.821 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_02 | 0.833 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_05 | 0.667 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_07 | 0.125 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_08 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_01 | 0.500 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_02 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_03 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_05 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_08 | 0.857 | 0.000 |
| mixed | gained | congestion | 2024 | congestion_02 | 0.818 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_01 | 0.857 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_02 | 0.786 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_03 | 0.656 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_04 | 0.650 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_05 | 0.821 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_06 | 0.714 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_07 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_01 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_02 | 0.583 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_03 | 0.650 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_08 | 0.625 | 0.000 |
| mixed | gained | congestion | 2025 | congestion_02 | 0.778 | 0.000 |
| mixed | gained | congestion | 2025 | congestion_03 | 0.727 | 0.000 |
| mixed | gained | congestion | 2025 | congestion_07 | 0.556 | 0.000 |
| mixed | gained | step_change | 2025 | step_change_02 | 0.625 | 0.000 |
| mixed | gained | step_change | 2025 | step_change_03 | 0.643 | 0.000 |
| mixed | gained | step_change | 2025 | step_change_05 | 0.550 | 0.000 |
| mixed | gained | step_change | 2025 | step_change_06 | 0.688 | 0.000 |
| mixed | gained | step_change | 2025 | step_change_08 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_01 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_04 | 0.708 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_06 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_07 | 0.781 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_08 | 0.857 | 0.000 |
| mixed | gained | congestion | 2026 | congestion_02 | 0.800 | 0.000 |
| mixed | gained | congestion | 2026 | congestion_06 | 0.725 | 0.000 |
| mixed | gained | congestion | 2026 | congestion_08 | 0.667 | 0.000 |
| mixed | gained | step_change | 2026 | step_change_02 | 0.875 | 0.000 |
| mixed | gained | step_change | 2026 | step_change_05 | 0.375 | 0.000 |
| mixed | gained | step_change | 2026 | step_change_08 | 0.357 | 0.000 |
| mixed | gained | interference_drift | 2027 | interference_drift_04 | 0.333 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_01 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_04 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_05 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_07 | 0.812 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_08 | 0.650 | 0.000 |
| mixed | gained | congestion | 2027 | congestion_04 | 0.700 | 0.000 |
| mixed | gained | step_change | 2027 | step_change_02 | 0.875 | 0.000 |
| mixed | gained | step_change | 2027 | step_change_03 | 0.750 | 0.000 |
| mixed | gained | step_change | 2027 | step_change_04 | 0.312 | 0.000 |
| mixed | gained | step_change | 2027 | step_change_06 | 0.531 | 0.000 |
| mixed | gained | step_change | 2027 | step_change_07 | 0.833 | 0.000 |
| mixed | gained | step_change | 2027 | step_change_08 | 0.429 | 0.000 |
| mixed | gained | interference_drift | 2028 | interference_drift_07 | 0.188 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_01 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_03 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_05 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_06 | 0.708 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2028 | congestion_01 | 0.818 | 0.000 |
| mixed | gained | congestion | 2028 | congestion_06 | 0.125 | 0.200 |
| mixed | gained | step_change | 2028 | step_change_03 | 0.833 | 0.000 |
| mixed | gained | step_change | 2028 | step_change_04 | 0.800 | 0.000 |
| mixed | gained | step_change | 2028 | step_change_05 | 0.650 | 0.000 |
| mixed | gained | step_change | 2028 | step_change_08 | 0.531 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_01 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_03 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_04 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_05 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_06 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_07 | 0.812 | 0.000 |
| mixed | gained | congestion | 2029 | congestion_04 | 0.800 | 0.000 |
| mixed | gained | congestion | 2029 | congestion_05 | 0.750 | 0.000 |
| mixed | gained | congestion | 2029 | congestion_06 | 0.575 | 0.000 |
| mixed | gained | congestion | 2029 | congestion_08 | 0.778 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_04 | 0.781 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_05 | 0.875 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_07 | 0.667 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_08 | 0.571 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_02 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_05 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_06 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2030 | congestion_02 | 0.614 | 0.000 |
| mixed | gained | congestion | 2030 | congestion_08 | 0.583 | 0.000 |
| mixed | gained | step_change | 2030 | step_change_01 | 0.667 | 0.000 |
| mixed | gained | step_change | 2030 | step_change_02 | 0.350 | 0.000 |
| mixed | gained | step_change | 2030 | step_change_04 | 0.719 | 0.000 |
| mixed | gained | step_change | 2030 | step_change_06 | 0.429 | 0.000 |
| mixed | gained | step_change | 2030 | step_change_07 | 0.679 | 0.000 |
| nr | lost | coverage_hole | 2013 | coverage_hole_04 | 0.100 | 0.200 |
| nr | lost | interference_drift | 2030 | interference_drift_03 | 0.591 | 0.000 |
| nr | gained | coverage_hole | 2001 | coverage_hole_01 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2001 | coverage_hole_03 | 0.821 | 0.000 |
| nr | gained | coverage_hole | 2001 | coverage_hole_04 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2001 | coverage_hole_05 | 0.857 | 0.000 |
| nr | gained | interference_drift | 2002 | interference_drift_04 | 0.361 | 0.000 |
| nr | gained | coverage_hole | 2002 | coverage_hole_01 | 0.571 | 0.000 |
| nr | gained | coverage_hole | 2003 | coverage_hole_06 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2004 | coverage_hole_03 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2004 | coverage_hole_06 | 0.844 | 0.000 |
| nr | gained | interference_drift | 2005 | interference_drift_04 | 0.725 | 0.000 |
| nr | gained | coverage_hole | 2005 | coverage_hole_01 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2005 | coverage_hole_02 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2005 | coverage_hole_03 | 0.792 | 0.000 |
| nr | gained | coverage_hole | 2005 | coverage_hole_06 | 0.607 | 0.000 |
| nr | gained | interference_drift | 2006 | interference_drift_03 | 0.725 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_01 | 0.531 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_02 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_03 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_05 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_06 | 0.650 | 0.000 |
| nr | gained | coverage_hole | 2007 | coverage_hole_01 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2007 | coverage_hole_04 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2008 | coverage_hole_05 | 0.708 | 0.000 |
| nr | gained | coverage_hole | 2009 | coverage_hole_04 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2009 | coverage_hole_05 | 0.542 | 0.000 |
| nr | gained | coverage_hole | 2009 | coverage_hole_06 | 0.625 | 0.000 |
| nr | gained | coverage_hole | 2010 | coverage_hole_01 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2010 | coverage_hole_03 | 0.812 | 0.000 |
| nr | gained | coverage_hole | 2010 | coverage_hole_06 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2011 | coverage_hole_01 | 0.708 | 0.000 |
| nr | gained | coverage_hole | 2011 | coverage_hole_02 | 0.844 | 0.000 |
| nr | gained | coverage_hole | 2012 | coverage_hole_01 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2012 | coverage_hole_02 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2012 | coverage_hole_04 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2012 | coverage_hole_06 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2013 | coverage_hole_01 | 0.781 | 0.000 |
| nr | gained | coverage_hole | 2013 | coverage_hole_02 | 0.550 | 0.000 |
| nr | gained | coverage_hole | 2013 | coverage_hole_03 | 0.550 | 0.000 |
| nr | gained | coverage_hole | 2014 | coverage_hole_01 | 0.821 | 0.000 |
| nr | gained | coverage_hole | 2014 | coverage_hole_03 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2014 | coverage_hole_04 | 0.781 | 0.000 |
| nr | gained | coverage_hole | 2015 | coverage_hole_01 | 0.812 | 0.000 |
| nr | gained | coverage_hole | 2015 | coverage_hole_02 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2015 | coverage_hole_04 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2015 | coverage_hole_06 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2016 | coverage_hole_01 | 0.781 | 0.000 |
| nr | gained | coverage_hole | 2016 | coverage_hole_06 | 0.542 | 0.000 |
| nr | gained | coverage_hole | 2017 | coverage_hole_02 | 0.821 | 0.000 |
| nr | gained | coverage_hole | 2018 | coverage_hole_03 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2018 | coverage_hole_04 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2018 | coverage_hole_05 | 0.800 | 0.000 |
| nr | gained | interference_drift | 2019 | interference_drift_05 | 0.675 | 0.000 |
| nr | gained | coverage_hole | 2019 | coverage_hole_02 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2019 | coverage_hole_03 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2019 | coverage_hole_04 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2019 | coverage_hole_06 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2020 | coverage_hole_01 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2020 | coverage_hole_02 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2020 | coverage_hole_04 | 0.857 | 0.036 |
| nr | gained | coverage_hole | 2021 | coverage_hole_02 | 0.786 | 0.000 |
| nr | gained | coverage_hole | 2021 | coverage_hole_05 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2021 | coverage_hole_06 | 0.969 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_01 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_02 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_04 | 0.821 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_06 | 0.667 | 0.000 |
| nr | gained | interference_drift | 2023 | interference_drift_06 | 0.700 | 0.000 |
| nr | gained | coverage_hole | 2023 | coverage_hole_02 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2023 | coverage_hole_03 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2023 | coverage_hole_04 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2023 | coverage_hole_06 | 0.714 | 0.000 |
| nr | gained | coverage_hole | 2024 | coverage_hole_04 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2024 | coverage_hole_05 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2024 | coverage_hole_06 | 0.450 | 0.000 |
| nr | gained | interference_drift | 2025 | interference_drift_01 | 0.375 | 0.000 |
| nr | gained | coverage_hole | 2025 | coverage_hole_01 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2025 | coverage_hole_02 | 0.792 | 0.000 |
| nr | gained | coverage_hole | 2025 | coverage_hole_03 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2025 | coverage_hole_05 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2026 | coverage_hole_03 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2026 | coverage_hole_04 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2026 | coverage_hole_05 | 0.821 | 0.000 |
| nr | gained | coverage_hole | 2027 | coverage_hole_03 | 0.594 | 0.000 |
| nr | gained | coverage_hole | 2027 | coverage_hole_05 | 0.792 | 0.000 |
| nr | gained | coverage_hole | 2028 | coverage_hole_01 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2028 | coverage_hole_02 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2028 | coverage_hole_03 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2028 | coverage_hole_06 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2029 | coverage_hole_02 | 0.650 | 0.000 |
| nr | gained | coverage_hole | 2029 | coverage_hole_04 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2029 | coverage_hole_05 | 0.857 | 0.000 |
| nr | gained | interference_drift | 2030 | interference_drift_04 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2030 | coverage_hole_05 | 0.708 | 0.000 |
| nr | gained | coverage_hole | 2030 | coverage_hole_06 | 0.875 | 0.000 |

### Arm B

mixed lost 69, mixed gained 288, nr lost 4, nr gained 77

| Family | Change | Type | Seed | Event | listed | healthy twin |
|---|---|---|---|---|---|---|
| mixed | lost | interference_drift | 2001 | interference_drift_01 | 0.036 | 0.357 |
| mixed | lost | interference_drift | 2001 | interference_drift_04 | 0.679 | 0.071 |
| mixed | lost | interference_drift | 2001 | interference_drift_07 | 0.025 | 0.000 |
| mixed | lost | step_change | 2001 | step_change_01 | 0.094 | 0.000 |
| mixed | lost | interference_drift | 2002 | interference_drift_03 | 0.464 | 0.000 |
| mixed | lost | interference_drift | 2002 | interference_drift_06 | 0.111 | 0.000 |
| mixed | lost | interference_drift | 2003 | interference_drift_01 | 0.107 | 0.000 |
| mixed | lost | interference_drift | 2003 | interference_drift_06 | 0.125 | 0.125 |
| mixed | lost | interference_drift | 2004 | interference_drift_07 | 0.062 | 0.156 |
| mixed | lost | step_change | 2004 | step_change_08 | 0.375 | 0.438 |
| mixed | lost | handover_cluster | 2005 | handover_cluster_07 | 0.233 | 0.000 |
| mixed | lost | interference_drift | 2006 | interference_drift_06 | 0.250 | 0.000 |
| mixed | lost | step_change | 2006 | step_change_01 | 0.650 | 0.650 |
| mixed | lost | interference_drift | 2007 | interference_drift_01 | 0.375 | 0.000 |
| mixed | lost | interference_drift | 2007 | interference_drift_08 | 0.100 | 0.000 |
| mixed | lost | interference_drift | 2008 | interference_drift_08 | 0.250 | 0.000 |
| mixed | lost | congestion | 2008 | congestion_06 | 0.196 | 0.089 |
| mixed | lost | interference_drift | 2009 | interference_drift_01 | 0.150 | 0.000 |
| mixed | lost | interference_drift | 2009 | interference_drift_04 | 0.196 | 0.000 |
| mixed | lost | step_change | 2009 | step_change_03 | 0.400 | 0.600 |
| mixed | lost | step_change | 2009 | step_change_08 | 0.094 | 0.250 |
| mixed | lost | interference_drift | 2010 | interference_drift_01 | 0.375 | 0.000 |
| mixed | lost | interference_drift | 2010 | interference_drift_02 | 0.432 | 0.091 |
| mixed | lost | interference_drift | 2011 | interference_drift_01 | 0.227 | 0.182 |
| mixed | lost | congestion | 2011 | congestion_04 | 0.071 | 0.000 |
| mixed | lost | congestion | 2011 | congestion_05 | 0.143 | 0.036 |
| mixed | lost | step_change | 2011 | step_change_07 | 0.107 | 0.000 |
| mixed | lost | interference_drift | 2012 | interference_drift_01 | 0.556 | 0.111 |
| mixed | lost | interference_drift | 2012 | interference_drift_02 | 0.231 | 0.000 |
| mixed | lost | coverage_hole | 2012 | coverage_hole_04 | 0.125 | 0.312 |
| mixed | lost | step_change | 2013 | step_change_05 | 0.250 | 0.312 |
| mixed | lost | interference_drift | 2015 | interference_drift_01 | 0.167 | 0.111 |
| mixed | lost | handover_cluster | 2015 | handover_cluster_01 | 0.121 | 0.000 |
| mixed | lost | congestion | 2015 | congestion_03 | 0.375 | 0.000 |
| mixed | lost | interference_drift | 2017 | interference_drift_03 | 0.444 | 0.000 |
| mixed | lost | step_change | 2017 | step_change_08 | 0.350 | 0.100 |
| mixed | lost | handover_cluster | 2018 | handover_cluster_01 | 0.342 | 0.067 |
| mixed | lost | step_change | 2018 | step_change_03 | 0.458 | 0.417 |
| mixed | lost | step_change | 2018 | step_change_04 | 0.450 | 0.200 |
| mixed | lost | step_change | 2018 | step_change_07 | 0.219 | 0.156 |
| mixed | lost | interference_drift | 2019 | interference_drift_03 | 0.339 | 0.196 |
| mixed | lost | interference_drift | 2019 | interference_drift_05 | 0.075 | 0.000 |
| mixed | lost | handover_cluster | 2019 | handover_cluster_02 | 0.456 | 0.094 |
| mixed | lost | interference_drift | 2020 | interference_drift_03 | 0.344 | 0.000 |
| mixed | lost | interference_drift | 2020 | interference_drift_04 | 0.375 | 0.036 |
| mixed | lost | congestion | 2021 | congestion_08 | 0.357 | 0.250 |
| mixed | lost | interference_drift | 2022 | interference_drift_01 | 0.100 | 0.100 |
| mixed | lost | interference_drift | 2022 | interference_drift_07 | 0.232 | 0.268 |
| mixed | lost | coverage_hole | 2022 | coverage_hole_06 | 0.500 | 0.200 |
| mixed | lost | congestion | 2023 | congestion_03 | 0.167 | 0.000 |
| mixed | lost | step_change | 2023 | step_change_05 | 0.400 | 0.000 |
| mixed | lost | interference_drift | 2024 | interference_drift_04 | 0.281 | 0.000 |
| mixed | lost | step_change | 2024 | step_change_08 | 0.094 | 0.188 |
| mixed | lost | interference_drift | 2025 | interference_drift_01 | 0.339 | 0.000 |
| mixed | lost | interference_drift | 2025 | interference_drift_03 | 0.200 | 0.000 |
| mixed | lost | step_change | 2025 | step_change_05 | 0.250 | 0.000 |
| mixed | lost | step_change | 2025 | step_change_07 | 0.344 | 0.219 |
| mixed | lost | handover_cluster | 2026 | handover_cluster_01 | 0.433 | 0.000 |
| mixed | lost | step_change | 2026 | step_change_06 | 0.375 | 0.583 |
| mixed | lost | interference_drift | 2027 | interference_drift_03 | 0.154 | 0.231 |
| mixed | lost | interference_drift | 2027 | interference_drift_07 | 0.575 | 0.100 |
| mixed | lost | step_change | 2027 | step_change_04 | 0.250 | 0.000 |
| mixed | lost | interference_drift | 2028 | interference_drift_02 | 0.083 | 0.000 |
| mixed | lost | interference_drift | 2028 | interference_drift_03 | 0.114 | 0.159 |
| mixed | lost | step_change | 2028 | step_change_06 | 0.286 | 0.000 |
| mixed | lost | interference_drift | 2029 | interference_drift_02 | 0.375 | 0.021 |
| mixed | lost | interference_drift | 2030 | interference_drift_05 | 0.500 | 0.000 |
| mixed | lost | handover_cluster | 2030 | handover_cluster_02 | 0.537 | 0.100 |
| mixed | lost | step_change | 2030 | step_change_02 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_01 | 0.688 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_02 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_03 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2001 | coverage_hole_05 | 0.857 | 0.000 |
| mixed | gained | congestion | 2001 | congestion_07 | 0.429 | 0.000 |
| mixed | gained | step_change | 2001 | step_change_05 | 0.500 | 0.000 |
| mixed | gained | step_change | 2001 | step_change_08 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_01 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_04 | 0.375 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_06 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_07 | 0.625 | 0.000 |
| mixed | gained | coverage_hole | 2002 | coverage_hole_08 | 0.750 | 0.000 |
| mixed | gained | congestion | 2002 | congestion_02 | 0.667 | 0.000 |
| mixed | gained | congestion | 2002 | congestion_06 | 0.222 | 0.000 |
| mixed | gained | congestion | 2002 | congestion_08 | 0.500 | 0.000 |
| mixed | gained | step_change | 2002 | step_change_05 | 0.786 | 0.000 |
| mixed | gained | step_change | 2002 | step_change_08 | 0.083 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_03 | 0.562 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_04 | 0.333 | 0.000 |
| mixed | gained | coverage_hole | 2003 | coverage_hole_08 | 0.188 | 0.000 |
| mixed | gained | congestion | 2003 | congestion_01 | 0.545 | 0.114 |
| mixed | gained | congestion | 2003 | congestion_02 | 0.857 | 0.000 |
| mixed | gained | congestion | 2003 | congestion_03 | 0.150 | 0.000 |
| mixed | gained | congestion | 2003 | congestion_07 | 0.719 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_01 | 0.875 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_05 | 0.083 | 0.000 |
| mixed | gained | step_change | 2003 | step_change_06 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_01 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_03 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_04 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_05 | 0.562 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_06 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_07 | 0.400 | 0.000 |
| mixed | gained | coverage_hole | 2004 | coverage_hole_08 | 0.583 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_01 | 0.531 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_03 | 0.250 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_04 | 0.857 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_07 | 0.531 | 0.000 |
| mixed | gained | congestion | 2004 | congestion_08 | 0.750 | 0.000 |
| mixed | gained | step_change | 2004 | step_change_02 | 0.464 | 0.000 |
| mixed | gained | interference_drift | 2005 | interference_drift_05 | 0.050 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_01 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_02 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_03 | 0.688 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_05 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_06 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2005 | coverage_hole_07 | 0.200 | 0.000 |
| mixed | gained | congestion | 2005 | congestion_07 | 0.556 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_02 | 0.821 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_03 | 0.667 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_04 | 0.100 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_06 | 0.438 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_07 | 0.800 | 0.000 |
| mixed | gained | step_change | 2005 | step_change_08 | 0.042 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_01 | 0.281 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_02 | 0.900 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_03 | 0.625 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_04 | 0.679 | 0.036 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_05 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2006 | coverage_hole_07 | 0.857 | 0.000 |
| mixed | gained | congestion | 2006 | congestion_08 | 0.800 | 0.000 |
| mixed | gained | step_change | 2006 | step_change_03 | 0.750 | 0.000 |
| mixed | gained | step_change | 2006 | step_change_07 | 0.875 | 0.000 |
| mixed | gained | step_change | 2006 | step_change_08 | 0.583 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_01 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_02 | 0.607 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_03 | 0.562 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_06 | 0.500 | 0.000 |
| mixed | gained | coverage_hole | 2007 | coverage_hole_08 | 0.800 | 0.000 |
| mixed | gained | congestion | 2007 | congestion_01 | 0.786 | 0.000 |
| mixed | gained | congestion | 2007 | congestion_02 | 0.179 | 0.000 |
| mixed | gained | congestion | 2007 | congestion_05 | 0.231 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_03 | 0.750 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_06 | 0.312 | 0.000 |
| mixed | gained | step_change | 2007 | step_change_07 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2008 | coverage_hole_02 | 0.812 | 0.000 |
| mixed | gained | coverage_hole | 2008 | coverage_hole_03 | 0.600 | 0.000 |
| mixed | gained | coverage_hole | 2008 | coverage_hole_05 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2008 | coverage_hole_08 | 0.875 | 0.000 |
| mixed | gained | congestion | 2008 | congestion_01 | 0.179 | 0.000 |
| mixed | gained | congestion | 2008 | congestion_02 | 0.750 | 0.000 |
| mixed | gained | congestion | 2008 | congestion_03 | 0.107 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_03 | 0.643 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_04 | 0.656 | 0.000 |
| mixed | gained | step_change | 2008 | step_change_06 | 0.656 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_01 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_04 | 0.600 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_05 | 0.200 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_06 | 0.100 | 0.000 |
| mixed | gained | coverage_hole | 2009 | coverage_hole_07 | 0.833 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_02 | 0.750 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_03 | 0.143 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_05 | 0.339 | 0.000 |
| mixed | gained | congestion | 2009 | congestion_06 | 0.286 | 0.000 |
| mixed | gained | step_change | 2009 | step_change_06 | 0.250 | 0.000 |
| mixed | gained | step_change | 2009 | step_change_07 | 0.750 | 0.000 |
| mixed | gained | interference_drift | 2010 | interference_drift_08 | 0.028 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_02 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_03 | 0.786 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_04 | 0.250 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_05 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2010 | coverage_hole_07 | 0.083 | 0.000 |
| mixed | gained | congestion | 2010 | congestion_04 | 0.800 | 0.000 |
| mixed | gained | congestion | 2010 | congestion_05 | 0.639 | 0.000 |
| mixed | gained | congestion | 2010 | congestion_07 | 0.636 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_03 | 0.857 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_04 | 0.800 | 0.000 |
| mixed | gained | step_change | 2010 | step_change_08 | 0.417 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_04 | 0.500 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_05 | 0.719 | 0.000 |
| mixed | gained | coverage_hole | 2011 | coverage_hole_06 | 0.800 | 0.000 |
| mixed | gained | congestion | 2011 | congestion_07 | 0.477 | 0.000 |
| mixed | gained | step_change | 2011 | step_change_01 | 0.750 | 0.000 |
| mixed | gained | step_change | 2011 | step_change_02 | 0.750 | 0.000 |
| mixed | gained | step_change | 2011 | step_change_08 | 0.786 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_01 | 0.917 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_05 | 0.542 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_06 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2012 | coverage_hole_08 | 0.750 | 0.000 |
| mixed | gained | congestion | 2012 | congestion_01 | 0.292 | 0.000 |
| mixed | gained | congestion | 2012 | congestion_03 | 0.788 | 0.000 |
| mixed | gained | step_change | 2012 | step_change_07 | 0.300 | 0.000 |
| mixed | gained | interference_drift | 2013 | interference_drift_06 | 0.571 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_03 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_06 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_07 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2013 | coverage_hole_08 | 0.375 | 0.000 |
| mixed | gained | congestion | 2013 | congestion_04 | 0.712 | 0.000 |
| mixed | gained | congestion | 2013 | congestion_05 | 0.321 | 0.000 |
| mixed | gained | congestion | 2013 | congestion_06 | 0.857 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_01 | 0.594 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_03 | 0.583 | 0.000 |
| mixed | gained | step_change | 2013 | step_change_07 | 0.500 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_03 | 0.500 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_04 | 0.812 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_05 | 0.625 | 0.000 |
| mixed | gained | coverage_hole | 2014 | coverage_hole_06 | 0.857 | 0.000 |
| mixed | gained | congestion | 2014 | congestion_01 | 0.800 | 0.000 |
| mixed | gained | congestion | 2014 | congestion_04 | 0.393 | 0.000 |
| mixed | gained | congestion | 2014 | congestion_08 | 0.625 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_01 | 0.542 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_02 | 0.600 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_03 | 0.714 | 0.000 |
| mixed | gained | step_change | 2014 | step_change_07 | 0.500 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_01 | 0.844 | 0.000 |
| mixed | gained | coverage_hole | 2015 | coverage_hole_02 | 0.500 | 0.000 |
| mixed | gained | congestion | 2015 | congestion_02 | 0.229 | 0.000 |
| mixed | gained | congestion | 2015 | congestion_04 | 0.571 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_02 | 0.750 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_06 | 0.250 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_07 | 0.500 | 0.000 |
| mixed | gained | step_change | 2015 | step_change_08 | 0.300 | 0.000 |
| mixed | gained | coverage_hole | 2016 | coverage_hole_01 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2016 | coverage_hole_03 | 0.150 | 0.000 |
| mixed | gained | coverage_hole | 2016 | coverage_hole_05 | 0.562 | 0.000 |
| mixed | gained | congestion | 2016 | congestion_03 | 0.607 | 0.000 |
| mixed | gained | congestion | 2016 | congestion_05 | 0.125 | 0.000 |
| mixed | gained | congestion | 2016 | congestion_08 | 0.778 | 0.000 |
| mixed | gained | step_change | 2016 | step_change_01 | 0.417 | 0.000 |
| mixed | gained | step_change | 2016 | step_change_07 | 0.714 | 0.000 |
| mixed | gained | coverage_hole | 2017 | coverage_hole_01 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2017 | coverage_hole_05 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2017 | coverage_hole_07 | 0.500 | 0.000 |
| mixed | gained | congestion | 2017 | congestion_03 | 0.625 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_02 | 0.750 | 0.000 |
| mixed | gained | step_change | 2017 | step_change_04 | 0.812 | 0.000 |
| mixed | gained | interference_drift | 2018 | interference_drift_08 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2018 | coverage_hole_04 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2018 | coverage_hole_05 | 0.625 | 0.000 |
| mixed | gained | coverage_hole | 2018 | coverage_hole_06 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2018 | coverage_hole_07 | 0.500 | 0.000 |
| mixed | gained | congestion | 2018 | congestion_02 | 0.321 | 0.000 |
| mixed | gained | congestion | 2018 | congestion_03 | 0.607 | 0.000 |
| mixed | gained | congestion | 2018 | congestion_06 | 0.156 | 0.000 |
| mixed | gained | congestion | 2018 | congestion_08 | 0.806 | 0.000 |
| mixed | gained | step_change | 2018 | step_change_01 | 0.875 | 0.000 |
| mixed | gained | step_change | 2018 | step_change_05 | 0.438 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_01 | 0.281 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_02 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_03 | 0.464 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_05 | 0.562 | 0.031 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_06 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_07 | 0.250 | 0.000 |
| mixed | gained | coverage_hole | 2019 | coverage_hole_08 | 0.500 | 0.000 |
| mixed | gained | congestion | 2019 | congestion_05 | 0.583 | 0.000 |
| mixed | gained | congestion | 2019 | congestion_08 | 0.521 | 0.000 |
| mixed | gained | step_change | 2019 | step_change_03 | 0.438 | 0.000 |
| mixed | gained | step_change | 2019 | step_change_04 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_01 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_03 | 0.688 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_04 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_05 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_06 | 0.188 | 0.000 |
| mixed | gained | coverage_hole | 2020 | coverage_hole_07 | 0.083 | 0.000 |
| mixed | gained | congestion | 2020 | congestion_05 | 0.208 | 0.000 |
| mixed | gained | step_change | 2020 | step_change_02 | 0.708 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_01 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_02 | 0.792 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_03 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_05 | 0.708 | 0.000 |
| mixed | gained | coverage_hole | 2021 | coverage_hole_08 | 0.750 | 0.000 |
| mixed | gained | congestion | 2021 | congestion_02 | 0.250 | 0.000 |
| mixed | gained | congestion | 2021 | congestion_05 | 0.571 | 0.000 |
| mixed | gained | congestion | 2021 | congestion_06 | 0.150 | 0.000 |
| mixed | gained | step_change | 2021 | step_change_01 | 0.417 | 0.000 |
| mixed | gained | step_change | 2021 | step_change_05 | 0.600 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_01 | 0.714 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_04 | 0.250 | 0.000 |
| mixed | gained | coverage_hole | 2022 | coverage_hole_08 | 0.875 | 0.000 |
| mixed | gained | congestion | 2022 | congestion_03 | 0.725 | 0.000 |
| mixed | gained | congestion | 2022 | congestion_06 | 0.364 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_01 | 0.550 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_02 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_03 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_04 | 0.250 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_06 | 0.042 | 0.000 |
| mixed | gained | coverage_hole | 2023 | coverage_hole_07 | 0.792 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_04 | 0.429 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_05 | 0.500 | 0.000 |
| mixed | gained | congestion | 2023 | congestion_06 | 0.667 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_01 | 0.792 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_02 | 0.500 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_03 | 0.500 | 0.000 |
| mixed | gained | step_change | 2023 | step_change_08 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_01 | 0.250 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_02 | 0.667 | 0.000 |
| mixed | gained | coverage_hole | 2024 | coverage_hole_08 | 0.857 | 0.000 |
| mixed | gained | congestion | 2024 | congestion_02 | 0.750 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_01 | 0.792 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_02 | 0.667 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_05 | 0.833 | 0.000 |
| mixed | gained | step_change | 2024 | step_change_06 | 0.679 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_02 | 0.250 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_03 | 0.083 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_04 | 0.281 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_05 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_06 | 0.406 | 0.000 |
| mixed | gained | coverage_hole | 2025 | coverage_hole_08 | 0.500 | 0.000 |
| mixed | gained | congestion | 2025 | congestion_02 | 0.625 | 0.000 |
| mixed | gained | congestion | 2025 | congestion_04 | 0.750 | 0.000 |
| mixed | gained | congestion | 2025 | congestion_08 | 0.750 | 0.000 |
| mixed | gained | step_change | 2025 | step_change_08 | 0.417 | 0.000 |
| mixed | gained | interference_drift | 2026 | interference_drift_03 | 0.018 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_01 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_03 | 0.625 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_04 | 0.312 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_07 | 0.625 | 0.000 |
| mixed | gained | coverage_hole | 2026 | coverage_hole_08 | 0.833 | 0.000 |
| mixed | gained | congestion | 2026 | congestion_01 | 0.712 | 0.000 |
| mixed | gained | step_change | 2026 | step_change_02 | 0.214 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_01 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_02 | 0.917 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_06 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2027 | coverage_hole_07 | 0.844 | 0.000 |
| mixed | gained | congestion | 2027 | congestion_01 | 0.571 | 0.000 |
| mixed | gained | congestion | 2027 | congestion_06 | 0.714 | 0.000 |
| mixed | gained | congestion | 2027 | congestion_07 | 0.725 | 0.000 |
| mixed | gained | step_change | 2027 | step_change_02 | 0.500 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_01 | 0.857 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_04 | 0.875 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_06 | 0.450 | 0.000 |
| mixed | gained | coverage_hole | 2028 | coverage_hole_07 | 0.750 | 0.000 |
| mixed | gained | congestion | 2028 | congestion_01 | 0.568 | 0.000 |
| mixed | gained | congestion | 2028 | congestion_02 | 0.800 | 0.000 |
| mixed | gained | congestion | 2028 | congestion_03 | 0.125 | 0.031 |
| mixed | gained | step_change | 2028 | step_change_03 | 0.750 | 0.000 |
| mixed | gained | step_change | 2028 | step_change_04 | 0.750 | 0.000 |
| mixed | gained | step_change | 2028 | step_change_05 | 0.688 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_01 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_03 | 0.821 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_04 | 0.750 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_05 | 0.250 | 0.000 |
| mixed | gained | coverage_hole | 2029 | coverage_hole_06 | 0.800 | 0.000 |
| mixed | gained | congestion | 2029 | congestion_05 | 0.750 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_01 | 0.167 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_02 | 0.400 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_03 | 0.562 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_07 | 0.375 | 0.000 |
| mixed | gained | step_change | 2029 | step_change_08 | 0.625 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_02 | 0.800 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_03 | 0.594 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_05 | 0.650 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_07 | 0.833 | 0.000 |
| mixed | gained | coverage_hole | 2030 | coverage_hole_08 | 0.750 | 0.000 |
| mixed | gained | congestion | 2030 | congestion_04 | 0.667 | 0.000 |
| mixed | gained | congestion | 2030 | congestion_05 | 0.375 | 0.000 |
| mixed | gained | step_change | 2030 | step_change_04 | 0.375 | 0.000 |
| mixed | gained | step_change | 2030 | step_change_06 | 0.208 | 0.000 |
| nr | lost | coverage_hole | 2001 | coverage_hole_06 | 0.188 | 0.000 |
| nr | lost | interference_drift | 2005 | interference_drift_05 | 0.100 | 0.000 |
| nr | lost | coverage_hole | 2020 | coverage_hole_06 | 0.125 | 0.000 |
| nr | lost | coverage_hole | 2028 | coverage_hole_03 | 0.500 | 0.000 |
| nr | gained | coverage_hole | 2001 | coverage_hole_01 | 0.625 | 0.000 |
| nr | gained | coverage_hole | 2001 | coverage_hole_03 | 0.708 | 0.000 |
| nr | gained | coverage_hole | 2001 | coverage_hole_05 | 0.714 | 0.000 |
| nr | gained | interference_drift | 2002 | interference_drift_05 | 0.444 | 0.000 |
| nr | gained | coverage_hole | 2002 | coverage_hole_01 | 0.542 | 0.000 |
| nr | gained | coverage_hole | 2002 | coverage_hole_04 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2002 | coverage_hole_05 | 0.156 | 0.000 |
| nr | gained | coverage_hole | 2002 | coverage_hole_06 | 0.583 | 0.000 |
| nr | gained | coverage_hole | 2003 | coverage_hole_01 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2003 | coverage_hole_02 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2003 | coverage_hole_04 | 0.250 | 0.000 |
| nr | gained | coverage_hole | 2003 | coverage_hole_06 | 0.650 | 0.000 |
| nr | gained | coverage_hole | 2004 | coverage_hole_02 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2004 | coverage_hole_04 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2004 | coverage_hole_05 | 0.438 | 0.000 |
| nr | gained | coverage_hole | 2005 | coverage_hole_01 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2005 | coverage_hole_02 | 0.600 | 0.000 |
| nr | gained | coverage_hole | 2005 | coverage_hole_06 | 0.792 | 0.000 |
| nr | gained | interference_drift | 2006 | interference_drift_02 | 0.594 | 0.000 |
| nr | gained | interference_drift | 2006 | interference_drift_05 | 0.312 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_02 | 0.700 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_05 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2006 | coverage_hole_06 | 0.562 | 0.000 |
| nr | gained | interference_drift | 2007 | interference_drift_01 | 0.625 | 0.000 |
| nr | gained | coverage_hole | 2008 | coverage_hole_02 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2008 | coverage_hole_05 | 0.600 | 0.000 |
| nr | gained | interference_drift | 2009 | interference_drift_04 | 0.571 | 0.000 |
| nr | gained | coverage_hole | 2009 | coverage_hole_02 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2009 | coverage_hole_05 | 0.600 | 0.000 |
| nr | gained | coverage_hole | 2010 | coverage_hole_01 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2010 | coverage_hole_03 | 0.571 | 0.000 |
| nr | gained | coverage_hole | 2010 | coverage_hole_04 | 0.536 | 0.000 |
| nr | gained | coverage_hole | 2011 | coverage_hole_03 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2011 | coverage_hole_06 | 0.700 | 0.000 |
| nr | gained | coverage_hole | 2012 | coverage_hole_04 | 0.625 | 0.000 |
| nr | gained | coverage_hole | 2012 | coverage_hole_05 | 0.083 | 0.000 |
| nr | gained | interference_drift | 2013 | interference_drift_05 | 0.545 | 0.000 |
| nr | gained | coverage_hole | 2014 | coverage_hole_01 | 0.542 | 0.000 |
| nr | gained | coverage_hole | 2014 | coverage_hole_03 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2015 | coverage_hole_02 | 0.938 | 0.000 |
| nr | gained | coverage_hole | 2016 | coverage_hole_02 | 0.688 | 0.000 |
| nr | gained | coverage_hole | 2016 | coverage_hole_03 | 0.150 | 0.000 |
| nr | gained | coverage_hole | 2016 | coverage_hole_05 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2016 | coverage_hole_06 | 0.400 | 0.000 |
| nr | gained | coverage_hole | 2018 | coverage_hole_03 | 0.844 | 0.000 |
| nr | gained | coverage_hole | 2018 | coverage_hole_04 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2018 | coverage_hole_06 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2019 | coverage_hole_01 | 0.688 | 0.000 |
| nr | gained | coverage_hole | 2019 | coverage_hole_04 | 0.667 | 0.000 |
| nr | gained | coverage_hole | 2019 | coverage_hole_06 | 0.800 | 0.000 |
| nr | gained | coverage_hole | 2020 | coverage_hole_01 | 0.562 | 0.000 |
| nr | gained | coverage_hole | 2020 | coverage_hole_04 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2021 | coverage_hole_03 | 0.833 | 0.000 |
| nr | gained | coverage_hole | 2021 | coverage_hole_04 | 0.393 | 0.000 |
| nr | gained | coverage_hole | 2021 | coverage_hole_05 | 0.792 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_01 | 0.321 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_02 | 0.458 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_05 | 0.600 | 0.000 |
| nr | gained | coverage_hole | 2022 | coverage_hole_06 | 0.650 | 0.000 |
| nr | gained | coverage_hole | 2023 | coverage_hole_02 | 0.688 | 0.000 |
| nr | gained | coverage_hole | 2023 | coverage_hole_03 | 0.821 | 0.000 |
| nr | gained | coverage_hole | 2023 | coverage_hole_04 | 0.333 | 0.000 |
| nr | gained | coverage_hole | 2024 | coverage_hole_04 | 0.406 | 0.000 |
| nr | gained | coverage_hole | 2024 | coverage_hole_05 | 0.857 | 0.000 |
| nr | gained | coverage_hole | 2025 | coverage_hole_01 | 0.333 | 0.000 |
| nr | gained | coverage_hole | 2025 | coverage_hole_06 | 0.906 | 0.000 |
| nr | gained | coverage_hole | 2026 | coverage_hole_03 | 0.500 | 0.000 |
| nr | gained | coverage_hole | 2027 | coverage_hole_04 | 0.812 | 0.000 |
| nr | gained | coverage_hole | 2027 | coverage_hole_05 | 0.562 | 0.000 |
| nr | gained | coverage_hole | 2028 | coverage_hole_01 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2028 | coverage_hole_05 | 0.875 | 0.000 |
| nr | gained | coverage_hole | 2029 | coverage_hole_01 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2029 | coverage_hole_02 | 0.333 | 0.000 |
| nr | gained | coverage_hole | 2029 | coverage_hole_04 | 0.125 | 0.000 |
| nr | gained | coverage_hole | 2029 | coverage_hole_05 | 0.375 | 0.000 |
| nr | gained | coverage_hole | 2030 | coverage_hole_02 | 0.750 | 0.000 |
| nr | gained | coverage_hole | 2030 | coverage_hole_06 | 0.857 | 0.000 |

## Per event type

### Arm A

| Family | Type | Events | Detected v2 / v3 | Typed v2 / v3 | Median delay change, h |
|---|---|---|---|---|---|
| mixed | congestion | 240 | 239 / 239 | 215 / 215 | 0.000 |
| mixed | coverage_hole | 240 | 239 / 239 | 199 / 199 | 0.000 |
| mixed | handover_cluster | 239 | 239 / 239 | 234 / 234 | 0.000 |
| mixed | interference_drift | 240 | 176 / 176 | 129 / 129 | 0.000 |
| mixed | step_change | 240 | 235 / 235 | 193 / 193 | 0.000 |
| nr | coverage_hole | 180 | 179 / 179 | 169 / 169 | 0.000 |
| nr | interference_drift | 180 | 179 / 179 | 157 / 157 | 0.000 |

### Arm A-counted

| Family | Type | Events | Detected v2 / v3 | Typed v2 / v3 | Median delay change, h |
|---|---|---|---|---|---|
| mixed | congestion | 240 | 162 / 239 | 15 / 215 | -36 |
| mixed | coverage_hole | 240 | 96 / 239 | 2 / 176 | -24 |
| mixed | handover_cluster | 239 | 239 / 237 | 233 / 236 | 6.000 |
| mixed | interference_drift | 240 | 201 / 177 | 55 / 129 | 0.000 |
| mixed | step_change | 240 | 103 / 235 | 2 / 191 | -24 |
| nr | coverage_hole | 180 | 93 / 179 | 7 / 94 | -36 |
| nr | interference_drift | 180 | 173 / 179 | 53 / 157 | 0.000 |

### Arm B

| Family | Type | Events | Detected v2 / v3 | Typed v2 / v3 | Median delay change, h |
|---|---|---|---|---|---|
| mixed | congestion | 240 | 159 / 225 | 17 / 167 | 0.000 |
| mixed | coverage_hole | 240 | 92 / 226 | 9 / 115 | -12 |
| mixed | handover_cluster | 239 | 239 / 233 | 229 / 223 | 6.000 |
| mixed | interference_drift | 240 | 202 / 171 | 64 / 120 | 0.000 |
| mixed | step_change | 240 | 126 / 182 | 14 / 124 | -6.000 |
| nr | coverage_hole | 180 | 92 / 160 | 17 / 60 | -9.000 |
| nr | interference_drift | 180 | 174 / 179 | 59 / 153 | 0.000 |

## Which KPI and path raise the false episodes

| Arm | Rules | Family | Episodes | Per 100 cells per week | Flagged KPI | Listed by |
|---|---|---|---|---|---|---|
| A | rules_v2 | mixed | 228 | 1.279 | sinr_ul_pusch 139, user_dl_tput_mbps 44, prb_util_dl 15 | waited 134, fast 90, explained 4 |
| A | rules_v2 | healthy | 302 | 1.379 | sinr_ul_pusch 175, user_dl_tput_mbps 78, sinr_dl_avg 24 | waited 184, fast 114, explained 4 |
| A | rules_v2 | low | 286 | 1.337 | sinr_ul_pusch 168, user_dl_tput_mbps 75, sinr_dl_avg 20 | waited 173, fast 110, explained 3 |
| A | rules_v3 | mixed | 228 | 1.279 | sinr_ul_pusch 139, user_dl_tput_mbps 44, prb_util_dl 15 | waited 134, fast 90, explained 4 |
| A | rules_v3 | healthy | 302 | 1.379 | sinr_ul_pusch 175, user_dl_tput_mbps 78, sinr_dl_avg 24 | waited 184, fast 114, explained 4 |
| A | rules_v3 | low | 286 | 1.337 | sinr_ul_pusch 168, user_dl_tput_mbps 75, sinr_dl_avg 20 | waited 173, fast 110, explained 3 |
| A-counted | rules_v2 | mixed | 3364 | 18.86 | ho_intra_sr 1792, ho_inter_sr 1544, sinr_ul_pusch 27 | fast 3345, explained 11, waited 8 |
| A-counted | rules_v2 | healthy | 4542 | 20.74 | ho_intra_sr 2394, ho_inter_sr 2109, sinr_ul_pusch 37 | fast 4522, waited 11, explained 9 |
| A-counted | rules_v2 | low | 4444 | 20.78 | ho_intra_sr 2328, ho_inter_sr 2077, sinr_ul_pusch 37 | fast 4422, waited 11, explained 11 |
| A-counted | rules_v3 | mixed | 221 | 1.239 | sinr_ul_pusch 140, user_dl_tput_mbps 46, sinr_dl_avg 12 | waited 128, fast 88, explained 5 |
| A-counted | rules_v3 | healthy | 301 | 1.374 | sinr_ul_pusch 174, user_dl_tput_mbps 78, sinr_dl_avg 23 | waited 186, fast 111, explained 4 |
| A-counted | rules_v3 | low | 285 | 1.332 | sinr_ul_pusch 166, user_dl_tput_mbps 76, sinr_dl_avg 19 | waited 175, fast 107, explained 3 |
| B | rules_v2 | mixed | 6320 | 34.85 | ho_intra_sr 3398, ho_inter_sr 2845, sinr_ul_pusch 52 | fast 6219, waited 53, explained 48 |
| B | rules_v2 | healthy | 7961 | 36.35 | ho_intra_sr 4358, ho_inter_sr 3529, sinr_ul_pusch 51 | fast 7853, waited 64, explained 44 |
| B | rules_v2 | low | 7707 | 35.97 | ho_intra_sr 4219, ho_inter_sr 3417, sinr_ul_pusch 49 | fast 7600, waited 62, explained 45 |
| B | rules_v3 | mixed | 696 | 3.838 | ul_interference_dbm 269, sinr_ul_pusch 261, sinr_dl_avg 57 | waited 599, fast 90, explained 7 |
| B | rules_v3 | healthy | 985 | 4.498 | ul_interference_dbm 411, sinr_ul_pusch 339, sinr_dl_avg 99 | waited 863, fast 109, explained 13 |
| B | rules_v3 | low | 960 | 4.480 | ul_interference_dbm 398, sinr_ul_pusch 335, sinr_dl_avg 92 | waited 843, fast 106, explained 11 |

## Confusion matrices

Mixed family: share of each injected type's events whose score for a type reaches 0.5 on the worklist. A row can add to more than 1.

**Arm A, rules_v2**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.896 | 0.000 | 0.000 | 0.000 | 0.029 |
| coverage_hole | 0.000 | 0.000 | 0.829 | 0.925 | 0.000 | 0.008 |
| handover_cluster | 0.000 | 0.021 | 0.000 | 0.862 | 1.000 | 0.000 |
| interference_drift | 0.537 | 0.000 | 0.000 | 0.000 | 0.000 | 0.396 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.083 | 0.117 | 0.500 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| step_change | 0.000 | 0.000 | 0.000 | 0.804 | 0.000 | 0.075 |

**Arm A, rules_v3**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.896 | 0.000 | 0.000 | 0.000 | 0.029 |
| coverage_hole | 0.000 | 0.000 | 0.829 | 0.925 | 0.000 | 0.008 |
| handover_cluster | 0.000 | 0.021 | 0.000 | 0.862 | 1.000 | 0.000 |
| interference_drift | 0.537 | 0.000 | 0.000 | 0.000 | 0.000 | 0.396 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.083 | 0.117 | 0.500 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| step_change | 0.000 | 0.000 | 0.000 | 0.804 | 0.000 | 0.075 |

**Arm A-counted, rules_v2**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.062 | 0.000 | 0.000 | 0.000 | 0.838 |
| coverage_hole | 0.000 | 0.000 | 0.008 | 0.004 | 0.000 | 0.900 |
| handover_cluster | 0.000 | 0.017 | 0.000 | 0.000 | 0.992 | 0.000 |
| interference_drift | 0.229 | 0.000 | 0.000 | 0.000 | 0.000 | 0.529 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.000 | 0.283 | 0.250 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.942 |
| step_change | 0.000 | 0.000 | 0.000 | 0.008 | 0.000 | 0.867 |

**Arm A-counted, rules_v3**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.896 | 0.000 | 0.000 | 0.000 | 0.029 |
| coverage_hole | 0.000 | 0.000 | 0.733 | 0.925 | 0.000 | 0.008 |
| handover_cluster | 0.000 | 0.000 | 0.000 | 0.004 | 0.987 | 0.013 |
| interference_drift | 0.537 | 0.000 | 0.000 | 0.000 | 0.000 | 0.392 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.017 | 0.117 | 0.500 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 1.000 |
| step_change | 0.000 | 0.000 | 0.000 | 0.796 | 0.000 | 0.083 |

**Arm B, rules_v2**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.071 | 0.000 | 0.000 | 0.000 | 0.792 |
| coverage_hole | 0.000 | 0.000 | 0.037 | 0.050 | 0.000 | 0.850 |
| handover_cluster | 0.000 | 0.004 | 0.000 | 0.013 | 0.962 | 0.004 |
| interference_drift | 0.267 | 0.000 | 0.000 | 0.000 | 0.000 | 0.463 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.000 | 0.100 | 0.033 |
| stadium_spike | 0.000 | 0.004 | 0.000 | 0.000 | 0.000 | 0.875 |
| step_change | 0.000 | 0.000 | 0.000 | 0.058 | 0.000 | 0.746 |

**Arm B, rules_v3**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.696 | 0.000 | 0.004 | 0.000 | 0.100 |
| coverage_hole | 0.000 | 0.000 | 0.479 | 0.700 | 0.000 | 0.125 |
| handover_cluster | 0.000 | 0.004 | 0.000 | 0.272 | 0.937 | 0.038 |
| interference_drift | 0.500 | 0.000 | 0.000 | 0.000 | 0.000 | 0.425 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.000 | 0.067 | 0.400 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.996 |
| step_change | 0.000 | 0.000 | 0.000 | 0.517 | 0.000 | 0.333 |

## Worklist rows that match no type

Share of worklist cell-windows.

| Family | A rules_v2 | A rules_v3 | A-counted rules_v2 | A-counted rules_v3 | B rules_v2 | B rules_v3 |
|---|---|---|---|---|---|---|
| mixed | 14.5% of 78290 | 14.5% of 78290 | 41.0% of 62529 | 12.1% of 68288 | 56.5% of 78209 | 17.6% of 54702 |
| nr | 24.2% of 92429 | 24.2% of 92429 | 84.9% of 78508 | 48.0% of 54691 | 80.6% of 90763 | 33.2% of 43986 |
| healthy | 86.5% of 1923 | 86.5% of 1923 | 98.7% of 22359 | 86.5% of 1916 | 94.7% of 41914 | 85.5% of 4736 |
| low | 25.2% of 11365 | 25.2% of 11365 | 82.3% of 27736 | 23.9% of 10274 | 86.8% of 46426 | 43.4% of 11240 |

## False episodes in `watch` and `cause_pending`

Per 100 cells per week.

|  | A rules_v2 | A rules_v3 | A-counted rules_v2 | A-counted rules_v3 | B rules_v2 | B rules_v3 |
|---|---|---|---|---|---|---|
| healthy, watch | 0.913 | 0.913 | 0.114 | 0.932 | 0.516 | 4.644 |
| healthy, cause_pending | 0.429 | 0.429 | 3.000 | 0.434 | 5.922 | 1.868 |
| low, watch | 0.870 | 0.870 | 0.117 | 0.893 | 0.518 | 4.686 |
| low, cause_pending | 0.411 | 0.411 | 2.973 | 0.411 | 5.899 | 1.885 |
| mixed, watch | 0.942 | 0.942 | 0.112 | 0.908 | 0.474 | 4.345 |
| mixed, cause_pending | 0.544 | 0.544 | 2.798 | 0.561 | 5.663 | 1.737 |
