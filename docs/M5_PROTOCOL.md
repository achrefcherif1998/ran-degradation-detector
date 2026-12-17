# Milestone 5: acceptance marks and how they are computed

Written and committed before any rule, threshold or weight was tuned, and before any Milestone 5
feature was computed on any dataset. The marks were approved with the Milestone 5 plan and its
amendments. After this commit they do not move; a miss is reported as a miss.

## Data and splits

| Use | Scenario file | Seeds |
|---|---|---|
| Tuning `config/rules_v1.yaml` | `config/scenarios/m4_mixed.yaml` | 1-10 |
| Validation, the marks below | `config/scenarios/m4_mixed.yaml` | 11-20 |
| Healthy-only, one mark below | `config/scenarios/m5_healthy.yaml` | 1-10 |
| Low density, reported without marks | `config/scenarios/m5_low.yaml` (one event of each fault type, 5 events) | 11-20 |
| Second validation range, reserved | to be decided if it is ever needed | 101-110 |
| Held out until Milestone 7 | not touched | 1001-1030 |

Order of events:

1. Features, rules code and evaluation code are written and tested. Rules, thresholds and weights
   are tuned on seeds 1-10 of `m4_mixed` only.
2. Features, both rule configurations and the evaluation code are frozen in a commit.
3. One run of the frozen code on validation seeds 11-20, the healthy datasets and the low-density
   datasets. Its results are the results. A run that crashes before producing metrics may be
   repeated with the crash fixed and nothing else changed, and the report says so.
4. Seeds 101-110 are used only if rules, features, thresholds or these definitions change after
   the run in step 3. At that point seeds 11-20 have become development data.

No feature table is built for `m4_mixed` or `m5_low` on seeds 11-20 before step 3, and no healthy
dataset is scored before step 3. What has touched these seeds before: unit tests generate
topologies for seeds 0-19 and change logs for seeds 0-20 and 51-129 (so including 101-110). No
KPI features or detector output. The healthy datasets share their topologies with the tuning
datasets; they are not used in tuning.

## The system under test

`rules_v1` with the static features (`static__duplex_tdd`, `static__facing_sea`,
`static__area_coastal`) switched off. **Every mark applies to this configuration.** The
configuration with them on is frozen at the same time, run on the same validation data and
reported as a bonus. It cannot turn a miss into a pass.

## Definitions

Window ends are 6 hours apart, from day 24 00:00 to day 42 00:00 (73 per dataset). An event is
active at window end `t` if `onset < t <= end`, with `onset` and `end` from ground truth.
Degradation events are the five fault types; stadium events and public holidays are benign.

**Alert.** A cell and window end at which the detector raises a detection. An alert is either
`cause_pending` (estimated time since onset under 24h) or typed, and is *hidden* if
`benign_likelihood` is at or above the configured cut-off.

**Worklist alert.** An alert that is neither pending nor hidden.

**Cell-window classes**, for scoring worklist alerts:

- *true*: the cell is a ground-truth cell of a degradation event active at `t`.
- *neutral*: not true, and the cell is a ground-truth cell of a degradation event with
  `end < t <= end + 72h`, or a spill cell (including the other cell of a PCI confusion) of a
  degradation event with `onset < t <= end + 72h`.
- *false*: everything else, including benign events and a faulty cell before its onset.

**Episode.** A maximal run of consecutive window ends with a worklist alert on one cell. An
episode is true if any of its windows is true, otherwise false if any of its windows is false,
otherwise neutral.

**Episode precision.** True episodes / (true + false episodes), pooled over seeds.

**False episodes per 100 cells per week.** 100 x false episodes / cell-weeks, pooled over seeds,
where cell-weeks is the number of false-class cell-windows / 28. All cells count, LTE and NR; the
two technologies are also reported separately.

**Detected.** At least one ground-truth cell of the event has a worklist alert at some window end
at which the event is active. Recall is over all events of the type.

