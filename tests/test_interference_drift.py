"""Duct injector: profile, targeting, records, and end-to-end signature."""
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pytest

from ran_sim import GeneratorConfig, TopologyConfig
from ran_sim.generator import GLITCH_SENTINEL, generate_all_dataframes, generate_kpi_series
from ran_sim.injectors import build_injections, duct_shape
from ran_sim.scenarios import ScenarioFile, load_scenario_file
from ran_sim.topology import generate_topology

DEMO = load_scenario_file("config/scenarios/m2_demo.yaml")
_, CELLS = generate_topology(seed=42)
BY_NAME = {c.name: c for c in CELLS}


def spec_with(**params):
    duct = DEMO.scenarios[0]
    duct = duct.model_copy(update={"params": duct.params.model_copy(update=params)})
    return DEMO.model_copy(update={"scenarios": [duct]})


SPEC = spec_with()
INJ = build_injections(SPEC, CELLS)
GT = INJ.ground_truth[0]
TARGETS = GT["cell_names"]
SPILL = GT["spill_cells"]


def offset(inj, cell):
    return inj.hooks[cell]["ul_noise_offset_db"]


# --- diurnal profile ---

def test_shape_is_zero_overnight():
    assert (duct_shape(np.array([23, 23.5, 0, 3, 6, 7])) == 0).all()


def test_shape_rises_from_07_to_14():
    values = duct_shape(np.arange(7, 15))
    assert (np.diff(values) > 0).all() and values[-1] == 1


def test_shape_plateaus_from_14_to_17():
    assert (duct_shape(np.arange(14, 18)) == 1).all()


def test_shape_decays_from_17_to_23():
    values = duct_shape(np.arange(17, 24))
    assert (np.diff(values) < 0).all() and values[-1] == 0


# --- day-scale behaviour, isolated by switching off the other sources of variation ---

def test_envelope_grows_over_ramp_days():
    inj = build_injections(spec_with(heat=(1.0, 1.0), jitter_h=0.0, mitigation_day=None), CELLS)
    peaks = offset(inj, TARGETS[0]).reshape(42, 24).max(axis=1)[24:38] / offset(
        inj, TARGETS[0]
    ).max()
    np.testing.assert_allclose(peaks, [0.2, 0.4, 0.6, 0.8] + [1.0] * 10)


def test_heat_varies_by_day_within_bounds():
    inj = build_injections(spec_with(jitter_h=0.0, ramp_days=1, mitigation_day=None), CELLS)
    cell = BY_NAME[TARGETS[0]]
    scale = 12 * cell.facing_sea * np.exp(-cell.distance_to_coast_km / 8)
    heat = offset(inj, cell.name).reshape(42, 24).max(axis=1)[24:38] / scale
    assert heat.min() >= 0.7 and heat.max() <= 1.2 and heat.std() > 0.05


def test_jitter_moves_onset_by_at_most_an_hour():
    inj = build_injections(spec_with(mitigation_day=None), CELLS)
    days = offset(inj, TARGETS[0]).reshape(42, 24)[24:38]
    onset = (days > 0).argmax(axis=1)
    assert onset.min() >= 6 and onset.max() <= 9 and len(set(onset)) > 1


def test_mitigation_scales_the_effect_from_that_day():
    with_m = offset(INJ, TARGETS[0])
    without = offset(build_injections(spec_with(mitigation_day=None), CELLS), TARGETS[0])
    split = 34 * 24
    np.testing.assert_array_equal(with_m[:split], without[:split])
    np.testing.assert_allclose(with_m[split:], 0.3 * without[split:])


# --- targeting and spatial scaling ---

def test_targets_match_the_selector():
    assert len(TARGETS) == 6
    for name in TARGETS:
        c = BY_NAME[name]
        assert name.startswith("4G_") and c.duplex_mode == "TDD"
        assert c.area_type == "coastal" and c.facing_sea >= 0.6


def test_magnitude_scales_with_facing_sea_and_distance_inland():
    scale = {n: BY_NAME[n].facing_sea * np.exp(-BY_NAME[n].distance_to_coast_km / 8)
             for n in TARGETS}
    per_unit = [offset(INJ, n).max() / scale[n] for n in TARGETS]
    np.testing.assert_allclose(per_unit, per_unit[0])


def test_spill_cells_are_other_tdd_cells_of_the_same_technology():
    assert SPILL and not set(SPILL) & set(TARGETS)
    for name in SPILL:
        assert name.startswith("4G_") and BY_NAME[name].duplex_mode == "TDD"


def test_spill_is_weaker_than_the_strongest_target():
    strongest = max(offset(INJ, n).max() for n in TARGETS)
    for name in SPILL:
        assert 0 < offset(INJ, name).max() <= 0.3 * strongest + 1e-9


def test_explicit_fdd_target_is_rejected():
    raw = SPEC.model_dump()
    raw["scenarios"][0]["target"] = {"cells": ["4G_cell_12"]}
    with pytest.raises(ValueError, match="TDD"):
        build_injections(ScenarioFile.model_validate(raw), CELLS)


def test_selector_asking_for_too_many_cells_is_rejected():
    raw = SPEC.model_dump()
    raw["scenarios"][0]["target"]["count"] = 500
    with pytest.raises(ValueError, match="eligible"):
        build_injections(ScenarioFile.model_validate(raw), CELLS)


# --- records ---

