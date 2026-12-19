# Milestone 7 results: held-out evaluation on seeds 1001-1030

**Arm A passes 39 of 41 marks. Arm B passes 13 of 41.** The arms are never pooled. All data is synthetic.

- Arm A is the simulator of Milestone 5b on unseen seeds. Arm B is the second traffic and noise model with wider event ranges.
- Arm B tests traffic and noise shape, not different physics: both models share the KPI relationships and the same author.
- **The cause of the arm B failure is not identified.** Under the protocol, a broad failure of arm B means `rules_v2` is specific to the first simulator.
- `rules_v2` was frozen; marks and predictions were [committed before the run](M7_PROTOCOL.md). Output: [`m7/heldout.json`](m7/heldout.json), run commit `421f9ab`, committed unmodified.
- One run, resumed once. Two datasets (arm A, `m5b_nr`, seeds 1010 and 1027) failed to build; the one traceback kept (seed 1027) is a `PermissionError` on the harness's folder rename, outside frozen code. The resume rebuilt both with the same sha256 as the files the first attempt had written.
- **Seeds 1001-1030 are now spent.**

Written by `python -m ran_eval.m7_report` from the two output files.

## Every mark

Pooled over the 30 datasets of a family. Intervals are 95% bootstrap over datasets. *Narrow*: the interval contains the threshold. *Never*: at least half the events never reached that stage. The placebo and the PCI count have no interval. Seeds 101-110 are the Milestone 5b validation (10 datasets per family).

