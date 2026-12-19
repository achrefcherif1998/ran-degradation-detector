# Milestone 8 plan: volume-aware guard for rate KPIs (`rules_v3`)

**Approved, with the additions below.** The ML comparison moves to a later milestone. `rules_v2`, its frozen files and every published result stay as they are.

## Approval and additions

The plan was approved with all four recommendations (D1-D4) and these additions, which take precedence over the text below.

1. The M8 protocol states the expected run time (three arms of 120 datasets on seeds 2001-2030, `rules_v2` and `rules_v3` scored on the same datasets) and the sleep, update and environment precautions used for Milestone 7.
2. Arm A-counted gets its own marks, predictions and pass/miss rules, committed in the protocol before any run, like arms A and B.
3. Nothing from COOPER is committed to git beyond a download script and file checksums, and the data is not redistributed. It is treated as research-only until the authors answer about the licence.
4. Every stop point is kept: after the seed guard and attempt columns, after tuning on seeds 1-10 (diagnosis note), at the protocol and freeze (frozen ids), and after the validation run.
5. The 12 slow regression cases (`tests/test_guard_regression.py`, `RAN_FULL_REGRESSION=1`) are run again at the freeze commit, and must pass, before any validation run. The M8 protocol says so.

## Why

Switched on alone on top of the first simulator, **counted rates** raise healthy false episodes from 1.21 to 21.08 per 100 cells per week, and AR(1) noise raises them to 4.41 (`M7_EXPLORATORY.md`, seeds 1-10, in-sample). The mark is 1.30. This makes counted rates the largest single cause found so far. It does not prove they are the whole cause of the arm B failure, which mixes several changes.

## 1. What the detector sees today

| Rate KPI | Cells | Attempts drawn by `v2` per RRC user per hour |
|---|---|---|
| `rrc_setup_sr` | 4G, 5G | 4 |
| `ho_intra_sr`, `ho_inter_sr` | 4G, 5G | 2 |
| `erab_setup_sr`, `erab_drop_rate` | 4G | 4 |
| `volte_cssr`, `volte_drop_rate` | 4G | 1 |
| `sgnb_addition_sr` | 5G | 1 |
| `scg_drop_rate` | 5G | 4 |

`ul_bler` and `srvcc_ratio` are also ratios, but `v2` does not count them; this plan leaves them alone.

**Attempt counts are not stored.** The KPI tables (generator output and Mongo) hold the rates only. `v2` draws `n = max(1, Poisson(k x users))` inside `model_v2.counted` and throws `n` away. The one stored count, `ho_attempts`, is not the denominator of the handover rates. Per-neighbour attempts and successes are stored, and the handover-cluster rule already uses them with a 30-attempt minimum.

**Where the rates reach a decision** (read from the code; how much each path contributes to false alarms has not been measured):

- `ho_intra_sr` and `ho_inter_sr` are flag KPIs, so they can flag a cell-day and become the "primary" KPI behind deviation, step and persistence features.
- Every hourly KPI with a worse direction counts in the "several KPIs at once" hours that let an alert skip the watch wait.
- Window medians of the rates are supporting evidence in the rules; drop rates are also averaged over 6 and 24 hours, unweighted.

### Proposed columns

- `<kpi>_att` for the nine rates, present **only when the `counted` ingredient is on** (all of `v2`). `counted` returns the `n` it already draws, so no random number is added or moved.
- Missing and glitched hours are marked in the new columns as in the others.
- **Regression test:** against the tagged current `master`, `v1` output is byte-identical with no new column; every existing `v2` column, the relation counts and the ground truth are byte-identical; `rate x att` is a whole number; `rules_v2` gives identical features and detections with the new columns present.
- **Two existing tests change** (the plan first said one): `tests/test_m7_explore.py` hashes whole `v2` frames, so it drops `*_att` before hashing and keeps its stored hashes; `tests/test_model_v2.py` compared `v2` with `v1` column for column, so it now compares the columns `v1` has and checks that the only extras are `*_att`.
- **Real counters:** the attempt column is the counter the rate is divided by. In COOPER: `RRC.ConnEstabAtt` for RRC setup and `MM.HoExe{Intra,Inter}FreqReqOut` for handovers. For drop rates it is the number of releases, and for SgNB addition and VoLTE setup the matching attempt counters; exact 3GPP names to be confirmed against TS 32.425 and TS 28.552. The adapter supplies attempts and the rate, never a rate alone when a count exists.

## 2. Guard options

