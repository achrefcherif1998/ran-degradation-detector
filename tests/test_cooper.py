"""The COOPER adapter and arm C, on made-up tables only. No COOPER value is used here."""
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import pytest

from ran_detect.rules import load_rules, score_table
from ran_eval import cooper

SITES = ["Site_1", "Site_1", "Site_2", "Site_2"]
MODES = ["NSA Option 3", "NSA Option 3", "SA Option 2", "SA Option 2"]
CELLS = [f"Cell_{i}" for i in range(1, 5)]


def made_up(directory: Path, days: int = 31, seed: int = 0) -> Path:
    """Four invented cells with COOPER's column names: two NSA (counters 0), two SA."""
    rng = np.random.default_rng(seed)
    rows: List[Dict[str, Any]] = []
    for cell, mode in zip(CELLS, MODES, strict=True):
        sa = mode.startswith("SA")
        for day in range(1, days + 1):
            for hour in range(24):
                load = 1 + 0.8 * np.sin((hour - 6) / 24 * 2 * np.pi)
                attempts = int(rng.poisson(40 * load)) if sa else 0
                moves = int(rng.poisson(10 * load)) if sa else 0
                row: Dict[str, Any] = {
                    "LocalCellName": cell, "datetime": f"day {day:02d} {hour:02d}:00:00",
                    "RRC.ConnEstabAtt": attempts, "RRC.ConnEstabSucc": int(rng.binomial(attempts, 0.99)),
                    "RRC.ConnMax": int(rng.poisson(20 * load)),
                    "MM.HoExeIntraFreqReqOut": moves, "MM.HoExeIntraFreqSuccOut": int(rng.binomial(moves, 0.97)),
                    "MM.HoExeInterFreqReqOut": moves, "MM.HoExeInterFreqSuccOut": int(rng.binomial(moves, 0.97)),
                    "UECNTX.Est.Att": attempts, "UECNTX.Est.Succ": int(rng.binomial(attempts, 0.99)),
                    "ThpVolDl": 4e6 * load * rng.uniform(0.9, 1.1), "ThpVolUl": 4e5 * load,
                    "ThpTimeDl": 2e8, "ThpTimeUl": 1e8, "CellUnavail.System": 0,
                }
                for i in range(16):
                    row[f"CARR.WBCQIDist.Bin{i}"] = 100 if i == 9 else 0
                rows.append(row)
    table = pd.DataFrame(rows)
    split = len(table) * 3 // 4
    (directory / "dataset").mkdir(parents=True)
    (directory / "metadata").mkdir()
    table.iloc[split:].to_csv(directory / "dataset" / "test_data.csv", index=False)
    table.iloc[:split].to_csv(directory / "dataset" / "train_data.csv", index=False)
    pd.DataFrame({
        "SiteLabel": SITES, "LocalCellName": CELLS, "PCI": [1, 2, 3, 4], "DuplexMode": ["FDD"] * 4,
        "OperationMode": MODES,
    }).to_csv(directory / "metadata" / "topology.csv", index=False)
    return directory


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return made_up(tmp_path_factory.mktemp("cooper"))


@pytest.fixture(scope="module")
def loaded(data: Path) -> cooper.Loaded:
    return cooper.load(data)


def test_both_files_are_joined_in_time_order_on_a_monday(loaded: cooper.Loaded) -> None:
    frame = loaded.inputs.kpis["nr"]
    assert loaded.start == pd.Timestamp("2025-01-06") and loaded.start.day_name() == "Monday"
    assert len(frame) == 4 * 31 * 24 and frame["ts"].max() == loaded.start + pd.Timedelta(days=31, hours=-1)
    assert cooper.load.__defaults__ == (0,)


def test_the_other_offsets_move_the_first_day_only(data: Path) -> None:
    assert cooper.load(data, offset=3).start.day_name() == "Thursday"


def test_cells_are_urban_without_neighbours_or_change_log(loaded: cooper.Loaded) -> None:
    cells = loaded.inputs.cells
    assert set(cells["area_type"]) == {"urban"} and list(cells["site"]) == SITES
    assert all(n == [] for n in cells["neighbors"]) and set(cells["tech"]) == {"nr"}
    assert loaded.inputs.change_log.empty and loaded.inputs.ho_relations.empty
    assert loaded.standalone == ["Cell_3", "Cell_4"]


def test_counters_map_to_rates_with_their_attempts(data: Path, loaded: cooper.Loaded) -> None:
    raw = pd.read_csv(data / "dataset" / "train_data.csv")
    frame = loaded.inputs.kpis["nr"].set_index(["cell_name", "ts"])
    source = raw[raw["LocalCellName"] == "Cell_3"].iloc[100]
    got = frame.loc[("Cell_3", loaded.start + pd.Timedelta(hours=100))]
    assert got["rrc_setup_sr"] == source["RRC.ConnEstabSucc"] / source["RRC.ConnEstabAtt"]
    assert got["rrc_setup_sr_att"] == source["RRC.ConnEstabAtt"]
    assert got["erab_setup_sr_att"] == source["UECNTX.Est.Att"]
    assert got["ho_intra_sr_att"] == source["MM.HoExeIntraFreqReqOut"]
    assert got["ho_attempts"] == source["MM.HoExeIntraFreqReqOut"] + source["MM.HoExeInterFreqReqOut"]
    assert got["dl_volume_gb"] == pytest.approx(source["ThpVolDl"] / 8e6)
    assert got["user_dl_tput_mbps"] == pytest.approx(1000 * source["ThpVolDl"] / source["ThpTimeDl"])
    assert got["cqi_avg"] == 9 and got["rrc_users_max"] == source["RRC.ConnMax"]
    assert np.isnan(got["ss_rsrp_avg"]) and np.isnan(got["prb_util_dl"]) and np.isnan(got["rrc_users_avg"])


