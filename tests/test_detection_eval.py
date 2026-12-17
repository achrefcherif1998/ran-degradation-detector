"""Metric definitions from docs/M5_PROTOCOL.md, on hand-built detector output."""
from typing import Any, Dict, List, Sequence

import numpy as np
import pandas as pd
import pytest

from ran_detect.rules import TYPES
from ran_eval import detection

START = pd.Timestamp("2024-06-03")
ENDS = pd.date_range(START + pd.Timedelta(days=24), START + pd.Timedelta(days=42), freq="6h")
CELLS = ["4G_a", "4G_b", "4G_c", "4G_d", "5G_a"]


def day(d: float) -> pd.Timestamp:
    return START + pd.Timedelta(days=d)


def scored(seed: int = 1, cells: Sequence[str] = CELLS) -> pd.DataFrame:
    """Detector output with no alerts at all."""
    index = pd.MultiIndex.from_product([ENDS, cells], names=["window_end", "cell_name"])
    out = index.to_frame(index=False)
    out.insert(0, "seed", seed)
    out["tech"] = np.where(out.cell_name.str.startswith("5G_"), "nr", "lte")
    for t in TYPES:
        out[f"score__{t}"] = 0.0
    out["severity"] = 0.0
    out["benign_likelihood"] = 0.0
    out["alert"] = False
    out["hidden"] = False
    out["status"] = "none"
    return out


def alert(
    frame: pd.DataFrame, cell: str, first: float, last: float, *, status: str = "typed",
    hidden: bool = False, severity: float = 0.5, **scores: Any,
) -> pd.DataFrame:
    out = frame.copy()
    rows = (out.cell_name == cell) & (out.window_end >= day(first)) & (out.window_end <= day(last))
    out.loc[rows, "alert"] = True
    out.loc[rows, "status"] = status
    out.loc[rows, "hidden"] = hidden
    out.loc[rows, "severity"] = severity
    for t, v in scores.items():
        out.loc[rows, f"score__{t}"] = v
    return out


def truth(*events: Dict[str, Any], seed: int = 1) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    for i, e in enumerate(events):
        rows.append({
            "seed": seed, "scenario_id": f"e{i}", "scenario_type": e["type"],
            "cell_names": e.get("cells", ["4G_a"]), "spill_cells": e.get("spill", []),
            "start": day(e.get("start", 28)), "end": day(e.get("end", 33)),
            "severity": e.get("severity", 0.5), "params": e.get("params", {}),
        })
    return pd.DataFrame(rows)


STEP = {"type": "step_change"}


def classes(t: pd.DataFrame, cell: str, at: float) -> str:
    frame = scored()
    out = detection.window_classes(frame, t)
    return str(out[(frame.cell_name == cell) & (frame.window_end == day(at))][0])


# --- cell-window classes ---

@pytest.mark.parametrize("at,expected", [
    (27, "false"), (28, "false"), (28.25, "true"), (33, "true"),
    (33.25, "neutral"), (36, "neutral"), (36.25, "false"),
])
def test_classes_around_an_event(at: float, expected: str) -> None:
    assert classes(truth(STEP), "4G_a", at) == expected


@pytest.mark.parametrize("at,expected", [(28, "false"), (30, "neutral"), (36, "neutral"), (37, "false")])
def test_spill_cells(at: float, expected: str) -> None:
    assert classes(truth({**STEP, "spill": ["4G_b"]}), "4G_b", at) == expected


def test_the_other_cell_of_a_pci_confusion_is_neutral() -> None:
    t = truth({"type": "handover_cluster", "params": {"confused_with": "4G_c"}})
    assert classes(t, "4G_c", 30) == "neutral"


@pytest.mark.parametrize("kind", ["stadium_spike", "public_holiday"])
def test_benign_events_are_false(kind: str) -> None:
    assert classes(truth({"type": kind}), "4G_a", 30) == "false"


def test_events_of_another_dataset_do_not_apply() -> None:
    assert classes(truth(STEP, seed=2), "4G_a", 30) == "false"


# --- episodes ---

