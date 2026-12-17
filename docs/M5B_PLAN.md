# Milestone 5b plan: detector fixes, NR faults, cross-technology checks

For review. No code until approved, and the marks below are proposals until they are committed as
`docs/M5B_PROTOCOL.md`. Evidence for the fixes is in [`M5_DIAGNOSIS.md`](M5_DIAGNOSIS.md).

## Scope

### A. Fixes the diagnosis supports (`rules_v2`)

`rules_v1` stays in the repository unchanged, so the two can be compared on the same datasets.

1. **UL interference evidence from afternoon hours.** Replace the 72h all-hours median with the
   12:00-18:00 median over 7 days, with the 72h afternoon median at a higher threshold as a fast
   path. In alerting, the drift gate and the pending rule. Two new causal features.
2. **Persistence for unexplained alerts.** An alert with no match score >= 0.5 is stored with
   status `watch` and reaches the worklist from its N-th consecutive window, N = 3 or 4, fixed
   before validation. An alert that matches a type goes to the worklist as today.
3. **Handover gate on isolated relation failure.** Failures on one or two relations, the cell's
   other relations healthy, radio healthy. PCI conflict becomes support and appears in the evidence
   string when present; its absence is stated ("no PCI change on record").
4. **Holiday clause.** Does not apply to a cell whose longest run of bad hours has reached about
   16h.

Not proposed, because the diagnosis does not support it: a separate NR alert threshold, night
contrast for drift, lower thresholds to chase drift events under 2 dB, any change based on target
load.

### B. Simulator work (before any NR rule is written)

1. UE transmit power responds to UL noise and path loss under power control, with physics tests.
   Today `ue_tx_power_avg_dbm` is independent noise, so the NR duct signature in the spec cannot be
   detected.
2. `interference_drift` and `coverage_hole` on NR cells through the existing injectors, with
   `ss_rsrp_avg`, `sgnb_addition_sr` and `scg_drop_rate` responding to the coverage loss.
3. Co-sited events: one duct applied to LTE TDD and n78 cells of the same site with shared weather.
4. **Handover decoys**: relation failures that are not a PCI problem, (i) one relation failing
   because the target-side cell has a coverage hole, (ii) a site-wide X2 fault hitting all
   relations towards one site. Without these, fix A3 is validated on data where it cannot fail.

### C. NR rules and cross-technology checks

1. NR variants of drift (UL BLER, UE tx power) and coverage hole (SCG drops, SgNB addition) in
   `rules_v2.yaml`.
2. `also_affects` for co-sited detections on both technologies.
3. An NR-only fault leaves the LTE anchor off the worklist; FDD cells at a ducted site stay off.
4. An LTE-only fault on an anchor cell: the NR cell stays off the worklist unless it has alert
   evidence of its own. To be written into DECISIONS.
5. NR false alarms: test whether the noisier common mode of small NR area groups is the cause
   (seeds 1-10, pooled against per-area median). Change it only if the test says so.

## Data

| Scenario file | Contents per dataset | Tuning | Validation, once |
|---|---|---|---|
| `m4_mixed` (unchanged) | 40 LTE faults, stadiums, holidays | 1-10 | 101-110 |
| `m5b_nr` (new) | 6 NR ducts (3 co-sited with an LTE TDD duct), 6 NR coverage holes, 6 handover decoys | 1-10 | 101-110 |
| `m5_healthy` (unchanged) | no events | 1-10 | 101-110 |
| `m5_low` (unchanged) | 5 LTE faults | 1-10 | 101-110 |

40 validation datasets, about 3.5 hours to build and score. NR ducts are drawn from coastal n78
cells with at least 4 dB effective interference; the scarcest tuning seed has 6, the median has 11.
Seeds 11-20 are not used. Seeds 1001-1030 stay locked.

## Proposed marks

All on seeds 101-110, one run of the frozen code, point estimate decides, intervals reported.
"Measured" is `rules_v1` plus fixes A1-A4 on seeds 1-10, in-sample; marks are set with room for
that optimism and for seed-to-seed variation (about +-0.35 on a false-episode rate over 10
datasets).

### False episodes

