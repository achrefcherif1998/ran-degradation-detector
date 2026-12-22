# Design Decisions

## Milestone 0 Decisions
- Repository structure: Docker-first with clear separation of concerns
- Database: MongoDB 7 time-series collections
- Config: Pydantic models for type safety
- Testing: pytest with smoke test
- CI: GitHub Actions lint and tests

## Milestone 1 Decisions
- **Latent Variable Model**: All KPIs derived from shared physical latent variables (users, path loss, noise floor, DL interference, diurnal load) rather than independent sampling. Ensures physically plausible KPI relationships.
- **Vectorization**: NumPy operations across all 1,008 hourly samples at once per cell; no per-row Python loops over the full dataset.
- **Parameter Storage**: All baseline parameters (RSRP/SINR/noise base & std, load factor, diurnal shape, TDD multiplier, coastal interference) in config/topology.yaml.
- **Determinism**: Single seed controls all random processes via `np.random.default_rng(seed)`.
- **Topology Generation**: Exact counts enforced: 40 sites, 200 LTE (120 FDD/80 TDD), 80 NR (20 FDD/60 TDD), collision-free PCIs, NR anchor linkage to same-sector LTE cell.
- **Missing samples & counter glitches**: ~0.5% missing samples + ~0.2% counter glitches (implausible sentinel values) injected for realism.
- **Per-technology columns**: LTE data only has `rsrp_avg`, `erab_*`, `volte_*` and `srvcc_ratio`; NR data only has `ss_rsrp_avg`, `ul_bler`, `sgnb_addition_sr`, `scg_drop_rate`, `ue_tx_power_avg_dbm`. Columns of the other technology are absent, not NaN.
- **Geography**: Coastline, landward border and urban centres are defined in config/topology.yaml. Sites are sampled on land and area type is classified from position: urban within 4 km of a centre, else coastal within 5 km of the coastline, else suburban within 12 km of a centre, else rural. Cells are co-located with their site.
- **facing_sea**: `(1 + cos(azimuth - bearing to the nearest coastline point)) / 2`, so 1 points at the sea, 0.5 is side-on and 0 points inland.
- **No ducting in the healthy baseline**: No KPI depends on `facing_sea`, and coastal cells use the suburban UL noise-floor level. Duct interference comes only from the Milestone 2 injector, on TDD cells.
- **DL interference**: Separate latent variable from UL noise floor.
- **Counter glitch sentinel**: Every KPI in a glitched hour is set to `-9999.0` (`GLITCH_SENTINEL`), which is outside the valid range of all KPIs including SINR and dBm values. Missing samples are NaN (omitted from MongoDB documents). Consumers must drop sentinel rows before computing statistics or baselines.
- **Weekly pattern**: Offered load is multiplied by a per-area `weekend_factor` on Saturday and Sunday and by a per-day factor (sigma 3%) shared by all cells of the area type. The dataset seed drives the shared factor.
- **Inter-cell interference**: DL SINR falls linearly with DL PRB utilization, with the slope set per cell so the within-cell correlation is about -0.3.
- **UL/DL throughput**: Peak UL link rate is 0.21x DL, giving a median user UL throughput of about a quarter of DL.
- **Load calibration**: Per-area `user_scale` and `cell_load_sigma` live in config/topology.yaml. The per-cell load factor is a clipped normal keyed by seed and cell name (a lognormal tail cannot hold busy-hour p90 60-70% and p99 < 85% together). Targets hold on average across seeds; any single seed can fall slightly outside a band, and the distribution test pins seed 120.
- **Path loss variation**: Stationary AR(1) (phi 0.9, std 2 dB), so the warm-up and the scenario window share the same healthy statistics.
- **Uplink KPIs**: UL PRB utilization is DL times a noisy ~0.55 ratio; UL MCS is derived from UL SINR.
- **Volumes**: GB per hour = average Mbps x 0.45.
- **Cell vs user throughput**: Volume is derived from cell throughput (link rate x PRB utilization, rises with load). `user_*_tput_mbps` is link rate x free PRB share (floored at 5%, falls with load), so congestion shows as PRB up and user throughput down.
- **Injection hooks**: `generate_kpi_series` takes `rsrp_offset_db` and `load_multiplier` (scalar or per hour). Injectors should perturb these latent inputs rather than edit output KPIs, so dependent KPIs move together. An RSRP offset reaches DL SINR at 0.5 dB per dB.
- **Scenario schema**: docs/SPEC.md has no scenario schema, so it is defined in `src/ran_sim/scenarios.py` (approved in the Milestone 2 plan). `start_day` is 0-based; ground-truth `end` is exclusive.
- **Interference drift**: Adds `ul_noise_offset_db` = peak_db x facing_sea x exp(-distance_to_coast / inland_decay_km) x ramp envelope x heat(day) x duct profile(hour - jitter(day)). Heat and jitter are regional (shared by all cells of a scenario). Spill cells are the other TDD cells of the same technology at each target's nearest neighbour sites. Severity is peak offset / 20 dB, capped at 1.
- **Congestion**: Multiplies offered load in the configured hours, ramping over `ramp_days`. Severity is peak multiplier - 1, capped at 1.
- **Step change**: `tx_power_offset_db` moves reported RSRP and DL SINR but not the uplink (unlike `rsrp_offset_db`, which is path loss). `bandwidth_factor` scales PRB capacity and peak rates. Severity is max(power loss / 15 dB, 1 - bandwidth_factor), capped at 1.
- **Coverage hole**: RSRP offset and fewer users on the target, a load multiplier on its nearest neighbors (recorded as spill cells). Severity is RSRP loss / 20 dB, capped at 1.
- **Handover cluster**: The target cell is given the PCI of the cell that shares the most neighbor lists with it. Every cell that has both as neighbors fails on those two relations; those source cells are the ground-truth cells. Severity is failure_rate / 0.5, capped at 1.
- **Handover relation counters**: `ho_attempts` is split over a cell's neighbors with weights 1/rank; a relation succeeds at the cell's healthy intra- or inter-frequency success rate minus its injected failure probability. Cell-level `ho_intra_sr`/`ho_inter_sr` drop by the weighted failure probability of their relations.
- **Benign events**: Load multipliers only, labelled `benign_event`. Severity is the size of the load change, so it says how anomalous the event is, not how harmful.
- **change_log has no scenario reference**: The detector reads this collection, so records carry no scenario id or reason.
- **Routine changes**: Every dataset's `change_log` also contains planned changes drawn from the dataset seed (`src/ran_sim/change_log.py`), covering each parameter an injector can log over the same value ranges, hours and revert pattern, including harmless PCI reuse. They have no KPI effect. Without them, having a change-log entry identified the injected cells with 100% precision; `tests/test_change_log.py` bounds this. Rows are stored sorted by time, so order does not separate the two.
- **Baseline windows**: Median per cell, KPI, hour of day and day type over the most recent 21 days in which that cell-hour is not flagged. Only days before the scored day are used.
- **Pooled MAD**: MAD is computed from residuals pooled over +-2 hours and both day types, with small-sample corrections. A MAD per hour x day-type bucket has about 6 samples on weekends and put ~5% of healthy cell-hours beyond 3 sigma (~10% on weekends); pooled, the typical KPI is at ~1%.
- **Deviation sign**: Positive is worse, per `config/baseline.yaml`. Volumes, user counts, `ho_attempts` and VoLTE traffic are `neutral`: raw sign kept, no worse direction.
- **Common mode**: Per-hour median z of the cell's technology and area type, excluding flagged cell-hours. Flags are an input; deciding what to flag belongs to the detector.

