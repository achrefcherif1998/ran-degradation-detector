"""The API against a small hand-made database. Every endpoint, its filters, and what it must not mix."""
import os
import uuid
from datetime import datetime, timedelta
from typing import Any, Iterator

import numpy as np
import pandas as pd
import pytest
from bson import Binary
from fastapi.testclient import TestClient
from pymongo import MongoClient

from ran_api.app import create_app
from ran_api.ranges import seed_status
from ran_eval.detection import on_worklist

MONGO_URI = os.getenv("MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin")
T0 = datetime(2024, 6, 3)
DS = "d1"
E1, E2 = T0 + timedelta(days=8), T0 + timedelta(days=8, hours=6)


def cell(name: str, site: str, tech: str, **extra: Any) -> dict[str, Any]:
    return {
        "dataset_id": DS, "cell_name": name, "site_name": site, "cell_id": 1, "pci": 1,
        "duplex_mode": extra.pop("duplex_mode", "TDD"), "band": "B40", "azimuth": 0.0, "tilt": 3.0,
        "lat": 40.0 + len(name) / 100, "lon": 18.0, "area_type": "coastal", "distance_to_coast_km": 1.0,
        "facing_sea": 0.9, "neighbors": [], **extra,
    }


def detection(name: str, tech: str, end: datetime, severity: float, status: str = "typed", *,
              hidden: bool = False, scorer: str = "rules_v2", drift: float = 0.8, also: list[str] | None = None) -> dict[str, Any]:
    scores = {"interference_drift": drift, "congestion": 0.1, "coverage_hole": 0.0, "step_change": 0.1,
              "handover_cluster": 0.0}
    return {
        "_id": f"{DS}|{scorer}|{name}|{end.isoformat()}", "dataset_id": DS, "tech": tech, "cell_name": name,
        "window": {"start": end - timedelta(hours=72), "end": end}, "severity": severity, "scores": scores,
        "benign_likelihood": 0.0, "status": status, "hidden": hidden, "evidence": [f"interference_drift: {name}"],
        "also_affects": also or [], "scorer": scorer,
    }