Today's score is a robust z-score against the cell's history. For a success rate near 1 the spread often sits on the floor (0.0007 for RRC setup), so **one failure** looks enormous. With a normal failure probability of 0.003 (illustration, computed, not measured on the data):

| Attempts in the hour | z of one failure, if the spread is on the floor | Binomial deviate of one failure |
|---|---|---|
| 1 | 961 | 2.97 |
| 4 | 238 | 2.51 |
| 10 | 94 | 2.17 |
| 30 | 29 | 1.70 |
| 100 | 6.7 | 1.04 |

*Corrected on 2026-12-19, during deliverable 2: the middle column first left out the factor 1.4826 that the detector applies to the spread, so it read 1424, 353, 139, 43 and 10. The binomial column and the choice of G3 do not change.*

| Option | How | For | Against |
|---|---|---|---|
| G1 skip low-attempt hours | rate is missing below a minimum | simplest | to keep one failure harmless against this floor the minimum would be several hundred attempts, which blanks most hours; at 30 one failure is still 29 |
| G2 sum over a window | failures / attempts over 6, 24 or 72 h | good power for rare failures | slows the step-shaped onset; a 72 h sum replaces the hourly signal the rules use |
| G3 binomial-aware deviation | score the failure count against what the attempts allow | scales with volume by itself; no minimum needed | assumes independent attempts; real counters cluster, so it will still be too confident there |

**Recommendation: G3 for the hourly values, plus G2 only for the existing 6 h and 24 h drop-rate aggregates** (sum failures and attempts, then apply G3).

Fixed from reasoning, before any tuning:

- Baseline failure probability `p0 = (F + 0.5) / (N + 1)`, with `F` and `N` summed over the same history the baseline uses today. The 0.5 is the usual Jeffreys prior, so `p0` is never 0.
- Score = the normal quantile of the mid-p binomial upper tail of the failure count, positive meaning worse, capped at +/-50.
- Zero attempts: the hour is missing. **No minimum-attempts constant.**
- No `_att` column for a KPI: it is scored exactly as `rules_v2` does, and the fallback logs a warning.

Known limit: on a very clean cell (`p0` near 0.0005) a single failure can still pass the flag threshold of 3. A flag needs 3 such hours in a day.

The guard is a switch in `config/rules_v3.yaml`. With it off, every output is byte-identical to today's.

## 3. Data ranges

| Range | Use |
|---|---|
| seeds 1-10, both arms | diagnosis and tuning (in-sample) |
| **seeds 2001-2030** (new, reserved) | one validation run, both arms, `rules_v2` and `rules_v3` on the same datasets |
| seeds 101-110, 1001-1030 | spent; not used |

The seed guard gets the new range, with its own switch and test, before anything else is built. Each arm is 120 datasets (four families x 30).

**Tuning rules.** First measure on seeds 1-10 which of the paths above produces the false alarms. `rules_v3` starts as `rules_v2` plus the guard. Thresholds change only if the guard alone loses real events on seeds 1-10, and every change is listed. The guard's constants above are not tuned.

## 4. Marks and predictions

### Arm A: no regression

On arm A there are no attempt columns, so `rules_v3` **is** `rules_v2` there. Required:

- **A1 (blocking):** identical detections from both rule sets on every arm A dataset.
- **A2:** compared with the committed arm A numbers on seeds 1001-1030 (`M7_RESULTS.md`), each of the 39 marks that passed still passes, and no mark's value is worse than the worse end of its committed interval. Where the interval is a single point, one event of slack.

Because of A1, an A2 failure can only be seed-to-seed variation and will be reported as that. Prediction: the two healthy false-episode marks miss again, and one or more narrow passes (low-density precision 0.470 against 0.45, for example) may flip either way.

**A1 shows nothing about whether the guard loses real events**, since it is never switched on. Hence the next arm.

### Arm A-counted (proposed addition)

The first simulator plus only the `counted` ingredient, which already exists as an exploratory switch: same events as arm A, counted rates, attempt columns. It tests the guard directly. All 41 marks, `rules_v2` and `rules_v3` paired.

Predictions for `rules_v3`: healthy false episodes fall from about 20 to between 1 and 2.5 (mark 1.30: uncertain); 33 or more of 41 marks pass; SgNB-supported 5G coverage-hole typing is the most likely to weaken, since it has the fewest attempts.

### Arm B

**Marks: the same 41, same thresholds.** No looser set is written for arm B. In addition, three statements about the guard, paired on the same data:

