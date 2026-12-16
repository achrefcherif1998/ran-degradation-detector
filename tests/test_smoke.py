"""Integration tests against a real MongoDB (set MONGO_URI; see README)."""
import os
import subprocess
import sys
import uuid

import pytest
from pymongo import MongoClient

from ran_sim.change_log import build_change_log
from ran_sim.injectors import build_injections
from ran_sim.scenarios import load_scenario_file
from ran_sim.topology import generate_topology

MONGO_URI = os.getenv("MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin")


@pytest.fixture(scope="session")
def mongo_client():
    client: MongoClient = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
    yield client
    client.close()


def test_mongo_connection(mongo_client):
    result = mongo_client.admin.command("ping")
    assert result["ok"] == 1


def test_generator_smoke(mongo_client):
    """The CLI writes a full dataset in the layout from docs/SPEC.md."""
    database = f"ran_test_{uuid.uuid4().hex[:8]}"
    cmd = [
        sys.executable, "-m", "ran_sim", "generate",
        "--scenario", "config/scenarios/healthy.yaml", "--database", database,
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=600,
            env={**os.environ, "MONGO_URI": MONGO_URI},
        )
        assert result.returncode == 0, f"Generator failed: {result.stderr}"
        assert "Dataset generated" in result.stdout

        db = mongo_client[database]
        dataset = db.datasets.find_one({})
        assert dataset is not None
        dataset_id = dataset["dataset_id"]
        assert dataset["counts"] == {"sites": 40, "lte_cells": 200, "nr_cells": 80}
        assert dataset_id == "healthy_seed42"
        assert dataset["scenario_config"]["scenarios"] == []
        assert db.ground_truth.count_documents({}) == 0
        spec = load_scenario_file("config/scenarios/healthy.yaml")
        routine = build_change_log(spec.dataset, generate_topology(seed=42)[1], [])
        assert db.change_log.count_documents({}) == len(routine) > 0
        assert (dataset["date_range"]["end"] - dataset["date_range"]["start"]).days == 41

        kinds = {c["name"]: c["type"] for c in db.list_collections()}
        assert kinds["kpis_lte"] == "timeseries"
        assert kinds["kpis_nr"] == "timeseries"
        assert kinds["ho_relations_lte"] == "timeseries"
        relations = db.ho_relations_lte
        assert len(relations.distinct("meta.cell_name")) == 200
        sample = relations.find_one({"attempts": {"$gte": 0}})
        assert set(sample["meta"]) == {"dataset_id", "cell_name", "neighbor"}
        assert {"ts", "attempts", "successes"} <= set(sample)
        assert relations.count_documents({}) > 1_500_000

        ours = {"dataset_id": dataset_id}
        assert db.cells_lte.count_documents(ours) == 200
        assert db.cells_nr.count_documents(ours) == 80
        assert db.kpis_lte.count_documents({"meta.dataset_id": dataset_id}) == 201_600
        assert db.kpis_nr.count_documents({"meta.dataset_id": dataset_id}) == 80_640
        assert len(db.kpis_lte.distinct("meta.cell_name")) == 200
        assert len(db.kpis_nr.distinct("meta.cell_name")) == 80

        for field in ("erab_drop_rate", "erab_setup_sr", "rsrp_avg", "volte_cssr", "srvcc_ratio"):
            assert db.kpis_nr.count_documents({field: {"$exists": True}}, limit=1) == 0, field
        assert db.kpis_lte.count_documents({"ss_rsrp_avg": {"$exists": True}}, limit=1) == 0
    finally:
        mongo_client.drop_database(database)


def _generate(scenario, database):
    return subprocess.run(
        [sys.executable, "-m", "ran_sim", "generate",
         "--scenario", str(scenario), "--database", database],
        capture_output=True, text=True, timeout=600,
        env={**os.environ, "MONGO_URI": MONGO_URI},
    )


def _records(db):
    projection = {"_id": False}
    return (
        list(db.ground_truth.find({}, projection).sort("scenario_id")),
        list(db.change_log.find({}, projection).sort(
            [("ts", 1), ("cell_name", 1), ("parameter", 1)]
        )),
    )


def test_scenario_run_writes_records_and_is_reproducible(mongo_client, tmp_path):
    scenario = "config/scenarios/m2_demo.yaml"
    first, second = (f"ran_test_{uuid.uuid4().hex[:8]}" for _ in range(2))
    try:
        result = _generate(scenario, first)
        assert result.returncode == 0, result.stderr
        db = mongo_client[first]

        spec = load_scenario_file(scenario)
        cells = generate_topology(seed=spec.dataset.seed)[1]
        expected = build_injections(spec, cells)
        ground_truth, change_log = _records(db)
        assert len(ground_truth) == 2
        assert change_log == [
            {**r, "ts": r["ts"].replace(tzinfo=None)}
            for r in build_change_log(spec.dataset, cells, expected.change_log)
        ]
        by_id = {r["scenario_id"]: r for r in ground_truth}
        for want in expected.ground_truth:
            got = by_id[want["scenario_id"]]
            naive = {k: want[k].replace(tzinfo=None) for k in ("start", "end")}
            assert got == {**want, **naive}

        # Same file, same database: nothing is written twice.
        again = _generate(scenario, first)
        assert again.returncode == 0, again.stderr
        assert "already exists" in again.stdout
        assert db.kpis_lte.count_documents({}) == 201_600
        assert _records(db) == (ground_truth, change_log)

        # Same dataset id, different scenario: refuse rather than mix or overwrite.
        altered = tmp_path / "altered.yaml"
        with open(scenario) as f:
            altered.write_text(f.read().replace("peak_db: 12", "peak_db: 9"))
        clash = _generate(altered, first)
        assert clash.returncode != 0
        assert "different configuration" in clash.stderr
        assert _records(db) == (ground_truth, change_log)

        # Same file, fresh database: identical records and identical KPIs.
        assert _generate(scenario, second).returncode == 0
        other = mongo_client[second]
        assert _records(other) == (ground_truth, change_log)
        cell = by_id["duct_01"]["cell_names"][0]

        def series(database):
            query = {"meta.cell_name": cell}
            return list(database.kpis_lte.find(query, {"_id": False}).sort("ts"))

        assert series(db) == series(other)

        def relations(database):
            query = {"meta.cell_name": cell}
            order = [("meta.neighbor", 1), ("ts", 1)]
            return list(database.ho_relations_lte.find(query, {"_id": False}).sort(order))

        assert relations(db) and relations(db) == relations(other)
    finally:
        mongo_client.drop_database(first)
        mongo_client.drop_database(second)