| Mark | Required | 101-110 | A value | A interval | A | B value | B interval | B |
|---|---|---|---|---|---|---|---|---|
| `healthy/false_per_100_cells_week` | <= 1.3 | 1.260 pass | 1.429 | 1.219 to 1.676 | miss, narrow | 37.77 | 36.83 to 38.63 | miss |
| `healthy/false_per_100_cells_week_nr` | <= 2 | 1.486 pass | 1.598 | 1.199 to 1.998 | pass | 31.79 | 29.73 to 33.71 | miss |
| `low/false_per_100_cells_week` | <= 1.3 | 1.248 pass | 1.417 | 1.211 to 1.665 | miss, narrow | 37.57 | 36.6 to 38.47 | miss |
| `low/precision` | >= 0.45 | 0.497 pass | 0.470 | 0.430 to 0.510 | pass, narrow | 0.037 | 0.035 to 0.041 | miss |
| `mixed/false_per_100_cells_week` | <= 1.5 | 1.207 pass | 1.380 | 1.196 to 1.572 | pass, narrow | 34.6 | 33.52 to 35.66 | miss |
| `mixed/precision` | >= 0.85 | 0.908 pass | 0.899 | 0.886 to 0.912 | pass | 0.286 | 0.277 to 0.295 | miss |
| `mixed/detected__step_change` | >= 0.9 | 0.975 pass | 0.996 | 0.988 to 1.000 | pass | 0.529 | 0.471 to 0.583 | miss |
| `mixed/typed__step_change` | >= 0.75 | 0.787 pass | 0.808 | 0.754 to 0.863 | pass | 0.017 | 0.004 to 0.033 | miss |
| `mixed/delay__step_change` | <= 24 | 25 miss | 23 | 20.5 to 28 | pass, narrow | 116.5 | 97 to never | miss |
| `mixed/time_to_worklist__step_change` | <= 42 | 38 pass | 38 | 34 to 41 | pass | 152.5 | 100.5 to never | miss |
| `mixed/detected__coverage_hole` | >= 0.95 | 1.000 pass | 1.000 | 1.000 to 1.000 | pass | 0.429 | 0.367 to 0.496 | miss |
| `mixed/typed__coverage_hole` | >= 0.8 | 0.810 pass | 0.858 | 0.808 to 0.904 | pass | 0.046 | 0.025 to 0.071 | miss |
| `mixed/delay__coverage_hole` | <= 24 | 14 pass | 13 | 11 to 15 | pass | never | 157.5 to never | miss |
| `mixed/time_to_worklist__coverage_hole` | <= 36 | 29 pass | 28 | 28 to 28 | pass | never | never to never | miss |
| `mixed/detected__handover_cluster` | >= 0.85 | 1.000 pass | 1.000 | 1.000 to 1.000 | pass | 1.000 | 1.000 to 1.000 | pass |
| `mixed/typed__handover_cluster` | >= 0.9 | 1.000 pass | 0.983 | 0.966 to 0.996 | pass | 0.971 | 0.950 to 0.988 | pass |
| `mixed/delay__handover_cluster` | <= 24 | 10 pass | 9.000 | 9.000 to 10 | pass | 8.000 | 7.000 to 8.000 | pass |
| `mixed/time_to_worklist__handover_cluster` | <= 36 | 27 pass | 27 | 27 to 27 | pass | 8.000 | 8.000 to 9.000 | pass |
| `mixed/detected__congestion` | >= 0.9 | 0.988 pass | 0.996 | 0.988 to 1.000 | pass | 0.683 | 0.637 to 0.733 | miss |
| `mixed/typed__congestion` | >= 0.8 | 0.925 pass | 0.879 | 0.842 to 0.917 | pass | 0.058 | 0.033 to 0.083 | miss |
| `mixed/delay__congestion` | <= 96 | 73 pass | 53 | 53 to 75 | pass | 121 | 100 to 145 | miss |
| `mixed/time_to_worklist__congestion` | <= 96 | 75 pass | 70 | 57 to 75 | pass | 142.5 | 115 to 149 | miss |
| `mixed/delay__interference_drift` | <= 96 | 125.5 miss | 80 | 76 to 83.5 | pass | 79 | 70 to 82 | pass |
| `mixed/time_to_worklist__interference_drift` | <= 132 | 131 pass | 99 | 93.5 to 105 | pass | 88 | 77 to 100 | pass |
| `mixed/detected__drift_2db` | >= 0.9 | 0.868 miss | 0.961 | 0.927 to 0.989 | pass | 0.977 | 0.948 to 1.000 | pass |
| `mixed/typed__drift_4db` | >= 0.75 | 0.875 pass | 0.876 | 0.818 to 0.922 | pass | 0.388 | 0.306 to 0.480 | miss |
| `mixed/precision_at_10` | >= 0.8 | 1.000 pass | 0.996 | 0.989 to 1.000 | pass | 0.842 | 0.805 to 0.878 | pass |
| `mixed/stadium_kept_off` | >= 0.9 | 0.988 pass | 0.988 | 0.975 to 1.000 | pass | 0.729 | 0.683 to 0.771 | miss |
| `mixed/holiday_share` | <= 0.01 | 0.002 pass | 0.003 | 0.001 to 0.005 | pass | 0.052 | 0.045 to 0.058 | miss |
| `mixed/placebo_over_limit` | <= 0 | -1.000 pass | -1.000 | none | pass | -1.000 | none | pass |
| `nr/detected__duct` | >= 0.85 | 1.000 pass | 0.989 | 0.972 to 1.000 | pass | 0.972 | 0.949 to 0.994 | pass |
| `nr/typed__duct` | >= 0.6 | 0.883 pass | 0.876 | 0.806 to 0.933 | pass | 0.356 | 0.294 to 0.425 | miss |
| `nr/delay__duct` | <= 120 | 55 pass | 55.5 | 52.5 to 56.5 | pass | 53 | 51 to 56 | pass |
| `nr/detected__coverage_hole` | >= 0.9 | 1.000 pass | 1.000 | 1.000 to 1.000 | pass | 0.656 | 0.578 to 0.733 | miss |
| `nr/typed__coverage_hole` | >= 0.7 | 1.000 pass | 0.939 | 0.906 to 0.972 | pass | 0.161 | 0.117 to 0.211 | miss |
| `nr/delay__coverage_hole` | <= 36 | 14.5 pass | 13.5 | 11 to 16 | pass | 51 | 36.5 to 93 | miss |
| `nr/cosited_linked` | >= 0.7 | 0.900 pass | 0.889 | 0.833 to 0.944 | pass | 0.867 | 0.789 to 0.933 | pass |
| `nr/anchor_listed` | <= 0.1 | 0.000 pass | 0.021 | 0.005 to 0.042 | pass | 0.385 | 0.328 to 0.441 | miss |
| `nr/fdd_listed` | <= 0.05 | 0.016 pass | 0.029 | 0.014 to 0.045 | pass | 0.480 | 0.417 to 0.540 | miss |
| `nr/decoys_typed` | <= 0.15 | 0.088 pass | 0.121 | 0.075 to 0.168 | pass, narrow | 0.173 | 0.115 to 0.247 | miss, narrow |
| `healthy/routine_pci_changes` | <= 0 | 0.000 pass | 0.000 | none | pass | 0.000 | none | pass |

