# RAN Degradation Detector

[![CI](https://github.com/achrefcherif1998/ran-degradation-detector/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/achrefcherif1998/ran-degradation-detector/actions/workflows/ci.yml)

**Built with:** Python, FastAPI, Streamlit, MongoDB, Docker

Detects and diagnoses degrading 4G/5G cells from hourly KPIs, with a ranked worklist, API and dashboard. Evaluated only on simulated networks.

## What is this?

A mobile network is thousands of antennas (cells), each one reporting numbers every hour: how many users are connected, how fast their data is, how many calls drop, how much interference it hears. Engineers cannot watch all of them by hand.

**RAN Degradation Detector** is a tool that watches the hourly KPIs (key performance indicators) of 4G and 5G cells, learns what "normal" looks like for each cell, notices when a cell starts to go wrong, and says what the likely cause is, with evidence. It produces a ranked worklist: look at these cells first, this is probably the problem, and this is why.

### What it can do

- **Learns normal per cell.** A baseline for each cell by hour of day and weekday or weekend, so a busy city cell at 6pm and a quiet rural cell at 3am are each judged against their own normal.
- **Diagnoses, not just flags.** Each alert gets an independent match score for five fault types: congestion, interference drift (a daytime interference rise on coastal cells, caused by atmospheric ducting), step change (a sudden power or bandwidth cut), coverage hole (for example a tilt change) and handover cluster (conflicting cell identities).
- **Avoids false alarms from harmless events.** A stadium event or a public holiday changes traffic without a fault, and the tool tries not to flag them.
- **Ranks by importance.** Severity combines how big the deviation is, how long it has lasted, how much traffic the cell carries, and how likely a benign cause is. Alerts that are too young or too weak to classify are shown as held back, not hidden.
- **Understands 4G and 5G together.** Separate 4G and 5G views, and a correlation view that puts a cell next to the other-technology cell on the same site, so a problem that affects both can be viewed in one place.
- **Explains itself.** Every alert carries plain-language evidence and the baseline band it was compared against.
- **Dashboard and API.** A Streamlit dashboard (worklist, 4G, 5G, correlation, map, evaluation, drift analysis) on top of a FastAPI service and MongoDB, started with one `docker compose up`.
- **Scenario simulator.** A configurable generator of synthetic networks with injected faults and recorded ground truth, so the detector can be measured against the truth.
- **Pre-registered evaluation** (pass criteria written down before each test run). Marks, held-out seeds and misses are all documented. See the results and the limitations below.

### What to know first

Real operator data is not public, so the tool has been evaluated only on simulated networks. It works mostly well on data from its own simulator. On a second simulator with a different traffic and noise model the evaluated `rules_v2` fails badly; `rules_v3`, which adds a guard designed after that failure, does much better there but still misses 16 of 41 marks. All results are reported, with their limits, below.

![Worklist: ranked cells with a banner counting held-back alerts](docs/dashboard/1_worklist.png)

Worklist page (synthetic data).

## Try it

With Docker and Docker Compose. Docker Desktop must be running, and ports 8501, 8000 and 27017 must be free. The first start takes several minutes.

```bash
# Start MongoDB, generate two 42-day datasets (m4_mixed and m5b_nr, seed 1), score them, load the
# published evaluation runs, and start the API (http://localhost:8000/docs) and dashboard
docker compose up --build
```

Open the dashboard at <http://localhost:8501>. The Compose file is for local use: it publishes MongoDB on port 27017 with the example password `example`.

To stop it:

```bash
docker compose down
```

<details>
<summary>Run the generator outside Docker</summary>

To run the generator outside Docker (MongoDB from Compose on localhost:27017):

```bash
pip install -e ".[dev]"
python -m ran_sim generate --scenario config/scenarios/healthy.yaml
```

`MONGO_URI` or `--mongo-uri` selects the server, `--database` the database (default `ran`). `--seed` overrides `dataset.seed`.

</details>

## Results in plain words

> `rules_v3` is `rules_v2` plus a guard for low-volume rate KPIs; no weight or threshold differs. The guard was designed **after** `rules_v2` failed on arm B, so arm B's failure is not an unseen test of it. It was examined on seeds 1-10 and validated once on fresh seeds 2001-2030: arm A 39 of 41 marks, arm A with counted rates 37 of 41, arm B 25 of 41. It reacts more slowly to some handover failures (arm B: 90th percentile 41 h, 2.5% never alerted), and very high traffic volume was not tested. On COOPER, a public synthetic dataset without fault labels, only descriptive results are possible.

The COOPER run has not been made yet. One run on 30 seeds per scenario family, marks and predictions committed before it; the arms are never pooled.

| Arm | Rules | Pre-registered marks passed | False episodes /100 cells/week, healthy (mark <= 1.3) | Low-density precision (mark >= 0.45) |
|---|---|---:|---:|---:|
| A | `rules_v2` | 39 of 41 | 1.379 | 0.4847 |
| A | `rules_v3` | 39 of 41 | 1.379 | 0.4847 |
| A with counted rates | `rules_v2` | 13 of 41 | 20.74 | 0.06403 |
| A with counted rates | `rules_v3` | 37 of 41 | 1.374 | 0.4799 |
| B | `rules_v2` | 13 of 41 | 36.35 | 0.04046 |
| B | `rules_v3` | 25 of 41 | 4.498 | 0.2138 |

- **Arm A:** the first simulator. Its rates are exact, so the guard changes nothing there.
- **Arm A with counted rates:** the same networks and faults, with each rate counted from a finite number of attempts, as a real network counts it.
- **Arm B:** counted rates, and a second traffic and noise model.

On arm A, `rules_v3` detected 0.9792 to 1 of the injected 4G step changes, coverage holes, handover clusters and congestion events and typed 0.8042 to 0.9791 correctly; for 4G interference drift, over all events, it was 0.7333 detected and 0.5375 typed; for the 5G ducts and coverage holes, 0.9944 detected and 0.8722 to 0.9389 typed.

Everything measured, including what the guard costs, is in [M8 results](docs/M8_RESULTS.md). The earlier held-out evaluation of `rules_v2` on seeds 1001-1030 (arm A 39 of 41, arm B 13 of 41) is in [M7 results](docs/M7_RESULTS.md).

**Glossary**

- **Seed:** the number that fixes one random synthetic network and its data; the same seed gives the same data.
- **Mark:** a pass threshold for one measurement, written down before the run.
- **Held-out / validation:** data from seeds that nothing was built or tuned on, generated only after the rules and marks were fixed.
- **Spent:** a seed range that has already had its evaluation run, so it no longer counts as unseen.
- **Arm:** one version of the simulator in an evaluation run, listed above.
- **`rules_v2`, `rules_v3`:** the frozen sets of detection rules ([`config/rules_v2.yaml`](config/rules_v2.yaml), [`config/rules_v3.yaml`](config/rules_v3.yaml)).
- **Effective dB:** the largest uplink noise rise injected on a drift event's cell (ground-truth severity x 20 dB).

### Limitations

- **Arm B still fails.** `rules_v3` misses 16 of 41 marks there, with 4.498 false episodes per 100 healthy cells per week against a mark of 1.3. The guard does nothing about autocorrelated or heavy-tailed noise.
- **Handover clusters reach the worklist later with the guard:** median 29 h against 8 h on arm B.
- **Weak interference drift is missed.** On arm A, 0.7333 of all drift events are detected and 0.5375 typed; from 4 dB effective, 0.8897 are typed correctly.
- **Overlapping faults are mistyped.** With events moved onto cells that already have one, the share typed correctly falls to 0.18 for handover clusters, 0.30 for interference drift and 0.61 for congestion, although nearly all are still detected.
- **Inland ducts are read as interference drift.** A duct-shaped UL interference rise on inland cells was detected 80 of 80 times and typed as drift 78 times: the rules cannot tell an inland cell from a coastal one.

The inland duct and overlap figures are exploratory, in-sample and for `rules_v2` (seeds 1-10, [study](docs/M7_EXPLORATORY.md)); the others are from the validation run.

## How it works

1. **Simulate:** a generator makes synthetic KPIs for 40 sites, 200 LTE cells and 80 5G cells, with injected faults and recorded ground truth.
2. **Compare:** each cell-hour is scored against that cell's own history, as a robust z-score per KPI.
3. **Diagnose:** every 6 hours, rules read each cell's trailing 72 hours and score five fault types, with evidence.
4. **Rank and show:** severity orders a worklist, served by a FastAPI service to a Streamlit dashboard.

## Where to go next

| If you are | Start with | Then |
|---|---|---|
| A recruiter or first-time visitor | [Results in plain words](#results-in-plain-words) | [Screenshots](#screenshots), [About](#about) |
| A telecom (RF/RNO) engineer | [Scenarios](docs/ARCHITECTURE.md#scenarios) | [Rules detector](docs/ARCHITECTURE.md#rules-detector), [API and dashboard](docs/ARCHITECTURE.md#api-and-dashboard) |
| A data scientist | [Protocols and results](#protocols-and-results) | [Baseline and deviations](docs/ARCHITECTURE.md#baseline-and-deviations), [Features](docs/ARCHITECTURE.md#features), [Milestone 7 details](docs/ARCHITECTURE.md#milestone-7-held-out-evaluation) |
| A developer | [Try it](#try-it) | [Development](#development), [Architecture and detail](docs/ARCHITECTURE.md), [Baseline data](docs/ARCHITECTURE.md#baseline-data), [Milestones](docs/ARCHITECTURE.md#milestones) |

## Screenshots

| Held-out arm A | Held-out arm B |
|---|---|
| ![Evaluation page, held-out arm A](docs/dashboard/6_evaluation.png) | ![Evaluation page, held-out arm B](docs/dashboard/8_evaluation_arm_b.png) |

Screenshots, from the Compose stack (`m5b_nr`, window end 2024-07-06; the evaluation pages use `m4_mixed`):

| | |
|---|---|
| [Worklist](docs/dashboard/1_worklist.png) | [4G](docs/dashboard/2_4g.png) |
| [5G, NR duct with the synthetic overlay on](docs/dashboard/3_5g_nr.png) | [Correlation, a co-sited duct (5G_cell_53 and 4G_cell_139)](docs/dashboard/4_correlation_cosited_duct.png) |
| [Map](docs/dashboard/5_map.png) | [Evaluation](docs/dashboard/6_evaluation.png) |
| [Drift against effective dB](docs/dashboard/7_drift.png) | [Evaluation, held-out arm B](docs/dashboard/8_evaluation_arm_b.png) |
| [Evaluation, Milestone 8 arm B with `rules_v3`](docs/dashboard/9_evaluation_m8.png) | |

What each page shows is in [API and dashboard](docs/ARCHITECTURE.md#api-and-dashboard).

## What this does not show

- **Performance on a real network.** The data, the faults and the ground truth all come from this repository's simulator.
- **Robustness to different physics.** Arm B changes counting, traffic and noise shape; both models share the KPI relationships and the same author.
- **That arm B is an unseen test of `rules_v3`.** The guard was designed after `rules_v2` failed there.
- **Behaviour at very high traffic volume**, which was not tested.
- **Anything about COOPER**, which has not been run.
- **A comparison with machine learning.** No ML baseline has been built.
- **Probabilities.** The match score of a fault type is not one, and calibration is reported descriptively only.
- **Independent review.** The protocols were committed before their runs, by the same author who wrote the simulator and the rules.
- **Fresh data for further work.** Seeds 101-110, 1001-1030 and 2001-2030 are spent; a changed rule set needs a new reserved range.

## Protocols and results

| Stage | Committed before the run | Results |
|---|---|---|
| Features | [M4](docs/M4_PROTOCOL.md), [M4 confirmation](docs/M4_CONFIRMATION_PROTOCOL.md) | [Features](docs/ARCHITECTURE.md#features) |
| `rules_v1` | [M5](docs/M5_PROTOCOL.md) | [`validate.json`](docs/m5/validate.json), [diagnosis](docs/M5_DIAGNOSIS.md) |
| `rules_v2` | [M5b](docs/M5B_PROTOCOL.md) | [M5b results](docs/M5B_RESULTS.md) |
| Held-out | [M7](docs/M7_PROTOCOL.md) | [M7 results](docs/M7_RESULTS.md) |
| `rules_v3` | [M8](docs/M8_PROTOCOL.md) | [M8 results](docs/M8_RESULTS.md), [tuning note](docs/M8_TUNING.md) |
| After the run (in-sample) | none | [M7 exploratory study](docs/M7_EXPLORATORY.md) |

Design decisions are in [`docs/DECISIONS.md`](docs/DECISIONS.md), the specification in [`docs/SPEC.md`](docs/SPEC.md). Commit hashes cited in the documents are from before a one-time history rewrite; [`docs/HISTORY_REWRITE.md`](docs/HISTORY_REWRITE.md) maps them.

## Development

```bash
docker compose up -d mongo   # the smoke tests need a real MongoDB
python -m pytest -q   # not bare `pytest`: the dashboard tests import from the repository root
ruff check .
mypy .
```

Tests default to the Compose credentials; set `MONGO_URI` to use another server.

## Roadmap

- Milestone 8: a volume guard for low-volume rate KPIs (`rules_v3`), validated on seeds 2001-2030 ([results](docs/M8_RESULTS.md)). The descriptive COOPER run is still to come. An ML comparison has not been started.

## About

Built by **Achref Cherif**: ICT master's in Padua, RF/RNO (radio network planning and optimisation) background at Huawei.<br>
I built it to turn field RF/RNO experience into a data-analysis project.<br>
GitHub: [achrefcherif1998](https://github.com/achrefcherif1998)

## License

[MIT](LICENSE)
