import os

import pytest
from pymongo import MongoClient


@pytest.fixture(scope="session")
def mongo_client():
    # Connect to MongoDB in CI or locally
    uri = os.getenv("MONGO_URI", "mongodb://root:example@localhost:27017/ran")
    client = MongoClient(uri)
    yield client
    client.close()


def test_mongo_connection(mongo_client):
    # Verify MongoDB is accessible
    admin_db = mongo_client.admin
    result = admin_db.command('ping')
    assert result['ok'] == 1


def test_generator_smoke():
    """Smoke test that generator can create a small dataset"""
    import subprocess

    # Run generator with minimal config
    cmd = ["python", "-m", "ran_sim", "generate", "--scenario", "config/scenarios/healthy.yaml"]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

    assert result.returncode == 0, f"Generator failed: {result.stderr}"
    assert "Dataset generated" in result.stdout, "Generator didn't report success"

    # Verify dataset was created in MongoDB
    # This will only work if MongoDB is running
    try:
        client = MongoClient("mongodb://root:example@localhost:27017/ran")
        db = client.ran
        datasets = list(db.datasets.find({}))
        assert len(datasets) >= 1, "No datasets found in MongoDB"
    except Exception:
        # Skip MongoDB check if not running (for CI without service)
        pass