## Misses

A miss stays a miss: no rerun, retuning or replacement quantity.

| Arm | Mark | Value | Required | Off by | Interval contains threshold | Also missed on 101-110 |
|---|---|---|---|---|---|---|
| A | `healthy/false_per_100_cells_week` | 1.429 | <= 1.3 | 0.129 | yes | no |
| A | `low/false_per_100_cells_week` | 1.417 | <= 1.3 | 0.117 | yes | no |
| B | `healthy/false_per_100_cells_week` | 37.77 | <= 1.3 | 36.47 | no | no |
| B | `healthy/false_per_100_cells_week_nr` | 31.79 | <= 2 | 29.79 | no | no |
| B | `low/false_per_100_cells_week` | 37.57 | <= 1.3 | 36.27 | no | no |
| B | `low/precision` | 0.037 | >= 0.45 | 0.413 | no | no |
| B | `mixed/false_per_100_cells_week` | 34.6 | <= 1.5 | 33.1 | no | no |
| B | `mixed/precision` | 0.286 | >= 0.85 | 0.564 | no | no |
| B | `mixed/detected__step_change` | 0.529 | >= 0.9 | 0.371 | no | no |
| B | `mixed/typed__step_change` | 0.017 | >= 0.75 | 0.733 | no | no |
| B | `mixed/delay__step_change` | 116.5 | <= 24 | 92.5 | no | yes |
| B | `mixed/time_to_worklist__step_change` | 152.5 | <= 42 | 110.5 | no | no |
| B | `mixed/detected__coverage_hole` | 0.429 | >= 0.95 | 0.521 | no | no |
| B | `mixed/typed__coverage_hole` | 0.046 | >= 0.8 | 0.754 | no | no |
| B | `mixed/delay__coverage_hole` | never | <= 24 | never | no | no |
| B | `mixed/time_to_worklist__coverage_hole` | never | <= 36 | never | no | no |
| B | `mixed/detected__congestion` | 0.683 | >= 0.9 | 0.217 | no | no |
| B | `mixed/typed__congestion` | 0.058 | >= 0.8 | 0.742 | no | no |
| B | `mixed/delay__congestion` | 121 | <= 96 | 25 | no | no |
| B | `mixed/time_to_worklist__congestion` | 142.5 | <= 96 | 46.5 | no | no |
| B | `mixed/typed__drift_4db` | 0.388 | >= 0.75 | 0.362 | no | no |
| B | `mixed/stadium_kept_off` | 0.729 | >= 0.9 | 0.171 | no | no |
| B | `mixed/holiday_share` | 0.052 | <= 0.01 | 0.042 | no | no |
| B | `nr/typed__duct` | 0.356 | >= 0.6 | 0.244 | no | no |
| B | `nr/detected__coverage_hole` | 0.656 | >= 0.9 | 0.244 | no | no |
| B | `nr/typed__coverage_hole` | 0.161 | >= 0.7 | 0.539 | no | no |
| B | `nr/delay__coverage_hole` | 51 | <= 36 | 15 | no | no |
| B | `nr/anchor_listed` | 0.385 | <= 0.1 | 0.285 | no | no |
| B | `nr/fdd_listed` | 0.480 | <= 0.05 | 0.430 | no | no |
| B | `nr/decoys_typed` | 0.173 | <= 0.15 | 0.023 | yes | no |

