"""Benign events: stadium spike and public holiday. Anomalous, but not degradations."""
from datetime import datetime, timezone

import numpy as np
import pytest
from pydantic import ValidationError

from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile
from ran_sim.topology import generate_topology

_, CELLS = generate_topology(seed=42)


def spec(scenario):
    return ScenarioFile.model_validate({
        "dataset": {"id": "t", "seed": 42, "start": "2024-06-03"}, "scenarios": [scenario],
    })


def stadium(**params):
    return spec({
        "id": "match_01", "type": "stadium_spike", "target": {"cells": ["4G_cell_21"]},
        "start_day": 26,
        "params": {"duration_days": 9, "event_days": [1, 8], "hours": [19, 23],
                   "peak_multiplier": 2.5, **params},
    })


HOLIDAY = spec({
    "id": "holiday_01", "type": "public_holiday",
    "target": {"tech": "lte", "area_type": "urban"}, "start_day": 30,
    "params": {"duration_days": 2, "load_factor": 0.6},
})


def test_stadium_load_spikes_only_on_event_evenings():
    m = build_injections(stadium(), CELLS).hooks["4G_cell_21"]["load_multiplier"].reshape(42, 24)
    expected = np.ones((42, 24))
    expected[[27, 34], 19:23] = 2.5
    np.testing.assert_allclose(m, expected)


@pytest.mark.parametrize("days", [[], [9], [-1]])
def test_stadium_event_days_must_be_inside_the_window(days):
    with pytest.raises(ValidationError, match="event_days"):
        stadium(event_days=days)


def test_stadium_ground_truth_is_benign():
    inj = build_injections(stadium(), CELLS)
    gt, = inj.ground_truth
    assert gt["scenario_type"] == "stadium_spike" and gt["label"] == "benign_event"
    assert gt["start"] == datetime(2024, 6, 29, tzinfo=timezone.utc)
    assert gt["end"] == datetime(2024, 7, 8, tzinfo=timezone.utc)
    assert inj.change_log == []


def test_holiday_without_a_count_hits_every_matching_cell():
    inj = build_injections(HOLIDAY, CELLS)
    urban = sorted(c.name for c in CELLS if c.area_type == "urban" and c.name.startswith("4G_"))
    gt, = inj.ground_truth
    assert sorted(inj.hooks) == gt["cell_names"] == urban


def test_holiday_lowers_load_for_exactly_its_days():
    inj = build_injections(HOLIDAY, CELLS)
    expected = np.ones(1008)
    expected[30 * 24 : 32 * 24] = 0.6
    for hooks in inj.hooks.values():
        assert set(hooks) == {"load_multiplier"}
        np.testing.assert_allclose(hooks["load_multiplier"], expected)


def test_holiday_ground_truth_is_benign():
    inj = build_injections(HOLIDAY, CELLS)
    gt, = inj.ground_truth
    assert gt["scenario_type"] == "public_holiday" and gt["label"] == "benign_event"
    assert gt["severity"] == pytest.approx(0.4)
    assert inj.change_log == []
