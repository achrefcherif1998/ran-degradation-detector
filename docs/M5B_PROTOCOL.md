# Milestone 5b: acceptance marks and how they are computed

Written and committed before any Milestone 5b simulator change, feature, rule or threshold was
written or tuned. The marks were approved with [`M5B_PLAN.md`](M5B_PLAN.md) and its amendments
(fast path and per-type time to worklist, NR power control, byte-identity, routine PCI conflicts).
After this commit they do not move; a miss is reported as a miss.

The state before 5b is tagged `m5-validated`.

## Data and splits

| Scenario file | Contents per dataset | Tuning | Validation, once |
|---|---|---|---|
| `m4_mixed` (unchanged) | 40 LTE faults, stadiums, holidays | 1-10 | 101-110 |
| `m5b_nr` (new) | 6 NR ducts (3 of them co-sited with an LTE TDD duct), 6 NR coverage holes, 6 handover decoys (3 target-side coverage holes, 3 X2 faults) | 1-10 | 101-110 |
| `m5_healthy` (unchanged) | no events | 1-10 | 101-110 |
| `m5_low` (unchanged) | 5 LTE faults | 1-10 | 101-110 |

Events in `m5b_nr` do not share cells. If a seed's topology has too few eligible cells for an event
type, that dataset gets as many as fit; event counts are reported and rates are over the events
that exist. NR ducts are drawn only from coastal n78 cells with at least 4 dB effective
interference at the drawn peak.

Seeds 11-20 are not used. Seeds 1001-1030 stay locked until Milestone 7.

Order of events:

1. Simulator, features, rules and evaluation code are written and tested. Everything that is
   fitted to data (ramps, weights, gates, the fast-path definition, N) is fitted on seeds 1-10.
2. Features, `config/rules_v2.yaml` and the evaluation code are frozen in a commit, and the results
   on seeds 1-10 are recorded, including any mark that already misses there.
3. One run of the frozen code on seeds 101-110 of all four scenario files. Its results are the
   results. A run that crashes before producing metrics may be repeated with the crash fixed and
   nothing else changed, and the report says so.

No dataset, feature table or detector output is built for seeds 101-110 before step 3. What has
touched these seeds before: unit tests generate change logs for seeds 51-129, which includes their
topologies. No KPI features or detector output.

## The system under test

`rules_v2` with the static features switched off. Every mark applies to this configuration.
`rules_v1` is run unchanged on the same validation datasets and reported next to it, without marks.

## Alert states

An alert has one of three statuses, and independently may be *hidden* by the benign guard:

- `cause_pending`: estimated time since onset under 24h (as in Milestone 5).
- `watch`: not pending, no match score >= 0.5, the alert is a *weak single-KPI* alert, and it has
  lasted fewer than N consecutive window ends. N is 3 or 4, fixed at the freeze.
- `typed`: everything else.

A **worklist alert** is an alert with status `typed` that is not hidden.

**Fast path.** An alert with a large multi-KPI shift (several KPIs beyond about 5 sigma in the same
hours) is never put in `watch`. Persistence applies only to weak single-KPI alerts. The exact
feature and thresholds that separate the two are fitted on seeds 1-10 and frozen in step 2; they
use only data available at the window end.

## Definitions

Window ends, event activity, cell-window classes, episodes, episode precision, false episodes per
100 cells per week, Detected, Typed, precision@10, stadium events, holiday cells and the
date-matched placebo are exactly as in [`M5_PROTOCOL.md`](M5_PROTOCOL.md), with "worklist alert"
as defined above. In addition:

- **Delay to alert.** Hours from onset to the first window end at which the event is active and any
  ground-truth cell has an unhidden alert, `cause_pending` and `watch` included. Infinite if none.
- **Time to worklist.** Hours from onset to the first window end at which the event is active and
  any ground-truth cell has a worklist alert. Infinite if none. The median is over all events of
  the type, undetected ones included.
- **Effective dB** of a drift event: the largest UL noise rise injected on its cell, which is
  ground-truth `severity` x 20 dB. Events "from 2 dB" have effective dB >= 2.
- **NR duct / NR coverage hole**: events of type `interference_drift` / `coverage_hole` on NR cells
  in `m5b_nr`. Detected, Typed and Delay as above.
- **Co-sited pair**: an NR duct and an LTE TDD duct injected on cells of one site with shared
  weather. A pair *is linked* if at some window end at which both events are active, the NR cell
  and the LTE cell both have a worklist alert (so each lists the other in `also_affects`).
  Denominator: all co-sited pairs.
