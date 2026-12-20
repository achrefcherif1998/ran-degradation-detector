# Milestone 8 protocol: validation of `rules_v3` on seeds 2001-2030

Committed before anything is generated for seeds 2001-2030 and before any detector run on COOPER. The plan is [`M8_PLAN.md`](M8_PLAN.md), the tuning note [`M8_TUNING.md`](M8_TUNING.md). After approval the marks, predictions and rules below do not move. A change needs a dated amendment, approved before the run; nothing changes after the run has started except as section 8 allows.

Nothing is frozen or run until this document is approved.

## 1. System under test

`rules_v3` is `rules_v2` plus the volume-aware guard (`src/ran_detect/guard.py`), exactly as committed at `8ec53d4`, and nothing else changed: every weight, ramp, gate and threshold in `config/rules_v3.yaml` is that of `config/rules_v2.yaml`. Static features are off.

`rules_v2` is scored on the same datasets as `rules_v3` and reported next to it. `rules_v1` is not part of this run.

**No threshold variant was adopted.** Five variants of the alert threshold and watch wait were tried on seeds 1-10 ([`M8_TUNING.md`](M8_TUNING.md), section 5):

| Variant | Arm A rows changed | Arm A marks | Arm B lost events got back (of 21) | Arm B healthy false /100 |
|---|---:|---:|---:|---:|
| none (`rules_v3`) | 0 | 41 | - | 4.67 |
| alert threshold 0.10 | 662 | 38 | 2 | 4.89 |
| alert threshold 0.08 | 2880 | 37 | 4 | 5.40 |
| watch 3 windows | 586 | 39 | 1 | 5.10 |
| watch 2 windows | 1099 | 41 | 2 | 5.64 |
| 0.10 and watch 2 | 1729 | 38 | 4 | 5.85 |

Every variant changes arm A detections, because a threshold applies with or without attempt counts, so every one breaks A1. The most any gets back is 4 of 21, and all raise healthy false episodes in arm B. The hourly flag threshold (`flags.threshold` in `config/features.yaml`, shared with `rules_v2`) and the guard's constants were not tried.

## 2. Arms and data

| Arm | Data | What it tests |
|---|---|---|
| A | model `v1`, scenario files `config/scenarios/m7/a/` | no regression: `rules_v3` has no attempt counts to act on |
| A-counted | arm A with the `counted` ingredient only | the guard against real events: the same injected events as arm A, counted rates |
| B | model `v2`, scenario files `config/scenarios/m7/b/` | the guard on the model `rules_v2` failed on |

Each arm has four families (`m4_mixed`, `m5b_nr`, `m5_healthy`, `m5_low`) on seeds 2001-2030: 120 datasets per arm, **360 in all**. All data is synthetic. The arms are never pooled.

A-counted is the arm A scenario with `ingredients: [counted]` set by the harness, as `ran_eval.m8_tune.spec_for` does. The harness checks that its ground truth equals arm A's for every dataset (it does on all 40 datasets of seeds 1-10) and stops if not.

Each dataset gets two feature tables from the same generated KPIs: guard off, scored by `rules_v2`, and guard on, scored by `rules_v3`.

**What has touched these seeds.** Tests of the seed guard call the check itself with 2001, 2015 and 2030, and confirm that generation refuses them. No topology, KPI dataset, feature table or detector output has been built for dataset seeds 2001-2030.

## 3. Marks and pass rules

### The 41 marks

The 41 marks and definitions of Milestone 7 ([`M7_PROTOCOL.md`](M7_PROTOCOL.md), section 5), unchanged, on each arm separately, for `rules_v3`. `rules_v2` is marked on the same data and shown next to it.

- Pass or miss is on the point estimate, pooled over the 30 datasets of the family.
- 95% intervals: 1000 bootstrap draws of the 30 datasets with replacement, seed 0, percentiles without interpolation. A pass or miss whose interval contains the threshold is labelled narrow. The placebo and the PCI count get no interval.
- A family that did not complete is "not obtained" and does not count as passed.

### Arm A: no regression

