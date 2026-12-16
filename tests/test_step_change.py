"""step_change: an abrupt, sustained power or bandwidth change at one timestamp."""
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from ran_sim.generator import generate_kpi_series
from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile
from ran_sim.topology import generate_topology

_, CELLS = generate_topology(seed=42)
BY_NAME = {c.name: c for c in CELLS}
NAME = "4G_cell_21"


def spec(**params):
    return ScenarioFile.model_validate({
        "dataset": {"id": "t", "seed": 42, "start": "2024-06-03"},
        "scenarios": [{
            "id": "step_01", "type": "step_change", "target": {"cells": [NAME]},
            "start_day": 26, "params": {"duration_days": 10, "start_hour": 3, **params},
        }],
    })


def series(**hooks):
    return generate_kpi_series(BY_NAME[NAME], seed=11, **hooks)


def changed_columns(a, b):
    return {c for c in a.columns if not a[c].equals(b[c])}


def test_needs_something_to_change():
    with pytest.raises(ValidationError, match="must set"):
        spec()


def test_window_end_accounts_for_the_start_hour():
    raw = spec(tx_power_offset_db=-6).model_dump()
    raw["scenarios"][0]["params"]["duration_days"] = 16
    with pytest.raises(ValidationError, match="past the end"):
        ScenarioFile.model_validate(raw)


@pytest.mark.parametrize("params,hook,value,neutral", [
    ({"tx_power_offset_db": -6}, "tx_power_offset_db", -6, 0),
    ({"bandwidth_factor": 0.5}, "bandwidth_factor", 0.5, 1),
])
def test_hook_is_a_step_over_exactly_the_window(params, hook, value, neutral):
    values = build_injections(spec(**params), CELLS).hooks[NAME][hook]
    expected = np.full(1008, float(neutral))
    expected[26 * 24 + 3 : 36 * 24 + 3] = value
    np.testing.assert_array_equal(values, expected)


def test_ground_truth_is_to_the_hour():
    gt, = build_injections(spec(tx_power_offset_db=-6), CELLS).ground_truth
    assert gt["scenario_type"] == "step_change" and gt["label"] == "degradation"
    assert gt["cell_names"] == [NAME]
    assert gt["start"] == datetime(2024, 6, 29, 3, tzinfo=timezone.utc)
    assert gt["end"] == datetime(2024, 7, 9, 3, tzinfo=timezone.utc)
    assert 0 < gt["severity"] <= 1


def test_change_and_revert_are_logged():
    log = build_injections(spec(tx_power_offset_db=-6), CELLS).change_log
    assert [e["parameter"] for e in log] == ["tx_power_offset_db"] * 2
    assert [(e["old_value"], e["new_value"]) for e in log] == [(0, -6), (-6, 0)]
    assert [e["ts"].day for e in log] == [29, 9]


def test_an_unlogged_step_writes_no_change_log():
    assert build_injections(spec(tx_power_offset_db=-6, logged=False), CELLS).change_log == []


@pytest.mark.parametrize("hooks", [
    {"tx_power_offset_db": np.zeros(1008)}, {"bandwidth_factor": np.ones(1008)},
])
def test_hooks_are_no_ops_at_their_defaults(hooks):
    pd.testing.assert_frame_equal(series(), series(**hooks), check_exact=True)


def test_power_cut_moves_rsrp_and_dl_sinr_but_not_the_uplink():
    a, b = series(), series(tx_power_offset_db=-8.0)
    changed = changed_columns(a, b)
    assert {"rsrp_avg", "sinr_dl_avg", "cqi_avg", "user_dl_tput_mbps"} <= changed
    assert not changed & {"sinr_ul_pusch", "ul_interference_dbm", "ul_mcs_avg",
                          "user_ul_tput_mbps", "ul_volume_gb", "prb_util_dl"}


def test_bandwidth_cut_raises_prb_and_lowers_throughput_without_touching_rsrp():
    a, b = series(), series(bandwidth_factor=0.5)
    ok = a.prb_util_dl > 0
    assert b.prb_util_dl[ok].mean() > 1.5 * a.prb_util_dl[ok].mean()
    assert b.user_dl_tput_mbps[ok].mean() < 0.6 * a.user_dl_tput_mbps[ok].mean()
    assert not changed_columns(a, b) & {"rsrp_avg", "ul_interference_dbm", "rrc_users_max"}
