"""Scenario YAML schema: a dataset block plus a list of scenarios."""
import copy

import pytest
import yaml
from pydantic import ValidationError

from ran_sim.scenarios import ScenarioFile, load_scenario_file

DUCT = {
    "id": "duct_01", "type": "interference_drift",
    "target": {"tech": "lte", "duplex": "TDD", "area_type": "coastal",
               "min_facing_sea": 0.6, "count": 6},
    "start_day": 24,
    "params": {"duration_days": 14, "ramp_days": 5, "peak_db": 12, "mitigation_day": 34},
}
CONGESTION = {
    "id": "congestion_01", "type": "congestion",
    "target": {"cells": ["4G_cell_12", "4G_cell_47"]},
    "start_day": 25,
    "params": {"duration_days": 14, "ramp_days": 7, "peak_multiplier": 1.6},
}
DATASET = {"id": "t", "seed": 42, "start": "2024-06-03", "days": 42, "warmup_days": 21}


def build(*scenarios, **dataset):
    return ScenarioFile.model_validate(
        {"dataset": {**DATASET, **dataset}, "scenarios": copy.deepcopy(list(scenarios))}
    )


def changed(base, path, value):
    out = copy.deepcopy(base)
    node = out
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    return out


def test_valid_file_with_both_types():
    spec = build(DUCT, CONGESTION)
    assert [s.type for s in spec.scenarios] == ["interference_drift", "congestion"]
    assert spec.scenarios[0].params.heat == (0.7, 1.2)
    assert spec.scenarios[1].params.hours == (17, 23)


@pytest.mark.parametrize("day", [0, 20])
def test_start_inside_warmup_is_rejected(day):
    with pytest.raises(ValidationError, match="warm-up"):
        build(changed(CONGESTION, ["start_day"], day))


def test_first_day_after_warmup_is_allowed():
    build(changed(CONGESTION, ["start_day"], 21))


def test_warmup_cannot_be_shortened_below_21_days():
    with pytest.raises(ValidationError):
        build(CONGESTION, warmup_days=10)


def test_window_must_fit_in_the_dataset():
    with pytest.raises(ValidationError, match="past the end"):
        build(changed(CONGESTION, ["params", "duration_days"], 30))


@pytest.mark.parametrize("day", [24, 38])
def test_mitigation_day_must_fall_inside_the_window(day):
    with pytest.raises(ValidationError, match="mitigation_day"):
        build(changed(DUCT, ["params", "mitigation_day"], day))


def test_duct_selector_must_be_tdd():
    with pytest.raises(ValidationError, match="TDD"):
        build(changed(DUCT, ["target", "duplex"], "FDD"))


def test_duplicate_scenario_ids_are_rejected():
    with pytest.raises(ValidationError, match="unique"):
        build(CONGESTION, CONGESTION)


def test_unknown_param_is_rejected():
    with pytest.raises(ValidationError):
        build(changed(DUCT, ["params", "peek_db"], 12))


def test_start_date_must_be_a_monday():
    with pytest.raises(ValidationError, match="Monday"):
        build(CONGESTION, start="2024-06-04")


@pytest.mark.parametrize("name", ["healthy", "m2_demo"])
def test_shipped_scenario_files_are_valid(name):
    spec = load_scenario_file(f"config/scenarios/{name}.yaml")
    assert spec.dataset.days == 42
    with open(f"config/scenarios/{name}.yaml") as f:
        assert set(yaml.safe_load(f)) == {"dataset", "scenarios"}
