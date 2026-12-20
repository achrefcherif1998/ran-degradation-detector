"""The Milestone 8 validation harness (docs/M8_PROTOCOL.md). No validation seed is generated here."""
import json
import logging
import math
import subprocess
from pathlib import Path
from typing import Any, List

import numpy as np
import pandas as pd
import pytest

from ran_eval import m7, m8
from ran_sim.seeds import M8_ENV

IDS = {"src/ran_detect": "a" * 40}


def built(seed: int, arm: str = "a") -> m8.Built:
    table = pd.DataFrame({"seed": [seed], "x": [1.5]})
    truth = pd.DataFrame({"seed": [seed], "scenario_id": ["e"]})
    return table, table.assign(x=2.5 if arm != "a" else 1.5), truth, pd.Series({"4G_cell_001": 20.0})


def fake(arm: str, family: str, seed: int) -> m8.Built:
    return built(seed, arm)


# --- the plan of the run ---

def test_the_run_has_360_datasets_two_tables_each() -> None:
    assert len(m8.jobs(range(2001, 2031))) == 360
    assert m8.ARMS == ("a", "a_counted", "b") and m8.RULES == ("rules_v2", "rules_v3")


def test_a_counted_is_arm_a_with_counted_rates_only() -> None:
    plain, counted = (m8.spec_for(arm, "m4_mixed", 1) for arm in ("a", "a_counted"))
    assert counted.dataset.ingredients == ("counted",) and counted.scenarios == plain.scenarios


# --- staging ---

def stage(root: Path, seed: int = 1, ids: dict = IDS, calls: list | None = None) -> str:
    def builder(arm: str, family: str, s: int) -> m8.Built:
        if calls is not None:
            calls.append(s)
        return built(s)

    return m8.stage_dataset(root, "a", "m4_mixed", seed, ids, builder)


def test_a_dataset_is_staged_with_both_tables_its_truth_and_its_hashes(tmp_path: Path) -> None:
    assert stage(tmp_path) == "built"
    folder = tmp_path / "a" / "m4_mixed" / "seed1"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(manifest["sha256"]) == ["features_v2.pkl", "features_v3.pkl", "truth.pkl", "users.pkl"]
    assert manifest["ids"] == IDS and len(manifest["commit"]) == 40 and manifest["peak_bytes"]["commit"] > 0


def test_a_finished_dataset_is_skipped_and_not_rewritten(tmp_path: Path) -> None:
    calls: list = []
    stage(tmp_path, calls=calls)
    before = {p.name: p.stat().st_mtime_ns for p in (tmp_path / "a" / "m4_mixed" / "seed1").iterdir()}
    assert stage(tmp_path, calls=calls) == "kept" and calls == [1]
    assert {p.name: p.stat().st_mtime_ns for p in (tmp_path / "a" / "m4_mixed" / "seed1").iterdir()} == before


def test_resume_under_other_ids_is_refused(tmp_path: Path) -> None:
    stage(tmp_path)
    with pytest.raises(m7.StagingError, match="different"):
        stage(tmp_path, ids={"src/ran_detect": "b" * 40})


def test_a_changed_staged_file_is_refused(tmp_path: Path) -> None:
    stage(tmp_path)
    path = tmp_path / "a" / "m4_mixed" / "seed1" / "features_v3.pkl"
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(m7.StagingError, match="sha256"):
        stage(tmp_path)


def failing_rename(monkeypatch: pytest.MonkeyPatch, times: int) -> List[int]:
    calls: List[int] = []
    real = Path.rename

    def rename(self: Path, target: Any) -> Path:
        calls.append(1)
        if len(calls) <= times:
            raise PermissionError("Access is denied")
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    monkeypatch.setattr(m8, "RENAME_WAIT_S", 0.0)
    return calls


def test_a_refused_rename_is_retried_with_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    calls = failing_rename(monkeypatch, 2)
    with caplog.at_level(logging.WARNING, logger="ran_eval.m8"):
        assert stage(tmp_path) == "built"
    assert len(calls) == 3 and [r.levelname for r in caplog.records] == ["WARNING", "WARNING"]


def test_a_rename_that_keeps_failing_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    failing_rename(monkeypatch, 99)
    with pytest.raises(PermissionError):
        stage(tmp_path)
    assert not (tmp_path / "a" / "m4_mixed" / "seed1").exists()


# --- the run ---

def fake_evaluate(staging: Path, families: dict, seeds: list) -> dict:
    return {"arms": {arm: {"families": sorted(f)} for arm, f in families.items()}}


def run(tmp_path: Path, builder: Any = fake, **kwargs: Any) -> Path:
    out = tmp_path / "validate.json"
    m8.run_validation(out, tmp_path / "staging", seeds=[1, 2], ids=IDS, workers=1,
                      builder=builder, evaluate=fake_evaluate, **kwargs)
    return out


