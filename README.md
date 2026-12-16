# RAN Degradation Detector

Synthetic 4G/5G cell KPI generator with rules-based degradation detection.

## Quick Start

```bash
# Start MongoDB and generate a healthy 42-day dataset (~282k hourly KPI documents)
docker compose up --build
```

The API and dashboard arrive in Milestone 6; until then their Compose services are behind the `later` profile.

To run the generator outside Docker (MongoDB from Compose on localhost:27017):

```bash
pip install -e ".[dev]"
python -m ran_sim generate --scenario config/scenarios/healthy.yaml
```

`MONGO_URI` or `--mongo-uri` selects the server, `--database` the database (default `ran`). `--seed` overrides `dataset.seed`.

## Scenarios

A scenario file has a `dataset` block and a list of `scenarios`, each with `type`, `target`, `start_day` and `params`. See [`config/scenarios/m2_all.yaml`](config/scenarios/m2_all.yaml) for one example of every type ([`m2_demo.yaml`](config/scenarios/m2_demo.yaml) has only the first two). Scenarios start on or after day 21 (0-based); days 0-20 are warm-up.

| `type` | Label | What is injected |
|---|---|---|
| `interference_drift` | `degradation` | Daytime UL noise rise on TDD cells, weaker on neighbor sites |
| `congestion` | `degradation` | Evening load growth over a ramp |
| `step_change` | `degradation` | Transmit power and/or bandwidth cut at one hour |
| `coverage_hole` | `degradation` | Downtilt: RSRP loss on the cell, extra load on its nearest neighbors |
| `handover_cluster` | `degradation` | PCI confusion: handover failures on the neighbor pairs involving the two cells |
| `stadium_spike` | `benign_event` | Load spike for a few hours on selected evenings |
| `public_holiday` | `benign_event` | Lower load on all matching cells for whole days |

A tilt-induced coverage hole is also an abrupt, sustained change, so it is expected to score high on both `step_change` and `coverage_hole`. Ground truth records it once, as `coverage_hole`.

```bash
python -m ran_sim generate --scenario config/scenarios/m2_all.yaml
# or, in Docker:
docker compose run --rm generator python -m ran_sim generate --scenario config/scenarios/m2_all.yaml
```

Each scenario writes one record to `ground_truth`; parameter changes (tilt, PCI, power, duct mitigation) go to `change_log`, mixed with about 200 routine changes on other cells that have no effect on any KPI (healthy datasets get these too). Every dataset also has hourly per-neighbor handover attempts and successes in `ho_relations_lte`. Datasets are keyed by `dataset.id`: rerunning the same file is a no-op, and a different file with the same id is refused.

[`notebooks/02_injector_signatures.ipynb`](notebooks/02_injector_signatures.ipynb) plots each scenario against a control cell and against the same cell without the injection:

- [Figure 5](docs/figures/figure_5.png): duct, hourly profile of UL interference, UL SINR, RSRP and load
- [Figure 6](docs/figures/figure_6.png): duct, afternoon UL interference over the 42 days
- [Figure 7](docs/figures/figure_7.png): congestion, hourly profile of PRB, user throughput, DL SINR and UL interference
- [Figure 8](docs/figures/figure_8.png): step change, a transmit power cut
- [Figure 9](docs/figures/figure_9.png): coverage hole, on the target and its absorbing neighbors
- [Figure 10](docs/figures/figure_10.png): handover cluster, failure rate per neighbor relation
- [Figure 11](docs/figures/figure_11.png): benign events, stadium spike and public holiday

## Baseline data

[`notebooks/01_baseline_validation.ipynb`](notebooks/01_baseline_validation.ipynb) generates the seed-42 dataset, writes [`docs/baseline_summary.csv`](docs/baseline_summary.csv) and these figures:

- [Figure 1](docs/figures/figure_1.png): busy-hour PRB utilization across cells, and UL interference by hour per area type
- [Figure 2](docs/figures/figure_2.png): median within-cell KPI correlations
- [Figure 3](docs/figures/figure_3.png): weekday against weekend load per area type
- [Figure 4](docs/figures/figure_4.png): map of the 40 sites with the coastline

Glitched hours carry the value `-9999` in every KPI and missing values are absent; drop both before computing statistics.

## Baseline and deviations

`ran_detect.baseline` scores every cell-hour against that cell's own history: a robust z-score per KPI, signed so that positive is worse.

```python
from ran_detect.baseline import compute_deviations, remove_common_mode

result = compute_deviations(kpis)             # one technology; .z, .median, .mad
z = remove_common_mode(result.z, cells)       # cells: cell_name, tech, area_type
```

`kpis` is a long frame as read from `kpis_lte` / `kpis_nr` or returned by `generate_all_dataframes`. Glitched and missing hours are handled. Both functions take an optional `flagged` frame (`cell_name`, `ts`) of cell-hours already known to be degraded, which are kept out of baselines and medians. Scoring starts after 14 days of data.

Which direction is worse for each KPI, the MAD floors, the common-mode grouping and the window lengths are in [`config/baseline.yaml`](config/baseline.yaml).

[`notebooks/03_baseline_deviation.ipynb`](notebooks/03_baseline_deviation.ipynb) has the validation results:

- [Figure 12](docs/figures/figure_12.png): share of healthy cell-hours beyond 3 sigma, per KPI
- [Figure 13](docs/figures/figure_13.png): a network-wide public holiday, before and after common-mode removal
- [Figure 14](docs/figures/figure_14.png): duct target cells against control cells, by hour of day
- [Figure 15](docs/figures/figure_15.png): the duct under a rolling baseline, a rolling baseline with ground-truth exclusion, and a frozen baseline

## Development

```bash
docker compose up -d mongo   # the smoke tests need a real MongoDB
pytest -q
ruff check .
mypy .
```

Tests default to the Compose credentials; set `MONGO_URI` to use another server.

## What it does

- Generates realistic synthetic network KPIs for 40 sites, 200 LTE cells, 80 5G cells
- Detects degradation patterns: interference drift, step change, congestion, handover cluster, coverage hole
- Provides prioritized worklist for optimization engineers
- Includes evaluation framework for validation

## Status

Milestone 0: Repository skeleton and documentation ✅
Milestone 1: Topology and baseline generator ✅
Milestone 2: Injectors and ground truth ✅

## Roadmap

- Milestone 3: Baseline detection
- Milestone 4: Feature extraction
- Milestone 5: Rules and severity
- Milestone 6: API and dashboard
- Milestone 7: Batch evaluation
- Milestone 8: ML comparison and polish

## License

MIT License