def test_non_standalone_zeros_are_not_recorded_and_are_counted(loaded: cooper.Loaded) -> None:
    frame = loaded.inputs.kpis["nr"].set_index("cell_name")
    for column in ("rrc_setup_sr", "rrc_setup_sr_att", "ho_intra_sr", "ho_attempts", "erab_setup_sr"):
        assert frame.loc["Cell_1", column].isna().all(), column
    assert loaded.stats["zero_attempt_hours"]["rrc_setup_sr"] >= 2 * 31 * 24
    assert loaded.stats["capped_hours"] == {"rrc_setup_sr": 0, "erab_setup_sr": 0, "ho_intra_sr": 0, "ho_inter_sr": 0}


def test_more_successes_than_attempts_are_capped_and_counted(tmp_path: Path) -> None:
    directory = made_up(tmp_path, days=2)
    path = directory / "dataset" / "train_data.csv"
    table = pd.read_csv(path)
    at = table.index[table["LocalCellName"] == "Cell_3"][:2]
    table.loc[at, "RRC.ConnEstabAtt"] = [5, 5]
    table.loc[at, "RRC.ConnEstabSucc"] = [7, 9]
    table.to_csv(path, index=False)
    got = cooper.load(directory)
    assert got.stats["capped_hours"]["rrc_setup_sr"] == 2
    assert got.inputs.kpis["nr"]["rrc_setup_sr"].max() <= 1


@pytest.fixture(scope="module")
def result(data: Path) -> Dict[str, Any]:
    return cooper.analyse(data, offsets=(0, 2))


def test_the_four_checks_are_answered(result: Dict[str, Any]) -> None:
    assert [c["id"] for c in result["checks"]] == ["C1", "C2", "C3", "C4"]
    assert result["checks"][0]["passes"] is True and result["checks"][2]["passes"] is True
    assert all(isinstance(c["passes"], bool) and c["detail"] for c in result["checks"])


def test_results_are_aggregates_by_group_for_both_rule_sets(result: Dict[str, Any]) -> None:
    for name in ("rules_v2", "rules_v3"):
        for group in ("standalone", "non_standalone"):
            block = result["groups"][name][group]
            assert block["cells"] == 2
            assert {"alert_windows", "worklist_rows", "episodes_per_100_cells_week", "types",
                    "share_unexplained", "share_held_back", "share_hidden"} <= set(block)
    assert set(result["changes"]) == {"added", "removed", "removed_by_attempts"}
    assert set(result["offsets"]) == {"0", "2"} and "windows_with_unavailability" in result["unavailability"]


def test_alerts_and_worklist_rows_are_also_per_100_cells_per_week(result: Dict[str, Any]) -> None:
    for name in ("rules_v2", "rules_v3"):
        for block in result["groups"][name].values():
            weeks = 2 * result["window_ends"] / 28  # two cells a group, 28 window ends a week
            for count, rate in (("alert_windows", "alerts"), ("worklist_rows", "worklist_rows")):
                assert block[f"{rate}_per_100_cells_week"] == pytest.approx(100 * block[count] / weeks, abs=1e-3)


def test_the_result_holds_no_hourly_value(result: Dict[str, Any], data: Path) -> None:
    def leaves(value: Any) -> int:
        if isinstance(value, dict):
            return sum(leaves(v) for v in value.values())
        return sum(leaves(v) for v in value) if isinstance(value, list) else 1

    assert leaves(result) < 500


def test_the_review_list_is_at_most_30_cells(data: Path) -> None:
    loaded = cooper.load(data)
    rows = score_table(cooper.features(loaded, guard=True), load_rules("config/rules_v3.yaml", static_features=False))
    assert len(cooper.review_cells(rows, limit=1)) <= 1


def test_arm_c_needs_its_own_flag(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.delenv(cooper.RUN_ENV, raising=False)
    with pytest.raises(SystemExit, match=cooper.RUN_ENV):
        cooper.main(["run", "--data", str(tmp_path), "--out", str(tmp_path / "cooper.json")])
    monkeypatch.setenv(cooper.RUN_ENV, "1")
    monkeypatch.setattr(cooper.m8, "FREEZE", tmp_path / "freeze.json")
    with pytest.raises(SystemExit, match="freeze"):
        cooper.main(["run", "--data", str(tmp_path), "--out", str(tmp_path / "cooper.json")])
    assert list(tmp_path.iterdir()) == []
