"""Randomized mixed scenario files: per-seed targets and onsets."""
from collections import Counter
from functools import lru_cache

import numpy as np
import pytest

from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile, load_scenario_file
from ran_sim.topology import generate_topology

PATH = "config/scenarios/m4_mixed.yaml"
DEV_SEEDS = range(1, 6)


@lru_cache
def resolved(seed: int):
    spec = load_scenario_file(PATH, seed=seed)
    _, cells = generate_topology(seed)
    return spec, build_injections(spec, cells)


@pytest.mark.parametrize("seed", DEV_SEEDS)
def test_eight_events_of_each_type_and_two_holidays(seed):
    spec, _ = resolved(seed)
    assert spec.dataset.seed == seed
    assert Counter(s.type for s in spec.scenarios) == {
        "handover_cluster": 8, "coverage_hole": 8, "interference_drift": 8, "congestion": 8,
        "step_change": 8, "stadium_spike": 8, "public_holiday": 2,
    }


@pytest.mark.parametrize("seed", DEV_SEEDS)
def test_start_days_are_between_24_and_36(seed):
    spec, _ = resolved(seed)
    assert all(24 <= s.start_day <= 36 for s in spec.scenarios)


@pytest.mark.parametrize("seed", DEV_SEEDS)
def test_no_onset_is_on_a_6h_or_24h_boundary(seed):
    _, inj = resolved(seed)
    assert all(r["start"].hour % 6 != 0 for r in inj.ground_truth)


def test_onset_days_and_hours_vary():
    _, inj = resolved(1)
    starts = [r["start"] for r in inj.ground_truth]
    assert len({s.day for s in starts}) >= 7 and len({s.hour for s in starts}) >= 8


@pytest.mark.parametrize("seed", DEV_SEEDS)
def test_events_do_not_share_cells(seed):
    _, inj = resolved(seed)
    owner: dict[str, str] = {}
    for r in inj.ground_truth:
        if r["scenario_type"] == "public_holiday":
            continue
        for cell in {*r["cell_names"], *r["spill_cells"]}:
            assert cell not in owner, (cell, owner.get(cell), r["scenario_id"])
            owner[cell] = r["scenario_id"]


@pytest.mark.parametrize("seed", DEV_SEEDS)
def test_some_abrupt_events_are_unlogged(seed):
    spec, _ = resolved(seed)
    for kind in ("handover_cluster", "coverage_hole", "step_change"):
        assert sum(not s.params.logged for s in spec.scenarios if s.type == kind) == 2


def test_same_seed_same_events_and_different_seed_different_events():
    assert load_scenario_file(PATH, seed=1) == load_scenario_file(PATH, seed=1)
    assert load_scenario_file(PATH, seed=1).scenarios != load_scenario_file(PATH, seed=2).scenarios


# --- start_hour on the scenario types that used to start at midnight ---

def _single(scenario):
    spec = ScenarioFile.model_validate({
        "dataset": {"id": "t", "seed": 1, "start": "2024-06-03"}, "scenarios": [scenario],
    })
    _, cells = generate_topology(1)
    return build_injections(spec, cells)


def test_drift_has_no_effect_before_its_start_hour():
    _, cells = generate_topology(1)
    name = next(c.name for c in cells if c.duplex_mode == "TDD" and c.area_type == "coastal")
    inj = _single({"id": "d", "type": "interference_drift", "target": {"cells": [name]}, "start_day": 25,
                   "params": {"duration_days": 5, "ramp_days": 1, "peak_db": 12, "spill": 0,
                              "jitter_h": 0, "start_hour": 15}})
    offset = inj.hooks[name]["ul_noise_offset_db"]
    assert not offset[: 25 * 24 + 15].any()
    assert offset[25 * 24 + 15] > 0 and offset[26 * 24 + 10] > 0
    assert inj.ground_truth[0]["start"].hour == 15


def test_congestion_has_no_effect_before_its_start_hour():
    inj = _single({"id": "c", "type": "congestion", "target": {"cells": ["4G_cell_1"]}, "start_day": 25,
                   "params": {"duration_days": 5, "ramp_days": 1, "peak_multiplier": 2, "start_hour": 20}})
    mult = inj.hooks["4G_cell_1"]["load_multiplier"]
    assert np.all(mult[: 25 * 24 + 20] == 1) and mult[25 * 24 + 20] == 2


def test_holiday_starts_at_its_start_hour():
    inj = _single({"id": "h", "type": "public_holiday", "target": {"cells": ["4G_cell_1"]}, "start_day": 25,
                   "params": {"duration_days": 1, "load_factor": 0.6, "start_hour": 5}})
    mult = inj.hooks["4G_cell_1"]["load_multiplier"]
    assert mult[25 * 24 + 4] == 1 and mult[25 * 24 + 5] == 0.6 and mult[26 * 24 + 5] == 1


@pytest.mark.parametrize("path", ["m2_all", "m2_demo", "m3_holiday"])
def test_existing_scenario_files_serialize_without_the_new_field(path):
    spec = load_scenario_file(f"config/scenarios/{path}.yaml")
    for s in spec.model_dump(mode="json")["scenarios"]:
        if s["type"] in ("interference_drift", "congestion", "stadium_spike", "public_holiday"):
            assert "start_hour" not in s["params"]
