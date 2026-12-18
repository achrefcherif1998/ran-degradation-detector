# Milestone 7 protocol: held-out evaluation on seeds 1001-1030

Committed before the second simulator model is built and before anything is generated for seeds
1001-1030. The plan is [`M7_PLAN.md`](M7_PLAN.md), approved with its four recommended choices.
After approval the marks, predictions and rules below do not move. A change needs a dated
amendment, approved before the run; nothing changes after the run has started except as section 6
allows.

## 1. Questions and arms

| Arm | Simulator | Event parameters | Question |
|---|---|---|---|
| A | `v1`, as in Milestone 5b | as in Milestone 5b | Does `rules_v2` hold on unseen datasets? |
| B | `v2` (section 4) | wider ranges (section 4) | Does it hold when traffic and noise change shape? |

**What arm B does and does not test.** Arm B tests traffic and noise shape, not different physics:
both models share the KPI relationships and the same author. The same sentence goes in the README
with the results.

Each arm has four dataset families (`m4_mixed`, `m5b_nr`, `m5_healthy`, `m5_low`) on seeds
1001-1030: 120 datasets per arm, 240 in all. All data is synthetic.

**What has touched these seeds before.** Unit tests of the guard build a dataset description with
seed 1001 and call the check itself; evaluation-guard tests use made-up frames labelled 1001.
Some tests use numbers from this range as per-cell noise seeds, with another dataset seed. No
topology, KPI dataset, feature table or detector output has been built for dataset seeds 1001-1030.

## 2. Frozen files

Git object ids at commit `bce4b665b24340ac53ef20cb7a6dd748d02236c1` (`master`). The run compares
the working files with them and refuses to start on any difference or on a dirty tree.

| Path | Object id |
|---|---|
| `src/ran_detect` (tree) | `b008edc0dfd649c7521b55aabbfabfd381367f1d` |
| `config/rules_v2.yaml` | `118710310fffc6d5a4edca32e95909a01da27064` |
| `config/rules_v1.yaml` | `549e1356b821bbf2534e828eb35c939599f936aa` |
| `config/baseline.yaml` | `0a8e3a36b238a7e5ee8080d3061ed982051a85d6` |
| `config/features.yaml` | `2e2b3851c2b10718f8b0923f7d813429d9325c3b` |
| `config/topology.yaml` | `6c56ba3eb28d64259e8e27940e180a495c215816` |
| `config/scenarios/m4_mixed.yaml` | `e6b7f63568aeeb0ebc9abf720e27665cfda30e16` |
| `config/scenarios/m5b_nr.yaml` | `7b71ae5f9e699e89b3692ed696e6df9581a8d98f` |
| `config/scenarios/m5_healthy.yaml` | `be8d07096e8b84a7e94e5128c938f51282e15c25` |
| `config/scenarios/m5_low.yaml` | `ffa053c103c2a8afdb2f8be59d3db647120c0692` |
| `src/ran_eval/build.py` | `6505530270f3f7e9cf7dbc1437e2f641ec0dfe8e` |
| `src/ran_eval/feature_dataset.py` | `f8ac591d8eccd25e3143c204a5046e0e020c21ce` |
| `src/ran_eval/detection.py` | `4a747fdc5d1e9df4970ecf3090a755bab8705bf7` |
| `src/ran_eval/detection_m5b.py` | `d90b124676dd627bdf681d42c792056359415eaf` |
| `src/ran_eval/m5b.py` | `67257d82e2307e1fe6fbff0794952ca394cb100c` |

`src/ran_sim` (tree `a819285dec4e9fbe0c7b48633e9ff4a5d61020f5`) changes before the run, only to add
`v2`. Its `v1` output must stay byte-identical: feature and truth tables of all four families on
seeds 1-10, built at `bce4b66` and again at the run commit.

New files are added before the run and fixed by the **run commit**: the harness, the `v2` code and
the scenario files under `config/scenarios/m7/`. The output file records the run commit, these
object ids and the installed package versions.