- **UL BLER and SCG drop rate**: Both are logistic in SINR (UL SINR for BLER, DL SINR for SCG drops) with damped multiplicative noise. They used to add a fixed amount when DL SINR < 10 dB, RSRP < -95 dBm or PRB > 70%, a 25-30x jump between adjacent 1 dB bins that put 15% of healthy cell-hours beyond 3 sigma. No other column changed. UL BLER now responds to UL interference on NR.

- **No log or logit on drop rates**: Tried for `erab_drop_rate` and `volte_drop_rate`. Healthy cell-hours beyond 3 sigma fell from 2.7% to 1.2% and 2.9% to 1.3%, but the remaining exceedances moved to the better side and recall on a 2x drop-rate increase (40 cells, 3 days) fell from 26% to 2% and 24% to 1%. At a matched 1% false-alarm rate recall was still lower (17% to 9%, 16% to 9%). Both stay untransformed.

## Milestone 4 Decisions
- **Held-out seeds**: Dataset seeds 1001-1030 are the frozen held-out set for the Milestone 7 evaluation. They must not be generated, inspected or evaluated before then. `src/ran_sim/seeds.py` refuses them in topology generation, scenario loading and event-level evaluation unless `RAN_ALLOW_HELDOUT_SEEDS=1` is set; only the final evaluation run should set it. The guard applies to dataset seeds, not per-cell noise seeds.
- **Seeds 21-50 are retired as held-out**: SPEC section 9 originally named them as the test set, but seed 42 was the development seed for Milestones 1-3 and the change-log precision of seeds 21-30 was measured while planning Milestone 4. SPEC section 9 now names the range above, and also carries the date-matched negatives rule for placebo checks and evaluation.
- **Development seeds**: Features were developed on seeds 1-5 and confirmed on seeds 6-10 (`docs/M4_CONFIRMATION_PROTOCOL.md`).
- **Flags for baseline exclusion**: A cell-day is flagged when any of the low-noise KPIs in `config/features.yaml` has at least 3 hours beyond 3 sigma against a baseline frozen at the end of warm-up. A rolling baseline cannot do this job, because it learns a slow ramp before the ramp is large enough to flag. A day's flag uses only that day and earlier ones.
- **Flag expiry**: Once an episode (flagged days with gaps of at most 2 days) reaches 14 flagged days, its days are admitted to the rolling baseline from the next day, so a permanent re-parameterisation becomes the new normal. Scores against the frozen reference are kept as separate features (`frz_*`) and do not expire.
- **Window runner**: One row per cell every 6 hours, describing the trailing 72 hours with 7 more days of context. Scores are computed once for all windows, which is valid because they are causal; `tests/test_feature_windows.py` scrambles everything after a window end and requires the row not to change.
- **Primary KPI**: Shape, duration, persistence, part-of-day and load-coupling features describe one series per cell: the flag KPI with the worst 24-hour stretch in the span. Magnitude features (`z_med__*`) are per KPI.
- **PCI feature**: `pci_confusion_ho` requires a same-PCI conflict on a relation carrying at least 9% of the cell's handover attempts over the trailing week. A conflict is not a fault by itself; a Milestone 5 rule should require it together with handover failures.
- **Routine PCI changes are benign**: Routine reuse only takes a PCI from a cell at least 35 km away, never creates a same-PCI conflict in any neighbor list, and creates a mod-3 conflict only on relations ranked 5th or weaker. Before this, a new mod-3 conflict on a strong relation appeared in 49 of 75 routine changes, so the feature would have been penalised for something the simulator made up.
- **Randomized scenario files**: A scenario file with a `randomize` block draws targets, start days and onset hours from the dataset seed (`src/ran_sim/mixed.py`), because the seed also generates the topology. Events do not share cells, except public holidays, which cover a whole technology.

