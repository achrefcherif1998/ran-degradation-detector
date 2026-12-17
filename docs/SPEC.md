# RAN Degradation Detector Specification

## 1. Goal

Given hourly cell-level KPIs from a mixed 4G/5G network, automatically flag cells whose performance has degraded against their own baseline, rank them by impact, and classify the likely degradation pattern, so an optimization engineer gets a prioritized worklist instead of scanning dashboards.

Outputs: (a) detection with a severity score, (b) prioritization weighted by traffic, (c) characterization with an independent match score in [0, 1] for each of five degradation types plus human-readable evidence. Scores are independent (not a softmax) because a cell can have several problems at once. Severity and type scores are separate. Rule scores are called **match scores**, not probabilities, until calibrated.

Degradation, not anomaly: a KPI getting worse than the cell's own normal in a direction that hurts users. Benign anomalies (stadium spike, public holiday) are hard negatives.

## 2. Degradation types

| Type | Meaning |
|---|---|
| `interference_drift` | Gradual UL interference rise, for example atmospheric duct interference on coastal TDD cells |
| `step_change` | Abrupt sustained change at one timestamp; describes the shape, not the cause |
| `congestion` | Busy-hour load growth, PRB utilization up, user throughput down |
| `handover_cluster` | Handover failures on specific neighbor pairs, for example PCI collision or confusion |
| `coverage_hole` | RSRP loss, often after a tilt or azimuth change, neighbor load increase |

Benign labels: `benign_event` (stadium spike, public holiday). A tilt-induced coverage hole is also a step, so it legitimately scores high on both `step_change` and `coverage_hole`; document this in the README.

## 3. Topology

- 40 sites (`site_1` to `site_40`), 3 sectors each, shared by both technologies.
- LTE: 200 cells named `4G_cell_1` to `4G_cell_200`: 120 FDD (one coverage-layer carrier per sector, for example B20, B3, B1) and 80 TDD (capacity layer on 80 of the 120 sectors, B40 or B38).
- NR: 80 cells named `5G_cell_1` to `5G_cell_80`: 60 TDD (n78) and 20 FDD (n28 or n1), at most one NR cell per sector.
- NSA anchoring: each NR cell has `anchor_lte_cell`, the FDD LTE cell of its own sector.
- PCI: LTE 0-503, NR 0-1007, collision-free in the baseline. Neighbor relations come from distance and antenna facing direction.
- Geography: synthetic peninsula in north-east Tunisia (Cap Bon-like), coast facing north-east towards Sicily and Italy. Each site has `area_type` (urban, suburban, rural, coastal) and `distance_to_coast_km`. Each cell has `facing_sea` computed from azimuth versus bearing to the nearest coast.

## 4. MongoDB data model

One database. Every document carries `dataset_id`.

```
datasets          dataset_id, seed, created_at, scenario_config (full YAML), counts, date_range
cells_lte         cell_name, site_name, cell_id (ECI-style int), pci, duplex_mode (FDD|TDD), band,
                     azimuth, tilt, lat, lon, area_type, distance_to_coast_km, facing_sea, neighbors[]
cells_nr          same fields (cell_id NCI-style int), plus anchor_lte_cell
kpis_lte          time-series collection: ts, meta{dataset_id, cell_name}, KPI fields
kpis_nr           time-series collection, same structure
ho_relations_lte  time-series: per cell pair hourly attempts and successes
change_log        timestamped parameter changes (tilt, azimuth, thresholds, PCI)
ground_truth      scenario_type, tech, cell_names[], start, end, severity, label (degradation|benign_event)
detections        see below
```

`detections` document: `dataset_id`, `tech`, `cell_name`, `window{start,end}`, `severity`, `scores{interference_drift, congestion, coverage_hole, step_change, handover_cluster}`, `benign_likelihood`, `evidence[]` (strings), `also_affects[]` (same-site other-technology cells), `scorer` (`rules_v1`, `rules_v2` or `ml_v1`), `status` (`cause_pending`, `watch` or `typed`; `watch` is a weak alert that matches no type yet and is not on the worklist).

Use MongoDB 7 time-series collections for KPI data (`timeField: ts`, `metaField: meta`), with an index on `meta.dataset_id`.

## 5. Granularity and volume