def test_consecutive_windows_are_one_episode() -> None:
    frame = alert(scored(), "4G_b", 30, 31)
    assert len(detection.episodes(frame, truth(STEP))) == 1


def test_a_gap_starts_a_new_episode() -> None:
    frame = alert(alert(scored(), "4G_b", 30, 31), "4G_b", 31.5, 32)
    assert len(detection.episodes(frame, truth(STEP))) == 2


def test_pending_and_hidden_alerts_are_not_on_the_worklist() -> None:
    frame = alert(alert(scored(), "4G_b", 30, 31, status="cause_pending"), "4G_c", 30, 31, hidden=True)
    assert len(detection.episodes(frame, truth(STEP))) == 0


@pytest.mark.parametrize("first,last,kind", [
    (27, 29, "true"), (27, 27.5, "false"), (34, 35, "neutral"), (35, 37, "false"), (32, 38, "true"),
])
def test_episode_kind(first: float, last: float, kind: str) -> None:
    frame = alert(scored(), "4G_a", first, last)
    assert list(detection.episodes(frame, truth(STEP)).kind) == [kind]


# --- events ---

def outcome(frame: pd.DataFrame, event: Dict[str, Any] = STEP) -> "pd.Series[Any]":
    return detection.event_outcomes(frame, truth(event)).iloc[0]


def test_not_detected() -> None:
    out = outcome(scored())
    assert not out.detected and not out.typed and out.delay_h == np.inf


def test_detected_by_any_ground_truth_cell() -> None:
    out = outcome(alert(scored(), "4G_b", 30, 31), {**STEP, "cells": ["4G_a", "4G_b"]})
    assert out.detected


@pytest.mark.parametrize("first,last", [(26, 28), (33.25, 35)])
def test_alerts_outside_the_event_do_not_detect_it(first: float, last: float) -> None:
    assert not outcome(alert(scored(), "4G_a", first, last)).detected


def test_a_pending_alert_does_not_detect_but_does_set_the_delay() -> None:
    out = outcome(alert(scored(), "4G_a", 28.5, 33, status="cause_pending"))
    assert not out.detected and out.delay_h == 12


def test_a_hidden_alert_does_not_set_the_delay() -> None:
    assert outcome(alert(scored(), "4G_a", 28.5, 33, hidden=True)).delay_h == np.inf


@pytest.mark.parametrize("scores,typed", [
    ({"step_change": 0.8}, True),
    ({"step_change": 0.4}, False),
    ({"step_change": 0.8, "coverage_hole": 0.9}, True),
    ({"step_change": 0.8, "handover_cluster": 0.9}, True),
    ({"step_change": 0.8, "congestion": 0.5}, False),
    ({"step_change": 0.8, "interference_drift": 0.7}, False),
])
def test_typed_for_a_step(scores: Dict[str, Any], typed: bool) -> None:
    assert outcome(alert(scored(), "4G_a", 29, 33, **scores)).typed == typed


@pytest.mark.parametrize("kind,scores,typed", [
    ("coverage_hole", {"coverage_hole": 0.7, "step_change": 0.9}, True),
    ("coverage_hole", {"coverage_hole": 0.7, "handover_cluster": 0.6}, False),
    ("handover_cluster", {"handover_cluster": 0.7, "coverage_hole": 0.6}, False),
    ("congestion", {"congestion": 0.7, "step_change": 0.6}, False),
    ("interference_drift", {"interference_drift": 0.7}, True),
])
def test_compatible_pairs(kind: str, scores: Dict[str, Any], typed: bool) -> None:
    assert outcome(alert(scored(), "4G_a", 29, 33, **scores), {"type": kind}).typed == typed


def test_typed_is_judged_at_the_last_window() -> None:
    frame = alert(scored(), "4G_a", 29, 32, step_change=0.9)
    assert not outcome(frame).typed  # no alert left at day 33