## Milestone 5 Decisions
- **Splits and marks**: Rules are tuned on seeds 1-10, validated once on seeds 11-20, and seeds 101-110 are reserved for a second validation if rules change after that run. Acceptance marks and all metric definitions are in `docs/M5_PROTOCOL.md`, committed before tuning. NR faults are deferred to Milestone 5b (`docs/M5B_PLAN.md`).
- **Rules**: `config/rules_v1.yaml`, tuned on seeds 1-10. Differences from the evidence table in SPEC section 8: the handover gate requires a PCI conflict on a pair with significant handover traffic *and* failures on that same pair (SPEC has the conflict as support); the coverage-hole gate also requires UL SINR down, which separates path loss from a transmit-power step; congestion does not use raw load-throughput correlation, which is confounded by time of day, and uses evening deviation and within-hour load coupling instead. Static evidence (TDD, coastal, sea-facing) exists for drift only and is off by default.
- **Alerts and ranking**: A cell alerts on magnitude x persistence. `traffic_weight` enters severity, so it changes the order of the worklist and never whether a cell is on it, and it is taken from warm-up traffic.
- **Pending without an onset estimate**: The onset estimate needs hours beyond 3 sigma, which a weak duct never has. Such a cell counts as older than 24h when its 72h median UL interference deviation is above the configured level, since a median cannot be high for less than half the window.
- **Known before the validation run**: Three things visible on the tuning seeds that tuning does not fix. (1) `m4_mixed` makes 2 of every 8 handover events unlogged, and the change log is the detector's only source for a changed PCI, so those events cannot satisfy the conflict gate; typed handover recall is capped at about 0.75 against a mark of 0.80. A network with a current configuration dump would not have this cap. (2) About 10% of drift events target a cell with under 1 dB of effective interference (inland-facing or far from the coast), so drift detection is capped near the 0.90 mark, and events under 4 dB are detected but rarely typed. (3) Median delay for a step sits close to 24h, and buying it back with faster alerts puts false episodes at the 2.0 mark.
- **Validation result**: One run on seeds 11-20 at `8fb1fba`, output committed unmodified in `d3019e4` (`docs/m5/validate.json`). 17 of 22 marks pass. Misses: step median delay (30h against 24h), handover typed (0.64 against 0.80), drift detected (0.73 against 0.90), drift typed (0.55 against 0.80), and false episodes on the healthy-only datasets (1.92 per 100 cells per week against 1.0). Nothing was changed in response to them. Any change to rules, features, thresholds or definitions from here makes seeds 11-20 development data and is validated on 101-110.
- **Precision is conditional on event density**: The false-episode rate was 1.8-2.2 per 100 cells per week with 40, 5 and 0 events per dataset, while episode precision fell from 0.87 to 0.38 between 40 and 5. Precision and precision@10 on `m4_mixed` should not be quoted without the density.
- **Severity orders faults above false alarms but not by size**: precision@10 is 0.99, while the Spearman correlation of severity with injected severity is 0.16 on both splits.