def test_the_run_stages_everything_then_writes_the_output_once(tmp_path: Path) -> None:
    result = json.loads(run(tmp_path).read_text(encoding="utf-8"))
    assert result["seeds"] == [1, 2] and result["identity"] == IDS and result["workers"] == 1
    assert {a: b["not_completed"] for a, b in result["arms"].items()} == {a: {} for a in m8.ARMS}
    assert len(list((tmp_path / "staging").glob("*/*/seed*/manifest.json"))) == 24
    with pytest.raises(m7.StagingError, match="exists"):
        run(tmp_path)


def broken(arm: str, family: str, seed: int) -> m8.Built:
    if arm == "b" and family == "m5_healthy" and seed == 2:
        raise RuntimeError("boom")
    return built(seed, arm)


def test_a_crash_writes_no_output_and_computes_no_metric(tmp_path: Path) -> None:
    evaluated: list = []

    def evaluate(*args: Any) -> dict:
        evaluated.append(args)
        return {}

    with pytest.raises(m7.IncompleteRunError, match="m5_healthy"):
        m8.run_validation(tmp_path / "validate.json", tmp_path / "staging", seeds=[1, 2], ids=IDS, workers=1,
                          builder=broken, evaluate=evaluate)
    assert not (tmp_path / "validate.json").exists() and evaluated == []
    assert len(list((tmp_path / "staging").glob("*/*/seed*/manifest.json"))) == 23


def test_accepting_an_incomplete_run_leaves_that_family_out_of_that_arm(tmp_path: Path) -> None:
    arms = json.loads(run(tmp_path, builder=broken, accept_incomplete=True).read_text(encoding="utf-8"))["arms"]
    assert arms["b"]["families"] == sorted(set(m8.FAMILIES) - {"m5_healthy"})
    assert "boom" in arms["b"]["not_completed"]["m5_healthy"] and arms["a"]["families"] == sorted(m8.FAMILIES)


def test_a_counted_with_another_ground_truth_stops_the_run(tmp_path: Path) -> None:
    def other_truth(arm: str, family: str, seed: int) -> m8.Built:
        v2, v3, truth, users = built(seed, arm)
        return v2, v3, truth.assign(scenario_id="other" if arm == "a_counted" else "e"), users

    with pytest.raises(m7.StagingError, match="ground truth"):
        run(tmp_path, builder=other_truth)
    assert not (tmp_path / "validate.json").exists()


def test_the_real_run_needs_the_m8_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(M8_ENV, raising=False)
    with pytest.raises(SystemExit, match=M8_ENV):
        m8.main(["run", "--out", str(tmp_path), "--staging", str(tmp_path)])
    assert list(tmp_path.iterdir()) == []