| | Statement | Prediction |
|---|---|---|
| B1 | healthy false episodes at most half of `rules_v2` | pass |
| B2 | low-density precision at least double `rules_v2` | pass |
| B3 | every arm B mark `rules_v2` passes, `rules_v3` passes too | uncertain; drift timing is the risk |

| Quantity | `rules_v2` on 1001-1030 | Prediction for `rules_v3` |
|---|---|---|
| healthy false episodes (<= 1.30) | 37.8, miss | 4 to 8, **miss** |
| low-density precision (>= 0.45) | 0.037, miss | 0.15 to 0.35, **miss** |
| mixed precision (>= 0.85) | 0.286, miss | 0.5 to 0.75, **miss** |
| step change, coverage hole, congestion typed | 0.017, 0.046, 0.058 | much higher, still **miss** |
| FDD and anchor cells listed at ducted sites | 0.480, 0.385 | lower, still **miss** |
| handover cluster marks | pass | pass |
| marks passed | 13 of 41 | **17 to 24** |

**Autocorrelated noise is expected to keep arm B failing.** AR(1) alone gives 4.41 false episodes, more than three times the mark, and the guard does nothing about it. These predictions are judgement, not calculation.

## 5. Dependency on COOPER

COOPER **has** attempt counts, but only for the 12 standalone cells and only for RRC setup, UE context setup and handovers (`COOPER_FEASIBILITY.md`). So `rules_v3` acts there on `rrc_setup_sr`, `erab_setup_sr` (with context setup as a stand-in), `ho_intra_sr` and `ho_inter_sr`. On the 72 other cells it has nothing to act on and equals `rules_v2`. RRC attempts on the 12 cells are high (median 317 per hour), so the visible difference is likely to be in handovers (median 6 and 11).

## Deliverables and stop points

1. Seed guard for 2001-2030; attempt columns with the regression test.
2. Guard behind the `rules_v3` switch, tests first; `rules_v2` identical.
3. Tuning on seeds 1-10, with a diagnosis note. **Stop for review.**
4. M8 protocol and frozen ids. **Stop for approval.**
5. Validation run, then arm C. **Stop with the results.**

Changing `src/ran_detect` means the Milestone 7 harness will refuse to run on new code. That is intended: its results reproduce from their run commit.

## Decisions for you

| | Decision | Recommendation |
|---|---|---|
| D1 | Add arm A-counted | yes: without it nothing tests the guard against real events on the first simulator |
| D2 | Guard: G3 plus summed aggregates | yes |
| D3 | Reserve seeds 2001-2030 | yes |
| D4 | Run arm C at all, given empty labels and unclear licence | yes, as a small descriptive arm; ask the authors about the licence first |

## Joint section: order of work (identical in `COOPER_FEASIBILITY.md` and `M8_PLAN.md`)

Nothing below starts without approval.

1. **Approve** both documents and the decisions listed in `M8_PLAN.md`.
2. **Build** the attempt-count columns, `rules_v3` and its tests. `rules_v2` output must stay identical.
3. **Tune** on seeds 1-10 only (in-sample).
4. **Write the M8 protocol:** marks, predictions, and the arm C checks and report layout.
5. **Freeze** `rules_v3`: commit, tag, and record the git object ids of `src/ran_detect`, the rule and feature configs and the COOPER adapter, with the COOPER file checksums. This happens **before any detector run on COOPER**.
6. **One validation run** on seeds 2001-2030.
7. **One arm C run** on COOPER: `rules_v2` and `rules_v3` side by side, with the checks already written.
8. **Report**, then update the README.

Rules for both runs:

- **No tuning on COOPER**, and no change to the adapter after its output has been seen. A crash may be fixed if the fix changes no score; the reason is recorded and the run repeated.
- **If marks miss,** they are published as misses next to `rules_v2` on the same data. Nothing is retuned and re-run on 2001-2030, which is then spent. A further attempt needs a new reserved range and approval.
- **If arm C shows nothing useful** (few alerts, or only `unexplained` ones), that is reported as the finding.
- **Disclosure:** this feasibility study read COOPER's values, including how many attempts its counters have, before `rules_v3` was designed. No detector has been run on it.

**README wording to add after the run** (brackets filled with the results, whatever they are):

> `rules_v3` adds a guard for low-volume rate KPIs. It was designed **after** `rules_v2` failed on arm B, so arm B's failure is not an unseen test of it. It was tuned on seeds 1-10 and validated once on fresh seeds 2001-2030: arm A [n] of 41 marks, arm B [n] of 41. On COOPER, a public synthetic dataset without fault labels, only descriptive results are possible.
