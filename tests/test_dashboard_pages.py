"""Every dashboard page renders against a stubbed API, and none reaches for the database."""
import ast
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from dashboard import api

APP = str(Path(__file__).resolve().parents[1] / "dashboard" / "app.py")
END = "2024-07-15T00:00:00"
TS = [f"2024-06-{d:02d}T{h:02d}:00:00" for d in (20, 21) for h in range(24)]
WINDOW = {"start": "2024-07-12T00:00:00", "end": END}
SCORES = {"interference_drift": 0.8, "congestion": 0.1, "coverage_hole": 0.0, "step_change": 0.1, "handover_cluster": 0.0}


def item(name: str, tech: str, **extra: Any) -> dict:
    return {"cell_name": name, "tech": tech, "severity": 0.7, "status": "typed", "hidden": False,
            "top_type": "interference_drift", "top_score": 0.8, "scores": SCORES, "evidence": [f"drift: {name}"],
            "also_affects": [], "window": WINDOW, "benign_likelihood": 0.0, "rank": 1, "held_back": None, **extra}


def cell(name: str, tech: str, **extra: Any) -> dict:
    return {"cell_name": name, "tech": tech, "site": "S1", "lat": 40.0, "lon": 18.0, "area_type": "coastal",
            "duplex_mode": "TDD", "facing_sea": 0.9, "pci": 1, "anchor_lte_cell": "4G_a" if tech == "nr" else None,
            "latest": {"severity": 0.7, "top_type": "interference_drift", "top_score": 0.8, "status": "typed",
                       "hidden": False}, **extra}


def drift_event(i: int, db: float, detected: bool, typed: bool) -> dict:
    return {"run_id": "m5b-validate-rules_v2", "scenario": "m4_mixed", "seed": 101, "scenario_id": f"d{i}",
            "scenario_type": "interference_drift", "tech": "lte", "effective_db": db, "detected": detected,
            "typed": typed, "delay_h": 60.0 if detected else None, "time_to_worklist_h": None}


RUN = {
    "run_id": "m5b-validate-rules_v2", "label": "Milestone 5b, rules_v2", "rules": "rules_v2", "range": "101-110",
    "status": "validation (spent)", "marks": [
        {"metric": "mixed/delay__step_change", "mark": "<= 24", "value": 25.0, "passes": False},
        {"metric": "healthy/false_per_100_cells_week", "mark": "<= 1.3", "value": 1.26, "passes": True}],
    "intervals": {}, "values": {"mixed/detected__drift_2db": 0.868, "mixed/typed__drift_4db": 0.875},
    "drift_all": {"events": 80, "detected": 0.6375, "typed": 0.475},
    "confusion": {"step_change": {"step_change": 0.8, "congestion": 0.1}},
    "calibration": {"bins": [{"n": 4, "mean_score": 0.9, "observed": 0.75}], "brier": 0.12, "alerts": 4},
}
CALLS: list[str] = []


