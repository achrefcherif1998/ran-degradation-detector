"""Milestone 5b changes the simulator. Healthy data must not move, except NR UE transmit power.

The reference is the generator as it was at tag `m5-validated`, extracted with git and run in its
own process, so the comparison is exact bytes on whatever platform the tests run on.
"""
import io
import subprocess
import sys
import tarfile
from pathlib import Path

import pandas as pd
import pytest

from ran_sim.generator import generate_all_dataframes
from ran_sim.models import GeneratorConfig, TopologyConfig

ROOT = Path(__file__).resolve().parents[1]
TAG = "m5-validated"
SEED = 3
MAY_CHANGE = "ue_tx_power_avg_dbm"

_SCRIPT = """
import sys
import pandas as pd
from ran_sim.generator import generate_all_dataframes
from ran_sim.models import GeneratorConfig, TopologyConfig
config = GeneratorConfig(
    topology=TopologyConfig(sites={}, area_params={}, scenarios=[]), scenarios=[], seed=int(sys.argv[2])
)
pd.to_pickle(generate_all_dataframes(config), sys.argv[1])
"""


@pytest.fixture(scope="module")
def frames(tmp_path_factory):
    try:
        archive = subprocess.run(
            ["git", "archive", TAG, "src", "config"], cwd=ROOT, check=True, capture_output=True
        ).stdout
    except (FileNotFoundError, subprocess.CalledProcessError):
        pytest.skip(f"needs git and the {TAG} tag")
    old_tree = tmp_path_factory.mktemp("m5_validated")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(old_tree, filter="data")
    out = old_tree / "frames.pkl"
    subprocess.run(
        [sys.executable, "-B", "-c", _SCRIPT, str(out), str(SEED)],
        cwd=old_tree, check=True, env={**__import__("os").environ, "PYTHONPATH": str(old_tree / "src")},
    )
    config = GeneratorConfig(
        topology=TopologyConfig(sites={}, area_params={}, scenarios=[]), scenarios=[], seed=SEED
    )
    old = dict(zip(("lte", "nr"), pd.read_pickle(out), strict=True))
    new = dict(zip(("lte", "nr"), generate_all_dataframes(config), strict=True))
    return old, new


@pytest.mark.parametrize("tech", ["lte", "nr"])
def test_same_rows_and_columns(frames, tech):
    old, new = frames
    assert list(new[tech].columns) == list(old[tech].columns)
    assert len(new[tech]) == len(old[tech])


@pytest.mark.parametrize("tech", ["lte", "nr"])
def test_healthy_columns_are_byte_identical(frames, tech):
    old, new = frames
    different = []
    for column in old[tech].columns:
        if column == MAY_CHANGE:
            continue
        a, b = old[tech][column], new[tech][column]
        same = a.to_numpy().tobytes() == b.to_numpy().tobytes() if a.dtype.kind in "fiM" else a.equals(b)
        if not same or a.dtype != b.dtype:
            different.append(column)
    assert different == []
