# RAN Degradation Detector

[![CI](https://github.com/achrefcherif1998/ran-degradation-detector/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/achrefcherif1998/ran-degradation-detector/actions/workflows/ci.yml)

## What is this?

A mobile network is thousands of antennas (cells), each one reporting numbers every hour: how many users are connected, how fast their data is, how many calls drop, how much interference it hears. Engineers cannot watch all of them by hand.

**RAN Degradation Detector** is a tool that watches the hourly KPIs of 4G and 5G cells, learns what "normal" looks like for each cell, notices when a cell starts to go wrong, and says what the likely cause is, with evidence. It produces a ranked worklist: look at these cells first, this is probably the problem, and this is why.

### What it can do

- **Learns normal per cell.** A baseline for each cell by hour of day and weekday or weekend, so a busy city cell at 6pm and a quiet rural cell at 3am are each judged against their own normal.
- **Diagnoses, not just flags.** Each alert gets an independent match score for five fault types: congestion, interference drift (the daytime radio-noise rise typical of coastal TDD cells), step change (a sudden power or bandwidth cut), coverage hole (for example a tilt change) and handover cluster (conflicting cell identities).
- **Avoids false alarms from harmless events.** A stadium event or a public holiday changes traffic without a fault, and the tool tries not to flag them.
- **Ranks by importance.** Severity combines how big the deviation is, how long it has lasted, how much traffic the cell carries, and how likely a benign cause is. Alerts that are too young or too weak to classify are shown as held back, not hidden.
- **Understands 4G and 5G together.** Separate 4G and 5G views, and a correlation view that puts a cell next to the other-technology cell on the same site, so a problem that affects both can be viewed in one place.
- **Explains itself.** Every alert carries plain-language evidence and the baseline band it was compared against.
- **Dashboard and API.** A Streamlit dashboard (worklist, 4G, 5G, correlation, map, evaluation, drift analysis) on top of a FastAPI service and MongoDB, started with one `docker compose up`.
- **Scenario simulator.** A configurable generator of synthetic networks with injected faults and recorded ground truth, so the detector can be measured against the truth.
- **Pre-registered evaluation.** Marks, held-out seeds and misses are all documented. See the results and the limitations below.

### What to know first

Real operator data is not public, so the tool has been evaluated only on simulated networks. It works well on data from its own simulator and much less well on a second simulator with a different noise model. Both results are reported, with their limits, below.

Synthetic 4G/5G cell KPI generator with rules-based degradation detection, an API and a dashboard. **All data is synthetic**: nothing here has been run on a real network.

## Headline results

Held-out evaluation: seeds 1001-1030, frozen rules (`rules_v2`), marks committed before the run, one run. The two arms are never pooled.

| | Arm A: the first simulator | Arm B: a second traffic and noise model |
|---|---|---|
| Pre-registered marks passed | **39 of 41** | **13 of 41** |
| False episodes /100 cells/week, healthy (mark <= 1.30) | 1.43 (95% interval 1.22-1.68), a miss | 37.8 (36.8-38.6) |
| Low-density precision (mark >= 0.45) | 0.47 | 0.037 |

## Limitations

- **Arm B fails, and the cause is not identified.** `rules_v2` has to be treated as specific to the first simulator.
- **Inland ducts are read as interference drift.** A duct-shaped UL interference rise on inland cells was detected 80 of 80 times and typed as drift 78 times: the rules cannot tell an inland cell from a coastal one.
- **Overlapping faults are mistyped.** With events moved onto cells that already have one, the share typed correctly falls to 0.18 for handover clusters, 0.30 for interference drift and 0.61 for congestion, although nearly all are still detected.
- **Weak interference drift is missed.** On arm A, 0.76 of all drift events are detected and 0.55 typed.

The inland duct and overlap figures are exploratory and in-sample (seeds 1-10, [study](docs/M7_EXPLORATORY.md)); the others are held-out.

## Screenshots

All from the Docker Compose stack, on synthetic data.

![Worklist: ranked cells with a banner counting held-back alerts](docs/dashboard/1_worklist.png)

| Held-out arm A | Held-out arm B |
|---|---|
| ![Evaluation page, held-out arm A](docs/dashboard/6_evaluation.png) | ![Evaluation page, held-out arm B](docs/dashboard/8_evaluation_arm_b.png) |

More under [API and dashboard](#api-and-dashboard).

## What this does not show

- **Performance on a real network.** The data, the faults and the ground truth all come from this repository's simulator.
- **Robustness to different physics.** Arm B changes traffic and noise shape only; both models share the KPI relationships and the same author.
- **That the rules would transfer after retuning.** No `rules_v3` exists, and nothing has been tuned against arm B.
- **A comparison with machine learning.** No ML baseline has been built.
- **Probabilities.** The match score of a fault type is not one, and calibration is reported descriptively only.
- **Independent review.** The protocols were committed before their runs, by the same author who wrote the simulator and the rules.
- **Fresh data for further work.** Seeds 101-110 and 1001-1030 are spent; a changed rule set needs a new reserved range.

## Protocols and results

| Stage | Committed before the run | Results |
|---|---|---|
| Features | [M4](docs/M4_PROTOCOL.md), [M4 confirmation](docs/M4_CONFIRMATION_PROTOCOL.md) | [Features](#features) |
| `rules_v1` | [M5](docs/M5_PROTOCOL.md) | [`validate.json`](docs/m5/validate.json), [diagnosis](docs/M5_DIAGNOSIS.md) |
| `rules_v2` | [M5b](docs/M5B_PROTOCOL.md) | [M5b results](docs/M5B_RESULTS.md) |
| Held-out | [M7](docs/M7_PROTOCOL.md) | [M7 results](docs/M7_RESULTS.md) |
| After the run (in-sample) | none | [M7 exploratory study](docs/M7_EXPLORATORY.md) |

Design decisions are in [`docs/DECISIONS.md`](docs/DECISIONS.md), the specification in [`docs/SPEC.md`](docs/SPEC.md). Commit hashes cited in the documents are from before a one-time history rewrite; [`docs/HISTORY_REWRITE.md`](docs/HISTORY_REWRITE.md) maps them.

## Quick Start

With Docker and Docker Compose:

```bash
# Start MongoDB, generate two 42-day datasets (m4_mixed and m5b_nr, seed 1), score them, load the
# published evaluation runs, and start the API (http://localhost:8000/docs) and dashboard
docker compose up --build
```

Open the dashboard at <http://localhost:8501>. The Compose file is for local use: it publishes MongoDB on port 27017 with the example password `example`.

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

## Features

`ran_detect.features.build_feature_table` produces one row per cell every 6 hours, describing the trailing 72 hours: deviation per KPI (against a rolling and a frozen baseline), step sharpness, trend, onset and duration, persistence, part of day, coupling with load, and context from neighbors, the same site, the change log and PCI relations. A row never depends on data at or after its window end.

```python
import pandas as pd

from ran_detect.features import build_feature_table
from ran_eval.feature_dataset import build_inputs
from ran_sim.scenarios import load_scenario_file

spec = load_scenario_file("config/scenarios/m4_mixed.yaml", seed=1)   # development seeds: 1-5
inputs, ground_truth = build_inputs(spec)                              # in memory, no MongoDB
features = build_feature_table(inputs, pd.Timestamp(spec.dataset.start))  # about 2.5 minutes
```

[`notebooks/04_feature_separation.ipynb`](notebooks/04_feature_separation.ipynb) tests the features against pass marks fixed in advance ([how they are computed](docs/M4_PROTOCOL.md)), on 250 events over seeds 1-5:

| Criterion | Feature, window | Pass mark | AUC (95% CI) | Result |
|---|---|---|---|---|
| Interference drift vs congestion | `dev_peak_hour`, event end | 0.90 | 0.887 (0.788-0.968) | miss |
| | `corr_prb`, event end | 0.90 | 0.578 (0.446-0.721) | miss |
| Step-shaped vs gradual | `step_sharpness`, 72h after onset | 0.85 | 0.785 (0.719-0.845) | miss |
| Benign vs degradation | `duration_h`, 72h after onset | 0.85 | 0.906 (0.866-0.943) | pass |
| | `recovered`, 72h after onset | either | 0.873 (0.817-0.927) | pass |
| Healthy cells, placebo labels | all 75 features, 12 pair-windows | at or under chance | 12 of 12 | pass |

The notebook also has AUC per feature by event age (6h, 24h, 72h, event end); the full table is [`docs/m4_auc_by_feature.csv`](docs/m4_auc_by_feature.csv).

### Confirmation on seeds 6-10

Looking at seeds 1-5 after the two misses suggested `dev_evening` and two new features. All three were then tested on seeds 6-10, with [the protocol](docs/M4_CONFIRMATION_PROTOCOL.md) committed first and [a single run](notebooks/05_feature_confirmation.ipynb). AUC with 95% CI; the pass mark applies to the bold cell.

| Feature | Pass mark | 6h | 24h | 72h | Event end | Result |
|---|---|---|---|---|---|---|
| `dev_evening`, drift vs congestion | 0.90 | 0.426 (0.297-0.553) | 0.715 (0.596-0.833) | 0.982 (0.949-1.000) | **0.997** (0.989-1.000) | pass |
| `corr_load_within_hour`, drift vs congestion | 0.90 | 0.455 (0.328-0.578) | 0.788 (0.682-0.888) | 0.950 (0.891-0.994) | **0.992** (0.974-1.000) | pass |
| `step_sharpness_hourly`, step vs gradual | 0.85 | 0.236 (0.173-0.304) | 0.829 (0.766-0.889) | **0.927** (0.884-0.964) | 0.930 (0.886-0.966) | pass |

None of the three is usable 6 hours after onset. The placebo check missed on these seeds: 10 of 12 pair-windows were at or under the limit, with both misses in step vs gradual (see the end of the notebook).

## Rules detector

Every 6 hours the detector scores each cell's feature row against five fault types with the rules in [`config/rules_v1.yaml`](config/rules_v1.yaml). Each type gets an independent match score in [0, 1] with evidence strings generated from the items that fired. An alert younger than about 24 hours is `cause_pending` and gets no type, and an alert that looks like a stadium event or a holiday is hidden. Severity (magnitude x persistence x traffic weight) orders the worklist.

```bash
python -m ran_sim generate --scenario config/scenarios/m4_mixed.yaml
python -m ran_detect run --dataset m4_mixed
# or both, in Docker: docker compose up --build
```

Results go to the `detections` collection, one document per cell and window end, including `also_affects`. The detector does not read `ground_truth`, and rerunning it replaces the dataset's detections.

### Results

Pass marks and metric definitions were [committed before tuning](docs/M5_PROTOCOL.md). Rules were tuned on seeds 1-10, frozen, and run once on seeds 11-20 (400 events). **17 of 22 marks pass.**

| | Mark | Seeds 1-10 (tuning) | Seeds 11-20 (validation) | Result |
|---|---|---|---|---|
| `step_change` detected | >= 0.90 | 1.00 | 0.99 | pass |
| `step_change` typed | >= 0.75 | 0.80 | 0.76 | pass |
| `step_change` median delay | <= 24h | 28h | 30h | **miss** |
| `coverage_hole` detected | >= 0.95 | 1.00 | 1.00 | pass |
| `coverage_hole` typed | >= 0.80 | 0.85 | 0.85 | pass |
| `coverage_hole` median delay | <= 24h | 14.5h | 16h | pass |
| `handover_cluster` detected | >= 0.85 | 1.00 | 1.00 | pass |
| `handover_cluster` typed | >= 0.80 | 0.68 | 0.64 | **miss** |
| `handover_cluster` median delay | <= 24h | 9h | 9h | pass |
| `interference_drift` detected | >= 0.90 | 0.81 | 0.73 | **miss** |
| `interference_drift` typed | >= 0.80 | 0.53 | 0.55 | **miss** |
| `interference_drift` median delay | <= 96h | 91h | 78h | pass |
| `congestion` detected | >= 0.90 | 1.00 | 1.00 | pass |
| `congestion` typed | >= 0.80 | 0.91 | 0.93 | pass |
| `congestion` median delay | <= 96h | 75h | 55.5h | pass |
| Episode precision | >= 0.80 | 0.88 | 0.87 | pass |
| False episodes per 100 cells per week | <= 2.0 | 1.78 | 1.85 | pass |
| precision@10 | >= 0.80 | 0.99 | 0.99 | pass |
| Stadium events kept off the worklist | >= 0.90 | 1.00 | 1.00 | pass |
| Cells put on the worklist by a public holiday | <= 1% | 0.40% | 0.34% | pass |
| Date-matched placebo, statistics outside their band | <= 1 | 2 | 1 | pass |
| False episodes per 100 cells per week, healthy-only datasets (seeds 1-10) | <= 1.0 | | 1.92 | **miss** |

The false-alarm rate barely depends on how many faults there are, so precision does: with 5 events per dataset instead of 40, the same rules give 2.17 false episodes per 100 cells per week and an episode precision of 0.38.

[`notebooks/06_rules_detector.ipynb`](notebooks/06_rules_detector.ipynb) has intervals, the multi-label confusion matrix, time to typed, results by event age, and LTE and NR false alarms separately. NR faults are in Milestone 5b, below.

### Milestone 5b: `rules_v2`, NR faults and cross-technology checks

The detector job now scores with [`config/rules_v2.yaml`](config/rules_v2.yaml); `rules_v1` is kept unchanged for comparison. What changed, and why, is in [`docs/M5_DIAGNOSIS.md`](docs/M5_DIAGNOSIS.md) and [`docs/M5B_PLAN.md`](docs/M5B_PLAN.md):

- UL interference evidence from the afternoon hours (12:00-18:00), over 7 days and over 72 hours.
- A new `watch` status: a weak alert that matches no fault type waits for its 4th consecutive window before it reaches the worklist. Alerts with several KPIs far out together skip the wait.
- Handover failures on one or two relations with healthy radio on both sides count as a handover cluster; a PCI conflict is support, and the evidence says "no PCI change on record" when there is none. Failures caused by a weak target cell, or towards a whole site, are told apart.
- The simulator gained NR power control (UE transmit power with open and closed loop, a 23 dBm cap and UL BLER beyond it), NR coverage holes and ducts, co-sited ducts and handover decoys. Healthy columns other than NR UE transmit power are byte-identical to the generator at tag `m5-validated`.

Marks were [committed before tuning](docs/M5B_PROTOCOL.md), tuned on seeds 1-10 (41 of 41 in-sample, [`tune.json`](docs/m5b/tune.json)), frozen, and run once on seeds 101-110 on 40 datasets ([`validate.json`](docs/m5b/validate.json)). **38 of 41 marks pass.**

| Mark | Seeds 101-110 | `rules_v1` | Result |
|---|---|---|---|
| False episodes /100 cells/week, healthy (<= 1.30) | 1.26 | 1.74 | pass |
| Same, NR cells (<= 2.00) | 1.49 | 2.06 | pass |
| Same, low density (<= 1.30) / precision (>= 0.45) | 1.25 / 0.50 | 1.74 / 0.42 | pass |
| Same, mixed (<= 1.50) / precision (>= 0.85) | 1.21 / 0.91 | 1.68 / 0.88 | pass |
| `step_change` median delay to alert (<= 24h) | 25h | 27.5h | **miss** |
| `interference_drift` median delay to alert (<= 96h) | 125.5h | 103h | **miss** |
| `interference_drift` detected, events from 2 dB (>= 0.90) | 0.868 | 0.868 | **miss** |
| `handover_cluster` typed (>= 0.90) | 1.00 | 0.63 | pass |
| NR duct detected / typed / delay (>= 0.85 / >= 0.60 / <= 120h) | 1.00 / 0.88 / 55h | 1.00 / 0.95 / 52h | pass |
| NR coverage hole detected / typed / delay (>= 0.90 / >= 0.70 / <= 36h) | 1.00 / 1.00 / 14.5h | 1.00 / 0.82 / 14.5h | pass |
| Co-sited pairs linked / NR-only faults with LTE anchor listed / FDD cells at ducted sites listed | 0.90 / 0 / 1.6% | | pass |
| Handover decoys typed as handover (<= 15%) | 8.8% (X2 0/27, target-side hole 5/30 = 17%) | | pass |

Read the three misses and the thin margins together:

- **False episodes on these ten seeds were 1.26 per 100 cells per week** (95% interval 0.93-1.67), so the healthy mark of 1.30 passed narrowly. Low density was 1.25 (0.91-1.63). The held-out run of Milestone 7, on 30 seeds, gives 1.43 (1.22-1.68): a miss.
- **Drift, all events versus the marked subsets.** The marks judge detection from 2 dB effective and typing from 4 dB; over all 80 drift events the numbers are lower:

  | | Events | Detected | Typed |
  |---|---|---|---|
  | From 2 dB effective (mark: detected >= 0.90) | 53 | 0.868 | |
  | From 4 dB effective (mark: typed >= 0.75) | 40 | | 0.875 |
  | **All events** | 80 | **0.64** | **0.48** |

  `rules_v1` gets 0.66 and 0.46. The afternoon-UL fix improved drift on the tuning seeds and did not carry over.
- **Target-side coverage holes are confused with handover faults 17% of the time** (5 of 30 decoys typed as `handover_cluster`). Site-wide X2 faults never are (0 of 27). The pooled decoy mark (8.8%, <= 15%) passes only because the X2 decoys dilute it.
- **Seed 109 has seven coverage holes, not eight** (79 coverage-hole events in total). `m4_mixed` places as many as fit.

The other marks (time to worklist per type, precision@10, stadiums, holidays, placebo, routine PCI conflicts) pass; the full table with intervals is in `validate.json`. The three misses are discussed in [`docs/M5B_RESULTS.md`](docs/M5B_RESULTS.md).

## API and dashboard

`ran_api` (FastAPI, port 8000) reads MongoDB and writes nothing. `dashboard/` (Streamlit and Plotly, port 8501) reads **only through the API**; it has no database access, and a test checks that it imports none. Both are started by `docker compose up`.

| Endpoint | Returns |
|---|---|
| `GET /datasets`, `/cells/{tech}`, `/detections`, `/worklist` | datasets with their seed-range status; cells with latest severity; alerts; the worklist at a window end with counts of what it holds back |
| `GET /kpis/{tech}/{cell}`, `/correlation/{cell}`, `/changes/{cell}` | KPI series with the stored baseline band and alert windows; a cell next to its same-site other-technology cell; `change_log` entries |
| `GET /ground_truth` | injected events, labelled synthetic; the only endpoint that serves them |
| `GET /eval/ranges`, `/eval/runs`, `/eval/runs/{id}`, `/eval/events`, `/eval/limitations` | evaluation runs, each with its seed range and status; per-event outcomes; the drift limitation |

The detector job stores the baseline it scored against in `baselines`, so the band drawn is the one used. Evaluation runs are published by `python -m ran_eval.publish`, which re-scores the cached 5b runs and stops if any number differs from `docs/m5b/tune.json` or `validate.json`; all four runs (`rules_v1` and `rules_v2`, seeds 1-10 and 101-110) reproduce. The verified runs are in `docs/m5b/eval_published.json`. The two held-out runs (`rules_v2`, one per arm) are in `docs/m7/eval_published.json`, written from `docs/m7/heldout.json` by `python -m ran_eval.m7_report`. Compose loads both files.

| Page | What it shows |
|---|---|
| Worklist | Ranked cells, with a banner counting alerts held back (cause pending, watch, hidden) so the list is never silently shorter than the alerts |
| 4G, 5G | Cell table; KPI series with baseline band and alert windows shaded; the five match scores; evidence; parameter changes. The 5G tab defaults to the NR KPIs |
| Correlation | A cell and its same-site other-technology cell on one time axis, flagged when both are on the worklist |
| Map | Cells coloured by severity on OpenStreetMap tiles, or a plain latitude/longitude plot offline |
| Evaluation | Marks for the chosen run with passes and misses, confusion matrix, delay distribution, calibration |
| Drift vs effective dB | Detection and typing rate by effective dB with intervals, every drift event, and the all-event numbers next to the marked subsets |

Things to know when reading the dashboard:

- **The demo datasets are deliberately fault-dense.** `m4_mixed` and `m5b_nr` inject many faults and benign events into six weeks so that every page has something to show. The share of cells on the worklist (68 of 280 at the window in the screenshot) is not what to expect from a real network; false-alarm rates are measured separately, on healthy and low-density datasets (see Milestone 5b).
- **Unexplained alerts.** An alert that no fault type matches is labelled `unexplained` and says why it is listed: how many consecutive windows it has lasted, or that several KPIs shifted far together. They are common: 706 of the 2,770 listed cell-windows in `m5b_nr`. The stored detection does not name the KPIs involved.
- **Seed ranges.** Every evaluation view states its range and status, from `/eval/ranges`: 1-10 tuning (in-sample), 101-110 validation (spent), 1001-1030 held-out (spent). The dashboard datasets are seed 1, so they are in-sample too.
- **The drift limitation** (0.64 detected and 0.48 typed over all drift events; 0.868 from 2 dB and 0.875 typed from 4 dB) is shown on the Worklist, Evaluation and Drift pages. The text comes from `/eval/limitations`, which gives the figures on seeds 101-110 and, when published, on held-out arm A (seeds 1001-1030).
- **Ground truth** is off by default and appears only behind the sidebar overlay, labelled synthetic.
- **Calibration** is descriptive. No pass mark refers to it, and the match score is not a probability.
- The drift page offers the Milestone 5b and Milestone 7 runs. Milestone 5's seeds 11-20 are not in it.

Screenshots, from the Compose stack (`m5b_nr`, window end 2024-07-06; the evaluation pages use `m4_mixed`):

| | |
|---|---|
| [Worklist](docs/dashboard/1_worklist.png) | [4G](docs/dashboard/2_4g.png) |
| [5G, NR duct with the synthetic overlay on](docs/dashboard/3_5g_nr.png) | [Correlation, a co-sited duct (5G_cell_53 and 4G_cell_139)](docs/dashboard/4_correlation_cosited_duct.png) |
| [Map](docs/dashboard/5_map.png) | [Evaluation](docs/dashboard/6_evaluation.png) |
| [Drift against effective dB](docs/dashboard/7_drift.png) | [Evaluation, held-out arm B](docs/dashboard/8_evaluation_arm_b.png) |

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
Milestone 3: Baseline and deviations ✅
Milestone 4: Feature extraction (two pre-registered pass marks missed, replacements confirmed on seeds 6-10, see above)
Milestone 5: Rules and severity (17 of 22 pre-registered pass marks, see above)
Milestone 5b: `rules_v2`, NR faults, cross-technology checks (38 of 41 pre-registered pass marks, see above)
Milestone 6: API and dashboard (no rule, feature or threshold changed; see above)
Milestone 7: held-out evaluation (arm A 39 of 41 marks, arm B 13 of 41, see below)

## Milestone 7: held-out evaluation

The protocol, marks and predictions are in [`docs/M7_PROTOCOL.md`](docs/M7_PROTOCOL.md), committed before the run. Results are in [`docs/M7_RESULTS.md`](docs/M7_RESULTS.md): every mark next to seeds 101-110, the prediction scorecard (2 of 6 right for arm A, 3 of 6 for arm B) and what is reported without marks.

| | Arm A | Arm B |
|---|---|---|
| Marks passed | 39 of 41 | 13 of 41 |
| Healthy false episodes /100 cells/week (<= 1.30) | 1.43 | 37.8 |
| Low-density precision (>= 0.45) | 0.47 | 0.037 |

Arm B tests traffic and noise shape, not different physics: both models share the KPI relationships and the same author. The cause of its failure is not identified.

After the run, each `v2` ingredient was switched on alone and the stress tests and ablations of the protocol were run, all on seeds 1-10: [`docs/M7_EXPLORATORY.md`](docs/M7_EXPLORATORY.md). **It is exploratory and in-sample**; it does not identify the cause of the arm B failure on unseen data and changes no result.

```bash
python -m ran_eval.m7_explore build    # about 5 hours on mains; cached in results/m7/explore
python -m ran_eval.m7_explore report
```

**Seeds 1001-1030 are spent.** `python -m ran_eval.m7 run` refuses to run while `docs/m7/heldout.json` exists.

## Roadmap

- Milestone 8: ML comparison and polish (not started)

## License

[MIT](LICENSE)
