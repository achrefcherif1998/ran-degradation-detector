"""The held-out harness (docs/M7_PROTOCOL.md section 6).

No test here generates anything for seeds 1001-1030: the run is exercised with other seeds and
made-up datasets.
"""
import sys
import subprocess
import json
import re
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
import pytest
import yaml

from ran_eval import detection_m5b, m7
from ran_sim.seeds import ALLOW_ENV

FAMILIES = ["m4_mixed", "m5b_nr", "m5_healthy", "m5_low"]
ORIGINAL = {f: Path(f"config/scenarios/{f}.yaml") for f in FAMILIES}
IDS = {"src/ran_detect": "a" * 40}


def load(path: Path) -> Dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


# --- scenario copies ---

@pytest.mark.parametrize("family", FAMILIES)
def test_arm_a_differs_only_by_allow_fewer(family: str) -> None:
    original, copy = load(ORIGINAL[family]), load(m7.scenario_path("a", family))
    for event in copy.get("randomize", {}).get("events", []):
        assert event.pop("allow_fewer") is True
    for event in original.get("randomize", {}).get("events", []):
        event.pop("allow_fewer", None)
    assert copy == original


# (family, type) -> parameter -> arm B range, from the table in section 4 of the protocol.
DRIFT = {"duration_days": [7, 14], "ramp_days": [2, 10], "peak_db": [8.0, 16.0]}
HOLE = {"duration_days": [3, 8], "extra_downtilt_deg": [3.0, 7.0], "rsrp_loss_db": [5.0, 12.0]}
RANGES_B: Dict[str, Dict[str, Any]] = {
    "interference_drift": DRIFT,
    "handover_cluster": {"duration_days": [3, 8], "failure_rate": [0.15, 0.40]},
    "coverage_hole": HOLE,
    "congestion": {"duration_days": [7, 14], "ramp_days": [2, 10], "peak_multiplier": [1.4, 2.2]},
    "step_change": {"duration_days": [3, 8], "tx_power_offset_db": [-10.0, -3.0]},
    "stadium_spike": {"peak_multiplier": [1.8, 3.5]},
    "public_holiday": {"load_factor": [0.45, 0.80]},
    "handover_decoy": {"duration_days": [3, 8], "failure_rate": [0.15, 0.40], "rsrp_loss_db": [5.0, 12.0]},
}


@pytest.mark.parametrize("family", FAMILIES)
def test_arm_b_is_v2_with_the_protocol_ranges_and_nothing_else(family: str) -> None:
    a, b = load(m7.scenario_path("a", family)), load(m7.scenario_path("b", family))
    assert b["dataset"].pop("model") == "v2" and b["dataset"] == a["dataset"]
    events_a = a.get("randomize", {}).get("events", [])
    events_b = b.get("randomize", {}).get("events", [])
    assert len(events_a) == len(events_b)
    for one, two in zip(events_a, events_b, strict=True):
        ranges = RANGES_B[one["type"]]
        for name, value in two["params"].items():
            if isinstance(value, dict):
                assert value["range"] == ranges[name], (one["type"], name)
                assert [type(x) for x in value["range"]] == [type(x) for x in ranges[name]]
            else:
                assert value == one["params"][name]
        assert set(one["params"]) == set(two["params"])
        assert {k: v for k, v in one.items() if k != "params"} == {k: v for k, v in two.items() if k != "params"}


@pytest.mark.parametrize("family", ["m4_mixed", "m5b_nr", "m5_low"])
def test_arm_a_resolves_to_the_same_events_on_seeds_1_to_10(family: str) -> None:
    from ran_sim.scenarios import load_scenario_file

    for seed in range(1, 11):
        original = load_scenario_file(str(ORIGINAL[family]), seed=seed)
        copy = load_scenario_file(str(m7.scenario_path("a", family)), seed=seed)
        assert copy.model_dump() == original.model_dump(), seed


@pytest.mark.parametrize("family", ["m4_mixed", "m5b_nr", "m5_low"])
def test_arm_b_resolves_on_seeds_1_to_3(family: str) -> None:
    from ran_sim.scenarios import load_scenario_file

    for seed in (1, 2, 3):
        spec = load_scenario_file(str(m7.scenario_path("b", family)), seed=seed)
        assert spec.dataset.model == "v2" and spec.scenarios


# --- frozen files ---

def test_frozen_ids_are_the_ones_in_the_protocol() -> None:
    text = Path("docs/M7_PROTOCOL.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `([^`]+)`(?: \(tree\))? \| `([0-9a-f]{40})` \|$", text, re.M)
    assert dict(rows) == m7.FROZEN and len(rows) == 15


# The commit the Milestone 7 run was made at, in the rewritten history (docs/HISTORY_REWRITE.md).
# Later work may change the detector and the evaluation code; what was run is checked there.
RUN_COMMIT = "52546d7"
# Rules, baseline, features, topology and scenarios must also still be what was run.
STILL_FROZEN = [path for path in m7.FROZEN if path.startswith("config/")]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()


