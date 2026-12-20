"""The Milestone 8 report writer, on a made-up result. No seed is generated or scored."""
import copy
import json
from pathlib import Path
from typing import Any, Dict

import pytest

from ran_eval import detection_m5b as marks_m5b
from ran_eval import m8_report

TUNE = json.loads(Path("docs/m8/tune.json").read_text(encoding="utf-8"))


def block(values: Dict[str, float]) -> Dict[str, Any]:
    marks = []
    for metric, mark in marks_m5b.MARKS.items():
        value = values.get(metric, mark.threshold)
        passes = value >= mark.threshold if mark.at_least else value <= mark.threshold
        marks.append({"metric": metric, "value": value, "mark": f"{'>=' if mark.at_least else '<='} {mark.threshold:g}",
                      "passes": passes, "result": "pass" if passes else "miss", "interval": [value, value],
                      "narrow": False})
    tail = {"events": 240, "never_alerted": 0, "share_never": 0.0, "delay_median_h": 9.0, "delay_p90_h": 15.0}
    return {
        "values": {**{m: marks_m5b.MARKS[m].threshold for m in marks_m5b.MARKS}, **values}, "marks": marks,
        "handover_delay": {"all": tail, **{b: {**tail, "users_median": 20.0} for b in ("low", "middle", "high")}},
        "false_alarms": {part: {"episodes": 3, "per_100_cells_week": 1.0, "by_primary_kpi": {"ho_intra_sr": 3},
                                "listed_by": {"fast": 3}} for part in ("healthy", "low", "mixed")},
    }


def by_type(detected_v3: int) -> Dict[str, Any]:
    return {"by_type": {"congestion": {"events": 100, "detected_v2": 50, "detected_v3": detected_v3, "typed_v2": 1,
                                       "typed_v3": 2, "median_delay_change_h": 0.0}}, "lost": [], "gained": []}


def result() -> Dict[str, Any]:
    healthy, low = "healthy/false_per_100_cells_week", "low/precision"
    values = {
        "a": ({}, {}),
        "a_counted": ({healthy: 20.0, low: 0.07}, {healthy: 1.40, low: 0.5, "nr/typed__coverage_hole": 0.55}),
        "b": ({healthy: 38.0, low: 0.04}, {
            healthy: 5.0, low: 0.2, "mixed/precision": 0.7, "mixed/typed__step_change": 0.45,
            "mixed/typed__coverage_hole": 0.55, "mixed/detected__handover_cluster": 0.99,
            "mixed/typed__handover_cluster": 0.93,
        }),
    }
    arms = {
        arm: {"rules_v2": block(v2), "rules_v3": block(v3), "families": [], "not_completed": {},
              "paired_events": {"mixed": by_type(99), "nr": by_type(99)},
              "event_signal": {p: {"events": 1, "all_events": {}, "lost": [], "gained": []} for p in ("mixed", "nr")}}
        for arm, (v2, v3) in values.items()
    }
    arms["a"]["a1"] = {"datasets": 120, "expected": 120, "differing": [], "passes": True}
    arms["a"]["a2"] = {"passes": True, "failures": []}
    return {"seeds": list(range(2001, 2031)), "commit": "c" * 40, "workers": 6, "arms": arms}


def judged(data: Dict[str, Any]) -> Dict[str, str]:
    return {r["id"]: r["judged"] for r in m8_report.scorecard(data)}


def test_every_prediction_of_the_protocol_is_judged() -> None:
    assert sorted(judged(result())) == sorted(
        ["P-A1", "P-AC1", "P-B1", "P-AC2", "P-AC3", "P-AC4", "P-B2", "P-B3", "P-B4", "P-B5", "P-B6", "B1", "B2", "B3"]
    )


def test_predictions_are_right_only_if_every_part_holds() -> None:
    data = result()
    got = judged(data)
    assert got["P-AC2"] == "right" and got["P-B2"] == "right" and got["P-B5"] == "right" and got["P-B6"] == "right"
    assert got["B1"] == "right" and got["B2"] == "right" and got["P-AC4"] == "right"
    passing = copy.deepcopy(data)
    passing["arms"]["a_counted"]["rules_v3"]["values"]["healthy/false_per_100_cells_week"] = 1.2
    assert judged(passing)["P-AC2"] == "wrong"  # in range, but it passed
    fewer = copy.deepcopy(data)
    fewer["arms"]["a_counted"]["paired_events"]["mixed"] = by_type(90)
    assert judged(fewer)["P-AC4"] == "wrong"


