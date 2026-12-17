"""Cached feature tables for the Milestone 5 evaluation."""
import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from ran_eval import build


def test_seed_ranges() -> None:
    assert build.parse_seeds("1-3,7") == [1, 2, 3, 7]


def test_builds_once_and_then_reads_the_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fake(scenario: str, seed: int) -> Any:
        calls.append(seed)
        return pd.DataFrame({"cell_name": ["a"]}), pd.DataFrame({"scenario_id": ["e"]}), {"total_s": 1.0}

    monkeypatch.setattr(build, "_build", fake)
    first = build.load_or_build("config/scenarios/m4_mixed.yaml", 3, tmp_path)
    second = build.load_or_build("config/scenarios/m4_mixed.yaml", 3, tmp_path)
    assert calls == [3]
    pd.testing.assert_frame_equal(first[0], second[0])
    pd.testing.assert_frame_equal(first[1], second[1])
    assert json.loads((tmp_path / "m4_mixed" / "seed3.json").read_text())["total_s"] == 1.0


def test_scenario_files_do_not_share_a_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake(scenario: str, seed: int) -> Any:
        calls.append(scenario)
        return pd.DataFrame(), pd.DataFrame(), {"total_s": 1.0}

    monkeypatch.setattr(build, "_build", fake)
    build.load_or_build("config/scenarios/m4_mixed.yaml", 3, tmp_path)
    build.load_or_build("config/scenarios/m5_low.yaml", 3, tmp_path)
    assert len(calls) == 2
