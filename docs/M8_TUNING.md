# Milestone 8, deliverable 3: tuning on seeds 1-10

All numbers here are **in-sample** (seeds 1-10). They say nothing about how `rules_v3` will do on seeds 2001-2030, which are still locked. Raw numbers for every configuration are in [m8/tune.json](m8/tune.json); `python -m ran_eval.m8_tune build` then `report` reproduces them.

Three numbers come from one-off checks on the same cached tables and are not in `tune.json`: the 7 of 80 slower handover clusters, the 0.84 chance level and the deviate of 1 to 1.7 (all in section 4). The `commit` field in `tune.json` is the commit the run started from; the script that wrote it is committed together with the file.

**Result: no threshold is changed.** `rules_v3` stays `rules_v2` plus the guard. The guard does lose some real events in arm B; no rules threshold tried gets them back at an acceptable cost.

Arms: **A** is the Milestone 7 arm A data (exact rates). **A-counted** is arm A with counted rates only. **B** is model v2. Marks are the 41 of Milestone 7.

## 1. Which path produces the false alarms (rules_v2)

Healthy family, false worklist episodes on 10 datasets:

| | A | A-counted | B |
|---|---:|---:|---:|
| episodes | 88 | 1539 | 2808 |
| per 100 cells per week | 1.21 | 21.08 | 38.47 |
| flagged KPI is a handover success rate | 4 | 1529 | 2782 |
| listed by the several-KPIs fast path | 41 | 1525 | 2778 |
| episodes with the fast path switched off | - | 1057 | 2052 |

The guard on one group of KPIs at a time (healthy episodes):

| Guard on | A-counted | B |
|---|---:|---:|
| nothing (`rules_v2`) | 1539 | 2808 |
| handover success rates only | 97 | 419 |
| drop rates only | 1541 | 2801 |
| setup success rates only | 1480 | 2717 |
| all (`rules_v3`) | 89 | 341 |

The handover success rates are the whole problem. The fast path adds about a third on top; it is not the cause.

**What is left in B under rules_v3** (341 episodes): the flagged KPI is UL interference in 149, UL SINR in 106, DL SINR in 43; a handover rate in 9. 213 of them reach their magnitude through `ul_int_aft_7d`, and 257 have interference drift as top type. These are not counted rates, so the guard cannot act on them.

## 2. What rules_v3 changes, paired on the same datasets

| | A v2 = v3 | A-counted v2 | A-counted v3 | B v2 | B v3 |
|---|---:|---:|---:|---:|---:|
| marks passed (of 41) | 41 | 14 | 40 | 12 | 25 |
| healthy false per 100 cells per week | 1.21 | 21.08 | 1.22 | 38.47 | 4.67 |
| low-density precision | 0.51 | 0.07 | 0.51 | 0.04 | 0.20 |
| mixed precision | 0.91 | 0.44 | 0.91 | 0.28 | 0.74 |
| mixed events detected (of 400) | 386 | 275 | 386 | 281 | 345 |
| NR events detected (of 119) | 119 | 89 | 119 | 85 | 116 |

- Arm A feature tables are identical in all 40 datasets, so detections are too.
- No arm has a mark that `rules_v2` passes and `rules_v3` misses.
- A-counted `rules_v3` detects the same number of events as exact-rate arm A in both families, with no event missed by one and caught by the other.

### Per event type (mixed family)

Detected and typed are shares of events; delay is hours to the first alert, median.

| | A | A-counted v2 | A-counted v3 | B v2 | B v3 |
|---|---:|---:|---:|---:|---:|
| interference drift: detected / typed | 0.83 / 0.54 | 0.88 / 0.21 | 0.83 / 0.54 | 0.88 / 0.23 | 0.78 / 0.54 |
| congestion | 1.00 / 0.91 | 0.60 / 0.06 | 1.00 / 0.91 | 0.69 / 0.08 | 0.95 / 0.78 |
| coverage hole | 1.00 / 0.85 | 0.46 / 0.03 | 1.00 / 0.80 | 0.49 / 0.09 | 0.89 / 0.60 |
| step change | 1.00 / 0.80 | 0.50 / 0.01 | 1.00 / 0.81 | 0.46 / 0.03 | 0.71 / 0.48 |
| handover cluster | 1.00 / 0.96 | 1.00 / 0.96 | 1.00 / 0.98 | 1.00 / 0.98 | 0.99 / 0.94 |
| delay: drift | 81.5 | 79 | 81.5 | 79.5 | 78.5 |
| delay: congestion | 72.5 | 168.5 | 72.5 | 144.5 | 76 |
| delay: coverage hole | 13 | never | 13 | never | 21 |
| delay: step change | 22 | 146.5 | 21 | never | 37.5 |
| delay: handover cluster | 9 | 8 | 11 | 5 | 14 |

Weakest point in A-counted: 5G coverage holes typed (NR family) fall from 0.97 on exact rates to 0.57. It is the one mark `rules_v3` misses there, and the plan named it as the likely one.

## 3. Events the guard loses