def test_typed_uses_the_median_over_alerted_ground_truth_cells() -> None:
    frame = scored()
    for cell, v in [("4G_a", 0.9), ("4G_b", 0.8), ("4G_c", 0.1)]:
        frame = alert(frame, cell, 29, 33, step_change=v)
    assert outcome(frame, {**STEP, "cells": ["4G_a", "4G_b", "4G_c", "4G_d"]}).typed


def test_time_to_typed() -> None:
    frame = alert(alert(scored(), "4G_a", 28.25, 29.75, step_change=0.2), "4G_a", 30, 33, step_change=0.9)
    assert outcome(frame).time_to_typed_h == 48


def test_confusion_row() -> None:
    frame = alert(scored(), "4G_a", 29, 33, step_change=0.9, coverage_hole=0.6)
    matrix = detection.confusion_matrix(detection.event_outcomes(frame, truth(STEP, {"type": "congestion", "cells": ["4G_b"]})))
    assert matrix.loc["step_change", "coverage_hole"] == 1
    assert matrix.loc["step_change", "congestion"] == 0
    assert matrix.loc["congestion", "no worklist alert"] == 1


# --- worklist metrics ---

def test_precision_and_false_rate() -> None:
    frame = alert(alert(scored(), "4G_a", 29, 31), "4G_b", 30, 31)
    out = detection.worklist_metrics(frame, truth(STEP))
    assert out["precision"] == 0.5
    false_windows = len(ENDS) * len(CELLS) - 20 - 12  # minus true and neutral windows of 4G_a
    assert out["false_per_100_cells_week"] == pytest.approx(100 / (false_windows / 28))


def test_false_rate_by_technology() -> None:
    frame = alert(scored(), "5G_a", 30, 31)
    out = detection.worklist_metrics(frame, truth(STEP))
    assert out["false_per_100_cells_week_nr"] == pytest.approx(100 / (len(ENDS) / 28))
    assert out["false_per_100_cells_week_lte"] == 0


def test_no_events_at_all() -> None:
    out = detection.worklist_metrics(alert(scored(), "4G_b", 30, 31), pd.DataFrame())
    assert out["precision"] == 0
    assert out["false_per_100_cells_week"] == pytest.approx(100 / (len(ENDS) * len(CELLS) / 28))


def test_pending_false_episodes_are_counted_separately() -> None:
    frame = alert(scored(), "4G_b", 30, 31, status="cause_pending")
    out = detection.worklist_metrics(frame, truth(STEP))
    assert out["false_per_100_cells_week"] == 0 and out["pending_false_per_100_cells_week"] > 0


def test_precision_at_10_ranks_by_severity() -> None:
    cells = [f"4G_{i:02d}" for i in range(15)]
    frame = scored(cells=cells)
    for i, cell in enumerate(cells):
        frame = alert(frame, cell, 28, 35, severity=1 - i / 100)
    t = truth({**STEP, "cells": cells[:4] + cells[10:], "start": 25, "end": 36})
    assert detection.precision_at_10(frame, t) == pytest.approx(0.4)


def test_precision_at_10_removes_neutral_cells_first() -> None:
    frame = alert(alert(scored(), "4G_a", 28, 35, severity=0.5), "4G_b", 28, 35, severity=0.9)
    t = truth({**STEP, "spill": ["4G_b"], "start": 25, "end": 36})
    assert detection.precision_at_10(frame, t) == 1


def test_an_empty_worklist_scores_zero() -> None:
    assert detection.precision_at_10(scored(), truth(STEP)) == 0


# --- benign ---

@pytest.mark.parametrize("first,last,kept", [(29, 30, False), (35, 36, False), (37, 38, True), (26, 28, True)])
def test_stadium_kept_off(first: float, last: float, kept: bool) -> None:
    event = {"type": "stadium_spike", "start": 28, "end": 33}
    assert outcome(alert(scored(), "4G_a", first, last), event).kept_off == kept


def test_holiday_share_counts_episodes_that_start_in_the_period() -> None:
    frame = alert(alert(scored(), "4G_b", 29.5, 31), "4G_c", 26, 31)
    t = truth({"type": "public_holiday", "cells": ["4G_a", "4G_b", "4G_c", "4G_d"], "start": 29, "end": 30})
    assert detection.holiday_counts(frame, t) == (1, 4)