**Typed.** At the event's last window end (the last one with `t <= end`), at least one
ground-truth cell has a worklist alert, and, taking for each type the median match score over the
ground-truth cells with a worklist alert there: the true type's score is >= 0.5 **and** no
incompatible type's score is >= 0.5. Compatible pairs, in either direction:
`step_change` with `coverage_hole`, and `step_change` with `handover_cluster`. Every other pair of
types is incompatible. The denominator is all events of the type, detected or not.

**Delay.** Hours from onset to the first window end at which the event is active and any
ground-truth cell has an unhidden alert, pending included. An event with no such window has
infinite delay and stays in the median.

**Time to typed** (reported, no mark). Hours from onset to the first window end at which the event
is active and the Typed condition holds there. Events never typed have infinite time and stay in
the median.

**Multi-label confusion matrix** (reported, no mark). Rows are the true type, including the two
benign types; columns are the five types plus "no worklist alert". An entry is the share of the
row's events whose median match score for that column, computed as for Typed, is >= 0.5 at the
event's last window end. Rows need not sum to 1.

**precision@10.** At day 28 00:00 and day 35 00:00 of each dataset, the worklist alerts at that
window end are ranked by severity, cells that are neutral there are removed, and precision is the
share of true cells among the first 10 (among all, if fewer than 10; 0 if none). The metric is the
mean over both days and all seeds. Day 42 is not used: every event has ended by then.

**Stadium event kept off the worklist.** No ground-truth cell of the event has a worklist alert at
any window end with `onset < t <= end + 72h`.

**Cells put on the worklist by a public holiday.** Among cells of the holiday's technology that no
other event touches (ground-truth or spill), the share with a worklist episode *starting* at a
window end with `onset < t <= end + 24h`. Pooled over holidays and seeds.

## Marks

On validation seeds 11-20, `m4_mixed`, pooled.

| Type | Detected | Typed | Median delay |
|---|---|---|---|
| `step_change` | >= 0.90 | >= 0.75 | <= 24h |
| `coverage_hole` | >= 0.95 | >= 0.80 | <= 24h |
| `handover_cluster` | >= 0.85 | >= 0.80 | <= 24h |
| `interference_drift` | >= 0.90 | >= 0.80 | <= 96h |
| `congestion` | >= 0.90 | >= 0.80 | <= 96h |

| Worklist | Mark |
|---|---|
| Episode precision | >= 0.80 |
| False episodes per 100 cells per week | <= 2.0 |
| precision@10 | >= 0.80 |
| Stadium events kept off the worklist | >= 0.90 |
| Cells put on the worklist by a public holiday | <= 1% |
| Date-matched placebo (below) | at or under its permutation limit |

On the healthy-only datasets, seeds 1-10:

| Healthy | Mark |
|---|---|
| False episodes per 100 cells per week | <= 1.0 |

Each mark passes or misses on its point estimate. 95% bootstrap intervals are reported next to it
and do not change the verdict: 1000 resamples, of events within type for recall, typed, delay and
stadium events, and of datasets for the other rates.

### Date-matched placebo

At each event's last window end, the event is replaced by one LTE cell of the same dataset that no
event touches, drawn with seed 0, keeping the event's type. For the three comparisons of Milestone
4 (congestion vs drift; step-shaped vs gradual; degradation vs benign; public holidays left out)
and six values (severity and the five match scores), the AUC between the two classes is computed:
18 statistics. Labels are permuted 1000 times, only among rows with the same window-end timestamp.
The check passes if the number of statistics outside their own 95% permutation band is at or below
the 95th percentile of that same count under the permutations. The count for 30 further draws of
the healthy cells is reported and does not change the verdict.

## Also reported, without marks

- Every mark's metric on tuning seeds 1-10, next to validation.
- By event age 6h, 24h, 72h (first window end at or after `onset + age`) and at the last window:
  share of ground-truth cells with an unhidden alert and share pending, next to the alert rate on
  date-matched negatives: cells of the same technology and dataset that no event touches, at the
  same window end.
- False episodes and precision on the low-density datasets.
- Pending alert episodes on false-class cell-windows per 100 cells per week, so that false alarms
  cannot hide in the pending state.
- NR separately. `m4_mixed` injects no NR faults, so NR can only contribute false alarms.
- Spearman correlation of severity with injected severity.
- Feature-building time per seed and where it goes.