`rules_v2` alerts so often on counted data that being "detected" can be chance. So every event was also scored on the same cells and hours of the healthy dataset of its seed.

| Share of event windows on the worklist | with the event | same cells, no event |
|---|---:|---:|
| A-counted v2 | 0.34 | 0.044 |
| A-counted v3 | 0.67 | 0.003 |
| B v2 | 0.34 | 0.074 |
| B v3 | 0.52 | 0.007 |

Events `rules_v2` lists and `rules_v3` does not:

- **A-counted: 5**, all interference drift, injected severity 0.18 or less. Exact-rate arm A does not detect any of the 5 either, so they are not a loss against what the rules can do with clean data.
- **B: 21** (mixed 20, NR 1): 10 drift, 6 step change, 3 coverage hole, 1 handover cluster, 1 congestion. In 20 of them `rules_v2` listed the event more often than the same cells without it, so there was real signal. 7 still alert under `rules_v3` but stay in the watch stage; 14 raise no alert. Over the same data `rules_v3` adds 64 mixed and 31 NR events net.

The condition for looking at thresholds (the guard alone loses real events) is therefore met in arm B.

## 4. Slow reaction to failure bursts

Handover clusters are the failure bursts on counted rates. Delay to first alert, hours, median / 90th percentile:

| Traffic of the target cells (median users) | A | A-counted v3 | B v2 | B v3 |
|---|---:|---:|---:|---:|
| low (17) | 10 / 15 | 11 / 25 | 5 / 11 | 17 / 29 |
| middle (20) | 10 / 13 | 11 / 17 | 7 / 9 | 11 / 22 |
| high (25) | 9 / 11 | 10 / 15 | 5 / 14 | 15 / 39 |
| all | 9 / 15 | 11 / 17 | 5 / 11 | 14 / 31 |

- **Against exact rates** (A-counted v3, same events): 2 h slower at the median; 7 of 80 events are more than 6 h slower.
- **Arm B is slower, and high traffic does not protect it.** Its 90th percentile there is 39 h, against 11 h for arm A. Arm B's events are not arm A's (lower failure rate, shorter), so this is not a like-for-like comparison.
- `rules_v2`'s short delays in B are not real speed: its chance of having a handover-cluster cell on the worklist with no event is 0.84.
- One cluster is never alerted in B (seed 8, `handover_cluster_01`: failure rate 0.24 on two relations per cell). Its cell-level handover deviate rises only to about 1 to 1.7, under the flag threshold of 3.
- The three traffic groups span only 17 to 25 median users, so these data do not test very high volume.

## 5. Thresholds tried

Each variant changes `rules_v3` only in memory. None is in `config/`.

| Variant | A rows that differ from v2 | A marks | A-counted marks | B marks | B lost events got back (of 21) | B healthy false /100 | B mixed precision |
|---|---:|---:|---:|---:|---:|---:|---:|
| `rules_v3` | 0 | 41 | 40 | 25 | - | 4.67 | 0.74 |
| alert threshold 0.10 | 662 | 38 | 37 | 25 | 2 | 4.89 | 0.74 |
| alert threshold 0.08 | 2880 | 37 | 37 | 25 | 4 | 5.40 | 0.72 |
| watch 3 windows | 586 | 39 | 38 | 25 | 1 | 5.10 | 0.71 |
| watch 2 windows | 1099 | 41 | 40 | 26 | 2 | 5.64 | 0.69 |
| 0.10 and watch 2 | 1729 | 38 | 37 | 26 | 4 | 5.85 | 0.69 |

Why none is adopted:

- **Every variant breaks A1** (identical detections on arm A, blocking), because the threshold applies with or without attempt counts.
- The most any gets back is 4 of 21. None changes the handover-cluster 90th percentile in B (31 h) or alerts the missed cluster.
- All raise healthy false episodes in B.

**Not tried:** the hourly flag threshold (3 sigma, `flags.threshold`) and the guard's constants. The plan fixes the guard's constants. `flags.threshold` lives in `config/features.yaml`, which is frozen and shared with `rules_v2`; a separate value for `rules_v3` would need new code and a change to the plan. It is the setting the slow and missed handover clusters point to.

## 6. Predictions in the plan, checked on seeds 1-10

These are not results: the predictions are about seeds 2001-2030.

| Prediction | Seeds 1-10 |
|---|---|
| A-counted healthy false about 20 → 1 to 2.5 | 21.08 → 1.22 |
| A-counted passes at least 33 of 41 | 40 |
| B healthy false 4 to 8, at most half of v2 (B1) | 4.67 |
| B low-density precision 0.15 to 0.35, at least double v2 (B2) | 0.20 |
| B mixed precision 0.5 to 0.75 | 0.74 |
| B passes 17 to 24 of 41 | 25 (above the range) |
| every B mark v2 passes, v3 passes (B3) | holds |

## 7. For the protocol

- The 12 slow regression cases (`RAN_FULL_REGRESSION=1`, `tests/test_guard_regression.py`) must pass at the freeze commit before any validation run.
- The sleep, update and environment precautions of Milestone 7 apply.