**Scenario copies.** A crowded topology can fail to place an event (seed 109 did). Arm A therefore
reads `config/scenarios/m7/a/`: copies of the four frozen files with `allow_fewer: true` added to
every event and no other difference. Where all events fit they resolve identically; this is checked
on seeds 1-10. Arm B reads `config/scenarios/m7/b/`, which also sets `model: v2`. Event counts are
reported, and rates are over the events that exist. The two arms never share a cache.

## 3. System under test

`rules_v2` with static features off; every mark applies to it. `rules_v1` is scored on the same
datasets and reported next to it, without marks.

## 4. The second model, `v2`

Selected by `model: v2` in the dataset block. Topology, KPI relationships, injectors, change log,
missing samples (0.5%) and counter glitches (0.2%) are those of `v1`.

**Daily load shape.** For hour of day `h`, with `g(c, s) = exp(-d^2 / (2 s^2))` and `d` the distance
from `h` to `c` around the 24 h clock:

- weekday: `0.35 + 0.65 g(11, 2.5) + 0.85 g(21, 2.5) + 0.35 g(15, 4)`
- weekend: `0.45 + 0.75 g(19, 5)`, then the area's weekend factor as in `v1`
- each is scaled so that its daily mean equals the daily mean of the area's `v1` shape
- each cell is shifted by a constant drawn uniformly from -2 to +2 h, seeded by dataset seed and
  cell name

**Noise.**

- The hourly Gaussian noise on load, RSRP, DL SINR and the UL noise floor is Student-t with 4
  degrees of freedom, divided by sqrt(2) so the standard deviation is that of `v1`. The slow path
  loss drift is unchanged.
- The load and UL noise floor series are AR(1) with coefficient 0.6 and t innovations, scaled to
  the same stationary standard deviation.
- The shared day-to-day load factor has standard deviation 6% (3% in `v1`), clipped to 0.8-1.2.

**Counted rates.** The smooth `v1` value, injected failures included, becomes a probability `p`;
the reported rate is `Binomial(n, p) / n` with `n = max(1, Poisson(k x RRC users))`:

| Rate | k |
|---|---|
| RRC setup, E-RAB setup, E-RAB drop, SCG drop | 4 |
| handover success (intra, inter) | 2 |
| VoLTE setup, VoLTE drop, SgNB addition | 1 |

UL BLER stays smooth. Per-relation handover counts are already binomial in `v1`; in `v2` the
hour's attempts are `Poisson(RRC users)` instead of uniform 0-99, and successes are drawn from the
smooth probability, not from the counted cell rate.

**Event ranges.** Uniform as in `v1` (integers where both ends are integers). Anything not listed is
unchanged, including start days, start hours, counts, eligibility and `min_effective_db` 4.0.

| Event | Parameter | A | B |
|---|---|---|---|
| interference drift (LTE and NR) | duration, days | 9-12 | 7-14 |
| | ramp, days | 3-8 | 2-10 |
| | peak, dB | 12-16 | 8-16 |
| handover cluster | duration, days | 5-8 | 3-8 |
| | failure rate | 0.25-0.40 | 0.15-0.40 |
| coverage hole (LTE and NR) | duration, days | 5-8 | 3-8 |
| | extra downtilt, deg | 4-7 | 3-7 |
| | RSRP loss, dB | 8-12 | 5-12 |
| congestion | duration, days | 9-12 | 7-14 |
| | ramp, days | 3-8 | 2-10 |
| | peak load multiplier | 1.7-2.2 | 1.4-2.2 |
| step change | duration, days | 5-8 | 3-8 |
| | transmit power, dB | -10 to -6 | -10 to -3 |
| stadium spike | peak load multiplier | 2.2-3.0 | 1.8-3.5 |
| public holiday | load factor | 0.55-0.70 | 0.45-0.80 |
| handover decoy | duration, days | 5-8 | 3-8 |
| | failure rate | 0.25-0.40 | 0.15-0.40 |
| | RSRP loss, dB (target-side hole) | 8-12 | 5-12 |

