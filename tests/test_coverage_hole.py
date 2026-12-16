"""coverage_hole: RSRP loss after a downtilt, with neighbours absorbing traffic."""
from datetime import datetime, timezone

import numpy as np
import pytest

from ran_sim.generator import generate_kpi_series
from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile
from ran_sim.topology import generate_topology

_, CELLS = generate_topology(seed=42)
BY_NAME = {c.name: c for c in CELLS}
NAME = "4G_cell_21"
SPEC = ScenarioFile.model_validate({
    "dataset": {"id": "t", "seed": 42, "start": "2024-06-03"},
    "scenarios": [{
        "id": "hole_01", "type": "coverage_hole", "target": {"cells": [NAME]}, "start_day": 27,
        "params": {"duration_days": 10, "start_hour": 2, "extra_downtilt_deg": 6,
                   "rsrp_loss_db": 10, "users_lost": 0.3, "absorbing_neighbors": 3,
                   "neighbor_load_increase": 0.25},
    }],
})
INJ = build_injections(SPEC, CELLS)
GT, = INJ.ground_truth
NEIGHBORS = BY_NAME[NAME].neighbors[:3]
WINDOW = slice(27 * 24 + 2, 37 * 24 + 2)


def expected(value, neutral):
    out = np.full(1008, float(neutral))
    out[WINDOW] = value
    return out


def test_only_the_target_and_its_absorbing_neighbours_are_hooked():
    assert set(INJ.hooks) == {NAME, *NEIGHBORS}


def test_target_loses_rsrp_and_users_over_exactly_the_window():
    hooks = INJ.hooks[NAME]
    assert set(hooks) == {"rsrp_offset_db", "load_multiplier"}
    np.testing.assert_array_equal(hooks["rsrp_offset_db"], expected(-10, 0))
    np.testing.assert_allclose(hooks["load_multiplier"], expected(0.7, 1))


@pytest.mark.parametrize("neighbor", NEIGHBORS)
def test_neighbours_gain_load_and_nothing_else(neighbor):
    hooks = INJ.hooks[neighbor]
    assert set(hooks) == {"load_multiplier"}
    np.testing.assert_allclose(hooks["load_multiplier"], expected(1.25, 1))


def test_ground_truth():
    assert GT["scenario_type"] == "coverage_hole" and GT["label"] == "degradation"
    assert GT["cell_names"] == [NAME]
    assert set(GT["spill_cells"]) == set(NEIGHBORS)
    assert GT["start"] == datetime(2024, 6, 30, 2, tzinfo=timezone.utc)
    assert GT["end"] == datetime(2024, 7, 10, 2, tzinfo=timezone.utc)
    assert 0 < max(GT["spill_cells"].values()) < GT["severity"] <= 1


def test_change_log_records_the_tilt_change_and_its_revert():
    tilt = round(BY_NAME[NAME].tilt, 1)
    assert [e["parameter"] for e in INJ.change_log] == ["tilt", "tilt"]
    assert [(e["old_value"], e["new_value"]) for e in INJ.change_log] == [
        (tilt, round(tilt + 6, 1)), (round(tilt + 6, 1), tilt),
    ]


def test_signature_on_target():
    a = generate_kpi_series(BY_NAME[NAME], seed=11)
    b = generate_kpi_series(BY_NAME[NAME], seed=11, **INJ.hooks[NAME])
    ok = np.zeros(1008, bool)
    ok[WINDOW] = True
    ok &= (a.prb_util_dl > 0).to_numpy()

    def shift(col):
        return float((b[col] - a[col])[ok].mean())

    assert -10.5 < shift("rsrp_avg") < -9
    assert shift("sinr_dl_avg") < -2
    assert shift("sinr_ul_pusch") < -3
    assert shift("prb_util_dl") < -3


@pytest.mark.parametrize("neighbor", NEIGHBORS)
def test_signature_on_neighbours(neighbor):
    a = generate_kpi_series(BY_NAME[neighbor], seed=11)
    b = generate_kpi_series(BY_NAME[neighbor], seed=11, **INJ.hooks[neighbor])
    ok = np.zeros(1008, bool)
    ok[WINDOW] = True
    ok &= (a.prb_util_dl > 0).to_numpy()
    assert b.rrc_users_max[ok].mean() > 1.15 * a.rrc_users_max[ok].mean()
    assert (b.prb_util_dl - a.prb_util_dl)[ok].mean() > 0
    assert b.rsrp_avg.equals(a.rsrp_avg)