@pytest.fixture(scope="module")
def db() -> Iterator[Any]:
    client: MongoClient = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    name = f"ran_api_test_{uuid.uuid4().hex[:8]}"
    d = client[name]
    d.datasets.insert_many([
        {"dataset_id": DS, "seed": 1, "scenario_config": {"dataset": {"start": T0}},
         "counts": {"lte_cells": 3, "nr_cells": 2}, "date_range": {"start": T0, "end": T0 + timedelta(days=10)}},
        {"dataset_id": "d101", "seed": 101, "scenario_config": {}, "counts": {}, "date_range": {}},
    ])
    d.cells_lte.insert_many([cell("4G_a", "S1", "lte"), cell("4G_b", "S1", "lte"), cell("4G_c", "S2", "lte")])
    d.cells_nr.insert_many([
        cell("5G_a", "S1", "nr", anchor_lte_cell="4G_a"), cell("5G_c", "S2", "nr", anchor_lte_cell="4G_c"),
    ])
    hours = pd.date_range(T0, periods=240, freq="h")
    for tech, names in (("lte", ["4G_a", "4G_b", "4G_c"]), ("nr", ["5G_a", "5G_c"])):
        rows = []
        for n in names:
            for i, ts in enumerate(hours):
                row = {"ts": ts.to_pydatetime(), "meta": {"dataset_id": DS, "cell_name": n},
                       "ul_interference_dbm": -100.0 + (5.0 if n == "4G_a" and i > 200 else 0.0),
                       "prb_util_dl": 40.0, "sinr_ul_pusch": 10.0}
                if i == 7:
                    row["ul_interference_dbm"] = -9999.0  # counter glitch
                if i == 8:
                    del row["ul_interference_dbm"]  # missing sample
                rows.append(row)
        d.create_collection(f"kpis_{tech}", timeseries={"timeField": "ts", "metaField": "meta"})
        d[f"kpis_{tech}"].insert_many(rows)
    d.detections.insert_many([
        detection("4G_a", "lte", E1, 0.9, also=["5G_a"]), detection("5G_a", "nr", E1, 0.7, also=["4G_a"]),
        detection("4G_b", "lte", E1, 0.5, hidden=True), detection("4G_c", "lte", E1, 0.4, "watch"),
        detection("5G_c", "nr", E1, 0.3, "cause_pending"),
        detection("4G_a", "lte", E2, 0.95, also=["5G_a"]), detection("4G_c", "lte", E2, 0.45, "typed"),
        detection("4G_c", "lte", E1, 0.99, scorer="rules_v1"),
    ])
    median = np.full(240, -100.0, dtype=np.float32)
    mad = np.full(240, 1.0, dtype=np.float32)
    median[:10] = np.nan
    d.baselines.insert_one({
        "dataset_id": DS, "tech": "lte", "cell_name": "4G_a", "kpi": "ul_interference_dbm",
        "start": T0, "median": Binary(median.tobytes()), "mad": Binary(mad.tobytes()),
    })
    d.change_log.insert_many([
        {"dataset_id": DS, "ts": T0 + timedelta(days=3), "tech": "lte", "cell_name": "4G_a", "parameter": "tilt",
         "old_value": 3.0, "new_value": 5.0},
        {"dataset_id": DS, "ts": T0 + timedelta(days=4), "tech": "lte", "cell_name": "4G_b", "parameter": "pci",
         "old_value": 1, "new_value": 2},
    ])
    d.ground_truth.insert_many([
        {"dataset_id": DS, "scenario_id": "drift_01", "scenario_type": "interference_drift", "label": "degradation",
         "tech": "lte", "cell_names": ["4G_a"], "start": T0 + timedelta(days=7), "end": T0 + timedelta(days=9),
         "severity": 0.35, "cell_severity": {"4G_a": 0.35}, "spill_cells": {}, "params": {}},
        {"dataset_id": DS, "scenario_id": "step_01", "scenario_type": "step_change", "label": "degradation",
         "tech": "lte", "cell_names": ["4G_c"], "start": T0 + timedelta(days=7), "end": T0 + timedelta(days=9),
         "severity": 0.4, "cell_severity": {"4G_c": 0.4}, "spill_cells": {}, "params": {}},
    ])
    runs = [
        ("m5b-tune", "rules_v2", [1, 10], "tuning (in-sample)"),
        ("m5b-validate", "rules_v2", [101, 110], "validation (spent)"),
    ]
    for run_id, rules, seeds, status in runs:
        d.eval_runs.insert_one({
            "run_id": run_id, "label": f"Milestone 5b, {rules}", "rules": rules, "seeds": seeds,
            "range": f"{seeds[0]}-{seeds[1]}", "status": status,
            "marks": [{"metric": "healthy/false_per_100_cells_week", "value": 1.26, "mark": "<= 1.3", "passes": True}],
            "values": {"mixed/detected__interference_drift": 0.6375, "mixed/typed__interference_drift": 0.475,
                       "mixed/detected__drift_2db": 0.868, "mixed/typed__drift_4db": 0.875},
            "drift_all": {"events": 80, "detected": 0.6375, "typed": 0.475},
            "confusion": {"interference_drift": {"interference_drift": 0.5}}, "calibration": {"bins": [], "brier": 0.1},
        })
        d.eval_events.insert_many([
            {"run_id": run_id, "seed": 1, "scenario_id": "drift_01", "scenario_type": "interference_drift",
             "tech": "lte", "effective_db": 7.0, "detected": True, "typed": True, "delay_h": 70.0, "time_to_worklist_h": 90.0},
            {"run_id": run_id, "seed": 1, "scenario_id": "drift_02", "scenario_type": "interference_drift",
             "tech": "lte", "effective_db": 0.8, "detected": False, "typed": False, "delay_h": None, "time_to_worklist_h": None},
            {"run_id": run_id, "seed": 1, "scenario_id": "step_01", "scenario_type": "step_change",
             "tech": "lte", "effective_db": None, "detected": True, "typed": True, "delay_h": 20.0, "time_to_worklist_h": 30.0},
        ])
    try:
        yield d
    finally:
        client.drop_database(name)
        client.close()


@pytest.fixture(scope="module")
def api(db: Any) -> TestClient:
    return TestClient(create_app(lambda: db))


def get(api: TestClient, path: str, **params: Any) -> Any:
    response = api.get(path, params={"dataset_id": DS, **params})
    assert response.status_code == 200, response.text
    return response.json()