- **A1 (blocking).** On every one of the 120 arm A datasets, the scored tables of `rules_v2` and `rules_v3` are equal at every window end (status, alert, visibility and every type score; only the scorer's name differs). If any differs, `rules_v3` is **not accepted**, whatever its marks: the result is published as a failure and nothing is retuned or re-run.
- **A2 (not blocking).** Against the committed arm A values on seeds 1001-1030 ([`M7_RESULTS.md`](M7_RESULTS.md)): each of the 39 marks that passed there still passes, and no mark's value is worse than the worse end of its committed interval.
  - Where the interval is a single point, one event of slack: for a share, the value with one more event counted in its favour is not worse than the point; for a median delay, the median with the single worst event left out is not worse than the point.
  - The placebo and the PCI count have no interval: they must pass.
  - Because of A1, an A2 failure can only be seed-to-seed variation and is reported as that.

### Arm A-counted

Same 41 marks, same pass rule, `rules_v2` next to `rules_v3`. Its predictions are P-AC1 to P-AC4 in section 4. It has no blocking condition. Events `rules_v2` lists and `rules_v3` does not are reported by type, against the healthy twin of the same cells and hours (section 5).

### Arm B

Same 41 marks, same pass rule, no looser set. Three statements about the guard, paired on the same datasets:

| | Statement |
|---|---|
| B1 | healthy false episodes per 100 cells per week (`m5_healthy`) under `rules_v3` are at most half of `rules_v2` |
| B2 | low-density precision (`m5_low`) under `rules_v3` is at least double `rules_v2` |
| B3 | every arm B mark `rules_v2` passes, `rules_v3` passes too |

## 4. Predictions

Written from the plan and the in-sample numbers, before anything exists for seeds 2001-2030. The predictions here replace those of the plan as what is judged; the plan's are shown in the report for comparison.

### How much the in-sample numbers are discounted

- **In-sample optimism.** The guard's constants were fixed from reasoning and no threshold was changed, so little was fitted. But `rules_v2`, on which `rules_v3` rests, was tuned on seeds 1-10 of arm A: there it passed 41 of 41, and 39 on unseen seeds 1001-1030. Its healthy false rate went from 1.21 to 1.43.
- **The guard was designed after seeing seeds 1-10**, and after `rules_v2` failed arm B. Its design answers the failure seen there.
- **Against a large discount:** `rules_v2` on arm B, never tuned on it, gave nearly the same numbers on seeds 1-10 (healthy false 38.47, 12 marks) and on 1001-1030 (37.77, 13 marks).

So the ranges are centred a little below the in-sample counts and widened downwards.

### Marks passed

| # | Quantity | Prediction | In-sample (seeds 1-10) |
|---|---|---|---|
| P-A1 | arm A marks passed | 38 to 40 | 41 |
| P-AC1 | arm A-counted marks passed | **35 to 39** | 40 |
| P-B1 | arm B marks passed | **19 to 26** | 25 |

A-counted is set below the suggested 36 to 40 for one reason: 40 needs both exact-rate healthy false-episode marks (`healthy` and `low`, <= 1.30) to pass. In-sample A-counted gives 1.22 and 1.24, beside arm A's 1.21 and 1.22, and arm A then gave 1.43 and 1.42 on unseen seeds: both missed. Expect the same here. Also near their threshold in-sample: coverage hole typed (0.80 against 0.80), low-density precision (0.51 against 0.45) and step change delay (21h against 24h).

For arm B, 19 to 26 is kept as suggested. Passes near their threshold in-sample: coverage hole delay (21h against 24h) and time to worklist (34h against 36h), handover typed (0.94 against 0.90), drift detected from 2 dB (0.95 against 0.90). Near misses that could pass: congestion typed (0.775 against 0.80), holiday share (0.0102 against 0.01).

### Quantities

| # | Quantity | Prediction | In-sample |
|---|---|---|---|
| P-AC2 | healthy false episodes, A-counted | falls from about 20 to 1.1 to 1.7; **more likely miss than pass** (<= 1.30) | 21.08 → 1.22 |
| P-AC3 | 5G coverage hole typed (`nr/typed__coverage_hole`, >= 0.70), A-counted | weaker than on exact rates: 0.45 to 0.70, **miss** | 0.57 (exact rates 0.97) |
| P-AC4 | events detected, A-counted against arm A | within 3% in the mixed and NR families | equal |
| P-B2 | healthy false episodes, B (<= 1.30) | 4 to 6, **miss** | 4.67 |
| P-B3 | low-density precision, B (>= 0.45) | 0.15 to 0.27, **miss** | 0.20 |
| P-B4 | mixed precision, B (>= 0.85) | 0.63 to 0.77, **miss** | 0.74 |
| P-B5 | step change typed and coverage hole typed, B | above 0.3 and 0.4, both **miss** | 0.48, 0.60 |
| P-B6 | handover cluster: detected and typed marks, B | pass; typed is the closer of the two | 0.99, 0.94 |
| B1 | | pass | 4.67 against 38.47 |
| B2 | | pass | 0.20 against 0.04 |
| B3 | | holds, with low confidence; handover typed is the likeliest way to fail | holds |

**Delay marks may miss.** Stated in advance: on A-counted and arm B, the delay and time-to-worklist marks, those of handover clusters included, may miss. The guard reacts more slowly to failures on few attempts: in-sample, the median handover-cluster delay goes from 9h (arm A) to 11h (A-counted) and 14h (arm B).

**5G coverage hole typing** is expected to be weaker on A-counted than on arm A (P-AC3): these cells have the fewest attempts.

A prediction is right only if every part of it holds. Each is judged in the report, and a wrong one is reported as wrong.

## 5. Reported without marks

### The delay tail of handover clusters

For each arm, for `rules_v2` and `rules_v3`, over the handover-cluster events of the 30 `m4_mixed` datasets:

- delay to first alert: median and 90th percentile (nearest-rank; an event never alerted counts as infinite);
- the share of events never alerted;
- the same per traffic tertile of the events, by the mean `rrc_users_avg` of the target cells over the whole dataset, with each tertile's median users.

**These data do not test very high volume.** In-sample the three traffic groups span only 17 to 25 median users. No statement about very high volume will be made from this run.

In-sample, for comparison (delay, hours, median / 90th percentile):

| Traffic (median users) | A | A-counted v3 | B v2 | B v3 |
|---|---:|---:|---:|---:|
| low (17) | 10 / 15 | 11 / 25 | 5 / 11 | 17 / 29 |
| middle (20) | 10 / 13 | 11 / 17 | 7 / 9 | 11 / 22 |
| high (25) | 9 / 11 | 10 / 15 | 5 / 14 | 15 / 39 |
| all | 9 / 15 | 11 / 17 | 5 / 11 | 14 / 31 |
| never alerted, of 80 | 0 | 0 | 0 | 1 |

`rules_v2`'s short delays in arm B are largely chance: it lists a handover-cluster cell with no event 0.84 of the time.

### Also without marks, per arm

- events `rules_v2` lists and `rules_v3` does not, and the reverse, by type, each with its share of worklist windows against the same cells and hours of the healthy dataset of its seed;
- which KPI and path raise the false episodes;
- per type: detected, typed, median delay; confusion matrices; share of worklist rows matching no type; false episodes in `watch` and `cause_pending`.

## 6. Frozen files and the freeze commit

### Ids that exist now

Git object ids at `8ec53d4`. They must be the same at the freeze commit; a difference needs an amendment before the freeze.

| Path | Object id |
|---|---|
| `src/ran_detect` (tree, with `guard.py`) | `a7549695cc28b8bf2ea7af333b939c8f8e797971` |
| `src/ran_detect/guard.py` | `9491b5a399f585af60050696984046051699ec9c` |
| `src/ran_sim` (tree) | `91e8647d205b8357098730effc36d5fe2d8000b3` |
| `config/rules_v3.yaml` | `f6910a1c7901c181a65fd6433044d1f4721d118f` |
| `config/rules_v2.yaml` | `118710310fffc6d5a4edca32e95909a01da27064` |
| `config/baseline.yaml` | `0a8e3a36b238a7e5ee8080d3061ed982051a85d6` |
| `config/features.yaml` | `2e2b3851c2b10718f8b0923f7d813429d9325c3b` |
| `config/topology.yaml` | `6c56ba3eb28d64259e8e27940e180a495c215816` |
| `config/scenarios/m7` (tree, arms A and B) | `b2432858f96a12e0ec99f9e51b6fdf6868a3f322` |
| `config/scenarios/m4_mixed.yaml` | `e6b7f63568aeeb0ebc9abf720e27665cfda30e16` |
| `config/scenarios/m5b_nr.yaml` | `7b71ae5f9e699e89b3692ed696e6df9581a8d98f` |
| `config/scenarios/m5_healthy.yaml` | `be8d07096e8b84a7e94e5128c938f51282e15c25` |
| `config/scenarios/m5_low.yaml` | `ffa053c103c2a8afdb2f8be59d3db647120c0692` |
| `src/ran_eval/build.py` | `6505530270f3f7e9cf7dbc1437e2f641ec0dfe8e` |
| `src/ran_eval/feature_dataset.py` | `f8ac591d8eccd25e3143c204a5046e0e020c21ce` |
| `src/ran_eval/detection.py` | `4a747fdc5d1e9df4970ecf3090a755bab8705bf7` |
| `src/ran_eval/detection_m5b.py` | `d90b124676dd627bdf681d42c792056359415eaf` |
| `src/ran_eval/m5b.py` | `67257d82e2307e1fe6fbff0794952ca394cb100c` |
| `src/ran_eval/m7.py` (statistics, bootstrap, mark table) | `c6f48f907f1887d3db7e9c3b7cd4ab8372a1e13f` |
| `src/ran_eval/publish.py` (event rows, calibration) | `369d4ac7657d37076fcdf78963f07d770405dfa8` |

### Ids that do not exist yet

Added after approval and before the freeze, each with tests:

- the validation harness `src/ran_eval/m8.py` and the report writer `src/ran_eval/m8_report.py`;
- the COOPER adapter `src/ran_eval/cooper.py`;
- the COOPER download script and its checksum file.

Before the freeze, the harness runs on seeds 1-10 only, and the adapter only on made-up tables. No detector is run on COOPER.

### COOPER files

[`CelfAI/COOPER`](https://huggingface.co/datasets/CelfAI/COOPER), revision `f4c05ebb6a6c94fdc8cd3ba908fd2acf6d086901`. SHA-256:

| File | SHA-256 |
|---|---|
| `dataset/train_data.csv` | `6687a849574ad843bcac34ba4ad00a186bf09284cd0a1ab00b73cc7a368d6767` |
| `dataset/test_data.csv` | `b7cfca869710258d5fd746fbd0c2ae8812603c3a9cd7bad4797bc8b8228b0160` |
| `metadata/topology.csv` | `7ca3a92f13679b7886e2def9e696170d90ae2dce1ce0e00a5c679a9c2583f7da` |
| `metadata/performance_indicators_meanings.csv` | `fc26a56260baf17c33c13c778155ce3b056f427f74c7d9263d3f0c0e0e3a0a2d` |
| `anomaly/train_anomaly_labels.csv` | `68861b101ec3cabe06b17133063e8708e9085a5c5b981294a956f068f94557ad` |
| `anomaly/test_anomaly_labels.csv` | `4293c7e7a0b873fb3bb18bf9a5aa3a8445366371561121eabba7c0e100cbdbef` |

### The freeze

1. Build the files above. The harness rehearses all three arms on seeds 1-10 and must **reproduce the values of `docs/m8/tune.json`** for both rule sets (marks: A 41 and 41, A-counted 14 and 40, B 12 and 25), with A1 holding. It saves the SHA-256 of every output of all three arms: the **reference**.
2. Commit, and tag the **freeze commit** `m8-freeze`.
3. **At that commit, before any validation run:** the full test suite, ruff and mypy, and the **12 slow regression cases** (`RAN_FULL_REGRESSION=1`, `tests/test_guard_regression.py`). All must pass. The only tests allowed to skip are the four in `tests/test_publish.py` that need the Milestone 5b feature caches.
4. Record in `docs/m8/freeze.json`: the freeze commit, every object id above and those of the new files, the installed package versions, and the raw test counts. This file is committed after the freeze commit and changes no frozen path.

The harness refuses to run if `freeze.json` is missing, if any id differs at `HEAD` or in the working tree, or if `src` or `config` has uncommitted changes.

## 7. The run

### Expected run time

360 datasets, two feature tables each.

| Step | Basis | Expected |
|---|---|---|
| Milestone 7, measured | 238 datasets with one table, 6 workers | 5h00 (11:52 to 16:51) |
| Milestone 7, measured | 2 rebuilt datasets and evaluation of 240, 2 rule sets | 54 min |
| Tuning on seeds 1-10, measured | 360 tables, 8 workers, from the file times | 6h20; median about 9 min of one worker per table |
| **This run, build** | 360 datasets x 2 tables = 720 tables, 8 workers | **about 14h** |
| **This run, evaluation** | 1.5 times Milestone 7's | **about 1h30** |

Plan for **15 to 17 hours** in all, so an overnight run and most of the next day. The rehearsal on seeds 1-10 is 240 tables, about 5 hours, before the freeze.

Disk: about 12 GB of staged tables (440 GB free today). The machine has 16 logical processors and 32 GB of RAM; 8 workers, as for the tuning build (Milestone 7 used 6).

### Sleep, update and environment precautions

As in Milestone 7:

- **Power.** Plugged in for the whole run; on battery this PC slows to roughly a third per worker and sleeps after 3 minutes. On mains it sleeps after 5 hours, so sleep is turned off for the run (`powercfg /change standby-timeout-ac 0`, restored afterwards to 300). The user does this; the run does not change settings.
- **Keep-awake.** The run is started through a wrapper that asks Windows to stay awake and logs the start, end and exit code.
- **Own window.** Started from a `.cmd` file in its own window, outside the chat app, with all output to a log. A preflight goes through the same path first and prints the head commit, any frozen differences and the allow flag.
- **Environment.** `PYTHONHASHSEED=0`, one BLAS thread per worker, pinned `numpy`, `pandas` and `scipy`. No disk cleanup while the run is going.

Added for this run:

- **Updates.** Milestone 7 recorded no precaution against a Windows Update restart. Before this run the user pauses Windows updates in Settings.
- **A durable Python environment.** Milestone 7 used one inside a temporary folder. This run uses one outside `%TEMP%`, built before the freeze; the rehearsal and the tests of section 6 run in it.

### Order, staging and output

Run once with `RAN_ALLOW_M8_SEEDS=1`. Each dataset is written once to `results/m8/staging/<arm>/<family>/seed<n>/`, through a temporary folder and a rename, with both feature tables, the ground truth, the frozen ids, the commit and each file's SHA-256. A staged file is never overwritten. The rename is retried a few times with a logged warning (Milestone 7 lost two datasets there; the one traceback kept is a `PermissionError`). Resume is allowed only if every frozen id is identical, and skips finished datasets. **No metric is computed until all 360 are staged**, and staged tables are not opened by hand. Then `docs/m8/validate.json` is written once, with all three arms and both rule sets; the run refuses if it exists. It is committed unmodified before any analysis.

## 8. Crash rules

As in Milestone 7:

- **A crash inside frozen code** (section 6). Only a change that alters no behaviour is allowed: memory, paths, file handling or parallelism. Anything that gives the failing input a value or a path it did not have, such as a default, a skip or a filter, is a change of behaviour. An allowed change needs every rehearsal output of all three arms byte-identical to the reference, and its reason, diff and new ids recorded in an amendment and in the output file. Staging is then not resumed: the old staging folder is kept, all datasets are built again, and every dataset finished before must reproduce its SHA-256.
- **Anything else is the run's result.** A family of an arm that did not complete for all 30 seeds is reported as not completed, with the traceback; its marks are "not obtained". No metric is computed on a partial family.
- **A crash outside frozen code** may be fixed if the rehearsal outputs stay byte-identical; the reason is recorded and resume follows the staging rule.
- After `validate.json` is written there is no rerun. **Misses are published as misses** next to `rules_v2` on the same data. Seeds 2001-2030 are then spent; a further attempt needs a new reserved range and approval.

## 9. Arm C: COOPER, descriptive only

One run, after the validation run, `rules_v2` and `rules_v3` side by side. **COOPER has no usable labels** (both label files are all zeros), so none of the 41 marks applies and nothing here says whether the detector is right.

### Licence

The dataset is tagged `apache-2.0`, its README says it is for research and educational use and leaves the licence section unfinished, and there is no licence file. It is treated as **research only** until the authors answer. **No COOPER data is committed**: the repository holds the download script, the checksums and aggregate results. No hourly or per-row value, and no extract of the data, appears in any committed file or figure. The authors are cited (Sousa et al., "COOPER: An Open Dataset of Synthetic Mobile Network Performance Indicators for Reproducible Research", ICT 2026, doi 10.1109/ICT70370.2026.11594714).

### Adapter choices, fixed here

- Both data files, joined in time order. The download stops on a checksum mismatch.
- `day 01` is a Monday. The other six offsets are reported as a sensitivity check.
- KPI mapping: that of [`COOPER_FEASIBILITY.md`](COOPER_FEASIBILITY.md), section 4. `erab_setup_sr` uses UE context setup as a stand-in. KPIs with no source are all-empty columns.
- Attempt columns for `rrc_setup_sr`, `erab_setup_sr`, `ho_intra_sr`, `ho_inter_sr`. Zero attempts: rate and attempts missing. More successes than attempts: successes capped, the number of such hours reported.
- The 72 non-standalone cells read 0 in every RRC, context and handover counter: treated as not recorded.
- All cells `area_type` urban; static features off.
- A crash may be fixed if the fix changes no score; the reason is recorded. The adapter is not changed after its output has been seen.

### Checks, written before the run

| Check | Expectation |
|---|---|
| C1 | both rule sets complete on all 84 cells |
| C2 | `interference_drift`, `congestion`, `coverage_hole` and `handover_cluster` score 0 everywhere |
| C3 | `rules_v3` equals `rules_v2` on the 72 cells without counters |
| C4 | on the 12 cells with counters, `rules_v3` raises no more alerts than `rules_v2` |

A failed check is reported as failed. With 31 days and the 21-day warm-up there are about 29 window ends per cell, so delay says little.

### Report layout: `docs/COOPER_RESULTS.md`

1. Source, revision, licence caveat, citation.
2. What the adapter did: mapping, all-empty KPIs, capped hours, zero-attempt hours.
3. C1 to C4, pass or fail.
4. Alerts and worklist rows per 100 cells per week, `rules_v2` and `rules_v3`, 12 standalone and 72 non-standalone cells separately. These are not "false" alerts: nobody knows the truth.
5. Types that fire, share `unexplained`, share held back, share hidden as benign.
6. Alerts `rules_v3` adds and removes, with how many attempts were behind each removed one, in bands.
7. Overlap of alerts with system-unavailability hours.
8. Review of every worklist cell if 30 or fewer, otherwise the top 30, against its counters: the reviewer's reading in words, not ground truth.
9. The seven calendar offsets.

If arm C shows nothing useful (few alerts, or only `unexplained`), that is reported as the finding.

**Disclosure.** The feasibility study read COOPER's values, including how many attempts its counters have, before `rules_v3` was designed. No detector has been run on it.

## 10. Reporting

- `docs/M8_RESULTS.md`, written by the report writer from `validate.json`: every mark with value, interval, pass or miss, per arm, `rules_v2` next to `rules_v3`, next to the in-sample values. The headline gives each arm's count. A1 and A2 first; then B1-B3, every prediction of section 4, and section 5.
- A miss stays a miss: no retuning, rerun, changed definition or subset offered in place of a marked quantity. Explanations found afterwards are labelled exploratory.
- Then README, `DECISIONS.md`, the dashboard labels and published evaluation runs.

### README wording to add after the run

Brackets filled with the results, whatever they are:

> `rules_v3` is `rules_v2` plus a guard for low-volume rate KPIs; no weight or threshold differs. The guard was designed **after** `rules_v2` failed on arm B, so arm B's failure is not an unseen test of it. It was examined on seeds 1-10 and validated once on fresh seeds 2001-2030: arm A [n] of 41 marks, arm A with counted rates [n] of 41, arm B [n] of 41. It reacts more slowly to some handover failures (arm B: 90th percentile [n] h, [n]% never alerted), and very high traffic volume was not tested. On COOPER, a public synthetic dataset without fault labels, only descriptive results are possible.

If A1 fails, the first sentence is followed by: "It is not accepted: its detections differed from `rules_v2` where no attempt counts exist."

## Amendments

### 1, 2026-12-20 (protocol approved as committed at `384e891`, with these conditions; nothing built or run yet)

No mark, prediction or pass rule changes.

- **Workers.** The rehearsal on seeds 1-10 measures each worker's peak memory and the machine's free RAM. The worker count of the run is set from that, 8 only if safe, otherwise 6, and is recorded in an amendment at the freeze. This replaces the 8 of section 7.
- **Two sessions.** The run may be split over two sessions under the staging-resume rule of section 7: the same frozen ids, finished datasets are not rebuilt. Windows updates stay paused and sleep stays off throughout, from the start of the first session to the end of the second.
- **Licence answer.** If the COOPER authors have not answered the licence question by the time of the report, the COOPER results say so.
- **Stop at the freeze.** After the freeze commit, its full suite, the 12 slow regression cases and `docs/m8/freeze.json`, work stops for review. No validation run and no detector run on COOPER before the go-ahead.

### 2, 2026-12-20 (at the freeze, after the rehearsal on seeds 1-10; no validation seed generated, no detector run on COOPER)

No mark, prediction, pass rule, rule, feature or threshold changes.

**Rehearsal.** Seeds 1-10, commit `f383094`, 6 workers, outputs in [`m8/rehearsal.json`](m8/rehearsal.json) and [`m8/reference_sha256.txt`](m8/reference_sha256.txt). It reproduced every value of `docs/m8/tune.json` for both rule sets (A 41 and 41, A-counted 14 and 40, B 12 and 25), and A1 held on all 40 datasets. A2, which does not block, failed on two marks on these tuning seeds: `mixed/typed__handover_cluster` 0.963 against 0.966 to 0.996, and `mixed/precision_at_10` 0.985 against 0.989 to 1.000.

**Workers: 6.** It was run with 6, not 8, because only about 7 GiB of RAM was free; a worker's peak does not depend on the count.

| Measured | GiB |
|---|---:|
| Physical memory | 31.6 |
| In use before the run started | 24.0 |
| Peak per worker (working set / commit) | 0.90 / 0.94 |
| Peak of the parent process (working set) | 1.31 |
| Lowest free memory seen during the rehearsal | 0.02 |

Eight workers would need 24.0 + 8 x 0.94 + 4 (reserve) = 35.6 GiB, more than the machine has, so the count is 6. **Six does not meet that reserve either** (33.7 GiB) with the memory as it was, and free memory nearly ran out at least once. So one precaution is added to section 7: before the run the user closes Docker Desktop (its WSL virtual machine held about 15 GiB of commit; the run does not need it) and other large applications, and the preflight records the free memory. A worker that runs out of memory is a crash under section 8.

**Run time.** Measured with 6 workers: 4h38 to build 240 tables, 24 minutes to evaluate, 5h02 in all with the reference hashes. Expected for the run: about 14h to build 720 tables and 1h15 to evaluate, 15 to 16 hours. Staged tables: 3.9 GB in the rehearsal, so about 12 GB.

**Correction to section 5's in-sample table.** It was computed with pandas' `nearest` interpolation, not the nearest-rank percentile that section 5 defines. The harness follows the definition. All-event figures are unchanged; the thirds are, under the definition:

| Traffic (median users) | A | A-counted v3 | B v2 | B v3 |
|---|---:|---:|---:|---:|
| low (17) | 10 / 17 | 11 / 31 | 5 / 11 | 17 / 31 |
| middle (20) | 10 / 16 | 11 / 17 | 7 / 10 | 11 / 23 |
| high (25) | 9 / 13 | 10 / 15 | 5 / 15 | 15 / 40 |
| all | 9 / 15 | 11 / 17 | 5 / 11 | 14 / 31 |
| never alerted, of 80 | 0 | 0 | 0 | 1 |

**Frozen paths.** Beyond the table of section 6 and the files it names as new, the harness also checks `config/cooper_sha256.txt`, `src/ran_eval/separation.py`, `src/ran_eval/m7_report.py`, `src/ran_eval/m8_tune.py` and this protocol.

**Changed after the rehearsal** (commit `b15c75a`): the report writer now prints the rest of section 5 (confusion matrices, rows matching no type, false episodes in `watch` and `cause_pending`), and the COOPER adapter gives alerts and worklist rows per 100 cells per week, as report item 4 asks. Neither file computes a number of the rehearsal or of the validation run.

**Arm C** needs `RAN_ALLOW_COOPER_RUN=1`, matching frozen ids and matching checksums, and refuses a second run.