## Predictions of section 7

Each is judged as written: every part of it must hold to be right.

| # | Quantity | A predicted | A got | A | B predicted | B got | B |
|---|---|---|---|---|---|---|---|
| P1 | healthy false episodes (<= 1.30) | pass, 1.10-1.30 | 1.43, miss | **wrong** | miss, above A | 37.77, miss | **right** |
| P2 | drift detected from 2 dB (>= 0.90) | miss | 0.961, pass | **wrong** | miss, below A | 0.977, pass | **wrong** |
| P3 | drift median delay (<= 96h) | miss | 80h, pass | **wrong** | miss, longer than A | 79h, pass | **wrong** |
| P4 | handover typed (>= 0.90) | pass | 0.983, pass | **right** | miss, below A | 0.971, pass | **wrong** |
| P5 | step median delay (<= 24h) | miss | 23h, pass | **wrong** | miss, not shorter than A | 116.5h, miss | **right** |
| P6 | marks passed, of 41 | 36 to 40 | 39 | **right** | fewer than A, at most 33 | 13 | **right** |

Right: 2 of 6 for arm A, 3 of 6 for arm B.

## Reported without marks

Per arm, `rules_v2` next to `rules_v1`. No mark refers to any of this.

### Drift over all events (m4_mixed)

|  | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| detected | 0.762 | 0.771 | 0.821 | 0.838 |
| typed | 0.554 | 0.533 | 0.246 | 0.212 |
| median delay, h | 80 | 80.5 | 79 | 70.5 |
| events | 240 | 240 | 240 | 240 |

### Drift by effective dB (m4_mixed)

Each cell is events: detected / typed.

| Effective dB | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| 0-1 | 45: 3 / 0 | 45: 5 / 0 | 45: 15 / 0 | 45: 19 / 0 |
| 1-2 | 17: 9 / 1 | 17: 11 / 0 | 23: 14 / 0 | 23: 13 / 0 |
| 2-4 | 33: 29 / 5 | 33: 27 / 2 | 43: 41 / 9 | 43: 42 / 7 |
| 4-7 | 42: 40 / 26 | 42: 40 / 25 | 54: 53 / 19 | 54: 53 / 15 |
| 7-10 | 56: 55 / 54 | 56: 55 / 54 | 52: 51 / 21 | 52: 52 / 19 |
| 10+ | 47: 47 / 47 | 47: 47 / 47 | 23: 23 / 10 | 23: 22 / 10 |

### Target-side coverage hole against handover

Decoys are handover failures that are not a PCI problem; each cell is typed as handover / decoys. The last two rows are the confusion between injected coverage holes and handover clusters.

|  | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| target-side coverage hole decoys | 21 / 90 | 0 / 90 | 20 / 90 | 0 / 90 |
| X2 fault decoys | 0 / 83 | 0 / 83 | 10 / 83 | 0 / 83 |
| coverage holes typed as handover | 0.000 | 0.000 | 0.000 | 0.000 |
| handover clusters typed as coverage hole | 0.000 | 0.000 | 0.000 | 0.000 |

### Confusion matrices (m4_mixed)

Share of each injected type's events whose score for a type reaches 0.5 on the worklist. A row can add to more than 1.

**Arm A, rules_v2**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.879 | 0.000 | 0.000 | 0.000 | 0.021 |
| coverage_hole | 0.000 | 0.000 | 0.858 | 0.946 | 0.000 | 0.004 |
| handover_cluster | 0.000 | 0.008 | 0.000 | 0.787 | 0.992 | 0.000 |
| interference_drift | 0.554 | 0.000 | 0.000 | 0.000 | 0.000 | 0.350 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.083 | 0.167 | 0.483 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.992 |
| step_change | 0.000 | 0.000 | 0.004 | 0.808 | 0.000 | 0.062 |

