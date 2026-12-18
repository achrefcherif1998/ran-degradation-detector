"""Dashboard data preparation (no Streamlit, no network)."""
import math

import pytest

from dashboard import prep


def test_window_ends_start_after_the_warmup_and_step_six_hours() -> None:
    ends = prep.window_ends({"start": "2024-06-03T00:00:00", "end": "2024-07-14T23:00:00"})
    assert ends[0] == "2024-06-25T00:00:00" and ends[-1] == "2024-07-15T00:00:00"
    assert ends[1] == "2024-06-25T06:00:00"


def test_held_back_banner_states_every_count() -> None:
    text = prep.held_back_text({"cause_pending": 2, "watch": 5, "hidden": 1})
    assert "2 alert(s) younger" in text and "5 weak alert(s) on watch" in text and "1 hidden" in text


def test_overlapping_windows_merge_into_one_span() -> None:
    spans = prep.merge_spans([{"end": "2024-07-01T00:00:00"}, {"end": "2024-07-01T06:00:00"},
                              {"end": "2024-07-10T00:00:00"}])
    assert len(spans) == 2
    assert spans[0][0].isoformat() == "2024-06-28T00:00:00" and spans[0][1].isoformat() == "2024-07-01T06:00:00"


def test_windows_split_by_how_the_worklist_treats_them() -> None:
    w = [{"status": "typed", "hidden": False}, {"status": "watch", "hidden": False},
         {"status": "typed", "hidden": True}, {"status": "cause_pending", "hidden": False}]
    groups = prep.split_windows(w)
    assert [len(groups[k]) for k in ("worklist", "held back", "hidden")] == [1, 2, 1]


def test_active_truth_includes_the_tail_after_the_event() -> None:
    event = {"start": "2024-07-01T00:00:00", "end": "2024-07-03T00:00:00", "cell_names": ["4G_a"]}
    assert prep.truth_cells([event], "2024-07-02T00:00:00") == {"4G_a"}
    assert prep.truth_cells([event], "2024-07-05T00:00:00") == {"4G_a"}  # inside the 72 h tail
    assert prep.truth_cells([event], "2024-07-07T00:00:00") == set()
    assert prep.truth_cells([event], "2024-07-01T00:00:00") == set()


def test_wilson_interval() -> None:
    lo, hi = prep.wilson(8, 10)
    assert lo == pytest.approx(0.490, abs=0.01) and hi == pytest.approx(0.943, abs=0.01)
    assert prep.wilson(0, 5)[0] == 0.0 and prep.wilson(5, 5)[1] == 1.0
    assert all(math.isnan(v) for v in prep.wilson(0, 0))


def event(db: float | None, detected: bool, typed: bool) -> dict:
    return {"effective_db": db, "detected": detected, "typed": typed}


def test_drift_bins_count_by_effective_db() -> None:
    events = [event(0.5, False, False), event(1.5, True, False), event(1.9, False, False),
              event(2.0, True, True), event(5.0, True, True), event(25.0, True, False), event(None, True, True)]
    bins = {b["bin"]: b for b in prep.drift_bins(events)}
    assert bins["0-1 dB"]["events"] == 1 and bins["0-1 dB"]["detected"] == 0
    assert bins["1-2 dB"]["events"] == 2 and bins["1-2 dB"]["detected"] == 1
    assert bins["2-4 dB"]["events"] == 1 and bins["2-4 dB"]["typed"] == 1
    assert bins["10+ dB"]["events"] == 1 and bins["10+ dB"]["typed"] == 0
    assert sum(b["events"] for b in bins.values()) == 6  # the event without a dB value is skipped
    assert math.isnan(bins["7-10 dB"]["detected_rate"])


def test_the_mark_thresholds_sit_on_bin_edges() -> None:
    assert all(m in prep.DRIFT_EDGES for m in prep.MARK_DB)


def test_drift_outcome_names() -> None:
    assert prep.drift_outcome(event(1, True, True)) == "typed"
    assert prep.drift_outcome(event(1, True, False)) == "detected, not typed"
    assert prep.drift_outcome(event(1, False, False)) == "not detected"


RUN = {
    "range": "101-110", "status": "validation (spent)", "rules": "rules_v2",
    "marks": [{"metric": "mixed/delay__step_change", "mark": "<= 24", "value": 25.0, "passes": False},
              {"metric": "healthy/false_per_100_cells_week", "mark": "<= 1.3", "value": 1.26, "passes": True}],
    "intervals": {"delay__step_change": [19.0, 32.0]},
    "confusion": {"step_change": {"step_change": 0.8, "congestion": 0.1}},
}


def test_marks_rows_state_misses_and_intervals() -> None:
    rows = prep.marks_rows(RUN)
    assert rows[0]["result"] == "MISS" and rows[0]["95% interval"] == "19.00-32.00"
    assert rows[1]["result"] == "pass" and rows[1]["95% interval"] == ""


def test_run_label_carries_range_and_status() -> None:
    assert prep.run_label(RUN) == "seeds 101-110, validation (spent): rules_v2"


def test_confusion_matrix_shape() -> None:
    assert prep.confusion_matrix(RUN) == (["step_change"], ["step_change", "congestion"], [[0.8, 0.1]])


def test_delays_skip_undetected_events() -> None:
    rows = prep.delays_by_type([{"scenario_type": "a", "delay_h": 5.0}, {"scenario_type": "a", "delay_h": None}])
    assert rows == [{"type": "a", "delay_h": 5.0}]


def test_calibration_points_skip_empty_bins() -> None:
    cal = {"bins": [{"n": 0, "mean_score": None, "observed": None}, {"n": 4, "mean_score": 0.9, "observed": 0.75}]}
    assert prep.calibration_points(cal) == [(0.9, 0.75, 4)]


def test_worklist_rows_mark_synthetic_truth_only_when_asked() -> None:
    item = {"rank": 1, "tech": "lte", "cell_name": "4G_a", "severity": 0.5, "top_type": "congestion",
            "top_score": 0.9, "evidence": ["e"], "also_affects": ["5G_a"], "held_back": None}
    assert "synthetic truth" not in prep.worklist_rows([item])[0]
    assert prep.worklist_rows([item], {"4G_a"})[0]["synthetic truth"] == "yes"
    assert prep.worklist_rows([{**item, "held_back": "watch"}])[0]["state"] == "watch"


def test_the_table_shows_the_evidence_of_the_top_type() -> None:
    item = {"top_type": "step_change", "evidence": ["coverage_hole: RSRP", "step_change: sharp"]}
    assert prep.headline(item) == "step_change: sharp"
    assert prep.headline({"top_type": "x", "evidence": ["a: b"]}) == "a: b"
    assert prep.headline({"top_type": "x", "evidence": []}) == ""


def test_an_unmatched_alert_is_shown_as_unexplained_with_its_reason() -> None:
    item = {"rank": 7, "tech": "lte", "cell_name": "4G_a", "severity": 0.9, "top_type": "step_change",
            "top_score": 0.06, "evidence": [], "also_affects": [], "held_back": None, "matched": False,
            "reason": "no fault type matches; alert in 22 consecutive 6 h windows"}
    (row,) = prep.worklist_rows([item])
    assert row["type"] == "unexplained" and row["evidence"] == item["reason"]
    assert prep.evidence_lines(item) == [item["reason"]]


def test_share_rounds_half_up() -> None:
    assert prep.share(0.475) == "0.48" and prep.share(0.6375) == "0.64" and prep.share(0.868, 3) == "0.868"
