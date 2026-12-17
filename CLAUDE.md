# Claude Code Instructions

Before making changes to this repository, read `docs/SPEC.md` to understand the project requirements and design decisions.

## Running the Stack

```bash
# Start all services
docker compose up --build

# Run tests
pytest -q

# Run lint
ruff check .

# Run type checking
mypy .
```

## Project Structure

- `src/ran_sim/` - Synthetic KPI generator
- `src/ran_detect/` - Detection engine
- `src/ran_api/` - FastAPI service
- `src/ran_eval/` - Batch evaluation
- `dashboard/` - Streamlit UI
- `config/` - Topology and rules configuration
- `notebooks/` - Analysis notebooks
- `tests/` - Unit tests

## Development Workflow

1. Create a branch for your work
2. Make changes
3. Run `docker compose up` to test locally
4. Run `pytest -q` to verify tests pass
5. Run `ruff check .` to ensure clean code
6. Commit with clear message (`feat(sim): healthy baseline generator`)
7. Push and open PR

## Documentation Requirements

- From Milestone 6 on (when the dashboard exists), every PR must include a screenshot of the dashboard showing the change
- Update README with new features and usage examples
- Keep documentation in sync with code changes