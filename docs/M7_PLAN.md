# Milestone 7 plan: held-out evaluation

For approval. No code until approved. **Seeds 1001-1030 are not generated, loaded or looked at until
`docs/M7_PROTOCOL.md` is committed and approved.** `rules_v2` is frozen.

## What is being asked

1. Does `rules_v2` hold on 30 datasets nobody has seen, from the simulator it was built on?
2. Does it hold when the traffic and noise model changes?

One run answers both. Answering them together on one changed simulator would not say which of the
two caused a miss, so the run has two arms on the same seeds 1001-1030:

| Arm | Simulator | Event parameters | Answers |
|---|---|---|---|
| A | current (`v1`) | as in Milestone 5b | sampling: was 101-110 lucky or unlucky? |
| B | second traffic and noise model (`v2`) | shifted ranges (spec section 9) | generalisation beyond the first simulator |

Each arm: `m4_mixed`, `m5b_nr`, `m5_healthy`, `m5_low` x 30 seeds, 120 datasets per arm, 240 in all.

## Frozen

`config/rules_v2.yaml`, `config/baseline.yaml`, `config/features.yaml` and everything under
`src/ran_detect/`. The protocol records the commit and a hash of each. The run refuses to start if
any differs or the tree is dirty. The simulator's `config/topology.yaml` and the four scenario
files are hashed too. `rules_v1` is scored alongside for comparison, as before.

## The second model (`v2`)

Built as a switch in the generator; `v1` output stays byte-identical (regression test against the
current commit, as in 5b). Relationships between KPIs (load, SINR, throughput, the NR power
control) stay; what changes is the shape of traffic and noise:

| | `v1` | `v2` |
|---|---|---|
| Diurnal shape | one profile per area type | two-peak weekday (late morning, late evening), flatter weekend, per-cell phase shift of up to +-2h |
| Noise distribution | Gaussian | Student-t with 4 degrees of freedom, scaled to the same standard deviation |
| Noise in time | independent hours (path loss aside) | autocorrelated (AR(1), 0.6) on the UL noise floor and load |
| Day-to-day load | 3% shared factor | 6% |
| Rates (drop, setup, handover) | smooth ratios | counted: binomial over the hour's attempts, so quiet cells are noisy |
| Event ranges | 5b | durations and magnitudes drawn from wider ranges that include weaker events |

The exact distributions and ranges go in the protocol.

**How `v2` is kept unseen by the detector.** It is checked only with simulator tests on seeds 1-3
(physics, ranges, the correlations in spec section 7). No feature, rule or detector output is
computed on `v2` data before the run. The harness rehearsal for arm B reports only "completed" or
the traceback; it writes no metrics, and the code enforces that.

## Marks, committed before the run

- **Arm A:** the 41 marks of `docs/M5B_PROTOCOL.md`, unchanged.
- **Arm B:** the same 41 thresholds. They are not adjusted for the harder model, because nothing
  justifies a particular adjustment without looking. I expect misses in arm B.
- Predictions, written into the protocol so they can be checked: step delay and drift delay miss
  again in A; the healthy false-episode mark (1.26 against 1.30 on 101-110) is a coin flip.
- Pass or miss is on the point estimate, as before. Every mark is reported with a 95% interval
  (bootstrap over datasets), and a pass whose interval crosses the threshold is labelled narrow.
- Reported without marks: drift over all events and by effective dB, the confusion between
  target-side coverage holes and handover, the share of worklist rows that match no type, and
  calibration.

## One run

1. Commit `docs/M7_PROTOCOL.md` with marks, predictions, hashes and the miss rules. **Stop for
   approval.**
2. Build `v2` and the harness; simulator tests; rehearsals on seeds 1-10 (arm A in full, arm B
   completion only).
3. Run once with `RAN_ALLOW_HELDOUT_SEEDS=1`. The output file is written once; the run refuses if
   it exists. Commit it unmodified before any analysis.
4. A crash before any metric may be fixed if the fix does not touch frozen files; the fix and the
   reason are recorded. Every scenario event gets `allow_fewer` beforehand, so placement cannot
   crash the run (the seed 109 problem). After the first metric is written there is no rerun.

About 240 datasets at roughly 190 s each (measured in Compose), so 3-4 hours at 4 workers.

## Calibration

**Descriptive only** (recommended): reliability curve and Brier score of the match score on both
arms, labelled as such, with no fit and no mark. Spec section 8 asks for isotonic regression. If
you want it, it is fitted on seeds 1-10 and tested on a new range, 201-230, reserved in the
protocol before fitting; it changes no score, status or worklist.

## If marks miss

- Every mark is listed with value, interval, pass or miss, per arm, next to 101-110. The headline
  states the count of each arm, A and B, never a pooled number.
- A miss stays a miss: no retuning, no rerun, no changed definition, no subset offered in place of
  the marked quantity.
- For each miss: how far, whether the interval contains the threshold, and whether it also missed
  on 101-110.
- Any explanation found afterwards is labelled exploratory and is a hypothesis for a later
  version, which would need a new validation range.
- If arm B fails broadly, the conclusion reported is that `rules_v2` is specific to the first
  simulator. None of this says anything about a real network; all data is synthetic.
- README, `DECISIONS.md` and the dashboard are updated with the result; 1001-1030 are marked spent.

## Decisions for you

1. **Two arms** (recommended) or only the combined harder test of spec section 9. Two arms double
   the run and make a miss attributable.
2. **Calibration:** descriptive (recommended), or isotonic with seeds 201-230.
3. **Stress tests and ablations** (spec section 9: overlaps, 2x noise, 5% missing data, shorter
   warm-up, inland duct; without common-mode removal, without part-of-day features). Recommended:
   descriptive, on seeds 1-10, after the held-out run, so they cannot influence it. The
   alternative is leaving them out.
4. **Rules versus ML** (`ml_v1`, spec sections 8-9). Recommended: not in this milestone. It needs
   its own training and validation ranges and would compete for attention with the one run that
   cannot be repeated.

## After the run

Publish both arms to the dashboard, labelled "1001-1030 held-out (spent)" with the arm, update the
seed-range labels, write the report. No dashboard dataset is generated from the held-out seeds.