class TestBasics:
    def test_health(self, api):
        assert api.get("/health").json() == {"status": "ok"}

    def test_kpi_names_the_dashboard_may_ask_for(self, api):
        names = api.get("/meta/kpis").json()["kpis"]
        assert "ul_interference_dbm" in names and "ue_tx_power_avg_dbm" in names

    def test_datasets_carry_their_seed_range_status(self, api):
        by_id = {d["dataset_id"]: d for d in api.get("/datasets").json()}
        assert by_id[DS]["range_status"] == "tuning (in-sample)"
        assert by_id["d101"]["range_status"] == "validation (spent)"
        assert set(by_id[DS]["scorers"]) == {"rules_v1", "rules_v2"}

    @pytest.mark.parametrize("seed,status", [
        (1, "tuning (in-sample)"), (10, "tuning (in-sample)"), (101, "validation (spent)"),
        (110, "validation (spent)"), (1001, "held-out (spent)"), (1030, "held-out (spent)"),
        (11, "validation (spent for rules_v1)"), (50, "development"),
    ])
    def test_seed_status(self, seed, status):
        assert seed_status(seed) == status

    @pytest.mark.parametrize("path", [
        "/worklist", "/detections", "/cells/lte", "/kpis/lte/4G_a", "/correlation/4G_a", "/changes/4G_a",
        "/ground_truth",
    ])
    def test_unknown_dataset_is_404(self, api, path):
        assert api.get(path, params={"dataset_id": "nope"}).status_code == 404

    def test_unknown_cell_is_404(self, api):
        for path in ("/kpis/lte/nope", "/correlation/nope", "/changes/nope"):
            assert api.get(path, params={"dataset_id": DS}).status_code == 404

    def test_unknown_technology_is_422(self, api):
        assert api.get("/cells/3g", params={"dataset_id": DS}).status_code == 422

    def test_nothing_is_writable(self, api):
        assert api.post("/worklist", params={"dataset_id": DS}).status_code == 405


class TestWorklist:
    def test_is_typed_and_not_hidden_ranked_by_severity(self, api):
        items = get(api, "/worklist", end=E1.isoformat())["items"]
        assert [i["cell_name"] for i in items] == ["4G_a", "5G_a"]
        assert [i["rank"] for i in items] == [1, 2]
        assert items[0]["top_type"] == "interference_drift" and items[0]["top_score"] == 0.8

    def test_defaults_to_the_latest_window_end(self, api):
        body = get(api, "/worklist")
        assert body["end"].startswith(E2.isoformat()[:16])
        assert [i["cell_name"] for i in body["items"]] == ["4G_a", "4G_c"]

    def test_equals_the_evaluation_worklist_rule(self, api, db):
        docs = list(db.detections.find({"dataset_id": DS, "scorer": "rules_v2", "window.end": E1}))
        frame = pd.DataFrame({"alert": True, "status": [d["status"] for d in docs],
                              "hidden": [d["hidden"] for d in docs], "cell_name": [d["cell_name"] for d in docs]})
        expected = set(frame.loc[on_worklist(frame), "cell_name"])
        assert {i["cell_name"] for i in get(api, "/worklist", end=E1.isoformat())["items"]} == expected

    def test_counts_what_it_holds_back(self, api):
        held = get(api, "/worklist", end=E1.isoformat())["held_back"]
        assert held == {"cause_pending": 1, "watch": 1, "hidden": 1}

    def test_include_adds_held_back_alerts_marked_as_such(self, api):
        items = get(api, "/worklist", end=E1.isoformat(), include="watch,pending")["items"]
        by_name = {i["cell_name"]: i for i in items}
        assert set(by_name) == {"4G_a", "5G_a", "4G_c", "5G_c"}
        assert by_name["4G_c"]["held_back"] == "watch" and by_name["5G_c"]["held_back"] == "cause_pending"
        assert by_name["4G_a"]["held_back"] is None
        assert [i["cell_name"] for i in items][:2] == ["4G_a", "5G_a"]  # typed first

    def test_hidden_alerts_are_never_listed(self, api):
        items = get(api, "/worklist", end=E1.isoformat(), include="watch,pending")["items"]
        assert "4G_b" not in {i["cell_name"] for i in items}

    def test_filters(self, api):
        assert [i["cell_name"] for i in get(api, "/worklist", end=E1.isoformat(), tech="nr")["items"]] == ["5G_a"]
        assert [i["cell_name"] for i in get(api, "/worklist", end=E1.isoformat(), min_severity=0.8)["items"]] == ["4G_a"]

    def test_scorer_selects_the_detections(self, api):
        items = get(api, "/worklist", end=E1.isoformat(), scorer="rules_v1")["items"]
        assert [i["cell_name"] for i in items] == ["4G_c"]

    def test_also_affects_is_carried(self, api):
        assert get(api, "/worklist", end=E1.isoformat())["items"][0]["also_affects"] == ["5G_a"]

    def test_never_contains_ground_truth(self, api):
        text = str(get(api, "/worklist", end=E1.isoformat()))
        assert "ground" not in text and "drift_01" not in text and "synthetic" not in text


