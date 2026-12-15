# Design Decisions

## Milestone 0 Decisions

- **Repository Structure**: Docker-first development with clear separation of concerns. Each major component has its own Python package (`src/ran_sim`, `src/ran_detect`, etc.)
- **Database**: MongoDB 7 with time-series collections for KPI data, using the `timeField` and `metaField` configuration for efficient querying.
- **Configuration**: Pydantic models for all configuration objects to ensure type safety.
- **Testing**: pytest for unit tests, with a smoke test for the baseline generator.
- **Linting**: ruff for code quality, mypy for type checking.
- **CI**: GitHub Actions running lint and tests on every push/PR.

## Assumptions

- MongoDB will be available in the CI environment for testing
- Network connectivity for downloading Docker images
- Sufficient disk space for MongoDB volume
- Python 3.11 environment available

## Next Steps

- Implement topology builder in `src/ran_sim`
- Create baseline KPI generator
- Write smoke test for generator
- Validate physical relationships in generated data