## Deviations from SPEC.md

SPEC sections 7-9 are copied from the original `AGENT_PROMPT.md`; the only edits are in section 9: the held-out range, the tuning/validation split of seeds 1-20 and the date-matched negatives rule. Where the implementation differs:

- **Pooled MAD** (section 8, layer 1). The spec reads as median and MAD per hour x day-type bucket. The median is per bucket; the MAD is pooled over +-2 hours and both day types, with small-sample corrections and a per-KPI floor. A weekend bucket has about 6 samples, and a MAD from 6 samples put ~5% of healthy cell-hours beyond 3 sigma.
- **Common mode for UL link quality** (section 8, layer 1). The spec subtracts the median per technology and area type. For `ul_interference_dbm`, `sinr_ul_pusch`, `ul_mcs_avg` and `ul_bler` the median of the other three area types' medians is subtracted instead: 28 of the 70 coastal LTE cells are TDD, and with a duct on all of them the area median removed 28% of the signal and pushed the healthy FDD cells to -0.53 sigma. Grouping by duplex mode removes all of it, because the duct is then the group median.
- **Scenario schema** (section 7, "Scenario YAML" and the injector table). The implemented schema is `src/ran_sim/scenarios.py`:

  | | Spec | Implementation |
  |---|---|---|
  | Dataset block | `seed`, `days`, `warmup_days`, `topology` counts | adds `id` and `start` (a Monday); no `topology` key, counts come from `config/topology.yaml` |
  | Scenario identity | none | every scenario has a unique `id`, which also keys its random stream |
  | Target | `tech: 4G`, `cell: auto` | `tech: lte` or `nr` with selector fields, or `cells: [...]`; omitting `count` targets all matches |
  | Duration | per scenario or implicit | every scenario has `params.duration_days`; abrupt ones also have `start_hour` |
  | Benign events | one `benign_event` type with `kind` | two types, `stadium_spike` and `public_holiday`; both are labeled `benign_event` in `ground_truth` |
  | Interference drift | `max_db`, `heat_wave` | `peak_db`, `heat: [low, high]`, explicit `spill` and `inland_decay_km` |
  | Step change | `variant`, `magnitude`, `start_ts` | `tx_power_offset_db` and/or `bandwidth_factor`; onset from `start_day` + `start_hour` |
  | Congestion | `growth_pct` | `peak_multiplier` applied within `hours` |
  | Handover cluster | `pair`, `collision_type` | one target cell plus `failure_rate`; the confused cell is derived; PCI confusion only |
  | Coverage hole | tilt or azimuth, `tilt_delta` | tilt only, `extra_downtilt_deg`; explicit neighbor load parameters |
  | Stadium | users x3 for 3-5 hours, one-off | configurable `event_days`, `hours`, `peak_multiplier` |
  | Public holiday | one day, all cells, `factor` | `duration_days` and `load_factor`; one entry per technology, so all cells takes two entries |