**Arm A, rules_v1**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.879 | 0.000 | 0.000 | 0.000 | 0.021 |
| coverage_hole | 0.000 | 0.000 | 0.858 | 0.946 | 0.000 | 0.000 |
| handover_cluster | 0.000 | 0.008 | 0.000 | 0.787 | 0.640 | 0.000 |
| interference_drift | 0.533 | 0.000 | 0.000 | 0.000 | 0.000 | 0.412 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.083 | 0.067 | 0.483 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.992 |
| step_change | 0.000 | 0.000 | 0.004 | 0.808 | 0.000 | 0.062 |

**Arm B, rules_v2**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.000 | 0.058 | 0.000 | 0.000 | 0.000 | 0.792 |
| coverage_hole | 0.000 | 0.000 | 0.046 | 0.054 | 0.000 | 0.854 |
| handover_cluster | 0.000 | 0.000 | 0.000 | 0.008 | 0.971 | 0.000 |
| interference_drift | 0.246 | 0.000 | 0.000 | 0.000 | 0.000 | 0.454 |
| public_holiday | 0.000 | 0.000 | 0.000 | 0.000 | 0.067 | 0.067 |
| stadium_spike | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.929 |
| step_change | 0.000 | 0.000 | 0.000 | 0.017 | 0.000 | 0.767 |

**Arm B, rules_v1**

| Injected | interference_drift | congestion | coverage_hole | step_change | handover_cluster | no worklist alert |
|---|---|---|---|---|---|---|
| congestion | 0.004 | 0.058 | 0.000 | 0.000 | 0.000 | 0.787 |
| coverage_hole | 0.000 | 0.000 | 0.046 | 0.054 | 0.000 | 0.838 |
| handover_cluster | 0.000 | 0.000 | 0.000 | 0.008 | 0.615 | 0.000 |
| interference_drift | 0.212 | 0.000 | 0.000 | 0.000 | 0.000 | 0.571 |
| public_holiday | 0.050 | 0.000 | 0.000 | 0.000 | 0.000 | 0.017 |
| stadium_spike | 0.013 | 0.000 | 0.000 | 0.000 | 0.000 | 0.912 |
| step_change | 0.000 | 0.000 | 0.000 | 0.017 | 0.000 | 0.775 |

### Worklist rows that match no type

Share of worklist cell-windows (matching / all).

| Family | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| mixed | 14.6% of 77577 | 20.1% of 77996 | 57.6% of 77309 | 62.4% of 79011 |
| nr | 24.3% of 93554 | 24.5% of 93699 | 81.6% of 92861 | 74.3% of 94673 |
| healthy | 89.0% of 1839 | 82.1% of 2280 | 94.8% of 43426 | 78.5% of 47048 |
| low | 23.2% of 11770 | 27.0% of 12190 | 86.6% of 48309 | 74.0% of 51823 |

### False episodes in `watch` and `cause_pending`

Per 100 cells per week.

|  | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| healthy, watch | 1.005 | 0.000 | 0.461 | 0.000 |
| healthy, cause_pending | 0.466 | 0.420 | 6.169 | 8.530 |
| low, watch | 0.991 | 0.000 | 0.467 | 0.000 |
| low, cause_pending | 0.477 | 0.416 | 6.143 | 8.487 |
| mixed, watch | 1.012 | 0.000 | 0.505 | 0.000 |
| mixed, cause_pending | 0.760 | 0.710 | 5.463 | 7.138 |

### Reliability of the match score, and Brier score

Descriptive; nothing is fitted and the score is not a probability. Per bin of the top score: alerts, share that sit on an event of that type.

**mixed**