class TestUnexplained:
    """An alert no fault type matches still says why it is where it is."""

    @pytest.fixture()
    def unexplained(self, db):
        ends = [E2 - timedelta(hours=6 * i) for i in range(5)]
        docs = [detection("4G_x", "lte", e, 0.9, drift=0.05) for e in ends]
        docs.append(detection("4G_y", "lte", E2, 0.8, drift=0.05))
        docs.append(detection("4G_z", "lte", E2, 0.2, "watch", drift=0.05))
        db.detections.insert_many(docs)
        yield
        db.detections.delete_many({"cell_name": {"$in": ["4G_x", "4G_y", "4G_z"]}})

    def rows(self, api):
        items = get(api, "/worklist", end=E2.isoformat(), include="watch,pending")["items"]
        return {i["cell_name"]: i for i in items}

    def test_a_long_running_alert_states_how_long(self, api, unexplained):
        row = self.rows(api)["4G_x"]
        assert row["matched"] is False
        assert row["reason"] == "no fault type matches; alert in 5 consecutive 6 h windows"

    def test_a_young_one_on_the_list_came_by_the_fast_path(self, api, unexplained):
        reason = self.rows(api)["4G_y"]["reason"]
        assert reason == "no fault type matches; listed without waiting because several KPIs shifted far together"

    def test_a_held_back_one_says_it_is_waiting(self, api, unexplained):
        assert "waits for 4 consecutive windows" in self.rows(api)["4G_z"]["reason"]

    def test_a_matched_alert_has_no_reason(self, api):
        row = self.rows(api)["4G_a"]
        assert row["matched"] is True and row["reason"] is None

    def test_cells_say_whether_the_type_matched(self, api):
        cells = {c["cell_name"]: c for c in get(api, "/cells/lte")}
        assert cells["4G_a"]["latest"]["matched"] is True


class TestDetectionsAndCells:
    def test_detections_filters(self, api):
        assert len(get(api, "/detections", scorer="rules_v2")) == 7
        assert len(get(api, "/detections", tech="nr")) == 2
        assert [d["cell_name"] for d in get(api, "/detections", status="watch")] == ["4G_c"]
        assert [d["cell_name"] for d in get(api, "/detections", cell_name="4G_a")] == ["4G_a", "4G_a"]
        assert len(get(api, "/detections", hidden="true")) == 1
        assert len(get(api, "/detections", start=E2.isoformat())) == 2

    def test_cells_list_with_latest_state(self, api):
        cells = {c["cell_name"]: c for c in get(api, "/cells/lte")}
        assert set(cells) == {"4G_a", "4G_b", "4G_c"}
        assert cells["4G_a"]["latest"]["severity"] == 0.95 and cells["4G_a"]["latest"]["top_type"] == "interference_drift"
        assert cells["4G_b"]["latest"] is None
        assert cells["4G_a"]["lat"] > 0 and cells["4G_a"]["site"] == "S1"

    def test_nr_cells_have_their_anchor(self, api):
        assert {c["cell_name"]: c["anchor_lte_cell"] for c in get(api, "/cells/nr")} == {"5G_a": "4G_a", "5G_c": "4G_c"}

    def test_cells_at_a_window_end(self, api):
        cells = {c["cell_name"]: c for c in get(api, "/cells/lte", end=E1.isoformat())}
        assert cells["4G_a"]["latest"]["severity"] == 0.9 and cells["4G_b"]["latest"]["hidden"] is True


