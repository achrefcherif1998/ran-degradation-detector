"""`rules_v2` must not move while the Milestone 8 guard is added (docs/M8_PLAN.md).

All four dataset families of model `v2` (config/scenarios/m7/b/) on seeds of the tuning range, at every
window end: the features and detections computed by the code at tag `m8-base` are compared with those of
the working code, with the attempt columns present and with them dropped. The same run checks that
`rules_v3` with its switch off is `rules_v2`.

Building the matrix takes over an hour serially, so it runs only with RAN_FULL_REGRESSION=1.
The cases are independent: run them in parallel with `-k <family>-<seed>`.
"""
import io
import os
import subprocess
import sys
import tarfile
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import pytest

from ran_detect.features import Inputs, build_feature_table, window_ends
from ran_detect.rules import load_rules, score_table
from ran_detect.runner import detection_documents
from ran_eval.feature_dataset import build_inputs
from ran_sim.scenarios import load_scenario_file

pytestmark = pytest.mark.skipif(
    os.environ.get("RAN_FULL_REGRESSION") != "1", reason="slow: set RAN_FULL_REGRESSION=1 (about 1.5 h serially)"
)

ROOT = Path(__file__).resolve().parents[1]
TAG = "m8-base"
FAMILIES = ["m4_mixed", "m5b_nr", "m5_healthy", "m5_low"]
SEEDS = [1, 2, 3]

# Runs in the tree of the tag: the same three steps as `compute` below, with that tree's code.
_SCRIPT = """
import sys
import pandas as pd
from ran_detect.features import build_feature_table
from ran_detect.rules import load_rules, score_table
from ran_detect.runner import detection_documents
from ran_eval.feature_dataset import build_inputs
from ran_sim.scenarios import load_scenario_file
spec = load_scenario_file(f"config/scenarios/m7/b/{sys.argv[2]}.yaml", seed=int(sys.argv[3]))
inputs, _ = build_inputs(spec)
table = build_feature_table(inputs, pd.Timestamp(spec.dataset.start))
rules = load_rules("config/rules_v2.yaml")
documents = detection_documents(score_table(table, rules), inputs.cells, dataset_id="d",
                                scorer=rules.scorer, window_hours=72)
pd.to_pickle((table, documents), sys.argv[1])
"""


def detections(table: pd.DataFrame, cells: pd.DataFrame, rules_file: str, **update: Any) -> List[Dict[str, Any]]:
    rules = load_rules(f"config/{rules_file}.yaml").model_copy(update=update)
    return detection_documents(score_table(table, rules), cells, dataset_id="d", scorer=rules.scorer, window_hours=72)


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("family", FAMILIES)
def test_rules_v2_is_unchanged_at_every_window_end(family: str, seed: int, tmp_path: Path) -> None:
    archive = subprocess.run(["git", "archive", TAG, "src", "config"], cwd=ROOT, check=True, capture_output=True).stdout
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(tmp_path, filter="data")
    out = tmp_path / "old.pkl"
    subprocess.run(
        [sys.executable, "-B", "-c", _SCRIPT, str(out), family, str(seed)],
        cwd=tmp_path, check=True, env={**os.environ, "PYTHONPATH": str(tmp_path / "src")},
    )
    old_table, old_documents = pd.read_pickle(out)

    spec = load_scenario_file(f"config/scenarios/m7/b/{family}.yaml", seed=seed)
    inputs, _ = build_inputs(spec)
    assert any(c.endswith("_att") for c in inputs.kpis["lte"].columns)
    dropped = Inputs(
        kpis={t: df.drop(columns=[c for c in df.columns if c.endswith("_att")]) for t, df in inputs.kpis.items()},
        cells=inputs.cells, change_log=inputs.change_log, ho_relations=inputs.ho_relations,
    )
    start = pd.Timestamp(spec.dataset.start)
    for case, given in (("attempts present", inputs), ("attempts dropped", dropped)):
        table = build_feature_table(given, start)
        pd.testing.assert_frame_equal(table, old_table, check_exact=True, obj=f"features, {case}")
        assert detections(table, given.cells, "rules_v2") == old_documents, case

    # rules_v3 with the guard off: the same features (the call above is what it makes), the same
    # detections apart from the scorer's own name.
    off = detections(table, inputs.cells, "rules_v3", volume_guard=False)
    renamed = [{**d, "scorer": "rules_v2", "_id": d["_id"].replace("|rules_v3|", "|rules_v2|")} for d in off]
    assert renamed == old_documents
    # The comparison covered something: every window end, and at least one detection.
    assert old_table["window_end"].nunique() == len(window_ends(start)) and old_documents
