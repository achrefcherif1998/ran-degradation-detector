"""The Milestone 8 results document, the published runs and the README numbers, against validate.json."""
import json
from pathlib import Path

import pytest

from ran_api.ranges import evaluation_ranges, seed_status
from ran_eval import m8, m8_docs

DATA = json.loads(Path("docs/m8/validate.json").read_text(encoding="utf-8"))
TUNE = json.loads(Path("docs/m8/tune.json").read_text(encoding="utf-8"))
RUNS = {doc["run_id"]: (doc, events) for doc, events in m8_docs.published_runs(DATA)}
STATUS = "validation (spent, M8)"


def section(text: str, title: str) -> str:
    return text.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def test_seeds_2001_to_2030_are_labelled_spent() -> None:
    assert [seed_status(s) for s in (2001, 2030)] == [STATUS, STATUS]
    assert seed_status(2031) == "development"
    assert {"range": "2001-2030", "status": STATUS} in evaluation_ranges()


def test_a2_is_reported_as_seed_variation_with_both_marks_still_passing() -> None:
    text = section(m8_docs.results_document(DATA, TUNE), "A1 and A2")
    assert "A1 passes" in text and "seed-to-seed variation" in text
    assert "`mixed/detected__step_change` 0.9792 (required >= 0.9)" in text
    assert "`mixed/time_to_worklist__coverage_hole` 29 (required <= 36)" in text


def test_the_costs_are_the_numbers_of_the_run() -> None:
    text = section(m8_docs.results_document(DATA, TUNE), "What rules_v3 costs")
    assert "A-counted 28 h against 9 h" in text and "B 29 h against 8 h" in text
    assert "0.9422 against 0.9942" in text
    assert "0.7333" in text and "0.5222" in text


def test_what_is_not_fixed_lists_every_arm_b_miss() -> None:
    text = section(m8_docs.results_document(DATA, TUNE), "What rules_v3 does not fix")
    assert "16 of 41" in text and "autocorrelated" in text and "heavy-tailed" in text
    missed = [m["metric"] for m in DATA["arms"]["b"]["rules_v3"]["marks"] if not m["passes"]]
    assert len(missed) == 16 and all(f"`{m}`" in text for m in missed)


def test_the_limits_give_the_traffic_range_of_the_run() -> None:
    text = section(m8_docs.results_document(DATA, TUNE), "Limits")
    assert "14.5 to 24.1 median users" in text and "synthetic" in text


def test_the_committed_results_document_is_the_generated_one() -> None:
    committed = Path("docs/M8_RESULTS.md").read_text(encoding="utf-8")
    assert committed == m8_docs.results_document(DATA, TUNE)


def test_one_published_run_per_arm_and_rule_set() -> None:
    assert set(RUNS) == {f"m8-{a}-{r}" for a in ("a", "a_counted", "b") for r in ("rules_v2", "rules_v3")}
    for doc, events in RUNS.values():
        assert (doc["range"], doc["status"]) == ("2001-2030", STATUS)
        assert len(doc["marks"]) == 41 and {e["run_id"] for e in events} == {doc["run_id"]}
        json.dumps([doc, events], allow_nan=False)
    assert sum(m["passes"] for m in RUNS["m8-b-rules_v3"][0]["marks"]) == 25


def test_published_runs_cannot_be_picked_as_the_limitation_run() -> None:
    # /eval/limitations selects by these two statuses.
    assert not {doc["status"] for doc, _ in RUNS.values()} & {"validation (spent)", "held-out (spent)"}


def test_the_committed_published_file_is_the_generated_one() -> None:
    committed = json.loads(Path("docs/m8/eval_published.json").read_text(encoding="utf-8"))
    assert committed == json.loads(json.dumps([{"run": d, "events": e} for d, e in RUNS.values()]))


@pytest.mark.parametrize("arm, label", [("a", "A"), ("a_counted", "A with counted rates"), ("b", "B")])
def test_the_readme_headline_numbers_are_those_of_the_run(arm: str, label: str) -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    for rules in m8.RULES:
        block = DATA["arms"][arm][rules]
        passed = sum(m["passes"] for m in block["marks"])
        row = (f"| {label} | `{rules}` | {passed} of 41 | "
               f"{block['values']['healthy/false_per_100_cells_week']:.4g} | {block['values']['low/precision']:.4g} |")
        assert row in readme


def test_the_readme_carries_the_protocol_wording_with_the_results() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    tail = DATA["arms"]["b"]["rules_v3"]["handover_delay"]["all"]
    assert "arm A 39 of 41 marks, arm A with counted rates 37 of 41, arm B 25 of 41." in readme
    assert f"(arm B: 90th percentile {tail['delay_p90_h']:g} h, {tail['share_never']:.1%} never alerted)" in readme


def test_the_frozen_files_are_unchanged_so_arm_c_can_still_run() -> None:
    assert m8.freeze_differences() == []