Hourly samples, 42 days per dataset (1,008 samples per cell): 21 days clean warm-up, then 21 days where scenarios may start. About 201,600 LTE and . 80,640 NR documents per dataset. Inject about 0.5% missing samples and occasional counter glitches.

## 6. KPI sets

LTE (`kpis_lte`):
- Radio: `rsrp_avg`, `sinr_dl_avg`, `sinr_ul_pusch`, `ul_interference_dbm`, `cqi_avg`
- Load: `prb_util_dl`, `prb_util_ul`, `rrc_users_avg`, `rrc_users_max`, `dl_volume_gb`, `ul_volume_gb`
- Throughput: `user_dl_tput_mbps`, `user_ul_tput_mbps`, `ul_mcs_avg`
- Accessibility and retainability: `rrc_setup_sr`, `erab_setup_sr`, `erab_drop_rate`
- Mobility: `ho_intra_sr`, `ho_inter_sr`, `ho_attempts`
- VoLTE (LTE only): `volte_traffic_erl`, `volte_cssr` (call setup success rate), `volte_drop_rate`, `srvcc_ratio`

NR (`kpis_nr`):
- Radio: `ss_rsrp_avg`, `sinr_dl_avg`, `sinr_ul_pusch`, `ul_interference_dbm`, `ul_bler`, `ul_mcs_avg`
- Load: `prb_util_dl`, `prb_util_ul`, `rrc_users_avg`, `dl_volume_gb`, `ul_volume_gb`
- Throughput: `user_dl_tput_mbps`, `user_ul_tput_mbps`
- EN-DC: `sgnb_addition_sr`, `scg_drop_rate`
- Power: `ue_tx_power_avg_dbm`

## 7. Generator

Latent variables drive KPIs through physical relationships:

```
users, traffic profile   ->  PRB utilization, volumes, VoLTE erlangs
path loss / tx power     ->  RSRP, UE tx power
UL noise floor           ->  UL interference, UL SINR -> MCS -> UL throughput
DL interference          ->  DL SINR -> CQI -> DL throughput
neighbor / PCI state     ->  HO success, drop rate, SRVCC ratio
```

Healthy baseline:
1. Traffic: users = area-type base load x diurnal profile (night trough, morning ramp, evening busy hour) x weekday/weekend factor x per-cell capacity factor + autocorrelated noise. TDD capacity layers carry more traffic than FDD in the same sector.
2. Radio: static RSRP baseline per area type with slow variation. DL SINR falls with load. UL noise has a floor with a small load-coupled term.
3. Derived: SINR to CQI to MCS to spectral efficiency; throughput = f(spectral efficiency, free PRBs, active users). Accessibility, drop rate and HO success depend on SINR and RSRP margins. NR UE tx power follows open-loop power control (rises with path loss).
4. VoLTE: erlangs scale with LTE users; `volte_cssr`, `volte_drop_rate`, `srvcc_ratio` depend on RSRP and SINR.
5. Messiness: AR(1) noise, about 0.5% missing samples, occasional glitches.

Injectors (each writes one `ground_truth` record with exact cells, start, end, severity):

| Scenario | Latent variable | Shape | Parameters | Footprint |
|---|---|---|---|---|
| Interference drift | UL noise floor (optional DL interference) | Ramp over days, daily duct profile | `max_db`, `ramp_days`, `heat_wave`, `mitigation_day` | TDD coastal sea-facing cells, weaker spill on neighbors |
| Step change | RS power drop or bandwidth cut | Abrupt, sustained | `variant`, `magnitude`, `start_ts` | One cell or one site |
| Congestion | Busy-hour users multiplier | Slow growth, daily recurrence | `growth_pct`, `ramp_days` | One or a few cells |
| Handover cluster | PCI collision or confusion on a neighbor pair | Immediate, persistent | `pair`, `collision_type` | Both cells and the relation |
| Coverage hole | Path loss via tilt or azimuth change (logged in `change_log`) | Step | `tilt_delta`, `rsrp_loss_db` | Target cell; neighbors gain load with healthy radio |
| Benign stadium event | Users spike x3 for 3-5 hours | One-off, full recovery | `cell`, `duration_h` | One cell |
| Benign public holiday | Network-wide traffic profile shift | One day | `factor` | All cells |

Duct interference profile (based on field experience: hot periods, rising from morning until 14:00, stable until 17:00, slowly decreasing to normal by night):