**Kept unseen by the detector.** `v2` is checked only by simulator tests on seeds 1-3 (shapes,
moments, ranges, the correlations of spec section 7). No feature, rule or detector output is
computed on `v2` data before the run, except that the arm B rehearsal executes the pipeline and
prints only "completed" or a traceback. It writes no metric or table that can be read afterwards,
and a test enforces this. No `v2` definition is changed because of detector behaviour.

## 5. Marks

Definitions are those of [`M5B_PROTOCOL.md`](M5B_PROTOCOL.md) (and through it
[`M5_PROTOCOL.md`](M5_PROTOCOL.md)). **Each arm is marked on the same 41 thresholds, unchanged.**

| Group | Marks |
|---|---|
| False episodes | `m5_healthy` <= 1.30; `m5_healthy` NR cells <= 2.00; `m5_low` <= 1.30; `m5_low` precision >= 0.45; `m4_mixed` <= 1.50; `m4_mixed` precision >= 0.85 |
| `step_change` | detected >= 0.90; typed >= 0.75; delay <= 24h; to worklist <= 42h |
| `coverage_hole` | detected >= 0.95; typed >= 0.80; delay <= 24h; to worklist <= 36h |
| `handover_cluster` | detected >= 0.85; typed >= 0.90; delay <= 24h; to worklist <= 36h |
| `congestion` | detected >= 0.90; typed >= 0.80; delay <= 96h; to worklist <= 96h |
| `interference_drift` | delay <= 96h; to worklist <= 132h; detected from 2 dB effective >= 0.90; typed from 4 dB effective >= 0.75 |
| Other worklist | precision@10 >= 0.80; stadium events kept off >= 0.90; cells listed by a holiday <= 1%; date-matched placebo within its permutation limit |
| NR duct | detected >= 0.85; typed >= 0.60; delay <= 120h |
| NR coverage hole | detected >= 0.90; typed >= 0.70; delay <= 36h |
| Cross-technology | co-sited pairs linked >= 0.70; anchors of NR-only faults listed <= 10%; FDD cells at ducted sites listed <= 5%; handover decoys typed as handover <= 15% |
| Routine PCI conflicts | cell-windows changed by a PCI conflict with no failing relation = 0 |

- Pass or miss is on the point estimate, pooled over the 30 datasets of the family.
- Each mark has a 95% interval: 1000 bootstrap draws of the 30 datasets with replacement, seed 0,
  percentiles without interpolation. A pass or miss whose interval contains the threshold is
  labelled narrow. The placebo and the PCI count get no interval.

**Reported without marks**, per arm: drift detection and typing over all events and by effective
dB; the confusion between target-side coverage holes and handover, X2 decoys separately; confusion
matrices; the share of worklist rows that match no type; false episodes in `watch` and
`cause_pending`; reliability curve and Brier score of the match score (descriptive, nothing
fitted); everything for `rules_v1`.

## 6. The run

1. Build `v2`, the scenario copies and the harness, with tests. Rehearse on seeds 1-10: arm A in
   full, arm B completion only. Save the sha256 of every arm A output (feature, truth, scored and
   event tables as CSV, and the metrics JSON, for both rule sets): the **reference**.
2. Commit. This is the run commit.
3. Run once with `RAN_ALLOW_HELDOUT_SEEDS=1`.

**Staging.** Each dataset's results are written once to `results/m7/staging/<arm>/`, through a
temporary file and a rename, with the frozen object ids, the run commit and the sha256 of each
file. A staged file is never overwritten. Resume is allowed only if all frozen object ids are
identical, and it skips finished datasets. No metric is computed until all 240 datasets are staged,
and staged tables are not opened by hand. Then `docs/m7/heldout.json` is written once, with both
arms; the run refuses if it exists. It is committed unmodified before any analysis.

**A crash inside frozen code** (section 2, and the `v2` code and scenario files of the run commit).
Only a change that alters no behaviour is allowed: memory, paths, file handling or parallelism.
Anything that gives the failing input a value or a path it did not have, such as a default, a skip
or a filter, is a change of behaviour. An allowed change needs:

