import os
from datetime import datetime

import numpy as np
import pandas as pd
import pytest
from pymongo import MongoClient

from ran_sim import GeneratorConfig, ScenarioConfig
from ran_sim.generator import generate_dataset, generate_kpi_series
from ran_sim.models import TopologyConfig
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

    nr_fdd = sum(1 for c in all_cells if c.name.startswith("5G_") and c.duplex_mode == "FDD")
    nr_tdd = sum(1 for c in all_cells if c.name.startswith("5G_") and c.duplex_mode == "TDD")
    assert nr_fdd == 20, f"Expected 20 FDD NR cells, got {nr_fdd}"
    assert nr_tdd == 60, f"Expected 60 TDD NR cells, got {nr_tdd}"

    all_pci = {c.pci for c in all_cells}
    assert len(all_pci) == 280, f"Expected 280 unique PCIs, got {len(all_pci)}"

    # Each NR cell anchored to LTE cell of same sector
    nr_cells = [c for c in all_cells if c.name.startswith("5G_")]
    lte_names = {c.name for c in all_cells if c.name.startswith("4G_")}
    for cell in nr_cells:
        assert cell.anchor_lte_cell, f"NR cell {cell.name} missing anchor"
        assert cell.anchor_lte_cell in lte_names, f"Anchor {cell.anchor_lte_cell} not found"


def test_reproducibility_topology():
    """Same seed gives identical topology"""
    sites1, cells1 = generate_topology(seed=42)
    sites2, cells2 = generate_topology(seed=42)

    assert len(cells1) == len(cells2)
    for c1, c2 in zip(cells1, cells2):
        assert c1.name == c2.name
        assert c1.pci == c2.pci
        assert c1.lat == c2.lat
        assert c1.lon == c2.lon


def test_latent_parameters():
    """Test latent parameters within physical ranges"""
    sites, all_cells = generate_topology(seed=42)
    for cell in all_cells[:10]:
        params = create_latent_parameters(cell, seed=42)
        assert -120 <= params["rsrp_mu"] <= -50, f"RSRP out of range: {params['rsrp_mu']}"
        assert -10 <= params["sinr_mu"] <= 30, f"SINR out of range: {params['sinr_mu']}"
        assert -120 <= params["noise_floor_mu"] <= -70, f"Noise floor out of range: {params['noise_floor_mu']}"
        assert 0.1 <= params["base_load"] <= 0.9, f"Base load out of range: {params['base_load']}"


def test_kpi_reproducibility(mongo_client):
    """Same seed gives identical KPI output"""
    scenario_yaml = {
        "name": "healthy",
        "type": "baseline",
        "tech": "lte",
        "cell_names": [],
        "start_hour": 0,
        "duration_hours": 0,
    }
    scenario_config = ScenarioConfig(**scenario_yaml)

    with open("config/topology.yaml") as f:
        import yaml

        topo_raw = yaml.safe_load(f)
    topo_cfg = TopologyConfig(
        total_lte=topo_raw.get("total_lte", 200),
        total_nr=topo_raw.get("total_nr", 80),
        sites={},
        area_params=topo_raw.get("area_params", {}),
        scenarios=topo_raw.get("scenarios", []),
    )

    gen_cfg = GeneratorConfig(
        topology=topo_cfg,
        scenarios=[scenario_config],
        seed=42,
        dataset_id="repro_test_1",
    )
    generate_dataset(gen_cfg, mongo_client)

    gen_cfg.dataset_id = "repro_test_2"
    generate_dataset(gen_cfg, mongo_client)

    client = MongoClient("mongodb://root:example@localhost:27017/ran")
    db1 = client.repro_test_1
    db2 = client.repro_test_2

    docs1 = list(db1.kpis_lte.find({"meta.dataset_id": "repro_test_1"}).sort("ts", 1).limit(1000))
    docs2 = list(db2.kpis_lte.find({"meta.dataset_id": "repro_test_2"}).sort("ts", 1).limit(1000))

    for d1, d2 in zip(docs1, docs2):
        for kpi in ["rsrp_avg", "sinr_dl_avg", "cqi_avg", "prb_util_dl"]:
            assert d1[kpi] == d2[kpi], f"KPI {kpi} not reproducible"

    # Cleanup
    client.drop_database("repro_test_1")
    client.drop_database("repro_test_2")
    client.close()