```
duct_db(t) = max_db * envelope(day) * shape(hour) * heat(day) * exposure(cell)
shape(hour): 07-14h smooth rise 0->1; 14-17h plateau 1; 17-23h slow decay 1->0; 23-07h zero
envelope(day): ramps over ramp_days then plateaus
heat(day): random 0.7-1.2 per day (optional multi-day heat wave)
exposure(cell): TDD only x facing_sea x decay with distance inland
```
Add about 1 hour day-to-day jitter on the rise time. `mitigation_day` ramps the interference back down.

Scenario YAML:

```yaml
dataset:
  seed: 42
  days: 42
  warmup_days: 21
  topology: { sites: 40, lte_fdd: 120, lte_tdd: 80, nr_tdd: 60, nr_fdd: 20 }
scenarios:
  - type: interference_drift
    target: { tech: 4G, duplex: TDD, area_type: coastal, count: 8, min_facing_sea: 0.6 }
    start_day: 25
    params: { max_db: 6, ramp_days: 5, heat_wave: false }
  - type: coverage_hole
    target: { tech: 4G, cell: auto }
    start_day: 28
    params: { tilt_delta: 3, rsrp_loss_db: 7 }
  - type: benign_event
    target: { tech: 4G, count: 2 }
    start_day: 32
    params: { kind: stadium, duration_h: 4, users_mult: 3 }
```
Scenarios may only start after the warm-up. Any parameter can be randomized in batch mode.

Generator validation: diurnal-profile plots, KPI correlation matrix, and pytest assertions (SINR vs CQI monotonic, throughput bounded by PRB capacity, probabilities within [0, 1], sector-level TDD/FDD relationships).

## 8. Detection engine

Runs every 6 hours on a trailing 72-hour window with 7 days of context.

Layer 1, baseline and deviation:
- Baseline per cell and KPI: hour-of-day x day-type (weekday/weekend) buckets, median and MAD over rolling 14-21 days.
- Exclude windows already flagged degraded from the rolling baseline.
- Signed robust z-score `(x - median) / (1.4826 * MAD)` with a floor on MAD; sign set per KPI so positive always means worse.
- Common-mode removal: subtract the network-wide median deviation per hour, per technology and area type.

Layer 2, features per cell and window: magnitude (median deviation per KPI); time shape (step sharpness, Theil-Sen slope of daily peak-hour deviation, recovery flag, duration); part of day (morning, afternoon, evening, night deviation, afternoon-vs-night contrast, hour of deviation peak vs hour of load peak); load coupling (rank correlation of deviation with PRB utilization and users); cross-KPI patterns (for example RSRP stable but UL SINR down); context (neighbor share affected, same-site other-technology status, nearby `change_log` event, PCI relations, duplex, area type, `facing_sea`, share of VoLTE traffic on TDD cells).

Layer 3, rules. Each evidence item is a soft ramp in [0, 1] (for example 0 at 2 sigma, 1 at 5 sigma). Per type:

```
score = gate * clip( sum(w_i * e_i) / sum(w_i) - sum(p_j * c_j), 0, 1 )
```
`gate` = minimum of must-have evidence; `e_i` supporting; `c_j` contradicting with penalty `p_j`. All weights, ramps and gates live in `config/rules_v2.yaml` (`rules_v1.yaml` is kept as the Milestone 5 reference).

| Type | Must have | Supports | Contradicts |
|---|---|---|---|
| Interference drift | UL interference up, UL SINR down | RSRP stable, normal load, afternoon-concentrated, peak-hour deviation growing daily, TDD + coastal + sea-facing, neighbors same pattern, UL MCS and throughput down, NR UE tx power up | Load-coupled, RSRP down, abrupt onset |
| Step change | Sharp single change point, sustained 24h or more | Several KPIs shift same hour, no recovery, load unchanged, nearby config change | Gradual ramp, recovers, strong diurnal modulation |
| Congestion | PRB util DL up, user DL throughput down | Users up, deviation at load peak hour, strong load-throughput correlation, SINR normal, growth over days | SINR or RSRP down, short recovering spike, common-mode |
| Handover cluster | HO success down on specific relations | PCI collision or mod-3 conflict on the pair, `erab_drop_rate` up, abrupt onset, both cells affected | Radio KPIs degraded, failures spread across all relations |
| Coverage hole | RSRP down, DL SINR and CQI down | Tilt or azimuth change within 24h before onset, neighbor load up with healthy radio, `volte_cssr` down, `srvcc_ratio` up, step shape | RSRP stable, recovers, load-coupled |