| Dataset | Metric | Mark | v1, seeds 1-10 | Measured |
|---|---|---|---|---|
| Healthy | false episodes /100 cells/week | **<= 1.30** | 1.92 | 0.97 |
| Healthy, NR cells | false episodes /100 cells/week | **<= 2.00** | 2.83 | 1.49 |
| Low density | false episodes /100 cells/week | **<= 1.30** | 1.98 | 0.95 |
| Low density | episode precision | **>= 0.45** | 0.40 | 0.57 |
| Mixed | false episodes /100 cells/week | <= 1.50 | 1.78 | 1.06 |
| Mixed | episode precision | >= 0.85 | 0.88 | 0.92 |

Milestone 5 set the healthy mark at 1.0. I propose 1.3: the fixes reach 0.97 in-sample, and a mark
equal to the in-sample number is close to a coin flip on new seeds.

### LTE faults (`m4_mixed`)

| Type | Detected | Typed | Median delay to alert | Median time to worklist | Measured |
|---|---|---|---|---|---|
| Step change | >= 0.90 | >= 0.75 | <= 24h | <= 60h | 1.00 / 0.80 / 22h / ~45h |
| Coverage hole | >= 0.95 | >= 0.80 | <= 24h | <= 54h | 1.00 / 0.85 / 14h / ~40h |
| Handover cluster | >= 0.85 | **>= 0.90** | <= 24h | <= 42h | 1.00 / 0.99 / 9h / ~29h |
| Congestion | >= 0.90 | >= 0.80 | <= 96h | | 1.00 / 0.91 / 75h |
| Drift, events >= 2 dB effective | **>= 0.90** | | <= 96h (all events) | | 0.95 / 80h |
| Drift, events >= 4 dB effective | | **>= 0.75** | | | 0.84 |

Time to worklist is new, because fix A2 could otherwise buy precision with latency that no mark
sees. The drift marks change denominator: detection is judged from 2 dB and typing from 4 dB, the
levels below which the diagnosis finds nothing to detect or type. Detection and typing over all
drift events are still reported next to them (0.81 and 0.54 today).

Unchanged from Milestone 5: precision@10 >= 0.80, stadium events kept off >= 0.90, holiday cells on
the worklist <= 1%, date-matched placebo.

### NR and cross-technology (`m5b_nr`)

No in-sample numbers exist yet. These are set below the LTE equivalents, and are frozen with the
protocol before NR tuning starts.

| Check | Mark |
|---|---|
| NR duct: detected / typed / median delay | >= 0.85 / >= 0.60 / <= 120h |
| NR coverage hole: detected / typed / median delay | >= 0.90 / >= 0.70 / <= 36h |
| Co-sited ducts where both technologies are detected and each lists the other in `also_affects` | >= 0.70 |
| NR-only faults where the LTE anchor goes on the worklist | <= 10% |
| FDD cells at a ducted site that go on the worklist | <= 5% |
| Handover decoys typed as `handover_cluster` | <= 15% |

## Order of work

1. Commit `docs/M5B_PROTOCOL.md` with the marks and definitions.
2. Simulator changes (B), with physics tests. Regression test: existing LTE datasets are
   byte-identical for the same seed.
3. Scenario file `m5b_nr`, evaluation code for the new metrics.
4. Fixes A1-A4 and NR rules C, tests first, tuned on seeds 1-10.
5. Freeze rules, features and evaluation in one commit. Report seeds 1-10, including any mark that
   already misses, before touching 101-110.
6. One run on 101-110. Commit the output unmodified.
7. Notebook, README, DECISIONS, report, stop. Milestone 6 is not started.

## Three decisions in this plan that are yours

1. **A3 reverses part of your Milestone 5 instruction** that the handover rule require a PCI
   conflict. The data says that requirement is the whole handover miss. If you want to keep it, A3
   drops out and the handover typed mark goes back to what it can reach, about 0.65.
2. **A2 trades time for precision.** Unexplained faults reach the worklist about 12h later. N = 3
   instead of 4 is milder: healthy 1.11 instead of 0.97.
3. **The drift marks change denominator** (from 2 dB and 4 dB effective). This uses ground truth to
   define which events count, which is legitimate for a mark but is easier than Milestone 5's. The
   alternative is to keep all-event marks at levels the data allows: detected >= 0.75, typed >= 0.45.