def test_holiday_leaves_out_cells_touched_by_other_events() -> None:
    frame = alert(scored(), "4G_b", 29.5, 31)
    t = truth(
        {"type": "public_holiday", "cells": ["4G_a", "4G_b", "4G_c", "4G_d"], "start": 29, "end": 30},
        {"type": "congestion", "cells": ["4G_b"], "spill": ["4G_c"]},
    )
    assert detection.holiday_counts(frame, t) == (0, 2)


# --- date-matched comparisons ---

def test_by_age_reads_negatives_at_the_same_window_end() -> None:
    frame = alert(scored(), "4G_a", 28.25, 33)
    frame = alert(frame, "4G_b", 29, 29)  # untouched, alerts only at day 29
    frame = alert(frame, "4G_c", 31, 31)  # untouched, alerts only at day 31
    table = detection.by_age(frame, truth(STEP)).set_index("age")
    assert table.loc["24h", "alert_rate"] == 1
    assert table.loc["24h", "negative_alert_rate"] == pytest.approx(1 / 3)  # 4G_b of b, c, d
    assert table.loc["72h", "negative_alert_rate"] == pytest.approx(1 / 3)  # 4G_c
    assert table.loc["6h", "negative_alert_rate"] == 0


def test_stratified_permutation_keeps_labels_within_their_window_end() -> None:
    groups = np.array([0, 0, 0, 1, 1, 2])
    labels = np.array([True, False, False, True, True, False])
    rng = np.random.default_rng(0)
    for _ in range(50):
        shuffled = detection.permute_within(labels, groups, rng)
        assert [shuffled[groups == g].sum() for g in range(3)] == [1, 2, 0]


def placebo_frame(leak: bool) -> "tuple[pd.DataFrame, pd.DataFrame]":
    cells = [f"4G_{i:03d}" for i in range(400)]
    frame = scored(cells=cells)
    rng = np.random.default_rng(3)
    for col in [f"score__{t}" for t in TYPES] + ["severity"]:
        frame[col] = rng.random(len(frame))
    kinds = TYPES + ["stadium_spike"]
    events = [
        {"type": kinds[i % 6], "cells": [cells[i]], "start": 28, "end": 33 if leak else 33 + (i % 6 == 0)}
        for i in range(180)
    ]
    return frame, truth(*events)


def test_placebo_passes_on_noise() -> None:
    frame, t = placebo_frame(leak=True)
    outside, limit = detection.placebo(frame, t, draw=0, permutations=300)
    assert outside <= limit


def test_placebo_is_not_fooled_by_a_pure_date_effect() -> None:
    frame, t = placebo_frame(leak=True)
    # Every congestion event ends on day 39, and every value on that day is much higher.
    t.loc[t.scenario_type == "congestion", "end"] = day(39)
    cols = [c for c in frame.columns if c.startswith("score__")] + ["severity"]
    frame.loc[frame.window_end == day(39), cols] += 10
    outside, limit = detection.placebo(frame, t, draw=0, permutations=300)
    assert outside <= limit


# --- marks ---

def test_marks_pass_and_miss_on_the_point_estimate() -> None:
    values = {name: (mark.threshold if mark.at_least else mark.threshold) for name, mark in detection.MARKS.items()}
    assert all(detection.check_marks(values).passes)
    values["precision"] = 0.799
    values["false_per_100_cells_week"] = 2.01
    table = detection.check_marks(values).set_index("metric")
    assert not table.loc["precision", "passes"] and not table.loc["false_per_100_cells_week", "passes"]


def test_the_marks_are_the_registered_ones() -> None:
    assert detection.MARKS["detected__coverage_hole"].threshold == 0.95
    assert detection.MARKS["typed__step_change"].threshold == 0.75
    assert detection.MARKS["delay__congestion"].threshold == 96 and not detection.MARKS["delay__congestion"].at_least
    assert detection.MARKS["holiday_share"].threshold == 0.01
    assert len(detection.MARKS) == 15 + 5
