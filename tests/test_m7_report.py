"""Milestone 7 results document and published evaluation runs, built from docs/m7/heldout.json."""
import json
from pathlib import Path

import pytest

from dashboard import prep
from ran_api.ranges import seed_status
from ran_eval import m7_report

HELDOUT = json.loads(Path("docs/m7/heldout.json").read_text(encoding="utf-8"))
RUNS = {doc["run_id"]: (doc, events) for doc, events in m7_report.published_runs(HELDOUT)}


def test_the_held_out_range_is_spent() -> None:
    assert seed_status(1001) == seed_status(1030) == "held-out (spent)"


def test_one_run_per_arm_and_the_arms_are_not_pooled() -> None:
    assert sorted(RUNS) == ["m7-a-rules_v2", "m7-b-rules_v2"]
    passed = {i: sum(m["passes"] for m in d["marks"]) for i, (d, _) in RUNS.items()}
    assert passed == {"m7-a-rules_v2": 39, "m7-b-rules_v2": 13}
    for doc, events in RUNS.values():
        assert len(doc["marks"]) == 41 and doc["range"] == "1001-1030" and doc["status"] == "held-out (spent)"
        assert events and all(e["run_id"] == doc["run_id"] for e in events)
    assert "different physics" in RUNS["m7-b-rules_v2"][0]["label"]


def test_published_runs_hold_no_infinity() -> None:
    for doc, events in RUNS.values():
        json.dumps([doc, events], allow_nan=False)


def test_dashboard_mark_rows_show_interval_narrow_and_a_value_never_reached() -> None:
    rows = {r["mark"]: r for r in prep.marks_rows(RUNS["m7-b-rules_v2"][0])}
    assert rows["mixed/delay__coverage_hole"]["value"] is None
    assert rows["mixed/delay__coverage_hole"]["95% interval"] == "157.50-never"
    assert rows["nr/typed__duct"]["95% interval"] == "0.29-0.43"
    a = {r["mark"]: r for r in prep.marks_rows(RUNS["m7-a-rules_v2"][0])}
    assert a["healthy/false_per_100_cells_week"]["narrow"] == "narrow"
    assert a["mixed/precision"]["narrow"] == ""


@pytest.mark.parametrize("prediction,arm_a,arm_b", [
    ("P1", "wrong", "right"), ("P2", "wrong", "wrong"), ("P3", "wrong", "wrong"),
    ("P4", "right", "wrong"), ("P5", "wrong", "right"), ("P6", "right", "right"),
])
def test_prediction_scorecard(prediction: str, arm_a: str, arm_b: str) -> None:
    row = {r["id"]: r for r in m7_report.scorecard(HELDOUT)}[prediction]
    assert (row["a"], row["b"]) == (arm_a, arm_b)


def test_the_committed_results_document_is_the_generated_one() -> None:
    committed = Path("docs/M7_RESULTS.md").read_text(encoding="utf-8")
    assert committed == m7_report.results_markdown(HELDOUT)


def test_the_committed_published_file_is_the_generated_one() -> None:
    committed = json.loads(Path("docs/m7/eval_published.json").read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps([{"run": d, "events": e} for d, e in RUNS.values()]))