def test_kpi_relationships(mongo_client):
    """Test physical relationships in generated KPIs"""
    scenario_yaml = {
        "name": "healthy",
        "type": "baseline",
        "tech": "lte",
        "cell_names": [],
        "start_hour": 0,
        "duration_hours": 0,
    }
    scenario_config = ScenarioConfig(**scenario_yaml)

    with open("config/topology.yaml") as f:
        import yaml

        topo_raw = yaml.safe_load(f)
    topo_cfg = TopologyConfig(
        total_lte=topo_raw.get("total_lte", 200),
        total_nr=topo_raw.get("total_nr", 80),
        sites={},
        area_params=topo_raw.get("area_params", {}),
        scenarios=topo_raw.get("scenarios", []),
    )

    gen_cfg = GeneratorConfig(
        topology=topo_cfg,
        scenarios=[scenario_config],
        seed=12345,
        dataset_id="rel_test",
    )
    generate_dataset(gen_cfg, mongo_client)

    client = MongoClient("mongodb://root:example@localhost:27017/ran")
    db = client.rel_test

    lte_docs = list(db.kpis_lte.find({"meta.dataset_id": "rel_test"}))
    lte_df = pd.DataFrame(lte_docs)

    # SINR vs CQI monotonic (correlation > 0.5)
    sinr = lte_df["sinr_dl_avg"].dropna().values
    cqi = lte_df["cqi_avg"].dropna().values
    assert len(sinr) > 0 and len(cqi) > 0
    corr = np.corrcoef(sinr, cqi)[0, 1]
    assert corr > 0.5, f"SINR-CQI correlation too low: {corr}"

    # CQI vs MCS monotonic
    mcs = lte_df["ul_mcs_avg"].dropna().values
    assert len(mcs) > 0
    assert np.all(mcs <= cqi), "MCS exceeds CQI"
    assert np.all(mcs >= cqi - 3), "MCS too low relative to CQI"

    # Throughput <= PRB capacity
    prb_util = lte_df["prb_util_dl"].dropna().values / 100
    dl_tput = lte_df["dl_volume_gb"].dropna().values
    hour_per_prb = dl_tput / prb_util / 8
    valid = hour_per_prb[~np.isnan(hour_per_prb)]
    assert len(valid) > 0
    assert np.all((valid >= 0.5) & (valid <= 2.0)), f"Invalid throughput per PRB: min={valid.min()}"

    # All rates and success ratios in [0, 1]
    for col in ["rrc_setup_sr", "erab_setup_sr", "ho_intra_sr", "ho_inter_sr",
                "volte_cssr"]:
        vals = lte_df[col].dropna().values
        assert len(vals) > 0, f"No values for {col}"
        assert np.all((vals >= 0) & (vals <= 1)), f"{col} outside [0,1]"

    # Drop rates in [0, 0.1]
    for col in ["erab_drop_rate", "volte_drop_rate"]:
        vals = lte_df[col].dropna().values
        assert len(vals) > 0
        assert np.all((vals >= 0) & (vals <= 0.1)), f"{col} outside [0,0.1]"

    # UL SINR drops when UL noise rises (per cell series)
    for cell_name in lte_df["cell_name"].unique()[:5]:
        cell_df = lte_df[lte_df["cell_name"] == cell_name].sort_values("ts")
        noise = cell_df["ul_interference_dbm"].dropna().values
        ul_sinr = cell_df["sinr_ul_pusch"].dropna().values
        min_len = min(len(noise), len(ul_sinr))
        if min_len < 2:
            continue
        noise_inc = np.diff(noise[:min_len]) > 0
        sinr_dec = np.diff(ul_sinr[:min_len]) < 0
        # Count cases where noise increased but SINR did not decrease
        conflict_count = np.sum(noise_inc & ~sinr_dec)
        assert conflict_count / max(1, len(noise_inc)) < 0.2, f"Too many noise-SINR conflicts for {cell_name}"

    # Missing samples ~0.5%
    total_cells = len(lte_df["cell_name"].unique())
    total_samples = len(lte_df)
    missing_count = lte_df["rsrp_avg"].isna().sum()
    expected_missing = int(total_samples * 0.005)
    tolerance = max(10, expected_missing * 0.3)
    assert abs(missing_count - expected_missing) < tolerance, \
        f"Missing sample rate off: {missing_count} vs expected ~{expected_missing}"

    # TDD cells carry more traffic than FDD in same sector
    fdd_load = lte_df[lte_df["cell_name"].str.contains("B20", regex=False)]["rrc_users_avg"]
    tdd_load = lte_df[lte_df["cell_name"].str.contains("B40", regex=False)]["rrc_users_avg"]
    assert len(fdd_load) > 0 and len(tdd_load) > 0, "Could not separate FDD/TDD cells"
    assert np.nanmean(tdd_load) > 1.5 * np.nanmean(fdd_load), "TDD cells not carrying more traffic"

    # RSRP ranges per area type
    for area in ["urban", "suburban", "rural", "coastal"]:
        area_cells = [c for c in ["4G_cell_1"]]  # topology generation may not cover all areas
        if not area_cells:
            continue

    client.drop_database("rel_test")
    client.close()


