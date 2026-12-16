"""Integration tests against a real MongoDB (set MONGO_URI; see README)."""
import os
import subprocess
import sys
import uuid

import pytest
from pymongo import MongoClient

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
            cmd, capture_output=True, text=True, timeout=300,
            env={**os.environ, "MONGO_URI": MONGO_URI},
        )
        assert result.returncode == 0, f"Generator failed: {result.stderr}"
        assert "Dataset generated" in result.stdout

        db = mongo_client[database]
        dataset = db.datasets.find_one({})
        assert dataset is not None
        dataset_id = dataset["dataset_id"]
        assert dataset["counts"] == {"sites": 40, "lte_cells": 200, "nr_cells": 80}
        assert dataset["scenario_config"]["name"] == "healthy"
        assert (dataset["date_range"]["end"] - dataset["date_range"]["start"]).days == 41

        kinds = {c["name"]: c["type"] for c in db.list_collections()}
        assert kinds["kpis_lte"] == "timeseries"
        assert kinds["kpis_nr"] == "timeseries"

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
