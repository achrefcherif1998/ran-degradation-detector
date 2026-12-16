"""change_log must contain routine changes, so that it does not give away the labels."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import pytest

from ran_sim.change_log import build_change_log
from ran_sim.injectors import build_injections
from ran_sim.scenarios import load_scenario_file
from ran_sim.topology import generate_topology

SPEC = load_scenario_file("config/scenarios/m2_all.yaml")
_, CELLS = generate_topology(seed=42)
BY_NAME = {c.name: c for c in CELLS}
INJECTED = build_injections(SPEC, CELLS).change_log
FAULT_CELLS = {r["cell_name"] for r in INJECTED}
FAULT_PARAMETERS = sorted({r["parameter"] for r in INJECTED})
SEEDS = range(100)


@lru_cache
def log(seed=42):
    return build_change_log(SPEC.dataset.model_copy(update={"seed": seed}), CELLS, INJECTED)


def routine(seed=42):
    return [r for r in log(seed) if r not in INJECTED]


def precision(flag):
    """Share of flagged cells that have a fault-related change, pooled over seeds."""
    flagged = hits = 0
    for seed in SEEDS:
        cells = {r["cell_name"] for r in log(seed) if flag(r)}
        flagged += len(cells)
        hits += len(cells & FAULT_CELLS)
    return hits / flagged


# --- the point of it ---

def test_having_any_change_says_little():
    assert precision(lambda r: True) < 0.10


@pytest.mark.parametrize("parameter", FAULT_PARAMETERS)
def test_having_a_change_to_a_fault_parameter_says_little(parameter):
    assert precision(lambda r: r["parameter"] == parameter) < 0.25


def test_large_tilt_changes_also_happen_on_healthy_cells():
    big = [r for r in routine() if r["parameter"] == "tilt"
           and r["new_value"] - r["old_value"] >= 5]
    assert big


def test_large_power_cuts_also_happen_on_healthy_cells():
    big = [r for r in routine() if r["parameter"] == "tx_power_offset_db"
           and r["new_value"] <= -6]
    assert big


def test_reverted_and_permanent_changes_both_happen():
    rows = [r for r in routine() if r["parameter"] == "tilt"]
    per_cell = defaultdict(int)
    for r in rows:
        per_cell[r["cell_name"]] += 1
    assert set(per_cell.values()) == {1, 2}


def test_changes_happen_during_warm_up_too():
    first_fault_day = datetime.combine(
        SPEC.dataset.start + timedelta(days=21), datetime.min.time(), tzinfo=timezone.utc
    )
    assert any(r["ts"] < first_fault_day for r in routine())


def test_a_healthy_dataset_has_a_change_log():
    assert len(build_change_log(SPEC.dataset, CELLS, [])) > 100


# --- decoys must be plausible ---

def test_old_values_match_the_cell_configuration():
    first = {}
    for r in routine():
        first.setdefault((r["cell_name"], r["parameter"]), r["old_value"])
    for (cell, parameter), old in first.items():
        if parameter == "pci":
            assert old == BY_NAME[cell].pci
        if parameter == "tilt":
            assert old == round(BY_NAME[cell].tilt, 1)


def test_routine_pci_changes_reuse_a_pci_without_causing_confusion():
    owner = {c.pci: c.name for c in CELLS}
    seen = set()
    moves = []
    for r in routine():
        if r["parameter"] == "pci" and r["cell_name"] not in seen:
            seen.add(r["cell_name"])
            moves.append((r["cell_name"], owner[r["new_value"]]))  # KeyError = not a reuse
    assert moves
    for cell, donor in moves:
        assert donor != cell
        assert donor not in BY_NAME[cell].neighbors and cell not in BY_NAME[donor].neighbors
        assert not any(cell in s.neighbors and donor in s.neighbors for s in CELLS)


def test_tdd_parameters_change_only_on_tdd_cells():
    rows = [r for r in routine() if r["parameter"] == "tdd_special_subframe_config"]
    assert rows and all(BY_NAME[r["cell_name"]].duplex_mode == "TDD" for r in rows)


def test_one_change_episode_per_cell_and_parameter():
    episodes = defaultdict(list)
    for r in log():
        episodes[r["cell_name"], r["parameter"]].append(r)
    for rows in episodes.values():
        assert len(rows) <= 2
        if len(rows) == 2:
            a, b = rows
            assert a["ts"] < b["ts"]
            assert (a["old_value"], a["new_value"]) == (b["new_value"], b["old_value"])


def test_timestamps_are_inside_the_dataset():
    start = datetime.combine(SPEC.dataset.start, datetime.min.time(), tzinfo=timezone.utc)
    assert all(start <= r["ts"] < start + timedelta(days=42) for r in log())


# --- and nothing else may give them away ---

def test_injected_records_are_all_present():
    assert all(r in log() for r in INJECTED)


def test_routine_and_injected_records_have_the_same_fields_and_types():
    for parameter in FAULT_PARAMETERS:
        def shape(rows, parameter=parameter):
            return {tuple((k, type(v)) for k, v in r.items())
                    for r in rows if r["parameter"] == parameter}
        assert shape(routine()) == shape(INJECTED), parameter


def test_order_does_not_separate_injected_from_routine():
    keys = [(r["ts"], r["cell_name"], r["parameter"]) for r in log()]
    assert keys == sorted(keys)


def test_same_seed_same_log_and_different_seed_different_log():
    assert build_change_log(SPEC.dataset, CELLS, INJECTED) == log()
    assert log(1) != log(2)