Benign guard: `benign_likelihood` (short duration, full recovery, load spike with healthy radio, or network-wide) multiplies severity down and tags the detection; benign items are hidden from the worklist by default.

Severity = magnitude x persistence x traffic_weight (magnitude: bad-direction deviation of key KPIs normalized to 0-1; persistence: share of window hours beyond threshold; traffic_weight: users and volume percentile).

Evidence strings are generated from the evidence items that fired, for example `UL interference +5.8 sigma, afternoon-only, slope +0.9 dB/day, RSRP within 1 sigma`.

Calibration: isotonic regression against ground truth, reliability curve and Brier score, produced in the evaluation milestone.

## 9. Evaluation

Metrics: event recall per type; precision and false alarms per 100 cells per week; detection delay in hours; precision@10 on weekly top-10 and Spearman correlation of severity with injected severity; per-type precision/recall with a multi-label confusion matrix; share of benign events kept off the worklist; reliability curve and Brier score.

Protocol: dev set of 20 datasets (seeds 1-20), of which seeds 1-10 are for tuning rules and seeds 11-20 are for validation and never tuned on (seeds 101-110 are reserved as a second validation range, used only if rules change after the 11-20 run); frozen held-out test set of 30 datasets (seeds 1001-1030) with different parameter ranges and a second traffic/noise model (different diurnal shape, heavier-tailed noise) that rules were never tuned on; stress tests (overlapping scenarios, 2x noise, 5% missing data, shorter warm-up, a duct event on a non-coastal cell as a hard negative); ablations (without common-mode removal, without part-of-day features, rules versus ML).

Date-matched negatives: events of different classes start and end at different calendar times, so the date alone can predict the label. In evaluation, each positive is compared with negatives read from the same dataset at the same window end, on cells that no event touches. In placebo checks, labels are permuted only among rows with the same window end.

## 10. API and dashboard

FastAPI endpoints: `GET /datasets`, `GET /cells/{tech}`, `GET /kpis/{tech}/{cell_name}` (with baseline band), `GET /detections`, `GET /worklist`, `GET /correlation/{cell_name}`, `GET /ground_truth`, `GET /eval/runs`.

Streamlit + Plotly dashboard (reads through the API):
- Sidebar: dataset selector, time window, severity threshold, ground-truth overlay toggle.
- Worklist page: ranked cells with technology badge, severity, top type and match score, evidence string; benign hidden by default.
- 4G tab and 5G tab: cell table and drill-down (KPI series with baseline band and flagged window shaded, bar chart of the five scores, evidence list, the cell's `change_log` events). Correlation view: the same-site other-technology cell (or the NR cell's LTE anchor) side by side on the same time axis, with a flag when both are affected.
- Map view: the synthetic peninsula with cells coloured by severity (OpenStreetMap tiles, no API token).
- Evaluation page: metrics, confusion matrix, delay distribution, calibration curve.

## 11. Repository layout and Docker

```
ran-degradation-detector/
|-- docker-compose.yml
|-- .github/workflows/ci.yml
|-- CLAUDE.md
|-- config/ { topology.yaml, rules_v1.yaml, rules_v2.yaml, scenarios/ }
|-- src/ { ran_sim/, ran_detect/, ran_api/, ran_eval/ }
|-- dashboard/
|-- notebooks/
|-- tests/
`-- docs/ { SPEC.md, DECISIONS.md, architecture diagram, screenshots }
```

Compose services: `mongo` (MongoDB 7, persistent volume), `generator` (one-shot job), `detector` (job writing `detections`), `api`, `dashboard`, and an `eval` profile for batch evaluation. `docker compose up` brings the stack up with a default dataset; `docker compose --profile eval up` runs the evaluation batch.

## 12. Stack

Python 3.11, NumPy, pandas, SciPy, statsmodels, scikit-learn (final milestone), PyYAML, pydantic, pymongo, FastAPI, uvicorn, Streamlit, Plotly, pytest, ruff, GitHub Actions.