def stub(path: str, **params: Any) -> Any:
    CALLS.append(path)
    if path == "/datasets":
        return [{"dataset_id": "m5b_nr", "seed": 1, "range_status": "tuning (in-sample)",
                 "date_range": {"start": "2024-06-03T00:00:00", "end": "2024-07-14T23:00:00"}, "scorers": ["rules_v2"]}]
    if path == "/worklist":
        items = [item("4G_a", "lte", also_affects=["5G_a"]), item("5G_a", "nr", rank=2, also_affects=["4G_a"])]
        if params.get("include"):
            items.append(item("4G_w", "lte", rank=3, status="watch", held_back="watch"))
        return {"end": END, "scorer": "rules_v2", "held_back": {"cause_pending": 2, "watch": 3, "hidden": 1}, "items": items}
    if path in ("/cells/lte", "/cells/nr"):
        return [cell("4G_a", "lte") if path.endswith("lte") else cell("5G_a", "nr")]
    if path == "/meta/kpis":
        return {"kpis": ["ul_interference_dbm", "sinr_ul_pusch", "prb_util_dl", "rsrp_avg", "ul_bler",
                         "ue_tx_power_avg_dbm", "scg_drop_rate", "sgnb_addition_sr"]}
    if path.startswith("/kpis/"):
        names = params["kpis"].split(",")
        return {"ts": TS, "series": {k: [1.0] * len(TS) for k in names},
                "baseline": {k: {"median": [1.0] * len(TS), "lo": [0.5] * len(TS), "hi": [1.5] * len(TS)} for k in names},
                "alert_windows": [{"start": "2024-06-20T00:00:00", "end": "2024-06-21T06:00:00", "status": "typed",
                                   "severity": 0.5, "hidden": False}]}
    if path.startswith("/correlation/"):
        names = params["kpis"].split(",")
        both = {n: {k: [1.0] * len(TS) for k in names} for n in ("4G_a", "5G_a")}
        return {"cell_name": "4G_a", "partner": "5G_a", "relation": "anchor", "both_on_worklist": True, "ts": TS,
                "series": both, "baseline": {n: {} for n in both},
                "alert_windows": {n: [] for n in both}}
    if path == "/detections":
        return [item(params["cell_name"], "lte")]
    if path.startswith("/changes/"):
        return [{"ts": "2024-06-25T00:00:00", "parameter": "tilt", "old_value": 3.0, "new_value": 5.0}]
    if path == "/ground_truth":
        return {"synthetic": True, "note": "Synthetic ground truth: injected by the simulator.", "events": [
            {"scenario_id": "drift_01", "scenario_type": "interference_drift", "cell_names": ["4G_a", "5G_a"],
             "start": "2024-07-10T00:00:00", "end": "2024-07-14T00:00:00", "severity": 0.35, "effective_db": 7.0}]}
    if path == "/eval/limitations":
        return {"range": "101-110", "status": "validation (spent)", "drift_all": RUN["drift_all"],
                "text": "LIMITATION-TEXT-FROM-API over all drift events 0.64 detected and 0.48 typed.",
                "held_out": {"range": "1001-1030", "status": "held-out (spent)", "arm": "A",
                             "text": "HELD-OUT-TEXT-FROM-API"}}
    if path == "/eval/ranges":
        return [{"range": "1-10", "status": "tuning (in-sample)"}, {"range": "101-110", "status": "validation (spent)"},
                {"range": "1001-1030", "status": "locked until Milestone 7"}]
    if path == "/eval/runs":
        return [{**RUN, "marks_passed": 1, "marks_total": 2}]
    if path.startswith("/eval/runs/"):
        return RUN
    if path == "/eval/events":
        events = [drift_event(1, 0.8, False, False), drift_event(2, 3.0, True, False), drift_event(3, 8.0, True, True),
                  {**drift_event(4, 9.0, True, True), "scenario": "m5b_nr", "scenario_id": "nr_duct"}]
        return events if params.get("scenario_type") else events + [{**events[0], "scenario_type": "step_change"}]
    raise AssertionError(f"unexpected API call {path}")


@pytest.fixture(autouse=True)
def stubbed(monkeypatch: pytest.MonkeyPatch) -> None:
    CALLS.clear()
    monkeypatch.setattr(api, "get", stub)
    monkeypatch.setattr(api, "try_get", stub)


def run_page(page: str, **query: str) -> AppTest:
    at = AppTest.from_file(APP, default_timeout=60)
    at.query_params["page"] = page
    for k, v in query.items():
        at.query_params[k] = v
    return at.run()


def text(at: AppTest) -> str:
    parts = [e.value for e in at.markdown] + [e.value for e in at.warning] + [e.value for e in at.info]
    parts += [e.value for e in at.error] + [e.value for e in at.success] + [e.value for e in at.caption]
    parts += [e.value for e in at.subheader] + [e.value for e in at.header]
    return "\n".join(map(str, parts))


