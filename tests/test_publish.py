"""The publish step: event rows, calibration, run documents, and reproduction of the committed runs."""
import os
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from ran_detect.rules import TYPES
from ran_eval import publish

T0 = pd.Timestamp("2024-07-01")


def scored_frame() -> pd.DataFrame:
    ends = [T0 + pd.Timedelta(hours=6 * i) for i in range(1, 9)]
    rows = []
    for end in ends:
        for cell in ("4G_a", "4G_b"):
            rows.append({"seed": 1, "cell_name": cell, "window_end": end, "alert": False, "hidden": False,
                         "status": "none", "severity": 0.0, **{f"score__{t}": np.nan for t in TYPES}})
    frame = pd.DataFrame(rows)
    on = (frame["cell_name"] == "4G_a") & (frame["window_end"] >= T0 + pd.Timedelta(hours=18))
    frame.loc[on, ["alert", "status", "severity"]] = [True, "typed", 0.5]
    frame.loc[on, "score__interference_drift"] = 0.9
    frame.loc[on, [f"score__{t}" for t in TYPES if t != "interference_drift"]] = 0.1
    return frame


def truth_frame(severity: float = 0.35) -> pd.DataFrame:
    return pd.DataFrame([{
        "seed": 1, "scenario_id": "drift_01", "scenario_type": "interference_drift", "label": "degradation",
        "cell_names": ["4G_a"], "spill_cells": {}, "params": {}, "severity": severity,
        "start": T0, "end": T0 + pd.Timedelta(hours=48),
    }])


def test_effective_db_only_for_drift() -> None:
    assert publish.effective_db("interference_drift", 0.35) == pytest.approx(7.0)
    assert publish.effective_db("step_change", 0.35) is None


def test_event_rows_carry_outcome_and_effective_db() -> None:
    (row,) = publish.event_rows("r", scored_frame(), truth_frame(), "m4_mixed")
    assert row["run_id"] == "r" and row["scenario"] == "m4_mixed" and row["tech"] == "lte" and row["effective_db"] == pytest.approx(7.0)
    assert row["detected"] is True and row["typed"] is True
    assert row["delay_h"] == 18.0 and row["time_to_worklist_h"] == 18.0


def test_an_undetected_event_has_no_delay() -> None:
    scored = scored_frame()
    scored["alert"] = False
    scored["status"] = "none"
    (row,) = publish.event_rows("r", scored, truth_frame())
    assert row["detected"] is False and row["delay_h"] is None and row["time_to_worklist_h"] is None


def test_calibration_bins_and_brier() -> None:
    calib = publish.calibration(scored_frame(), truth_frame())
    assert calib["alerts"] == 6
    top = calib["bins"][-1]
    assert top["n"] == 6 and top["mean_score"] == pytest.approx(0.9) and top["observed"] == 1.0
    assert calib["brier"] == pytest.approx(0.01)
    assert sum(b["n"] for b in calib["bins"]) == 6


def test_calibration_counts_alerts_off_an_event_as_misses() -> None:
    other = truth_frame()
    other["scenario_type"] = "congestion"
    assert publish.calibration(scored_frame(), other)["bins"][-1]["observed"] == 0.0


def test_a_mismatch_with_the_committed_numbers_is_reported() -> None:
    import json

    committed = json.loads((publish.RUNS_DIR / "validate.json").read_text())["rules_v2"]["values"]
    assert publish.check_against_committed("validate", "rules_v2", committed) == []
    changed = {**committed, "healthy/false_per_100_cells_week": committed["healthy/false_per_100_cells_week"] + 0.01}
    (problem,) = publish.check_against_committed("validate", "rules_v2", changed)
    assert problem.startswith("healthy/false_per_100_cells_week")
    assert publish.check_against_committed("validate", "rules_v2", {**committed, "extra": 1.0})


def test_a_run_is_labelled_with_its_seed_range_and_status() -> None:
    import json

    for split, status, seeds in (("tune", "tuning (in-sample)", "1-10"), ("validate", "validation (spent)", "101-110")):
        stored = json.loads((publish.RUNS_DIR / f"{split}.json").read_text())["rules_v2"]
        doc = publish.run_document(
            f"m5b-{split}-rules_v2", split=split, rules_name="rules_v2", values=stored["values"],
            details=stored["details"], confusion={}, calib={}, commit=None,
        )
        assert doc["range"] == seeds and doc["status"] == status
        assert doc["drift_all"]["events"] == 80
    assert doc["drift_all"]["detected"] == pytest.approx(0.6375) and doc["drift_all"]["typed"] == pytest.approx(0.475)
    assert sum(m["passes"] for m in doc["marks"]) == 38 and len(doc["marks"]) == 41


def test_dump_and_load_round_trip(tmp_path: Path) -> None:
    run = {"run_id": "r", "marks": [], "values": {"a": None}, "drift_all": {"events": 1}}
    events = [{"run_id": "r", "scenario_id": "x", "effective_db": None, "delay_h": 1.5}]
    publish.dump([(run, events)], tmp_path / "p.json")
    assert publish.load(tmp_path / "p.json") == [(run, events)]


def test_publish_replaces_a_run_and_its_events() -> None:
    from pymongo import MongoClient

    client: Any = MongoClient(os.getenv("MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin"))
    db = client["ran_publish_test"]
    try:
        run = {"run_id": "r", "marks": []}
        publish.publish(db, [(run, [{"run_id": "r", "scenario_id": "a"}, {"run_id": "r", "scenario_id": "b"}])])
        publish.publish(db, [(run, [{"run_id": "r", "scenario_id": "c"}])])
        assert db.eval_runs.count_documents({}) == 1
        assert [e["scenario_id"] for e in db.eval_events.find()] == ["c"]
    finally:
        client.drop_database("ran_publish_test")


CACHES = {k: os.getenv(f"RAN_PUBLISH_{k.upper()}_CACHE") for k in ("tune", "validate")}


@pytest.mark.skipif(not all(CACHES.values()), reason="needs the feature caches (RAN_PUBLISH_TUNE_CACHE, ..._VALIDATE_CACHE)")
@pytest.mark.parametrize("split", ["tune", "validate"])
@pytest.mark.parametrize("rules_name", ["rules_v2", "rules_v1"])
def test_every_committed_number_is_reproduced(split: str, rules_name: str, monkeypatch: Any) -> None:
    from ran_detect.rules import load_rules
    from ran_eval import m5b

    monkeypatch.setenv("RAN_ALLOW_RESERVED_SEEDS", "1")
    rules = load_rules(m5b.RULES[rules_name], static_features=False)
    doc, events = publish.collect(split, rules_name, rules, Path(str(CACHES[split])))  # exits on any difference
    assert len(events) > 0 and doc["range"] in ("1-10", "101-110")
    assert doc["drift_all"]["events"] == 80  # m4_mixed only
    drift = [e for e in events if e["scenario_type"] == "interference_drift" and e["tech"] == "lte"]
    assert len(drift) == 110  # 80 in m4_mixed and 30 co-sited LTE ducts in m5b_nr
    assert sum(e["scenario"] == "m4_mixed" for e in drift) == 80
    assert all(e["effective_db"] is not None for e in drift)
