"""Congestion injector, and the contrast between its signature and the duct's."""
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from ran_sim import GeneratorConfig, TopologyConfig
from ran_sim.generator import GLITCH_SENTINEL, generate_all_dataframes
from ran_sim.injectors import build_injections
from ran_sim.scenarios import load_scenario_file
from ran_sim.topology import generate_topology

SPEC = load_scenario_file("config/scenarios/m2_demo.yaml")
_, CELLS = generate_topology(seed=42)
INJ = build_injections(SPEC, CELLS)
DUCT_GT, GT = INJ.ground_truth
TARGETS = ["4G_cell_21", "4G_cell_98"]


def multiplier(name=TARGETS[0]):
    return INJ.hooks[name]["load_multiplier"].reshape(42, 24)


def test_one_ground_truth_record_per_scenario():
    assert [r["scenario_id"] for r in INJ.ground_truth] == ["duct_01", "congestion_01"]


def test_ground_truth_cells_window_and_severity():
    assert GT["scenario_type"] == "congestion"
    assert GT["cell_names"] == TARGETS
    assert GT["start"] == datetime(2024, 6, 28, tzinfo=timezone.utc)
    assert GT["end"] == datetime(2024, 7, 12, tzinfo=timezone.utc)
    assert GT["severity"] == pytest.approx(0.6)
    assert GT["spill_cells"] == {}


def test_multiplier_is_one_outside_the_window():
    m = multiplier()
    assert (m[:25] == 1).all() and (m[39:] == 1).all()


def test_multiplier_applies_only_to_the_evening_hours():
    m = multiplier()
    assert (m[:, :17] == 1).all() and (m[:, 23:] == 1).all()
    assert (m[25:39, 17:23] > 1).all()


def test_multiplier_ramps_to_the_peak():
    expected = 1 + 0.6 * np.minimum(1, np.arange(1, 15) / 7)
    np.testing.assert_allclose(multiplier()[25:39, 19], expected)


def test_congestion_writes_no_change_log():
    congested = SPEC.model_copy(update={"scenarios": SPEC.scenarios[1:]})
    assert build_injections(congested, CELLS).change_log == []


def test_adding_congestion_does_not_change_the_duct():
    duct_only = build_injections(
        SPEC.model_copy(update={"scenarios": SPEC.scenarios[:1]}), CELLS
    )
    assert duct_only.ground_truth == [DUCT_GT]
    for name, hooks in duct_only.hooks.items():
        np.testing.assert_array_equal(
            hooks["ul_noise_offset_db"], INJ.hooks[name]["ul_noise_offset_db"]
        )


@pytest.fixture(scope="module")
def datasets():
    cfg = GeneratorConfig(
        topology=TopologyConfig(sites={}, area_params={}, scenarios=[]),
        scenarios=[], seed=42, dataset_id="t",
    )
    hooks = {n: INJ.hooks[n] for n in TARGETS}
    healthy = generate_all_dataframes(cfg, start=SPEC.dataset.start)[0]
    injected = generate_all_dataframes(cfg, start=SPEC.dataset.start, hooks=hooks)[0]

    def split(df):
        return {n: g.reset_index(drop=True) for n, g in df.groupby(df.meta.str["cell_name"])}

    return split(healthy), split(injected)


def test_cells_other_than_the_targets_are_unchanged(datasets):
    healthy, injected = datasets
    for name in set(healthy) - set(TARGETS):
        pd.testing.assert_frame_equal(healthy[name], injected[name], check_exact=True)


@pytest.mark.parametrize("name", TARGETS)
def test_evening_signature(datasets, name):
    a, b = datasets[0][name], datasets[1][name]
    ok = a.prb_util_dl.notna() & (a.prb_util_dl != GLITCH_SENTINEL)
    day, hour = a.index // 24, a.ts.dt.hour
    evening = ok & (day >= 31) & (day < 39) & hour.between(17, 22)

    assert (b.prb_util_dl - a.prb_util_dl)[evening].mean() > 8
    assert b.user_dl_tput_mbps[evening].mean() < 0.9 * a.user_dl_tput_mbps[evening].mean()
    assert abs((b.sinr_dl_avg - a.sinr_dl_avg)[evening].mean()) < 1


@pytest.mark.parametrize("name", TARGETS)
def test_kpis_change_only_in_evening_hours_of_the_ground_truth_window(datasets, name):
    a, b = datasets[0][name], datasets[1][name]
    differs = (a.prb_util_dl.fillna(0) != b.prb_util_dl.fillna(0))
    ts = a.ts[differs]
    assert ts.min() >= pd.Timestamp(GT["start"].replace(tzinfo=None))
    assert ts.max() < pd.Timestamp(GT["end"].replace(tzinfo=None))
    assert ts.dt.hour.between(17, 22).all()


@pytest.mark.parametrize("name", TARGETS)
def test_radio_and_uplink_noise_are_untouched(datasets, name):
    a, b = datasets[0][name], datasets[1][name]
    for col in ("rsrp_avg", "sinr_ul_pusch", "ul_interference_dbm", "ul_mcs_avg"):
        pd.testing.assert_series_equal(a[col], b[col], check_exact=True)


def test_signatures_differ_between_scenarios():
    """Duct and congestion on the same cell move different KPIs."""
    from ran_sim.generator import generate_kpi_series

    cell = next(c for c in CELLS if c.name == DUCT_GT["cell_names"][0])
    hours = np.arange(1008)
    window = (hours // 24 >= 31) & (hours // 24 < 34)
    healthy = generate_kpi_series(cell, seed=5)
    duct = generate_kpi_series(cell, seed=5, ul_noise_offset_db=np.where(window, 10.0, 0.0))
    load = generate_kpi_series(cell, seed=5, load_multiplier=np.where(window, 1.6, 1.0))
    ok = window & healthy.prb_util_dl.notna() & (healthy.prb_util_dl != GLITCH_SENTINEL)

    def shift(df, col):
        return float((df[col] - healthy[col])[ok].mean())

    assert shift(duct, "ul_interference_dbm") > 8 and shift(load, "ul_interference_dbm") == 0
    assert shift(duct, "sinr_ul_pusch") < -8 and shift(load, "sinr_ul_pusch") == 0
    assert shift(duct, "prb_util_dl") == 0 and shift(load, "prb_util_dl") > 5
    assert shift(duct, "user_dl_tput_mbps") == 0 and shift(load, "user_dl_tput_mbps") < -1
