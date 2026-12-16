"""In-memory datasets for feature evaluation match what `generate_dataset` produces."""
import dataclasses
import zlib

import pandas as pd
import pytest

from ran_eval.feature_dataset import build_inputs
from ran_sim.generator import generate_ho_relations, generate_kpi_series
from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile
from ran_sim.topology import generate_topology

SPEC = ScenarioFile.model_validate({
    "dataset": {"id": "t", "seed": 1, "start": "2024-06-03"},
    "scenarios": [{"id": "s", "type": "step_change", "target": {"cells": ["4G_cell_1"]},
                   "start_day": 25, "params": {"duration_days": 5, "tx_power_offset_db": -8}}],
})


@pytest.fixture(scope="module")
def built():
    return build_inputs(SPEC)


def test_every_cell_is_present(built):
    inputs, _ = built
    _, cells = generate_topology(1)
    assert set(inputs.cells.cell_name) == {c.name for c in cells}
    assert set(inputs.kpis["lte"].cell_name) | set(inputs.kpis["nr"].cell_name) == set(inputs.cells.cell_name)


def test_kpis_carry_the_injection(built):
    inputs, _ = built
    _, cells = generate_topology(1)
    cell = next(c for c in cells if c.name == "4G_cell_1")
    seed = (1 + zlib.crc32(cell.name.encode())) % 2**31
    hooks = build_injections(SPEC, cells).hooks[cell.name]
    expected = generate_kpi_series(cell, seed=seed, day_seed=1, start=SPEC.dataset.start, **hooks)
    got = inputs.kpis["lte"].query("cell_name == '4G_cell_1'").reset_index(drop=True)
    pd.testing.assert_series_equal(got["rsrp_avg"], expected["rsrp_avg"], check_index=False)


def test_relations_match_the_generator(built):
    inputs, _ = built
    _, cells = generate_topology(1)
    by_name = {c.name: c for c in cells}
    inj = build_injections(SPEC, cells)
    cell = by_name["4G_cell_1"]
    seed = (1 + zlib.crc32(cell.name.encode())) % 2**31
    df = generate_kpi_series(cell, seed=seed, day_seed=1, start=SPEC.dataset.start, **inj.hooks[cell.name])
    expected = generate_ho_relations(cell, by_name, df, seed, hooks=inj.hooks[cell.name])
    got = inputs.ho_relations.query("cell_name == '4G_cell_1'")[expected.columns].reset_index(drop=True)
    pd.testing.assert_frame_equal(got, expected, check_dtype=False)


def test_ground_truth_is_returned_separately(built):
    inputs, truth = built
    assert list(truth.scenario_id) == ["s"]
    assert {f.name for f in dataclasses.fields(inputs)} == {"kpis", "cells", "change_log", "ho_relations"}


def test_change_log_is_naive_and_contains_the_injected_change(built):
    inputs, truth = built
    log = inputs.change_log
    assert log["ts"].dt.tz is None
    assert ((log.cell_name == "4G_cell_1") & (log.parameter == "tx_power_offset_db")).any()
    assert not {"scenario_id", "source", "injected"} & set(log.columns)