- **Milestone 5b: what changed from the plan while tuning on seeds 1-10** (`docs/M5B_PROTOCOL.md`).
  - *Holiday clause.* The plan keyed it on a 16h run of bad hours. A holiday gives runs of 12-17h, so that either leaked holiday cells onto the worklist (2.2%, mark 1%) or, with a longer run, delayed steps past their mark. The clause is switched off instead by `multi3_5s_h` (hours with three KPIs beyond 5 sigma), which a holiday never produces.
  - *Fast path.* An alert skips `watch` if three KPIs are beyond 5 sigma together for 3 hours, or two for 6 hours. The first version also let two KPIs at 3 sigma through; that admitted 70 of 95 healthy false episodes. A weak alert that is not strictly single-KPI (two KPIs at 3-5 sigma) still waits.
  - *Persistence.* N = 4 window ends. N = 3 gave healthy 1.30 and low density 1.31 on seeds 1-10, against 1.21 and 1.22, for 4.5h less to worklist on steps.
  - *Handover gate.* A PCI conflict is support, not a requirement, as approved. Failures towards a weak target cell are told apart by the target's own RSRP (ramp 2.0 to 1.0 sigma); failures towards a whole site (X2) by the share of relations towards that site that fail.
  - *LTE-only fault on an anchor.* The NR cell stays off the worklist unless it has alert evidence of its own. No rule copies a detection across the anchor relation; `also_affects` only lists same-site alerts.
  - *NR common mode.* Pooling the median over all NR cells instead of per area type gave the same 38 false episodes (1.82) on healthy seeds 1-10, with different episodes. It is not the cause of the NR false alarms and was not changed.
  - *`rules_v1` is unchanged* and still scores the same datasets for comparison. The detector job now defaults to `rules_v2`.
  - *Decoy counts.* A seed's topology can hold fewer X2 decoys than the 3 asked for (29 of 30 over seeds 1-10); rates are over the decoys that exist.

- **Seed ranges after Milestone 5b.**
  - Seeds 1-10 are tuning data, and seeds 11-20 were spent on `rules_v1` (Milestone 5).
  - **Seeds 101-110 are spent for `rules_v2`.** They were run once on the frozen code (`docs/m5b/validate.json`) and must not be used to tune against. Any further change to rules, features, thresholds or the definitions in `docs/M5B_PROTOCOL.md` needs a new validation range, to be reserved before the change is made, and the same single-run protocol.
  - Seeds 1001-1030 stay locked until Milestone 7 and the guard in `ran_sim.seeds` still applies. The reserved-range guard for 101-110 stays too: using them again takes `RAN_ALLOW_RESERVED_SEEDS=1` and is a decision to be recorded here.
  - Milestone 6 changes no rule, feature or threshold. Its detector-job additions must leave `detections` unchanged, which a test checks.
- **Seed 109 has seven coverage holes, not eight.** `m4_mixed` could not place the eighth on that topology without sharing cells, which stopped the first validation attempt before any metric. `coverage_hole` in `m4_mixed.yaml` now places as many as fit (`allow_fewer`). Validation therefore has 79 coverage-hole events, not 80. Every seed where all eight fit resolves as before.

- **Milestone 6 choices.**
  - The detector job stores its rolling baseline in `baselines`; a test compares every column of the feature table, the scored table and the detection documents with and without it.
  - Evaluation data is published by `ran_eval.publish` and checked against `tune.json` and `validate.json` before it is written; Compose loads the verified file.
  - Seeds 11-20 are not in the dashboard: Milestone 5 stored aggregates only, and per-event data would mean scoring those seeds again.
  - Calibration (new, descriptive) has no mark.
  - Correlation pairs a cell with a same-site cell on the worklist in preference to its anchor, because a co-sited duct hits a sibling cell.