def require_run_commit(commit: str) -> None:
    found = subprocess.run(["git", "cat-file", "-e", f"{commit}^{{commit}}"], capture_output=True)
    if found.returncode != 0:
        pytest.fail(f"the Milestone 7 run commit {commit} is not in this repository's history; "
                    "fetch the full history (git fetch --unshallow)")


def test_the_frozen_ids_are_those_of_the_run_commit() -> None:
    require_run_commit(RUN_COMMIT)
    assert {path: git("rev-parse", f"{RUN_COMMIT}:{path}") for path in m7.FROZEN} == m7.FROZEN
    assert m7.FROZEN["src/ran_detect"].startswith("b008edc")


def test_a_missing_run_commit_fails_with_a_message() -> None:
    with pytest.raises(pytest.fail.Exception, match="not in this repository's history"):
        require_run_commit("0" * 40)


def test_the_frozen_configuration_is_unchanged_at_head() -> None:
    assert len(STILL_FROZEN) == 9
    assert [p for p in m7.frozen_differences() if p in STILL_FROZEN] == []


def test_a_changed_frozen_id_is_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(m7.FROZEN, "config/rules_v2.yaml", "0" * 40)
    assert "config/rules_v2.yaml" in m7.frozen_differences()


def test_the_m7_run_refuses_the_new_code(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*args: object, **kwargs: object) -> None:
        raise AssertionError("the run must not start")

    monkeypatch.setattr(m7, "run_heldout", never)  # so that nothing is generated even if it did not refuse
    monkeypatch.setenv("RAN_ALLOW_HELDOUT_SEEDS", "1")
    monkeypatch.setattr(sys, "argv", ["m7", "run"])
    with pytest.raises(SystemExit, match="frozen files differ from the protocol.*src/ran_detect"):
        m7.main()


def test_the_identity_covers_the_simulator_and_scenario_copies() -> None:
    identity = m7.identity()
    assert set(m7.FROZEN) | {"src/ran_sim", "config/scenarios/m7"} == set(identity)


# --- staging ---

