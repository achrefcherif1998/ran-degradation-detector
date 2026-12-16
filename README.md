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
python -m ran_sim generate --scenario config/scenarios/healthy.yaml --seed 42
```

`MONGO_URI` or `--mongo-uri` selects the server, `--database` the database (default `ran`).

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

## Roadmap

- Milestone 2: Injectors and ground truth
- Milestone 3: Baseline detection
- Milestone 4: Feature extraction
- Milestone 5: Rules and severity
- Milestone 6: API and dashboard
- Milestone 7: Batch evaluation
- Milestone 8: ML comparison and polish

## License

MIT License