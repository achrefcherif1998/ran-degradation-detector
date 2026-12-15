# Design Decisions

## Milestone 0 Decisions
- Repository structure: Docker-first with clear separation of concerns
- Database: MongoDB 7 time-series collections
- Config: Pydantic models for type safety
- Testing: pytest with smoke test
- CI: GitHub Actions lint and tests

## Milestone 1 Decisions
- **Latent Variable Model**: All KPIs derived from underlying physical variables (users, path loss, noise floor) rather than independent sampling
- **Vectorization**: NumPy operations across all cells/times simultaneously where possible
- **Parameter Storage**: All baseline parameters moved to config/topology.yaml
- **Determinism**: Single seed controls all random processes via numpy's random generator
- **Topology Generation**: Exact counts enforced via validation function

## Assumptions
- MongoDB available in CI environment
- 42-day dataset ~201,600 LTE docs + 80,640 NR docs fits memory
- Linear relationship between SINR and CQI for simplicity
- TDD cells carry 2x traffic of FDD in same sector (per spec)
- Coastal interference modeled as UL noise floor increase for facing_sea cells