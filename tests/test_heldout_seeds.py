"""The held-out evaluation seeds are refused unless explicitly unlocked.

No test here generates anything from a held-out seed: refusals happen before any work, and the
unlocked path is checked against the guard itself or with validation only.
"""
from datetime import date

import pandas as pd
import pytest

from ran_eval.separation import event_values, placebo_values
from ran_sim.generator import generate_kpi_series
from ran_sim.scenarios import DatasetSpec, load_scenario_file
from ran_sim.seeds import (
    ALLOW_ENV,
    HELD_OUT_SEEDS,
    HeldOutSeedError,
    check_dataset_seed,
)
from ran_sim.topology import generate_topology

LOCKED = "locked until Milestone 7"


@pytest.fixture(autouse=True)
def locked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ALLOW_ENV, raising=False)


def test_the_range_is_1001_to_1030() -> None:
    assert list(HELD_OUT_SEEDS) == list(range(1001, 1031))


@pytest.mark.parametrize("seed", [1001, 1015, 1030])
def test_held_out_seeds_are_refused(seed: int) -> None:
    with pytest.raises(HeldOutSeedError, match=LOCKED):
        check_dataset_seed(seed)


@pytest.mark.parametrize("seed", [1, 10, 21, 42, 50, 1000, 1031])
def test_other_seeds_are_allowed_including_the_retired_range(seed: int) -> None:
    check_dataset_seed(seed)


def test_the_env_flag_unlocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ALLOW_ENV, "1")
    check_dataset_seed(1001)
    assert DatasetSpec(id="t", seed=1001, start=date(2024, 6, 3)).seed == 1001


@pytest.mark.parametrize("value", ["", "0", "false", "no"])
def test_only_the_value_1_unlocks(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv(ALLOW_ENV, value)
    with pytest.raises(HeldOutSeedError):
        check_dataset_seed(1001)


# --- generation entry points ---

def test_topology_generation_refuses() -> None:
    with pytest.raises(HeldOutSeedError, match=LOCKED):
        generate_topology(seed=1001)


def test_kpi_generation_refuses_a_held_out_day_seed() -> None:
    _, cells = generate_topology(seed=1)
    with pytest.raises(HeldOutSeedError, match=LOCKED):
        generate_kpi_series(cells[0], seed=5, day_seed=1001)


def test_a_cell_noise_seed_in_the_range_is_not_a_dataset_seed() -> None:
    _, cells = generate_topology(seed=1)
    assert len(generate_kpi_series(cells[0], seed=1001, day_seed=1))


def test_dataset_spec_refuses() -> None:
    with pytest.raises(ValueError, match=LOCKED):
        DatasetSpec(id="t", seed=1001, start=date(2024, 6, 3))


@pytest.mark.parametrize("path", ["config/scenarios/healthy.yaml", "config/scenarios/m4_mixed.yaml"])
def test_scenario_seed_override_refuses(path: str) -> None:
    with pytest.raises(ValueError, match=LOCKED):
        load_scenario_file(path, seed=1001)


# --- evaluation entry points, for example on feature tables cached by an unlocked run ---

def frames() -> tuple[pd.DataFrame, pd.DataFrame]:
    t = pd.Timestamp("2024-07-01")
    features = pd.DataFrame([{"seed": 1001, "cell_name": "4G_a", "window_end": t + pd.Timedelta(hours=12), "f": 1.0}])
    truth = pd.DataFrame([{
        "seed": 1001, "scenario_id": "e", "scenario_type": "step_change", "cell_names": ["4G_a"],
        "spill_cells": [], "start": t, "end": t + pd.Timedelta(days=1),
    }])
    return features, truth


def test_event_values_refuses() -> None:
    features, truth = frames()
    with pytest.raises(HeldOutSeedError, match=LOCKED):
        event_values(features, truth, "6h", ["f"])


def test_placebo_values_refuses() -> None:
    features, truth = frames()
    with pytest.raises(HeldOutSeedError, match=LOCKED):
        placebo_values(features, truth, "6h", ["f"], seed=0)


def test_evaluation_runs_when_unlocked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ALLOW_ENV, "1")
    features, truth = frames()  # hand-made numbers, not held-out data
    assert event_values(features, truth, "6h", ["f"])["f"].tolist() == [1.0]


# --- seeds 101-110, reserved for a second validation (docs/M5_PROTOCOL.md) ---


@pytest.mark.parametrize("seed", [101, 110])
def test_reserved_validation_seeds_are_refused(monkeypatch: pytest.MonkeyPatch, seed: int) -> None:
    monkeypatch.delenv("RAN_ALLOW_RESERVED_SEEDS", raising=False)
    with pytest.raises(ValueError, match="reserved as a second validation range"):
        check_dataset_seed(seed)


def test_the_held_out_flag_does_not_open_the_reserved_range(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAN_ALLOW_HELDOUT_SEEDS", "1")
    monkeypatch.delenv("RAN_ALLOW_RESERVED_SEEDS", raising=False)
    with pytest.raises(ValueError, match="reserved"):
        check_dataset_seed(105)


def test_reserved_seeds_open_with_their_own_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAN_ALLOW_RESERVED_SEEDS", "1")
    check_dataset_seed(105)


@pytest.mark.parametrize("seed", [100, 111])
def test_seeds_next_to_the_reserved_range_are_open(seed: int) -> None:
    check_dataset_seed(seed)


# --- seeds 2001-2030, the Milestone 8 validation range (docs/M8_PLAN.md) ---

M8_ENV = "RAN_ALLOW_M8_SEEDS"


@pytest.mark.parametrize("seed", [2001, 2015, 2030])
def test_m8_validation_seeds_are_refused(monkeypatch: pytest.MonkeyPatch, seed: int) -> None:
    monkeypatch.delenv(M8_ENV, raising=False)
    with pytest.raises(HeldOutSeedError, match="Milestone 8 validation range"):
        check_dataset_seed(seed)


@pytest.mark.parametrize("seed", [2000, 2031])
def test_seeds_next_to_the_m8_range_are_open(monkeypatch: pytest.MonkeyPatch, seed: int) -> None:
    monkeypatch.delenv(M8_ENV, raising=False)
    check_dataset_seed(seed)


@pytest.mark.parametrize("other", [ALLOW_ENV, "RAN_ALLOW_RESERVED_SEEDS"])
def test_the_older_flags_do_not_open_the_m8_range(monkeypatch: pytest.MonkeyPatch, other: str) -> None:
    monkeypatch.delenv(M8_ENV, raising=False)
    monkeypatch.setenv(other, "1")
    with pytest.raises(HeldOutSeedError):
        check_dataset_seed(2001)


def test_the_m8_range_opens_with_its_own_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(M8_ENV, "1")
    check_dataset_seed(2001)


def test_generation_refuses_an_m8_seed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(M8_ENV, raising=False)
    with pytest.raises(HeldOutSeedError, match="Milestone 8"):
        generate_topology(seed=2001)
    with pytest.raises(ValueError, match="Milestone 8"):
        load_scenario_file("config/scenarios/m4_mixed.yaml", seed=2030)