def test_one_ground_truth_record_with_the_agreed_fields():
    assert len(INJ.ground_truth) == 1
    assert set(GT) == {
        "dataset_id", "scenario_id", "scenario_type", "label", "tech", "cell_names",
        "start", "end", "severity", "cell_severity", "spill_cells", "params",
    }
    assert GT["start"] == datetime(2024, 6, 27, tzinfo=timezone.utc)
    assert GT["end"] == datetime(2024, 7, 11, tzinfo=timezone.utc)
    assert GT["severity"] == max(GT["cell_severity"].values())
    assert 0 < GT["severity"] <= 1


def test_hooks_exist_for_exactly_the_recorded_cells():
    assert set(INJ.hooks) == set(TARGETS) | set(SPILL)


def test_injected_hours_match_the_ground_truth_window():
    for name, hooks in INJ.hooks.items():
        days = np.flatnonzero(hooks["ul_noise_offset_db"]) // 24
        assert (days.min(), days.max()) == (24, 37), name


def test_change_log_has_one_mitigation_entry_per_target_and_no_label():
    assert [e["cell_name"] for e in INJ.change_log] == TARGETS
    for entry in INJ.change_log:
        assert set(entry) == {
            "dataset_id", "ts", "tech", "cell_name", "parameter", "old_value", "new_value"
        }
        assert entry["ts"] == datetime(2024, 7, 7, tzinfo=timezone.utc)


def test_no_mitigation_means_no_change_log():
    assert build_injections(spec_with(mitigation_day=None), CELLS).change_log == []


def test_same_seed_same_injections():
    again = build_injections(SPEC, CELLS)
    assert again.ground_truth == INJ.ground_truth and again.change_log == INJ.change_log
    for name in INJ.hooks:
        np.testing.assert_array_equal(offset(again, name), offset(INJ, name))


def test_different_seed_different_injection():
    other = SPEC.model_copy(update={"dataset": SPEC.dataset.model_copy(update={"seed": 7})})
    inj = build_injections(other, CELLS)
    name = sorted(set(inj.hooks) & set(INJ.hooks))
    assert inj.ground_truth != INJ.ground_truth or any(
        not np.array_equal(offset(inj, n), offset(INJ, n)) for n in name
    )


# --- end to end through the generator ---

@pytest.fixture(scope="module")
def datasets():
    cfg = GeneratorConfig(
        topology=TopologyConfig(sites={}, area_params={}, scenarios=[]),
        scenarios=[], seed=42, dataset_id="t",
    )
    healthy = generate_all_dataframes(cfg, start=SPEC.dataset.start)
    injected = generate_all_dataframes(cfg, start=SPEC.dataset.start, hooks=INJ.hooks)
    return healthy, injected


def _cells(df):
    return {name: g.reset_index(drop=True) for name, g in df.groupby(df.meta.str["cell_name"])}


def test_cells_outside_targets_and_spill_are_unchanged(datasets):
    touched = set(TARGETS) | set(SPILL)
    checked = 0
    for healthy, injected in zip(*datasets, strict=True):
        h, i = _cells(healthy), _cells(injected)
        for name in set(h) - touched:
            pd.testing.assert_frame_equal(h[name], i[name], check_exact=True)
            checked += 1
    assert checked == 280 - len(touched)


def test_only_uplink_quality_columns_move(datasets):
    allowed = {"ul_interference_dbm", "sinr_ul_pusch", "ul_mcs_avg",
               "user_ul_tput_mbps", "ul_volume_gb"}
    h, i = _cells(datasets[0][0]), _cells(datasets[1][0])
    for name in TARGETS:
        changed = {c for c in h[name].columns if not h[name][c].equals(i[name][c])}
        assert {"ul_interference_dbm", "sinr_ul_pusch"} <= changed <= allowed, name


def test_kpis_change_only_inside_the_ground_truth_window(datasets):
    h, i = _cells(datasets[0][0]), _cells(datasets[1][0])
    start, end = (GT[k].replace(tzinfo=None) for k in ("start", "end"))
    for name in TARGETS:
        differs = h[name].sinr_ul_pusch.fillna(0) != i[name].sinr_ul_pusch.fillna(0)
        ts = h[name].ts[differs]
        assert ts.min() >= pd.Timestamp(start) and ts.max() < pd.Timestamp(end)


def test_afternoon_signature(datasets):
    h, i = _cells(datasets[0][0]), _cells(datasets[1][0])
    for name in TARGETS:
        a, b = h[name], i[name]
        ok = a.prb_util_dl.notna() & (a.prb_util_dl != GLITCH_SENTINEL)
        day = a.index // 24
        pm = ok & (day >= 29) & (day < 34) & a.ts.dt.hour.between(14, 17)
        night = ok & a.ts.dt.hour.between(0, 5)
        rise = (b.ul_interference_dbm - a.ul_interference_dbm)[pm].mean()
        fall = (b.sinr_ul_pusch - a.sinr_ul_pusch)[pm].mean()
        assert rise > 2, name
        assert fall < -2, name
        assert (b.ul_interference_dbm - a.ul_interference_dbm)[night].abs().max() == 0


def test_hook_default_is_a_no_op():
    cell = BY_NAME[TARGETS[0]]
    pd.testing.assert_frame_equal(
        generate_kpi_series(cell, seed=3),
        generate_kpi_series(cell, seed=3, ul_noise_offset_db=np.zeros(1008)),
        check_exact=True,
    )
