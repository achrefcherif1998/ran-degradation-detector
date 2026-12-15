# RAN Degradation Detector

Synthetic 4G/5G cell KPI generator with rules-based degradation detection.

## Quick Start

```bash
# Clone and setup
# (in project root)
docker compose up --build

# View dashboard at http://localhost:8501
# API at http://localhost:8000
```

## What it does

- Generates realistic synthetic network KPIs for 40 sites, 200 LTE cells, 80 5G cells
- Detects degradation patterns: interference drift, step change, congestion, handover cluster, coverage hole
- Provides prioritized worklist for optimization engineers
- Includes evaluation framework for validation

## Status

Milestone 0: Repository skeleton and documentation ✅

## Roadmap

- Milestone 1: Topology and baseline generator
- Milestone 2: Injectors and ground truth
- Milestone 3: Baseline detection
- Milestone 4: Feature extraction
- Milestone 5: Rules and severity
- Milestone 6: API and dashboard
- Milestone 7: Batch evaluation
- Milestone 8: ML comparison and polish

## License

MIT License