"""A duct on every coastal TDD cell must survive common-mode removal."""
from typing import Any

import numpy as np
import pandas as pd
import pytest

from ran_detect.baseline import compute_deviations, load_config, remove_common_mode
from ran_sim import GeneratorConfig, TopologyConfig
from ran_sim.generator import generate_all_dataframes
from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile
from ran_sim.topology import generate_topology

KPIS = ["ul_interference_dbm", "sinr_ul_pusch"]


@pytest.fixture(scope="module")
def afternoon() -> dict[str, Any]:
    """Raw and common-mode-adjusted z on LTE, days 26-28, 14-17h."""
    spec = ScenarioFile.model_validate({
        "dataset": {"id": "full_duct", "seed": 42, "start": "2024-06-03"},
        "scenarios": [{
            "id": "duct", "type": "interference_drift",
            "target": {"tech": "lte", "duplex": "TDD", "area_type": "coastal"},
            "start_day": 24,
            "params": {"duration_days": 14, "ramp_days": 2, "peak_db": 12, "spill": 0},
        }],
    })
    _, topology = generate_topology(seed=42)
    injections = build_injections(spec, topology)
    config = GeneratorConfig(
        topology=TopologyConfig(sites={}, area_params={}, scenarios=[]), scenarios=[], seed=42
    )
    lte, _ = generate_all_dataframes(config, start=spec.dataset.start, hooks=injections.hooks)

    full = load_config()
    subset = full.with_kpis({k: full.kpis[k].model_dump() for k in KPIS})
    raw = compute_deviations(lte, subset).z
    lte_cells = [c for c in topology if c.name.startswith("4G_")]
    table = pd.DataFrame(
        [{"cell_name": c.name, "tech": "lte", "area_type": c.area_type} for c in lte_cells]
    )
    adjusted = remove_common_mode(raw, table, config=subset)

    names = raw.index.get_level_values("cell_name")
    ts = raw.index.get_level_values("ts")
    day = (ts.normalize() - pd.Timestamp(spec.dataset.start)).days
    window = np.asarray((day >= 26) & (day <= 28) & ts.hour.isin(range(14, 18)))
    coastal = {d: {c.name for c in lte_cells if c.area_type == "coastal" and c.duplex_mode == d}
               for d in ("TDD", "FDD")}
    return {
        "raw": raw, "adjusted": adjusted, "n_targets": len(coastal["TDD"]),
        "targets": window & names.isin(coastal["TDD"]),
        "controls": window & names.isin(coastal["FDD"]),
    }


def test_every_coastal_tdd_cell_is_a_target(afternoon: dict[str, Any]) -> None:
    assert afternoon["n_targets"] == 28


@pytest.mark.parametrize("kpi", KPIS)
def test_duct_still_deviates_after_common_mode_removal(afternoon: dict[str, Any], kpi: str) -> None:
    before = afternoon["raw"][kpi][afternoon["targets"]].median()
    after = afternoon["adjusted"][kpi][afternoon["targets"]].median()
    assert before > 1.0, "the duct must be visible before removal for this test to mean anything"
    assert after > 0.9 * before


@pytest.mark.parametrize("kpi", KPIS)
def test_unaffected_coastal_cells_are_not_pushed_off_zero(afternoon: dict[str, Any], kpi: str) -> None:
    assert abs(afternoon["adjusted"][kpi][afternoon["controls"]].median()) < 0.25