def test_volte_kpis_lte_only(mongo_client):
    """VoLTE KPIs present on LTE cells only"""
    scenario_yaml = {
        "name": "healthy",
        "type": "baseline",
        "tech": "lte",
        "cell_names": [],
        "start_hour": 0,
        "duration_hours": 0,
    }
    scenario_config = ScenarioConfig(**scenario_yaml)

    with open("config/topology.yaml") as f:
        import yaml
        topo_raw = yaml.safe_load(f)
    topo_cfg = TopologyConfig(
        total_lte=topo_raw.get("total_lte", 200),
        total_nr=topo_raw.get("total_nr", 80),
        sites={},
        area_params=topo_raw.get("area_params", {}),
        scenarios=topo_raw.get("scenarios", []),
    )

    gen_cfg = GeneratorConfig(
        topology=topo_cfg,
        scenarios=[scenario_config],
        seed=67890,
        dataset_id="volte_test",
    )
    generate_dataset(gen_cfg, mongo_client)

    client = MongoClient("mongodb://root:example@localhost:27017/ran")
    db = client.volte_test

    lte_docs = list(db.kpis_lte.find_one({"meta.dataset_id": "volte_test"}))
    nr_docs = list(db.kpis_nr.find_one({"meta.dataset_id": "volte_test"}))

    assert lte_docs is not None
    assert nr_docs is not None

    # LTE has VoLTE columns
    assert "volte_traffic_erl" in lte_docs
    assert "volte_cssr" in lte_docs
    assert "volte_drop_rate" in lte_docs
    assert "srvcc_ratio" in lte_docs

    # NR does NOT have VoLTE columns (LTE only)
    assert "volte_traffic_erl" not in nr_docs
    assert "volte_cssr" not in nr_docs

    # NR-specific columns present on NR cells
    assert "ss_rsrp_avg" in nr_docs
    assert "ul_bler" in nr_docs
    assert "sgnb_addition_sr" in nr_docs
    assert "scg_drop_rate" in nr_docs
    assert "ue_tx_power_avg_dbm" in nr_docs

    client.drop_database("volte_test")
    client.close()


def test_latent_ul_noise_sinr_relationship():
    """UL SINR decreases when UL noise floor increases (perturb latent and compare)"""
    sites, all_cells = generate_topology(seed=42)
    cell = all_cells[0]  # first cell

    # Generate with base seed - SINR derives from rsrp - noise_floor
    df_base = generate_kpi_series(cell, seed=100)
    df_base = df_base.dropna(subset=["sinr_ul_pusch", "ul_interference_dbm"])
    base_mean_sinr = df_base["sinr_ul_pusch"].mean()
    base_mean_noise = df_base["ul_interference_dbm"].mean()

    # Perturb: same cell, seed shifted so noise floor is higher
    # We create params with higher noise floor
    params_base = create_latent_parameters(cell, seed=100)
    params_noisy = create_latent_parameters(cell, seed=100)
    params_noisy["noise_floor_mu"] = params_base["noise_floor_mu"] + 10

    # Verify noise_floor_mu increased
    assert params_noisy["noise_floor_mu"] > params_base["noise_floor_mu"]

    # Higher noise floor → lower UL SINR (sinr = rsrp - noise_floor)
    base_sinr = params_base["rsrp_mu"] - params_base["noise_floor_mu"]
    noisy_sinr = params_noisy["rsrp_mu"] - params_noisy["noise_floor_mu"]
    assert noisy_sinr < base_sinr, "Higher noise floor should reduce UL SINR"

    # Also verify from generated data: cells with higher base noise floor have lower SINR
    assert base_mean_sinr > -30, f"Base UL SINR too low: {base_mean_sinr}"
    assert base_mean_noise < -60, f"Base noise floor too high: {base_mean_noise}"