## Assumptions
- MongoDB available in CI as a service container, and locally through Docker Compose
- 42-day dataset ~201,600 LTE docs + 80,640 NR docs fits memory
- Linear relationship between SINR and CQI for simplicity
- TDD cells carry ~2x traffic of FDD in same sector (per spec)

## Milestone 7: choices made while building the harness (before the run)

- `v2` draws from its own random generators, so the `v1` stream, including which samples are missing or glitched, is consumed unchanged.
- The model reaches the frozen `build_inputs` through the per-cell hooks that `ran_sim.injectors` already returns, so no frozen file changes.
- Narrow `v1` limits on rates apply to the probability, not to the counted rate (protocol amendment 1).
- A dataset that fails to build stops the run without writing the output; `--accept-incomplete` records the family as not obtained. This keeps the allowed fix and resume of protocol section 6 possible.
- Intervals are computed from per-dataset statistics; the harness lists any mark where their pooled value differs from the frozen functions' (none in the rehearsal of arm A).

## Milestone 7: after the run

- **The run is accepted as valid.** One run at `421f9ab`, resumed once after two datasets failed at the harness's folder rename; the rebuilt files matched the first attempt's sha256.
- **Arm A passes 39 of 41 marks, arm B 13 of 41** (`docs/M7_RESULTS.md`). The cause of the arm B failure is not identified.
- **Seeds 1001-1030 are spent.** No dashboard dataset is generated from them. The guard in `ran_sim.seeds` stays.
- **No `rules_v3` without a new reserved validation range,** named before any rule, feature or threshold changes, and approval.

## CI: one test deselected on Linux

- **`test_default_output_is_byte_identical_to_the_run_commit` (three cases) is deselected in `.github/workflows/ci.yml` only.** Its hashes were recorded on the Windows machine of the held-out run, and all three cases fail on Linux. In the one case compared value by value (arm A, `m4_mixed`, seed 1), a few floating-point columns differed by at most 4.4e-16; every other column was equal. The other two cases were not compared value by value.
- The test, its hashes, the simulator, the detector and the frozen files are unchanged. The test still runs locally.
- CI therefore does not check that the default simulator output matches the run commit. Run the suite on the reference machine after any change under `src/ran_sim`.

## Milestone 8: the Milestone 7 freeze checks moved to the run commit

- **Why they moved.** Two tests required the frozen ids to match `HEAD`. The volume guard of `rules_v3` has to change `src/ran_detect`, so they could only fail from then on, although what Milestone 7 ran has not changed.
- **What is checked now** (`tests/test_m7.py`): every id in the table of `docs/M7_PROTOCOL.md` against `git rev-parse <run commit>:<path>` at the run commit `52546d7` (`421f9ab` before the history rewrite), failing if that commit is missing; the configuration and scenario files also at `HEAD`.
- **What no longer is:** that the detector and evaluation code at `HEAD` are the frozen ones. `rules_v2` behaviour is covered by `tests/test_guard_regression.py` (slow, not run in CI).
- **`python -m ran_eval.m7 run` still refuses** to run on code that differs from the frozen ids.

## Milestone 8: after the validation run

- **The run is accepted as valid.** One run on seeds 2001-2030 at the freeze code, 6 workers, all 360 datasets built; output committed unmodified (`docs/m8/validate.json`).
- **`rules_v3` passes 39 of 41 marks on arm A, 37 on arm A with counted rates and 25 on arm B** (`rules_v2`: 39, 13 and 13). A1 passes. A2 failed on two marks that still pass their thresholds, read as seed-to-seed variation. All 14 predictions were right (`docs/M8_RESULTS.md`).
- **Seeds 2001-2030 are spent.** They must not be used to tune against, and no dashboard dataset is generated from them. The guard in `ran_sim.seeds` stays, and its message still calls the range locked: `src/ran_sim` is frozen until arm C has run.
- **The sections on costs, on what is not fixed and on limits come from `ran_eval.m8_docs`,** not the frozen report writer, for the same reason. `python -m ran_eval.m8_docs` rewrites the document.
- **Published runs** use the status `validation (spent, M8)`, so `/eval/limitations` still quotes the Milestone 5b and 7 runs.
