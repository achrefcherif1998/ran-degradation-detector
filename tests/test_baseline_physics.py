import os

import pytest
from pymongo import MongoClient

from ran_sim.topology import create_latent_parameters, generate_topology, validate_topology


@pytest.fixture(scope="session")
def mongo_client():
    uri = os.getenv("MONGO_URI", "mongodb://root:example@localhost:27017/ran")
    client = MongoClient(uri)
    yield client
    client.close()


def test_topology_counts():
    """Test topology generation meets exact specifications"""
    sites, all_cells = generate_topology(seed=42)
    validate_topology(sites, all_cells)

    lte_count = sum(len(s.cells_lte) for s in sites.values())
    nr_count = sum(len(s.cells_nr) for s in sites.values())

    assert lte_count == 200, f"Expected 200 LTE cells, got {lte_count}"
    assert nr_count == 80, f"Expected 80 NR cells, got {nr_count}"

    fdd_lte = sum(1 for c in all_cells if c.name.startswith("4G_") and c.duplex_mode == "FDD")
    tdd_lte = sum(1 for c in all_cells if c.name.startswith("4G_") and c.duplex_mode == "TDD")
    assert fdd_lte == 120, f"Expected 120 FDD LTE cells, got {fdd_lte}"
    assert tdd_lte == 80, f"Expected 80 TDD LTE cells, got {tdd_lte}"

    all_pci = {c.pci for c in all_cells}
    assert len(all_pci) == 280, f"Expected 280 unique PCIs, got {len(all_pci)}"


def test_reproducibility():
    """Test that same seed gives identical output"""
    sites1, cells1 = generate_topology(seed=42)
    sites2, cells2 = generate_topology(seed=42)

    # All cell names and attributes should match
    assert len(cells1) == len(cells2)
    for c1, c2 in zip(cells1, cells2):
        assert c1.name == c2.name
        assert c1.pci == c2.pci
        assert c1.lat == c2.lat
        assert c1.lon == c2.lon


def test_latent_parameters(seed=42):
    """Test that latent parameters are within reasonable ranges"""
    sites, all_cells = generate_topology(seed=seed)
    for cell in all_cells[:10]:  # Test subset
        params = create_latent_parameters(cell, seed=42)
        assert -120 <= params["rsrp_mu"] <= -50, f"RSRP out of range: {params['rsrp_mu']}"
        assert -10 <= params["sinr_mu"] <= 30, f"SINR out of range: {params['sinr_mu']}"
        assert -120 <= params["noise_floor_mu"] <= -70, f"Noise floor out of range: {params['noise_floor_mu']}"
        assert 0.1 <= params["base_load"] <= 0.9, f"Base load out of range: {params['base_load']}"
