"""Event-level separation statistics used to judge the Milestone 4 features."""
import numpy as np
import pandas as pd
import pytest

from ran_eval.separation import auc, bootstrap_ci, event_values, placebo_values, spurious_count

T0 = pd.Timestamp("2024-06-27")


def hours(h: float) -> pd.Timestamp:
    return T0 + pd.Timedelta(hours=h)


def table() -> pd.DataFrame:
    ends = [hours(6 * i) for i in range(30)]
    return pd.DataFrame([
        {"seed": 1, "cell_name": c, "window_end": t, "f": k * 1000 + (t - T0) / pd.Timedelta(hours=1)}
        for k, c in enumerate(["a", "b", "c", "d"]) for t in ends
    ])


def truth() -> pd.DataFrame:
    return pd.DataFrame([{
        "seed": 1, "scenario_id": "e1", "scenario_type": "step_change",
        "cell_names": ["a", "b", "c"], "spill_cells": [],
        "start": hours(9), "end": hours(128),
    }])


@pytest.mark.parametrize("age,expected_end", [("6h", 18), ("24h", 36), ("72h", 84), ("mature", 126)])
def test_window_selection(age: str, expected_end: int) -> None:
    out = event_values(table(), truth(), age, ["f"])
    assert out["f"].tolist() == [1000 + expected_end]  # median of cells a, b, c


def test_an_onset_exactly_age_hours_before_a_window_end_uses_that_window() -> None:
    t = truth().assign(start=hours(12))
    assert event_values(table(), t, "6h", ["f"])["f"].tolist() == [1018]


def test_auc() -> None:
    assert auc(np.array([3.0, 4.0]), np.array([1.0, 2.0])) == 1
    assert auc(np.array([1.0, 2.0]), np.array([3.0, 4.0])) == 0
    assert auc(np.array([1.0, 1.0]), np.array([1.0, 1.0])) == 0.5


def test_auc_fills_missing_values_with_the_pooled_median() -> None:
    assert auc(np.array([np.nan, 5.0]), np.array([1.0, 3.0])) == auc(np.array([3.0, 5.0]), np.array([1.0, 3.0]))


def test_auc_of_an_all_missing_feature_is_chance() -> None:
    assert auc(np.array([np.nan]), np.array([np.nan])) == 0.5


def test_bootstrap_interval_brackets_the_estimate() -> None:
    rng = np.random.default_rng(0)
    pos, neg = rng.normal(1, 1, 40), rng.normal(0, 1, 40)
    lo, hi = bootstrap_ci(pos, neg)
    assert lo < auc(pos, neg) < hi and hi - lo < 0.35


def test_placebo_uses_only_untouched_cells_and_keeps_the_window() -> None:
    t = truth()
    t["spill_cells"] = [["d"]]
    t["cell_names"] = [["a", "b"]]
    out = placebo_values(table(), t, "6h", ["f"], seed=0)
    assert out["f"].tolist() == [2018]  # c is the only cell no event touches


def test_no_spurious_structure_in_noise() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(size=(80, 30))
    observed, limit = spurious_count(x, np.arange(80) < 40)
    assert observed <= limit


def test_real_structure_is_counted() -> None:
    rng = np.random.default_rng(2)
    x = rng.normal(size=(80, 30))
    x[:40, :12] += 1.5
    observed, limit = spurious_count(x, np.arange(80) < 40)
    assert observed >= 12 > limit