def test_a_missing_value_is_not_obtained_rather_than_wrong() -> None:
    data = result()
    del data["arms"]["b"]["rules_v3"]["values"]["mixed/precision"]
    assert judged(data)["P-B4"] == "not obtained"


def test_the_document_gives_each_arm_its_own_count_and_every_mark() -> None:
    text = m8_report.results_markdown(result(), TUNE)
    for arm in ("a", "a_counted", "b"):
        count = sum(m["passes"] for m in result()["arms"][arm]["rules_v3"]["marks"])
        assert f"{count} of 41" in text
    assert text.count("`mixed/precision_at_10`") >= 3 and "never pooled" in text
    assert text.index("## A1 and A2") < text.index("## Every mark")
    assert "A1 passes" in text and "very high volume" in text and "not accepted" not in text


def test_section_5_also_has_confusion_unmatched_rows_and_held_back_episodes() -> None:
    data = result()
    types = ["coverage_hole", "handover_cluster", "no worklist alert"]
    for arm in data["arms"].values():
        for rules in ("rules_v2", "rules_v3"):
            arm[rules]["details"] = {"mixed": {"confusion": {"coverage_hole": dict(zip(types, [0.6, 0.111, 0.2], strict=True))}}}
            arm[rules]["reported"] = {"mixed": {"worklist_rows": 200, "worklist_rows_matching_no_type": 25},
                                      "healthy": {"worklist_rows": 0, "worklist_rows_matching_no_type": 0}}
            arm[rules]["values"]["mixed/watch_false_per_100_cells_week"] = 0.222
            arm[rules]["values"]["mixed/cause_pending_false_per_100_cells_week"] = 0.333
    text = m8_report.results_markdown(data, TUNE)
    assert "## Confusion matrices" in text and "0.111" in text
    assert "12.5% of 200" in text and "no rows" in text
    assert "| mixed, watch |" in text and "0.222" in text and "| mixed, cause_pending |" in text and "0.333" in text


def test_a_failed_a1_says_rules_v3_is_not_accepted() -> None:
    data = result()
    data["arms"]["a"]["a1"] = {"datasets": 120, "expected": 120, "differing": ["m4_mixed seed 2001"], "passes": False}
    text = m8_report.results_markdown(data, TUNE)
    assert "**`rules_v3` is not accepted" in text and "m4_mixed seed 2001" in text


def cooper_result() -> Dict[str, Any]:
    group = {"cells": 12, "alert_windows": 4, "worklist_rows": 2, "episodes_per_100_cells_week": 0.5,
             "alerts_per_100_cells_week": 1.0, "worklist_rows_per_100_cells_week": 0.5,
             "types": {"step_change": 2}, "share_unexplained": 0.5, "share_held_back": None, "share_hidden": 0.0}
    return {
        "revision": "f4c05eb", "commit": "c" * 40, "cells": 84, "standalone": 12, "window_ends": 29,
        "adapter": {"zero_attempt_hours": {"rrc_setup_sr": 1}, "capped_hours": {"rrc_setup_sr": 2},
                    "empty_kpis": ["ss_rsrp_avg"], "first_day": "2025-01-06"},
        "checks": [{"id": "C1", "what": "both complete", "passes": True, "detail": "84"},
                   {"id": "C2", "what": "scores 0", "passes": False, "detail": "0.3"}],
        "groups": {name: {"standalone": group, "non_standalone": group} for name in ("rules_v2", "rules_v3")},
        "changes": {"added": 0, "removed": 3, "removed_by_attempts": {"under 100": 3}},
        "unavailability": {"windows_with_unavailability": 0.1}, "offsets": {"0": {}, "1": {}},
    }


def test_the_cooper_document_says_the_licence_question_is_unanswered() -> None:
    text = m8_report.cooper_markdown(cooper_result())
    assert "have not answered the licence question" in text and "research only" in text
    assert "doi 10.1109/ICT70370.2026.11594714" in text and "**fail**" in text
    assert "not yet written" in text and "nobody knows the truth" in text


@pytest.mark.parametrize("answer", ["They confirmed Apache 2.0 on 2027-01-02."])
def test_the_cooper_document_quotes_an_answer_when_there_is_one(answer: str) -> None:
    text = m8_report.cooper_markdown(cooper_result(), licence_answer=answer, review="Cell_3 looks like a step.")
    assert answer in text and "have not answered" not in text and "Cell_3 looks like a step." in text