| Top score | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| 0.0-0.2 | 7826: 0.351 | 11755: 0.095 | 40107: 0.095 | 45288: 0.045 |
| 0.2-0.4 | 6953: 0.402 | 8239: 0.208 | 7644: 0.407 | 7636: 0.184 |
| 0.4-0.6 | 10821: 0.525 | 16120: 0.236 | 9237: 0.777 | 13488: 0.330 |
| 0.6-0.8 | 25670: 0.728 | 15676: 0.524 | 11952: 0.938 | 5041: 0.689 |
| 0.8-1.0 | 26307: 0.792 | 26206: 0.777 | 8369: 0.962 | 7558: 0.937 |
| Brier | 0.215 | 0.207 | 0.122 | 0.102 |

**nr**

| Top score | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| 0.0-0.2 | 17058: 0.068 | 17031: 0.050 | 69755: 0.026 | 64868: 0.014 |
| 0.2-0.4 | 11851: 0.083 | 11960: 0.047 | 10403: 0.148 | 9888: 0.058 |
| 0.4-0.6 | 26359: 0.058 | 25917: 0.028 | 8235: 0.323 | 14380: 0.208 |
| 0.6-0.8 | 22583: 0.215 | 22199: 0.138 | 3198: 0.527 | 3903: 0.423 |
| 0.8-1.0 | 15703: 0.245 | 16592: 0.254 | 1270: 0.424 | 1634: 0.441 |
| Brier | 0.304 | 0.308 | 0.075 | 0.082 |

**healthy**

| Top score | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| 0.0-0.2 | 1251: 0.000 | 1362: 0.000 | 38552: 0.000 | 34694: 0.000 |
| 0.2-0.4 | 476: 0.000 | 670: 0.000 | 3914: 0.000 | 4067: 0.000 |
| 0.4-0.6 | 86: 0.000 | 221: 0.000 | 900: 0.000 | 7338: 0.000 |
| 0.6-0.8 | 26: 0.000 | 27: 0.000 | 52: 0.000 | 811: 0.000 |
| 0.8-1.0 | 0: - | 0: - | 8: 0.000 | 138: 0.000 |
| Brier | 0.044 | 0.055 | 0.015 | 0.058 |

**low**

| Top score | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| 0.0-0.2 | 1985: 0.157 | 2419: 0.052 | 39046: 0.011 | 35889: 0.007 |
| 0.2-0.4 | 1264: 0.278 | 1561: 0.133 | 4257: 0.091 | 4455: 0.049 |
| 0.4-0.6 | 1483: 0.461 | 2058: 0.246 | 1863: 0.435 | 8118: 0.078 |
| 0.6-0.8 | 2829: 0.680 | 1876: 0.490 | 1394: 0.844 | 1711: 0.423 |
| 0.8-1.0 | 4209: 0.793 | 4276: 0.781 | 1749: 0.919 | 1650: 0.832 |
| Brier | 0.193 | 0.184 | 0.037 | 0.069 |

### `rules_v1` next to `rules_v2` on the marked quantities

`rules_v1` carries no marks.

