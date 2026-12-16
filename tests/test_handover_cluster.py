"""handover_cluster: PCI confusion, seen as failures on specific neighbour pairs."""
import zlib

import numpy as np
import pandas as pd
import pytest
from pydantic import ValidationError

from ran_sim.generator import GLITCH_SENTINEL, generate_ho_relations, generate_kpi_series
from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile
from ran_sim.topology import generate_topology

_, CELLS = generate_topology(seed=42)
BY_NAME = {c.name: c for c in CELLS}
LTE = [c for c in CELLS if c.name.startswith("4G_")]


def _most_shared():
    """The LTE cell that appears in the most neighbour lists, so the cluster is non-trivial."""
    counts = {c.name: sum(c.name in s.neighbors for s in LTE) for c in LTE}
    return max(sorted(counts), key=counts.__getitem__)


X = _most_shared()


def spec(cells=(X,), **params):
    return ScenarioFile.model_validate({
        "dataset": {"id": "t", "seed": 42, "start": "2024-06-03"},
        "scenarios": [{
            "id": "ho_01", "type": "handover_cluster", "target": {"cells": list(cells)},
            "start_day": 25,
            "params": {"duration_days": 12, "start_hour": 4, "failure_rate": 0.35, **params},
        }],
    })


INJ = build_injections(spec(), CELLS)
GT, = INJ.ground_truth
Y = GT["params"]["confused_with"]
SOURCES = GT["cell_names"]
WINDOW = slice(25 * 24 + 4, 37 * 24 + 4)


def run(name, injected):
    cell = BY_NAME[name]
    seed = zlib.crc32(name.encode()) % 2**31
    hooks = INJ.hooks.get(name, {}) if injected else {}
    df = generate_kpi_series(cell, seed=seed, **hooks)
    pairs = INJ.ho_pairs.get(name, {}) if injected else {}
    rel = generate_ho_relations(cell, BY_NAME, df, seed, hooks=hooks, pair_failure=pairs)
    return df, rel


def in_window(ts):
    start = pd.Timestamp("2024-01-01")
    hour = (ts - start) // pd.Timedelta(hours=1)
    return (hour >= WINDOW.start) & (hour < WINDOW.stop)


# --- which cells and pairs ---

def test_sources_are_exactly_the_cells_that_neighbour_both():
    expected = sorted(s.name for s in LTE if X in s.neighbors and Y in s.neighbors)
    assert SOURCES == expected and len(SOURCES) >= 1


def test_only_the_two_confused_pairs_fail_from_each_source():
    assert set(INJ.ho_pairs) == set(SOURCES)
    for pairs in INJ.ho_pairs.values():
        assert set(pairs) == {X, Y}
        for values in pairs.values():
            expected = np.zeros(1008)
            expected[WINDOW] = 0.35
            np.testing.assert_allclose(values, expected)


def test_pairs_are_recorded():
    assert GT["params"]["pairs"] == [[s, n] for s in SOURCES for n in sorted([X, Y])]
    assert GT["scenario_type"] == "handover_cluster" and GT["label"] == "degradation"


def test_change_log_records_the_pci_change():
    assert [(e["cell_name"], e["parameter"]) for e in INJ.change_log] == [(X, "pci")] * 2
    first = INJ.change_log[0]
    assert (first["old_value"], first["new_value"]) == (BY_NAME[X].pci, BY_NAME[Y].pci)


def test_needs_exactly_one_explicit_lte_cell():
    with pytest.raises(ValidationError, match="exactly one LTE cell"):
        spec(cells=("4G_cell_1", "4G_cell_2"))
    with pytest.raises(ValidationError, match="exactly one LTE cell"):
        spec(cells=("5G_cell_1",))


# --- healthy relations ---

def test_pair_attempts_add_up_to_the_cell_counter():
    df, rel = run(SOURCES[0], injected=False)
    ok = df.ho_attempts.notna() & (df.ho_attempts != GLITCH_SENTINEL)
    sums = rel[rel.attempts != GLITCH_SENTINEL].groupby("ts").attempts.sum()
    np.testing.assert_array_equal(sums.to_numpy(), df.ho_attempts[ok].to_numpy())


def test_one_row_per_neighbour_per_present_hour():
    df, rel = run(SOURCES[0], injected=False)
    present = int(df.ho_attempts.notna().sum())
    assert len(rel) == present * len(BY_NAME[SOURCES[0]].neighbors)
    assert set(rel.neighbor) == set(BY_NAME[SOURCES[0]].neighbors)


def test_successes_never_exceed_attempts():
    _, rel = run(SOURCES[0], injected=False)
    clean = rel[rel.attempts != GLITCH_SENTINEL]
    assert ((clean.successes >= 0) & (clean.successes <= clean.attempts)).all()


def test_glitched_hours_carry_the_sentinel():
    cell = BY_NAME[SOURCES[0]]
    df = generate_kpi_series(cell, seed=5)
    df.loc[10, ["ho_attempts", "ho_intra_sr", "ho_inter_sr"]] = GLITCH_SENTINEL
    rel = generate_ho_relations(cell, BY_NAME, df, 5)
    row = rel[rel.ts == df.ts[10]]
    assert (row.attempts == GLITCH_SENTINEL).all() and (row.successes == GLITCH_SENTINEL).all()


# --- injected signature ---

@pytest.mark.parametrize("source", SOURCES)
def test_confused_pairs_fail_and_the_others_do_not_move(source):
    _, a = run(source, injected=False)
    _, b = run(source, injected=True)
    hit = b.neighbor.isin([X, Y]) & in_window(b.ts)
    pd.testing.assert_frame_equal(a[~hit], b[~hit], check_exact=True)

    rows = b[hit & (b.attempts != GLITCH_SENTINEL)]
    base = a[hit & (a.attempts != GLITCH_SENTINEL)]
    drop = base.successes.sum() / base.attempts.sum() - rows.successes.sum() / rows.attempts.sum()
    assert 0.28 < drop < 0.42


@pytest.mark.parametrize("source", SOURCES)
def test_only_handover_success_rates_move_at_cell_level(source):
    a, _ = run(source, injected=False)
    b, _ = run(source, injected=True)
    changed = {c for c in a.columns if not a[c].equals(b[c])}
    assert changed and changed <= {"ho_intra_sr", "ho_inter_sr"}


def test_hook_defaults_are_a_no_op():
    cell = BY_NAME[SOURCES[0]]
    zeros = np.zeros(1008)
    pd.testing.assert_frame_equal(
        generate_kpi_series(cell, seed=3),
        generate_kpi_series(cell, seed=3, ho_intra_failure=zeros, ho_inter_failure=zeros),
        check_exact=True,
    )
