"""The detector job: loading from MongoDB, writing detections, and what it must not read."""
import os
import uuid
from typing import Any, Iterator

import pandas as pd
import pytest
from pymongo import MongoClient

from ran_detect import runner
from ran_detect.features import window_ends
from ran_detect.rules import TYPES, load_rules, score_table
from ran_eval.feature_dataset import build_inputs
from ran_sim.generator import generate_dataset
from ran_sim.scenarios import load_scenario_file

MONGO_URI = os.getenv("MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin")


# --- also_affects, no database needed ---

CELLS = pd.DataFrame({
    "cell_name": ["4G_a", "4G_b", "5G_a", "5G_far"],
    "tech": ["lte", "lte", "nr", "nr"],
    "site": ["site_1", "site_1", "site_1", "site_2"],
})


def scored(alerting: list[str], hidden: tuple[str, ...] = (), end: str = "2024-07-01") -> pd.DataFrame:
    names = list(CELLS.cell_name)
    out = pd.DataFrame({
        "cell_name": names, "tech": list(CELLS.tech), "window_end": pd.Timestamp(end),
        "severity": 0.5, "benign_likelihood": 0.0,
        "alert": [n in alerting for n in names], "hidden": [n in hidden for n in names],
        "status": ["typed" if n in alerting else "none" for n in names],
        "evidence": [["congestion: x"] if n in alerting else [] for n in names],
    })
    for t in TYPES:
        out[f"score__{t}"] = 0.25
    return out


def docs(frame: pd.DataFrame) -> dict[str, dict[str, Any]]:
    built = runner.detection_documents(frame, CELLS, dataset_id="d", scorer="rules_v1", window_hours=72)
    return {d["cell_name"]: d for d in built}


def test_only_alerts_become_detections() -> None:
    assert set(docs(scored(["4G_a"]))) == {"4G_a"}


def test_also_affects_lists_same_site_cells_of_the_other_technology() -> None:
    out = docs(scored(["4G_a", "4G_b", "5G_a", "5G_far"]))
    assert out["4G_a"]["also_affects"] == ["5G_a"]
    assert out["5G_a"]["also_affects"] == ["4G_a", "4G_b"]
    assert out["5G_far"]["also_affects"] == []


def test_a_hidden_alert_is_not_listed_in_also_affects() -> None:
    assert docs(scored(["4G_a", "5G_a"], hidden=("5G_a",)))["4G_a"]["also_affects"] == []


def test_document_shape() -> None:
    doc = docs(scored(["4G_a"]))["4G_a"]
    assert doc["dataset_id"] == "d" and doc["tech"] == "lte" and doc["scorer"] == "rules_v1"
    assert doc["window"]["end"] - doc["window"]["start"] == pd.Timedelta(hours=72)
    assert doc["scores"] == {t: 0.25 for t in TYPES}
    assert doc["evidence"] == ["congestion: x"]
    assert doc["status"] == "typed" and doc["hidden"] is False


# --- against MongoDB ---


@pytest.fixture(scope="module")
def dataset() -> Iterator[Any]:
    client: MongoClient = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    name = f"ran_test_{uuid.uuid4().hex[:8]}"
    spec = load_scenario_file("config/scenarios/m4_mixed.yaml", seed=1)
    try:
        generate_dataset(spec, client, name)
        yield client[name], spec
    finally:
        client.drop_database(name)
        client.close()


class NoGroundTruth:
    """A database handle that refuses to hand out the ground truth."""

    def __init__(self, db: Any) -> None:
        self._db = db

    def __getattr__(self, name: str) -> Any:
        assert name != "ground_truth", "the detector read ground_truth"
        return getattr(self._db, name)

    def __getitem__(self, name: str) -> Any:
        assert name != "ground_truth", "the detector read ground_truth"
        return self._db[name]


def test_loaded_inputs_equal_the_in_memory_inputs(dataset: Any) -> None:
    db, spec = dataset
    loaded, start = runner.load_inputs(NoGroundTruth(db), spec.dataset.id)
    expected, _ = build_inputs(spec)
    assert start == pd.Timestamp(spec.dataset.start)

    def same(got: pd.DataFrame, want: pd.DataFrame, keys: list[str]) -> None:
        def order(df: pd.DataFrame) -> pd.DataFrame:
            return df.sort_values(keys).reset_index(drop=True)

        pd.testing.assert_frame_equal(order(got), order(want), check_like=True, check_dtype=False)

    assert set(loaded.kpis) == {"lte", "nr"}
    for tech in ("lte", "nr"):
        same(loaded.kpis[tech], expected.kpis[tech], ["cell_name", "ts"])
    same(loaded.cells, expected.cells, ["cell_name"])
    same(loaded.ho_relations, expected.ho_relations, ["cell_name", "neighbor", "ts"])
    same(loaded.change_log, expected.change_log, ["ts", "cell_name", "parameter"])