| Quantity | A rules_v2 | A rules_v1 | B rules_v2 | B rules_v1 |
|---|---|---|---|---|
| `healthy/false_per_100_cells_week` | 1.429 | 1.881 | 37.77 | 48.89 |
| `healthy/false_per_100_cells_week_nr` | 1.598 | 2.142 | 31.79 | 43.76 |
| `low/false_per_100_cells_week` | 1.417 | 1.870 | 37.57 | 48.75 |
| `low/precision` | 0.470 | 0.411 | 0.037 | 0.029 |
| `mixed/false_per_100_cells_week` | 1.380 | 1.839 | 34.6 | 44.87 |
| `mixed/precision` | 0.899 | 0.875 | 0.286 | 0.235 |
| `mixed/detected__step_change` | 0.996 | 0.996 | 0.529 | 0.546 |
| `mixed/typed__step_change` | 0.808 | 0.808 | 0.017 | 0.017 |
| `mixed/delay__step_change` | 23 | 26.5 | 116.5 | 107 |
| `mixed/time_to_worklist__step_change` | 38 | 33 | 152.5 | 114 |
| `mixed/detected__coverage_hole` | 1.000 | 1.000 | 0.429 | 0.487 |
| `mixed/typed__coverage_hole` | 0.858 | 0.858 | 0.046 | 0.046 |
| `mixed/delay__coverage_hole` | 13 | 15 | never | 162.5 |
| `mixed/time_to_worklist__coverage_hole` | 28 | 28.5 | never | never |
| `mixed/detected__handover_cluster` | 1.000 | 1.000 | 1.000 | 1.000 |
| `mixed/typed__handover_cluster` | 0.983 | 0.636 | 0.971 | 0.615 |
| `mixed/delay__handover_cluster` | 9.000 | 9.000 | 8.000 | 8.000 |
| `mixed/time_to_worklist__handover_cluster` | 27 | 27 | 8.000 | 8.000 |
| `mixed/detected__congestion` | 0.996 | 0.996 | 0.683 | 0.704 |
| `mixed/typed__congestion` | 0.879 | 0.879 | 0.058 | 0.058 |
| `mixed/delay__congestion` | 53 | 53 | 121 | 117.5 |
| `mixed/time_to_worklist__congestion` | 70 | 53 | 142.5 | 130 |
| `mixed/delay__interference_drift` | 80 | 80.5 | 79 | 70.5 |
| `mixed/time_to_worklist__interference_drift` | 99 | 82 | 88 | 81.5 |
| `mixed/detected__drift_2db` | 0.961 | 0.949 | 0.977 | 0.983 |
| `mixed/typed__drift_4db` | 0.876 | 0.869 | 0.388 | 0.341 |
| `mixed/precision_at_10` | 0.996 | 0.996 | 0.842 | 0.838 |
| `mixed/stadium_kept_off` | 0.988 | 0.983 | 0.729 | 0.704 |
| `mixed/holiday_share` | 0.003 | 0.002 | 0.052 | 0.076 |
| `mixed/placebo_over_limit` | -1.000 | -1.000 | -1.000 | -1.000 |
| `nr/detected__duct` | 0.989 | 0.994 | 0.972 | 0.972 |
| `nr/typed__duct` | 0.876 | 0.893 | 0.356 | 0.395 |
| `nr/delay__duct` | 55.5 | 56 | 53 | 52 |
| `nr/detected__coverage_hole` | 1.000 | 1.000 | 0.656 | 0.711 |
| `nr/typed__coverage_hole` | 0.939 | 0.706 | 0.161 | 0.094 |
| `nr/delay__coverage_hole` | 13.5 | 13.5 | 51 | 49 |
| `nr/cosited_linked` | 0.889 | 0.922 | 0.867 | 0.867 |
| `nr/anchor_listed` | 0.021 | 0.027 | 0.385 | 0.441 |
| `nr/fdd_listed` | 0.029 | 0.033 | 0.480 | 0.510 |
| `nr/decoys_typed` | 0.121 | 0.000 | 0.173 | 0.000 |
| `healthy/routine_pci_changes` | 0.000 | 0.000 | 0.000 | 0.000 |

## Reproducing this run

The detector has changed since (Milestone 8), so work from the run commit: `52546d7` in this repository (`421f9ab` in the documents, see [`HISTORY_REWRITE.md`](HISTORY_REWRITE.md)).

```bash
git worktree add ../ran-m7 52546d7
cd ../ran-m7
python -m ran_eval.m7 rehearse-a   # arm A on seeds 1-10; needs no held-out seed
```

`rehearse-a` rewrites `docs/m7/rehearsal_a.json` and `reference_sha256.txt` in that worktree; compare them with the committed ones. The held-out seeds are spent and the run is not repeated. Hashes were recorded on Windows; on Linux some floating-point values differ in the last bit ([`DECISIONS.md`](DECISIONS.md)).