- **NR-only fault**: an NR coverage hole, or an NR duct that is not part of a co-sited pair. Its
  *anchor goes on the worklist* if the NR cell's `anchor_lte_cell` has a worklist alert at any
  window end with `onset < t <= end`. Anchors touched by another injected event are left out of
  numerator and denominator.
- **FDD cell at a ducted site**: an FDD cell, LTE or NR, at the site of a duct target, touched by no
  injected event. It goes on the worklist if it has a worklist alert at any window end at which a
  duct at its site is active.
- **Handover decoy**: a set of relation failures that is not a PCI problem. It is *typed as
  handover* if any source cell of a failing relation, or the decoy's own cell, has a worklist alert
  with `score__handover_cluster` >= 0.5 at any window end with `onset < t <= end`. Denominator: all
  decoys. The two kinds are also reported separately.
- **Routine PCI conflict.** Over the cell-windows of the healthy validation datasets in which no
  relation of the cell is failing: the number of cell-windows whose alert, status or
  `score__handover_cluster` changes when a PCI conflict is switched on for the cell.

## Marks

All on seeds 101-110, pooled, `rules_v2`, static features off. Each mark passes or misses on its
point estimate. 95% bootstrap intervals are reported and do not change the verdict.

### False episodes

| Dataset | Metric | Mark |
|---|---|---|
| `m5_healthy` | false episodes per 100 cells per week | <= 1.30 |
| `m5_healthy`, NR cells | false episodes per 100 cells per week | <= 2.00 |
| `m5_low` | false episodes per 100 cells per week | <= 1.30 |
| `m5_low` | episode precision | >= 0.45 |
| `m4_mixed` | false episodes per 100 cells per week | <= 1.50 |
| `m4_mixed` | episode precision | >= 0.85 |

### LTE faults, `m4_mixed`

| Type | Detected | Typed | Median delay to alert | Median time to worklist | v1 time to worklist, seeds 1-10 |
|---|---|---|---|---|---|
| `step_change` | >= 0.90 | >= 0.75 | <= 24h | **<= 42h** | 33h |
| `coverage_hole` | >= 0.95 | >= 0.80 | <= 24h | **<= 36h** | 27h |
| `handover_cluster` | >= 0.85 | >= 0.90 | <= 24h | **<= 36h** | 27h |
| `congestion` | >= 0.90 | >= 0.80 | <= 96h | **<= 96h** | 75h |
| `interference_drift`, all events | reported | reported | <= 96h | **<= 132h** | 99h |
| `interference_drift`, from 2 dB effective | >= 0.90 | | | | |
| `interference_drift`, from 4 dB effective | | >= 0.75 | | | |

The time-to-worklist marks are set here, before tuning, from `rules_v1` on seeds 1-10 (last column)
plus about 9h for step, coverage and handover and more for the two ramped types. They are tighter
than the levels sketched in the plan (60h, 54h, 42h), which assumed no fast path.

### Other worklist marks, `m4_mixed`

| Metric | Mark |
|---|---|
| precision@10 | >= 0.80 |
| Stadium events kept off the worklist | >= 0.90 |
| Cells put on the worklist by a public holiday | <= 1% |
| Date-matched placebo | at or under its permutation limit |

### NR and cross-technology, `m5b_nr`

| Check | Mark |
|---|---|
| NR duct: detected | >= 0.85 |
| NR duct: typed | >= 0.60 |
| NR duct: median delay to alert | <= 120h |
| NR coverage hole: detected | >= 0.90 |
| NR coverage hole: typed | >= 0.70 |
| NR coverage hole: median delay to alert | <= 36h |
| Co-sited pairs linked through `also_affects` | >= 0.70 |
| NR-only faults where the LTE anchor goes on the worklist | <= 10% |
| FDD cells at a ducted site that go on the worklist | <= 5% |
| Handover decoys typed as handover | <= 15% |

### Routine PCI conflicts, `m5_healthy`

| Check | Mark |
|---|---|
| Cell-windows whose alert, status or handover score changes with a PCI conflict and no failing relation | 0 |

## Also reported, without marks

- Every metric on tuning seeds 1-10, next to validation, and `rules_v1` next to `rules_v2`.
- Drift detection and typing over all drift events.
- Time to worklist for NR types; share of alerts that pass through `watch`, and how many faults
  take the fast path.
- `watch` and `cause_pending` episodes on false-class cell-windows per 100 cells per week, so that
  false alarms cannot hide in either state.
- Confusion matrices, severity correlation, rates by technology.