@pytest.mark.parametrize("page", ["worklist", "4g", "5g", "correlation", "map", "evaluation", "drift"])
def test_every_page_renders_without_error(page: str) -> None:
    at = run_page(page)
    assert not at.exception, [e.value for e in at.exception]
    assert not at.error or page == "correlation"  # the correlation flag is an error box by design


def test_worklist_banner_states_held_back_counts_and_the_limitation_comes_from_the_api() -> None:
    at = run_page("worklist")
    body = text(at)
    assert "2 alert(s) younger than about 24 h" in body and "3 weak alert(s) on watch" in body and "1 hidden" in body
    assert "LIMITATION-TEXT-FROM-API" in body and "101-110 (validation (spent))" in body
    assert "HELD-OUT-TEXT-FROM-API" in body and "Held-out arm A, seeds 1001-1030 (held-out (spent))" in body
    assert "tuning (in-sample)" in body and "locked until Milestone 7" in body  # range labels from /eval/ranges
    assert "2 cells on the worklist" in body


def test_ground_truth_is_requested_only_behind_the_overlay() -> None:
    run_page("worklist")
    assert "/ground_truth" not in CALLS
    for page in ("4g", "map", "correlation"):
        CALLS.clear()
        run_page(page)
        assert "/ground_truth" not in CALLS, page
    CALLS.clear()
    at = run_page("worklist", overlay="1")
    assert "/ground_truth" in CALLS and "synthetic ground truth" in text(at)
    assert "synthetic truth" in at.dataframe[0].value.columns


def test_the_overlay_is_labelled_on_every_page_that_uses_it() -> None:
    for page in ("4g", "map", "correlation"):
        assert "synthetic ground truth" in text(run_page(page, overlay="1")), page


def test_held_back_alerts_are_listed_only_when_asked() -> None:
    assert len(run_page("worklist").dataframe[0].value) == 2
    assert len(run_page("worklist", held="1").dataframe[0].value) == 3


def test_5g_page_defaults_to_the_nr_kpis() -> None:
    at = run_page("5g")
    assert "ul_bler" in at.multiselect[0].value and "scg_drop_rate" in at.multiselect[0].value


def test_correlation_flags_when_both_cells_are_on_the_worklist() -> None:
    body = text(run_page("correlation"))
    assert "Both 4G_a and 5G_a are on the worklist" in body


def test_evaluation_labels_the_run_with_range_and_status_and_marks_the_miss() -> None:
    at = run_page("evaluation")
    body = text(at)
    assert "Seeds 101-110: validation (spent)" in body and "1 of 2 marks pass" in body
    assert "descriptive only" in body.lower() and "LIMITATION-TEXT-FROM-API" in body
    assert list(at.dataframe[0].value["result"]) == ["MISS", "pass"]


def test_drift_page_shows_all_event_and_marked_numbers_side_by_side() -> None:
    at = run_page("drift")
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["All 80 drift events: detected"] == "0.64" and metrics["All events: typed"] == "0.48"
    assert metrics["Events from 2 dB effective: detected (mark ≥ 0.90)"] == "0.868"
    assert metrics["Events from 4 dB effective: typed (mark ≥ 0.75)"] == "0.875"
    assert "LIMITATION-TEXT-FROM-API" in text(at)
    table = at.dataframe[0].value
    assert table["events"].sum() == 3  # the m5b_nr event is left out


def test_the_drift_page_has_no_window_end_slider() -> None:
    assert [s.label for s in run_page("worklist").select_slider] == ["Window end"]
    assert not run_page("drift").select_slider


def test_the_dashboard_has_no_database_access() -> None:
    for path in Path(APP).parent.rglob("*.py"):
        imported = {n.name.split(".")[0] for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                    if isinstance(node, (ast.Import, ast.ImportFrom)) for n in (node.names if isinstance(node, ast.Import)
                    else [ast.alias(name=node.module or "")])}
        assert not imported & {"pymongo", "motor", "bson", "ran_api", "ran_eval", "ran_detect", "ran_sim"}, path