class TestKpis:
    def test_series_with_baseline_band(self, api):
        body = get(api, "/kpis/lte/4G_a", kpis="ul_interference_dbm")
        assert len(body["ts"]) == 240
        series = body["series"]["ul_interference_dbm"]
        assert series[7] is None and series[8] is None  # glitch and missing
        assert series[100] == -100.0 and series[210] == -95.0
        band = body["baseline"]["ul_interference_dbm"]
        assert band["median"][100] == -100.0
        assert band["hi"][100] == pytest.approx(-100.0 + 3 * 1.4826)
        assert band["lo"][100] == pytest.approx(-100.0 - 3 * 1.4826)
        assert band["median"][0] is None  # before enough history

    def test_no_baseline_for_a_kpi_without_one(self, api):
        assert "prb_util_dl" not in get(api, "/kpis/lte/4G_a", kpis="prb_util_dl")["baseline"]

    def test_time_range(self, api):
        body = get(api, "/kpis/lte/4G_a", kpis="prb_util_dl", start=(T0 + timedelta(days=1)).isoformat(),
                   end=(T0 + timedelta(days=2)).isoformat())
        assert len(body["ts"]) == 24 and body["ts"][0].startswith("2024-06-04T00:00")
        assert len(body["baseline"]) == 0

    def test_alert_windows_of_the_cell(self, api):
        windows = get(api, "/kpis/lte/4G_a", kpis="prb_util_dl")["alert_windows"]
        assert [w["status"] for w in windows] == ["typed", "typed"]

    def test_alert_windows_stop_at_the_requested_end(self, api):
        windows = get(api, "/kpis/lte/4G_a", kpis="prb_util_dl", end=(E1 + timedelta(hours=1)).isoformat())["alert_windows"]
        assert [w["end"][:13] for w in windows] == [E1.isoformat()[:13]]

    def test_unknown_kpi_is_422(self, api):
        assert api.get("/kpis/lte/4G_a", params={"dataset_id": DS, "kpis": "nope"}).status_code == 422

    def test_the_technology_must_match_the_cell(self, api):
        assert api.get("/kpis/nr/4G_a", params={"dataset_id": DS}).status_code == 404


class TestCorrelation:
    def test_lte_cell_pairs_with_the_nr_cell_that_anchors_on_it(self, api):
        body = get(api, "/correlation/4G_a", end=E1.isoformat())
        assert body["partner"] == "5G_a" and body["relation"] == "anchor"
        assert body["both_on_worklist"] is True
        assert set(body["series"]) == {"4G_a", "5G_a"}

    def test_nr_cell_pairs_with_its_anchor(self, api):
        body = get(api, "/correlation/5G_c", end=E1.isoformat())
        assert body["partner"] == "4G_c" and body["relation"] == "anchor"
        assert body["both_on_worklist"] is False  # 4G_c is only watched, 5G_c is pending

    def test_same_site_pair_when_there_is_no_anchor(self, api):
        body = get(api, "/correlation/4G_b")
        assert body["partner"] == "5G_a" and body["relation"] == "same_site"

    def test_a_listed_sibling_wins_over_an_anchor_that_is_not_listed(self, api, db):
        db.cells_lte.insert_one(cell("4G_d", "S2", "lte"))
        db.detections.insert_one(detection("4G_d", "lte", E1, 0.6))
        try:
            body = get(api, "/correlation/5G_c", end=E1.isoformat())  # anchor 4G_c is only on watch
            assert body["partner"] == "4G_d" and body["relation"] == "same_site"
            assert body["both_on_worklist"] is False  # 5G_c itself is only pending
        finally:
            db.cells_lte.delete_one({"cell_name": "4G_d"})
            db.detections.delete_one({"cell_name": "4G_d"})

    def test_series_are_on_one_time_axis(self, api):
        body = get(api, "/correlation/4G_a", kpis="ul_interference_dbm,prb_util_dl")
        assert len(body["ts"]) == 240
        assert set(body["series"]["4G_a"]) == set(body["series"]["5G_a"]) == {"ul_interference_dbm", "prb_util_dl"}