- every arm A output on seeds 1-10 byte-identical to the reference, before and after;
- its reason, diff and new object ids recorded in an amendment and in the output file.

Because the object ids have changed, staging is not resumed: the old staging directory is kept and
all datasets are built again, and every dataset finished before must reproduce its sha256.

**Anything else counts as the run's result.** A dataset family of an arm that did not complete for
all 30 seeds is reported as not completed, with the traceback. Its marks are listed as "not
obtained" and do not count as passed. No metric is computed on a partial family. Families that did
complete are marked as usual.

**A crash outside frozen code** (harness reading, writing, scheduling or reporting) may be fixed if
the arm A rehearsal outputs stay byte-identical; the reason is recorded, and resume follows the
staging rule.

After `heldout.json` is written there is no rerun.

## 7. Predictions

Written before `v2` exists and before anything is generated for seeds 1001-1030. They are checked
one by one in the report; a wrong prediction is reported as wrong.

| # | Quantity | Arm A | Arm B |
|---|---|---|---|
| P1 | healthy false episodes per 100 cells per week (<= 1.30) | **pass**, between 1.10 and 1.30; low confidence | **miss**: above 1.30 and above A |
| P2 | drift detected from 2 dB (>= 0.90) | **miss**: below 0.90 | **miss**: below 0.90 and below A |
| P3 | drift median delay (<= 96h) | **miss**: above 96h | **miss**: above 96h and longer than A |
| P4 | handover typed (>= 0.90) | **pass** | **miss**: below 0.90 and below A |
| P5 | step median delay (<= 24h) | **miss**: above 24h; low confidence | **miss**: above 24h and not shorter than A |
| P6 | marks passed, of 41 | 36 to 40 | fewer than A, at most 33 |

Why: on seeds 101-110 the healthy rate was 1.26, drift from 2 dB 0.868, drift delay 125.5h, step
delay 25h and handover typed 1.00. Arm B has heavier and correlated noise, counted rates and
weaker events; the handover gate needs an isolated failure rate of about 0.10 to 0.18, so weaker
clusters should be typed less often.

## 8. Reporting

- Every mark with value, interval, pass or miss, for A and B, next to 101-110. The headline gives
  each arm's count; arms are never pooled.
- A miss stays a miss: no retuning, rerun, changed definition or subset offered in place of the
  marked quantity.
- For each miss: how far, whether the interval contains the threshold, and whether it also missed
  on 101-110. Explanations found afterwards are labelled exploratory.
- If arm B fails broadly, the conclusion is that `rules_v2` is specific to the first simulator.
- Seeds 1001-1030 are then spent. README, `DECISIONS.md`, the dashboard labels and the published
  evaluation runs are updated; no dashboard dataset is generated from them.

## 9. Stress tests and ablations

After `heldout.json` is committed, on seeds 1-10, and **labelled in-sample** wherever they appear:
overlapping events, 2x noise, 5% missing data, shorter warm-up, an inland duct as a hard negative;
without common-mode removal, without part-of-day features. They are descriptive, carry no marks and
cannot change the held-out result. Calibration fitting and rules versus ML are not in this
milestone.

## Amendments

### 1, 2026-12-18 (before anything was built or run)

Approved with the protocol. No mark or prediction changes.

- **Clipping.** `v2` clips RSRP, SINR, the UL noise floor, users and PRB utilisation as `v1` does.
  Rates: the probability `p` is the `v1` value with `v1`'s own limits and injected failures, and
  the counted rate `Binomial(n, p) / n` lies in [0, 1]. `v1`'s narrow limits (for example a setup
  success of at least 0.9) are not applied to the count, which would remove the counting noise the
  model is meant to have. Simulator tests on seeds 1-3 check: no value outside these limits, no
  value equal to the -9999 glitch sentinel except injected glitches, and NaN only at the missing
  samples (0.5%), the same hours as in `v1`. Simulator checks only; no detector output on `v2`.
- **The machine.** The run is not started on a machine that will sleep. An interrupted run resumes
  under the staging rule of section 6.