def test_the_real_run_refuses_without_a_matching_freeze_record(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(M8_ENV, "1")
    monkeypatch.setattr(m8, "FREEZE", tmp_path / "freeze.json")
    with pytest.raises(SystemExit, match="freeze"):
        m8.main(["run", "--out", str(tmp_path), "--staging", str(tmp_path / "s")])
    assert not (tmp_path / "s").exists()


# --- frozen files ---

def head(path: str) -> str:
    return subprocess.check_output(["git", "rev-parse", f"HEAD:{path}"], text=True).strip()


def test_the_frozen_paths_cover_the_protocol_table() -> None:
    text = Path("docs/M8_PROTOCOL.md").read_text(encoding="utf-8")
    listed = {line.split("`")[1] for line in text.splitlines() if line.startswith("| `") and len(line) > 60
              and line.split("`")[1].startswith(("src/", "config/"))}
    assert listed and listed <= set(m8.FROZEN_PATHS)
    for path in ("src/ran_eval/m8.py", "src/ran_eval/m8_report.py", "src/ran_eval/cooper.py",
                 "src/ran_eval/cooper_download.py", "config/cooper_sha256.txt", "src/ran_eval/m8_tune.py",
                 "docs/M8_PROTOCOL.md"):
        assert path in m8.FROZEN_PATHS


def test_a_missing_freeze_record_and_a_changed_id_are_reported(tmp_path: Path) -> None:
    record = tmp_path / "freeze.json"
    assert any("freeze" in d for d in m8.freeze_differences(record))
    ids = {"config/rules_v2.yaml": head("config/rules_v2.yaml"), "config/baseline.yaml": "0" * 40}
    record.write_text(json.dumps({"ids": ids}), encoding="utf-8")
    differing = m8.freeze_differences(record, paths=list(ids))
    assert differing == ["config/baseline.yaml"]


# --- A1 and A2 ---

def scored(status: str) -> pd.DataFrame:
    return pd.DataFrame({"seed": [1, 1], "status": ["none", status], "alert": [False, True]})


def test_a1_lists_the_datasets_whose_detections_differ() -> None:
    pairs = {("m4_mixed", 1): (scored("typed"), scored("typed")), ("m4_mixed", 2): (scored("typed"), scored("watch"))}
    assert m8.a1_check(pairs, expected=2) == {"datasets": 2, "expected": 2, "differing": ["m4_mixed seed 2"],
                                             "passes": False}
    assert m8.a1_check({k: v for k, v in pairs.items() if k[1] == 1}, expected=1)["passes"] is True
    assert m8.a1_check({k: v for k, v in pairs.items() if k[1] == 1}, expected=2)["passes"] is False


def committed(metric: str, low: float, high: float, passes: bool = True) -> dict:
    return {"metric": metric, "interval": [low, high], "passes": passes, "value": low}


def row(metric: str, value: float, passes: bool = True) -> dict:
    return {"metric": metric, "value": value, "passes": passes}


def test_a2_reports_a_lost_pass_and_a_value_worse_than_the_interval() -> None:
    old = [committed("mixed/precision", 0.88, 0.91), committed("low/precision", 0.43, 0.51)]
    good = [row("mixed/precision", 0.89), row("low/precision", 0.47)]
    assert m8.a2_check(good, old, {}) == {"passes": True, "failures": []}
    bad = [row("mixed/precision", 0.87), row("low/precision", 0.44, passes=False)]
    out = m8.a2_check(bad, old, {})
    assert out["passes"] is False
    assert {f["metric"]: f["why"] for f in out["failures"]} == {
        "mixed/precision": "worse than the committed interval", "low/precision": "passed before, misses now",
    }


def test_a2_gives_one_event_of_slack_where_the_interval_is_a_point() -> None:
    old = [committed("mixed/detected__handover_cluster", 1.0, 1.0)]
    stats = {"mixed/detected__handover_cluster": [1.0] * 79 + [0.0]}
    value = 79 / 80
    assert m8.a2_check([row("mixed/detected__handover_cluster", value)], old, stats)["passes"] is True
    stats = {"mixed/detected__handover_cluster": [1.0] * 78 + [0.0, 0.0]}
    assert m8.a2_check([row("mixed/detected__handover_cluster", 78 / 80)], old, stats)["passes"] is False
    delay = [committed("mixed/delay__handover_cluster", 9.0, 9.0)]
    values = {"mixed/delay__handover_cluster": [9.0, 9.0, 10.0]}
    assert m8.a2_check([row("mixed/delay__handover_cluster", 9.5)], delay, values)["passes"] is True


def test_a2_marks_without_an_interval_must_pass() -> None:
    old = [{"metric": "healthy/routine_pci_changes", "interval": None, "passes": True, "value": 0.0}]
    assert m8.a2_check([row("healthy/routine_pci_changes", 0.0)], old, {})["passes"] is True
    assert m8.a2_check([row("healthy/routine_pci_changes", 1.0, passes=False)], old, {})["passes"] is False


# --- the delay tail ---

def outcomes(delays: list) -> pd.DataFrame:
    return pd.DataFrame({"seed": [1] * len(delays), "scenario_id": [f"e{i}" for i in range(len(delays))],
                         "scenario_type": "handover_cluster", "delay_h": delays})


def test_the_delay_tail_is_nearest_rank_and_counts_the_never_alerted() -> None:
    delays = [float(i) for i in range(1, 10)] + [np.inf]
    truth = pd.DataFrame({"seed": 1, "scenario_id": [f"e{i}" for i in range(10)], "scenario_type": "handover_cluster",
                          "cell_names": [[f"c{i}"] for i in range(10)]})
    users = {1: pd.Series({f"c{i}": 10.0 + i for i in range(10)})}
    out = m8.handover_tail(outcomes(delays), truth, users)
    assert out["all"] == {"events": 10, "never_alerted": 1, "share_never": 0.1, "delay_median_h": 5.0,
                          "delay_p90_h": 9.0}
    assert [out[band]["users_median"] for band in ("low", "middle", "high")] == [11.5, 15.0, 18.0]
    assert out["low"]["delay_median_h"] == 2.0 and math.isinf(out["high"]["delay_p90_h"])


# --- memory and workers ---

def test_memory_is_measured() -> None:
    peak = m8.peak_memory()
    total, available = m8.memory_status()
    assert peak["commit"] > 1_000_000 and peak["working_set"] > 1_000_000
    assert 0 < available <= total


@pytest.mark.parametrize("peak_gb,used_gb,workers", [(2.0, 10.0, 8), (2.5, 10.0, 6), (1.0, 30.0, 6)])
def test_eight_workers_only_if_they_fit_with_a_reserve(peak_gb: float, used_gb: float, workers: int) -> None:
    gb = 1024**3
    assert m8.safe_workers(int(32 * gb), int(used_gb * gb), int(peak_gb * gb)) == workers


# --- the rehearsal ---

def test_the_rehearsal_lists_what_differs_from_the_tuning_numbers() -> None:
    tune = {"configurations": {"a/rules_v2": {"values": {"mixed/precision": 0.9082, "nr/delay__duct": "inf"}}}}
    result = {"arms": {"a": {"rules_v2": {"values": {"mixed/precision": 0.90824, "nr/delay__duct": np.inf}}}}}
    assert m8.differences_from_tune(result, tune, arms=("a",), rules=("rules_v2",)) == []
    result["arms"]["a"]["rules_v2"]["values"]["mixed/precision"] = 0.91
    assert m8.differences_from_tune(result, tune, arms=("a",), rules=("rules_v2",)) == [
        "a/rules_v2 mixed/precision: tune 0.9082, rehearsal 0.91"
    ]