class TestChangesAndGroundTruth:
    def test_changes_of_one_cell(self, api):
        changes = get(api, "/changes/4G_a")
        assert [(c["parameter"], c["old_value"], c["new_value"]) for c in changes] == [("tilt", 3.0, 5.0)]

    def test_ground_truth_is_labelled_synthetic_and_carries_effective_db(self, api):
        body = get(api, "/ground_truth")
        assert body["synthetic"] is True and "synthetic" in body["note"].lower()
        by_id = {e["scenario_id"]: e for e in body["events"]}
        assert by_id["drift_01"]["effective_db"] == pytest.approx(7.0)
        assert by_id["step_01"]["effective_db"] is None

    def test_ground_truth_is_reachable_only_there(self, api):
        for path in ("/detections", "/cells/lte", "/worklist", "/kpis/lte/4G_a", "/correlation/4G_a", "/changes/4G_a"):
            assert "synthetic" not in str(get(api, path))


class TestEval:
    def test_ranges_state_every_evaluation_range(self, api):
        ranges = {r["range"]: r["status"] for r in api.get("/eval/ranges").json()}
        assert ranges == {"1-10": "tuning (in-sample)", "101-110": "validation (spent)",
                          "1001-1030": "held-out (spent)",
                          "2001-2030": "validation (spent, M8)"}

    def test_runs_are_labelled_with_range_and_status(self, api):
        runs = {r["run_id"]: r for r in api.get("/eval/runs").json()}
        assert runs["m5b-validate"]["range"] == "101-110" and runs["m5b-validate"]["status"] == "validation (spent)"
        assert runs["m5b-tune"]["status"] == "tuning (in-sample)"
        assert runs["m5b-validate"]["marks_passed"] == 1 and runs["m5b-validate"]["marks_total"] == 1

    def test_one_run_in_full(self, api):
        run = api.get("/eval/runs/m5b-validate").json()
        assert run["marks"][0]["passes"] is True and run["status"] == "validation (spent)"
        assert api.get("/eval/runs/nope").status_code == 404

    def test_events_filter(self, api):
        rows = api.get("/eval/events", params={"run_id": "m5b-validate", "scenario_type": "interference_drift"}).json()
        assert [r["scenario_id"] for r in rows] == ["drift_01", "drift_02"]
        assert rows[0]["effective_db"] == 7.0 and rows[1]["detected"] is False

    def test_events_need_a_run(self, api):
        assert api.get("/eval/events", params={"run_id": "nope"}).status_code == 404

    def test_limitations_add_held_out_arm_a_next_to_validation(self, api, db, request):
        request.addfinalizer(lambda: db.eval_runs.delete_many({"run_id": {"$in": ["m7-a", "m7-b"]}}))
        base = db.eval_runs.find_one({"run_id": "m5b-validate"}, {"_id": 0})
        for arm, typed in (("B", 0.2458), ("A", 0.5542)):
            db.eval_runs.insert_one({
                **base, "run_id": f"m7-{arm.lower()}", "arm": arm, "range": "1001-1030", "status": "held-out (spent)",
                "drift_all": {"events": 240, "detected": 0.7625, "typed": typed},
                "values": {"mixed/detected__drift_2db": 0.961, "mixed/typed__drift_4db": 0.876},
            })
        body = api.get("/eval/limitations").json()
        assert body["range"] == "101-110"  # the validation figures stay
        held = body["held_out"]
        assert held["range"] == "1001-1030" and held["status"] == "held-out (spent)" and held["arm"] == "A"
        assert held["drift_all"] == {"events": 240, "detected": 0.7625, "typed": 0.5542}
        assert "0.76 are detected and 0.55 typed" in held["text"]
        assert "0.961" in held["text"] and "0.876" in held["text"]

    def test_limitations_without_a_held_out_run(self, api):
        assert api.get("/eval/limitations").json()["held_out"] is None

    def test_limitations_come_from_the_spent_validation_run(self, api):
        body = api.get("/eval/limitations").json()
        assert body["drift_all"] == {"events": 80, "detected": 0.6375, "typed": 0.475}
        assert body["range"] == "101-110" and body["status"] == "validation (spent)"
        assert body["drift_2db_detected"] == 0.868 and body["drift_4db_typed"] == 0.875
        assert "effective" in body["text"]
        assert "0.64 are detected and 0.48 typed" in body["text"]  # 0.475 rounds up, as in the README
