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

`detections` document: `dataset_id`, `tech`, `cell_name`, `window{start,end}`, `severity`, `scores{interference_drift, congestion, coverage_hole, step_change, handover_cluster}`, `benign_likelihood`, `evidence[]` (strings), `also_affects[]` (same-site other-technology cells), `scorer` (`rules_v1` or `ml_v1`).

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

## 7. API and dashboard

FastAPI endpoints: `GET /datasets`, `GET /cells/{tech}`, `GET /kpis/{tech}/{cell_name}` (with baseline band), `GET /detections`, `GET /worklist`, `GET /correlation/{cell_name}`, `GET /ground_truth`, `GET /eval/runs`.

Streamlit + Plotly dashboard (reads through the API):
- Sidebar: dataset selector, time window, severity threshold, ground-truth overlay toggle.
- Worklist page: ranked cells with technology badge, severity, top type and match score, evidence string; benign hidden by default.
- 4G tab and 5G tab: cell table and drill-down (KPI series with baseline band and flagged window shaded, bar chart of the five scores, evidence list, the cell's `change_log` events). Correlation view: the same-site other-technology cell (or the NR cell's LTE anchor) side by side on the same time axis, with a flag when both are affected.
- Map view: the synthetic peninsula with cells coloured by severity (OpenStreetMap tiles, no API token).
- Evaluation page: metrics, confusion matrix, delay distribution, calibration curve.

## 8. Repository layout and Docker

```
ran-degradation-detector/
|-- docker-compose.yml
|-- .github/workflows/ci.yml
|-- CLAUDE.md
|-- config/ { topology.yaml, rules_v1.yaml, scenarios/ }
|-- src/ { ran_sim/, ran_detect/, ran_api/, ran_eval/ }
|-- dashboard/
|-- notebooks/
|-- tests/
`-- docs/ { SPEC.md, DECISIONS.md, architecture diagram, screenshots }
```

Compose services: `mongo` (MongoDB 7, persistent volume), `generator` (one-shot job), `detector` (job writing `detections`), `api`, `dashboard`, and an `eval` profile for batch evaluation. `docker compose up` brings the stack up with a default dataset; `docker compose --profile eval up` runs the evaluation batch.

## 9. Stack

Python 3.11, NumPy, pandas, SciPy, statsmodels, scikit-learn (final milestone), PyYAML, pydantic, pymongo, FastAPI, uvicorn, Streamlit, Plotly, pytest, ruff, GitHub Actions.