def built(seed: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    return pd.DataFrame({"seed": [seed], "x": [1.5]}), pd.DataFrame({"seed": [seed], "scenario_id": ["e"]})


def stage(root: Path, seed: int = 1, ids: dict = IDS, calls: list | None = None) -> str:
    def builder(path: str, s: int) -> tuple[pd.DataFrame, pd.DataFrame]:
        if calls is not None:
            calls.append(s)
        return built(s)

    return m7.stage_dataset(root, "a", "m4_mixed", seed, ids, builder)


def test_a_finished_dataset_is_skipped_and_not_rewritten(tmp_path: Path) -> None:
    calls: list = []
    assert stage(tmp_path, calls=calls) == "built"
    target = tmp_path / "a" / "m4_mixed" / "seed1"
    before = {p.name: p.stat().st_mtime_ns for p in target.iterdir()}
    assert stage(tmp_path, calls=calls) == "kept" and calls == [1]
    assert {p.name: p.stat().st_mtime_ns for p in target.iterdir()} == before
    pd.testing.assert_frame_equal(m7.load_staged(tmp_path, "a", "m4_mixed", 1)[0], built(1)[0])


def test_resume_under_other_hashes_is_refused(tmp_path: Path) -> None:
    stage(tmp_path)
    with pytest.raises(m7.StagingError, match="different"):
        stage(tmp_path, ids={"src/ran_detect": "b" * 40})


def test_a_changed_staged_file_is_refused(tmp_path: Path) -> None:
    stage(tmp_path)
    path = tmp_path / "a" / "m4_mixed" / "seed1" / "features.pkl"
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(m7.StagingError, match="sha256"):
        stage(tmp_path)


def test_a_failed_build_leaves_nothing_that_looks_finished(tmp_path: Path) -> None:
    def broken(path: str, seed: int) -> tuple:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        m7.stage_dataset(tmp_path, "a", "m4_mixed", 1, IDS, broken)
    assert not (tmp_path / "a" / "m4_mixed" / "seed1").exists()
    assert stage(tmp_path) == "built"


# --- the run ---

def fake_evaluate(staging: Path, arm: str, families: list, seeds: list) -> dict:
    return {"families": sorted(families)}


def run(tmp_path: Path, builder=None, **kwargs) -> Path:
    out = tmp_path / "heldout.json"
    m7.run_heldout(
        out, tmp_path / "staging", seeds=[1, 2], ids=IDS, workers=1,
        builder=builder or (lambda path, seed: built(seed)), evaluate=fake_evaluate, **kwargs,
    )
    return out


def test_the_run_stages_everything_then_writes_the_output_once(tmp_path: Path) -> None:
    out = run(tmp_path)
    result = json.loads(out.read_text())
    assert result["seeds"] == [1, 2] and result["identity"] == IDS
    assert result["arms"]["a"]["families"] == result["arms"]["b"]["families"] == sorted(FAMILIES)
    assert result["arms"]["a"]["not_completed"] == {}
    assert len(list((tmp_path / "staging").glob("*/*/seed*/manifest.json"))) == 16
    with pytest.raises(m7.StagingError, match="exists"):
        run(tmp_path)


def failing_on_healthy_seed_2(path: str, seed: int) -> tuple:
    if "m5_healthy" in path and seed == 2 and "/b/" in path.replace("\\", "/"):
        raise RuntimeError("boom")
    return built(seed)


def test_a_crash_writes_no_output_and_computes_no_metric(tmp_path: Path) -> None:
    evaluated: list = []

    def evaluate(*args) -> dict:
        evaluated.append(args)
        return {}

    with pytest.raises(m7.IncompleteRunError, match="m5_healthy"):
        m7.run_heldout(tmp_path / "heldout.json", tmp_path / "staging", seeds=[1, 2], ids=IDS,
                       workers=1, builder=failing_on_healthy_seed_2, evaluate=evaluate)
    assert not (tmp_path / "heldout.json").exists() and evaluated == []
    assert len(list((tmp_path / "staging").glob("*/*/seed*/manifest.json"))) == 15


def test_accepting_an_incomplete_run_leaves_that_family_out(tmp_path: Path) -> None:
    out = run(tmp_path, builder=failing_on_healthy_seed_2, accept_incomplete=True)
    arms = json.loads(out.read_text())["arms"]
    assert arms["b"]["families"] == sorted(set(FAMILIES) - {"m5_healthy"})
    assert "boom" in arms["b"]["not_completed"]["m5_healthy"]
    assert arms["a"]["families"] == sorted(FAMILIES)


def test_marks_of_a_family_that_did_not_complete_are_not_obtained() -> None:
    rows = m7.mark_table({"mixed/precision": 0.9}, {"mixed/precision": (0.8, 0.95)}, {"mixed"})
    by = {r["metric"]: r for r in rows}
    assert len(rows) == 41
    assert by["mixed/precision"]["result"] == "pass" and by["mixed/precision"]["narrow"] is True
    assert by["healthy/false_per_100_cells_week"]["result"] == "not obtained"
    assert by["healthy/false_per_100_cells_week"]["passes"] is False
    assert by["mixed/detected__step_change"]["result"] == "miss"


def test_the_real_run_needs_the_held_out_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(ALLOW_ENV, raising=False)
    monkeypatch.setattr("sys.argv", ["m7", "run", "--out", str(tmp_path), "--staging", str(tmp_path)])
    with pytest.raises(SystemExit, match=ALLOW_ENV):
        m7.main()
    assert list(tmp_path.iterdir()) == []


# --- rehearsal of arm B ---

def test_the_arm_b_rehearsal_prints_completed_and_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    def pipeline(family: str, seed: int) -> None:
        print("severity 0.91")  # nothing a stage prints may get through
        np.seterr(all="warn")

    before = {p for p in Path("results").rglob("*")} if Path("results").exists() else set()
    monkeypatch.setattr("sys.argv", ["m7", "rehearse-b", "--workers", "1"])
    monkeypatch.setattr(m7, "rehearse_b_one", pipeline)
    m7.main()
    assert capsys.readouterr().out == "completed\n"
    after = {p for p in Path("results").rglob("*")} if Path("results").exists() else set()
    assert after == before


# --- intervals ---

def test_every_mark_but_placebo_and_pci_is_covered_by_the_bootstrap() -> None:
    without = {"mixed/placebo_over_limit", "healthy/routine_pci_changes"}
    assert set(m7.STATISTICS) == set(detection_m5b.MARKS) - without


def test_statistics_combine_over_datasets() -> None:
    parts = [
        {"mixed/true": np.array([3.0]), "mixed/false": np.array([1.0]), "mixed/delay__step_change": np.array([6.0, np.inf])},
        {"mixed/true": np.array([1.0]), "mixed/false": np.array([1.0]), "mixed/delay__step_change": np.array([12.0])},
    ]
    values = m7.combine(parts)
    assert values["mixed/precision"] == pytest.approx(4 / 6)
    assert values["mixed/delay__step_change"] == 12.0


def test_bootstrap_resamples_datasets_and_is_repeatable() -> None:
    parts = [{"mixed/true": np.array([float(i)]), "mixed/false": np.array([1.0])} for i in range(1, 11)]
    first = m7.bootstrap(parts, n=200)
    assert first == m7.bootstrap(parts, n=200)
    low, high = first["mixed/precision"]
    assert low < m7.combine(parts)["mixed/precision"] < high