def test_run_writes_detections_and_a_rerun_changes_nothing(dataset: Any) -> None:
    db, spec = dataset
    ends = window_ends(pd.Timestamp(spec.dataset.start))[44:46]
    rules = load_rules()
    written = runner.run(NoGroundTruth(db), spec.dataset.id, rules, ends=ends)
    first = list(db.detections.find().sort("_id"))
    assert written == len(first) > 0
    assert {d["window"]["end"] for d in first} <= {e.to_pydatetime() for e in ends}
    assert runner.run(NoGroundTruth(db), spec.dataset.id, rules, ends=ends) == written
    assert list(db.detections.find().sort("_id")) == first


def test_detections_that_no_longer_fire_are_removed(dataset: Any) -> None:
    db, spec = dataset
    db.detections.insert_one({"_id": "stale", "dataset_id": spec.dataset.id, "scorer": "rules_v1"})
    db.detections.insert_one({"_id": "other", "dataset_id": "someone_else", "scorer": "rules_v1"})
    runner.run(db, spec.dataset.id, load_rules(), ends=window_ends(pd.Timestamp(spec.dataset.start))[44:46])
    assert db.detections.count_documents({"_id": "stale"}) == 0
    assert db.detections.count_documents({"_id": "other"}) == 1


def test_unknown_dataset(dataset: Any) -> None:
    db, _ = dataset
    with pytest.raises(LookupError, match="no dataset 'nope'"):
        runner.load_inputs(db, "nope")


# --- the stored baseline band (Milestone 6) ---


def test_storing_baselines_leaves_every_detection_column_unchanged(dataset: Any) -> None:
    """The band is written next to the detections; no score may move because of it."""
    from ran_detect.features import build_feature_table, load_feature_config

    db, spec = dataset
    ends = window_ends(pd.Timestamp(spec.dataset.start))[44:46]
    rules = load_rules()
    inputs, start = runner.load_inputs(NoGroundTruth(db), spec.dataset.id)
    config = load_feature_config()

    plain = build_feature_table(inputs, start, ends=ends, config=config)
    sink: dict[str, Any] = {}
    with_sink = build_feature_table(inputs, start, ends=ends, config=config, baseline_out=sink)
    pd.testing.assert_frame_equal(plain, with_sink, check_exact=True)  # every column, every row
    assert set(sink) == {"lte", "nr"}

    before = score_table(plain, rules)
    pd.testing.assert_frame_equal(before, score_table(with_sink, rules), check_exact=True)
    expected = runner.detection_documents(
        before, inputs.cells, dataset_id=spec.dataset.id, scorer=rules.scorer, window_hours=config.window_hours
    )
    runner.run(NoGroundTruth(db), spec.dataset.id, rules, ends=ends)
    stored = list(db.detections.find({"dataset_id": spec.dataset.id, "scorer": rules.scorer}).sort("_id"))
    assert stored == sorted(expected, key=lambda d: d["_id"])  # whole documents, field by field


def test_baselines_are_stored_per_cell_and_kpi_on_the_hourly_grid(dataset: Any) -> None:
    import numpy as np

    db, spec = dataset
    runner.run(NoGroundTruth(db), spec.dataset.id, load_rules(), ends=window_ends(pd.Timestamp(spec.dataset.start))[44:46])
    docs = list(db.baselines.find({"dataset_id": spec.dataset.id, "cell_name": {"$regex": "^4G_"}, "kpi": "rsrp_avg"}))
    assert len(docs) == db.cells_lte.count_documents({"dataset_id": spec.dataset.id})
    doc = docs[0]
    median = np.frombuffer(doc["median"], dtype=np.float32)
    mad = np.frombuffer(doc["mad"], dtype=np.float32)
    ends = window_ends(pd.Timestamp(spec.dataset.start))[44:46]
    seen = (ends[-1] - pd.Timestamp(spec.dataset.start)) / pd.Timedelta(hours=1)
    hours = int(-(-seen // 24) * 24)  # the data the run saw, on a grid of whole days
    assert len(median) == len(mad) == hours
    assert pd.Timestamp(doc["start"]) == pd.Timestamp(spec.dataset.start) and doc["tech"] == "lte"
    assert np.isnan(median[:24 * 14]).all() and np.isfinite(median[-24:]).all()  # no history, then a band
    assert (mad[np.isfinite(mad)] > 0).all()


def test_baselines_are_replaced_on_a_rerun(dataset: Any) -> None:
    db, spec = dataset
    ends = window_ends(pd.Timestamp(spec.dataset.start))[44:46]
    runner.run(NoGroundTruth(db), spec.dataset.id, load_rules(), ends=ends)
    first = db.baselines.count_documents({"dataset_id": spec.dataset.id})
    runner.run(NoGroundTruth(db), spec.dataset.id, load_rules(), ends=ends)
    assert db.baselines.count_documents({"dataset_id": spec.dataset.id}) == first > 0
