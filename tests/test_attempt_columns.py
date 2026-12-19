"""Milestone 8 adds attempt counts for the counted rates of model `v2` (docs/M8_PLAN.md).

Nothing else may move: `v1` output is unchanged and has no new column, and every column `v2` already
had is unchanged. The reference is the code at tag `m8-base`, extracted with git and run in its own
process, so the comparison is exact bytes on whatever platform the tests run on.
"""
import io
import os
import subprocess
import sys
import tarfile
import zlib
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
import pytest

from ran_detect.features import build_feature_table
from ran_eval.feature_dataset import build_inputs
from ran_sim.generator import _kpi_documents, generate_kpi_series
from ran_sim.scenarios import load_scenario_file
from ran_sim.topology import generate_topology

ROOT = Path(__file__).resolve().parents[1]
TAG = "m8-base"
SEED = 1
DATASETS = ["a/m4_mixed", "b/m4_mixed", "b/m5b_nr"]
SHARED = ["rrc_setup_sr", "ho_intra_sr", "ho_inter_sr"]
RATES = {
    "lte": [*SHARED, "erab_setup_sr", "erab_drop_rate", "volte_cssr", "volte_drop_rate"],
    "nr": [*SHARED, "sgnb_addition_sr", "scg_drop_rate"],
}
GLITCH = -9999

_SCRIPT = """
import sys
import pandas as pd
from ran_eval.feature_dataset import build_inputs
from ran_sim.scenarios import load_scenario_file
out = {}
for name in sys.argv[3:]:
    spec = load_scenario_file(f"config/scenarios/m7/{name}.yaml", seed=int(sys.argv[2]))
    inputs, truth = build_inputs(spec)
    out[name] = {**inputs.kpis, "cells": inputs.cells, "log": inputs.change_log,
                 "ho": inputs.ho_relations, "truth": truth}
pd.to_pickle(out, sys.argv[1])
"""


def build(name: str) -> Any:
    spec = load_scenario_file(f"config/scenarios/m7/{name}.yaml", seed=SEED)
    inputs, truth = build_inputs(spec)
    return spec, inputs, truth


@pytest.fixture(scope="module")
def new() -> Dict[str, Any]:
    return {name: build(name) for name in DATASETS}


@pytest.fixture(scope="module")
def old(tmp_path_factory: pytest.TempPathFactory) -> Any:
    try:
        archive = subprocess.run(
            ["git", "archive", TAG, "src", "config"], cwd=ROOT, check=True, capture_output=True
        ).stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        pytest.skip(f"needs git and the {TAG} tag")
    tree = tmp_path_factory.mktemp("m8_base")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(tree, filter="data")
    out = tree / "built.pkl"
    subprocess.run(
        [sys.executable, "-B", "-c", _SCRIPT, str(out), str(SEED), *DATASETS],
        cwd=tree, check=True, env={**os.environ, "PYTHONPATH": str(tree / "src")},
    )
    return pd.read_pickle(out)


def frames(built: Any) -> Dict[str, pd.DataFrame]:
    _, inputs, truth = built
    return {**inputs.kpis, "cells": inputs.cells, "log": inputs.change_log, "ho": inputs.ho_relations, "truth": truth}


def csv(frame: pd.DataFrame) -> str:
    return str(frame.to_csv(index=False, lineterminator="\n"))


@pytest.mark.parametrize("name", DATASETS)
def test_every_column_that_existed_is_byte_identical(new: Dict[str, Any], old: Any, name: str) -> None:
    now = frames(new[name])
    for key, before in old[name].items():
        assert csv(now[key][list(before.columns)]) == csv(before), key


@pytest.mark.parametrize("name", DATASETS)
def test_only_the_counted_model_gains_columns(new: Dict[str, Any], old: Any, name: str) -> None:
    now = frames(new[name])
    for key, before in old[name].items():
        added = set(now[key].columns) - set(before.columns)
        counted = name.startswith("b/") and key in RATES
        assert added == ({f"{rate}_att" for rate in RATES[key]} if counted else set()), key


@pytest.mark.parametrize("name", ["b/m4_mixed", "b/m5b_nr"])
def test_rate_times_attempts_is_a_whole_count(new: Dict[str, Any], name: str) -> None:
    for tech, rates in RATES.items():
        frame = frames(new[name])[tech]
        for rate in rates:
            value, attempts = frame[rate].to_numpy(), frame[f"{rate}_att"].to_numpy()
            assert np.array_equal(np.isnan(value), np.isnan(attempts)), rate
            assert np.array_equal(value == GLITCH, attempts == GLITCH), rate
            valid = ~np.isnan(value) & (value != GLITCH)
            assert (attempts[valid] >= 1).all() and (attempts[valid] == np.round(attempts[valid])).all(), rate
            count = value[valid] * attempts[valid]
            assert np.abs(count - np.round(count)).max() < 1e-6, rate


@pytest.mark.parametrize("ingredients,present", [((), False), (("ar1",), False), (("counted",), True)])
def test_attempts_come_with_the_counted_ingredient(ingredients: tuple, present: bool) -> None:
    _, cells = generate_topology(SEED)
    for prefix, tech in (("4G_", "lte"), ("5G_", "nr")):
        cell = next(c for c in cells if c.name.startswith(prefix))
        seed = (SEED + zlib.crc32(cell.name.encode())) % 2**31
        frame = generate_kpi_series(cell, seed=seed, day_seed=SEED, ingredients=ingredients)
        added = {c for c in frame.columns if c.endswith("_att")}
        assert added == ({f"{rate}_att" for rate in RATES[tech]} if present else set())


def test_the_mongo_documents_carry_the_attempts() -> None:
    _, cells = generate_topology(SEED)
    cell = next(c for c in cells if c.name.startswith("4G_"))
    frame = generate_kpi_series(cell, seed=7, day_seed=SEED, model="v2", missing_rate=0.0)
    frame = frame.assign(site="s", area_type="urban", duplex_mode="FDD", tech="lte")
    doc = _kpi_documents(frame.head(1), "t")[0]
    assert {f"{rate}_att" for rate in RATES["lte"]} <= set(doc)


def test_rules_v2_computes_the_same_features_with_the_attempts_present(new: Dict[str, Any]) -> None:
    spec, inputs, _ = new["b/m4_mixed"]
    start = pd.Timestamp(spec.dataset.start)
    ends = [start + pd.Timedelta(days=28)]
    stripped = {t: df.drop(columns=[c for c in df.columns if c.endswith("_att")]) for t, df in inputs.kpis.items()}
    assert any(c.endswith("_att") for c in inputs.kpis["lte"].columns)
    pd.testing.assert_frame_equal(
        build_feature_table(inputs, start, ends=ends),
        build_feature_table(type(inputs)(stripped, inputs.cells, inputs.change_log, inputs.ho_relations), start, ends=ends),
        check_exact=True,
    )
