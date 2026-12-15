from datetime import datetime, timedelta
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import zlib

from .models import CellConfig, GeneratorConfig
from .topology import create_latent_parameters, generate_topology, validate_topology

# Fraction of hourly samples to mark missing
MISSING_SAMPLE_RATE = 0.005
# Fraction of hourly counter glitches (implausible sentinel values)
GLITCH_RATE = 0.002

# LTE-only KPI columns
LTE_ONLY_COLS = [
    "volte_traffic_erl", "volte_cssr", "volte_drop_rate", "srvcc_ratio",
    "erab_setup_sr", "erab_drop_rate", "rrc_setup_sr",
]

# NR-only KPI columns
NR_ONLY_COLS = [
    "ss_rsrp_avg", "ul_bler", "sgnb_addition_sr", "scg_drop_rate", "ue_tx_power_avg_dbm",
]


def apply_missing_and_glitch(arr: np.ndarray) -> np.ndarray:
    """Apply missing samples (~0.5%) and counter glitches (~0.2%).

    Missing: NaN.
    Glitch: implausible sentinel values:
      - Rates/proportions (|v| <= 1): 1.5
      - dBm metrics (negative): 0.0 dBm
      - Positive metrics (counts/throughput): -1.0
    """
    result = arr.astype(float).copy()
    missing_mask = np.random.default_rng().random(len(arr)) < MISSING_SAMPLE_RATE
    glitch_mask = np.random.default_rng().random(len(arr)) < GLITCH_RATE
    result[missing_mask] = np.nan
    glitch_idx = np.where(glitch_mask)[0]
    if len(glitch_idx) == 0:
        return result
    glitch_vals = arr[glitch_idx]
    is_rate = np.abs(glitch_vals) <= 1.0
    is_neg = (glitch_vals < 0) & (~is_rate)
    result[glitch_idx] = np.where(
        is_rate,
        1.5,
        np.where(is_neg, 0.0, -1.0),
    )
    return result


def generate_kpi_series(cell: CellConfig, seed: int, hours: int = 1008) -> pd.DataFrame:
    """Generate hourly KPIs from latent variables for one cell.

    All KPIs derive from shared physical latent variables (path loss drift,
    RSRP, SINR, noise floor, load, diurnal shape) so relationships between KPIs
    are physically plausible rather than independently sampled.
    """
    params = create_latent_parameters(cell, seed)
    rng = np.random.default_rng(seed)

    timestamps = pd.date_range(start="2024-01-01", periods=hours, freq="h")

    # --- Latent variables ---
    # Base diurnal: night low (~0.6), busy hour high (~1.4)
    base_diurnal = params["diurnal_mult"]
    # Add per-hour noise
    diurnal_profile = base_diurnal * rng.normal(1, 0.05, hours)
    diurnal_profile = np.clip(diurnal_profile, 0.3, 2.5)

    # TDD capacity layer carries more traffic than FDD
    tdd_mult = params.get("tdd_load_multiplier", 2.0) if cell.duplex_mode == "TDD" else 1.0
    base_users = params["base_load"] * 120 * tdd_mult
    user_counts = np.clip(
        base_users * diurnal_profile, 0, 500
    ).astype(int)

    path_loss_drift = rng.normal(0, 0.005 * np.arange(hours))
    rsrp = np.clip(
        params["rsrp_mu"]
        + rng.normal(0, params["rsrp_sigma"], hours)
        + path_loss_drift,
        -120,
        -50,
    )

    # DL interference as latent variable
    dl_interference = np.clip(
        params["noise_floor_mu"] - rng.normal(5, 3, hours),
        -120,
        -70,
    )

    noise_floor = np.clip(
        params["noise_floor_mu"] + rng.normal(0, params["noise_floor_sigma"], hours),
        -120,
        -70,
    )
    if cell.facing_sea:
        noise_floor += rng.normal(0, 3, hours)  # coastal ducting raises UL noise
        noise_floor = np.clip(noise_floor, -120, -70)

    sinr_ul = np.clip(rsrp - noise_floor, -20, 30)
    sinr_dl = np.clip(
        params["sinr_mu"] + rng.normal(0, params["sinr_sigma"] * 0.5, hours) + path_loss_drift * 0.5,
        -20,
        30,
    )

    # CQI from DL SINR (monotonic mapping)
    cqi_dl = np.clip(np.round(1 + (sinr_dl - (-10)) / 2), 0, 15)

    # PRB utilization: base_load * diurnal scaled to realistic range
    # Target: night 5-15%, busy hour 40-70%, p99 < 85%
    prb_capacity_dl = 75  # PRBs per cell
    prb_util_dl = np.clip(user_counts / prb_capacity_dl * 100, 0, 100)
    prb_util_ul = np.clip(user_counts / prb_capacity_dl * 100, 0, 100)

    dl_tput_mbps = user_counts * (sinr_dl / 10) * (prb_util_dl / 100) * 1.5
    ul_tput_mbps = user_counts * (sinr_ul / 10) * (prb_util_ul / 100) * 0.8

    rrc_users_avg = np.maximum(user_counts - rng.integers(0, 20, hours), 0)
    rrc_users_max = user_counts

    mcs_dl = np.clip(np.round(cqi_dl * 0.8), 0, 15)

    # Accessibility / retainability rates (all in [0,1])
    rrc_setup_sr = np.clip(0.99 + rng.normal(0, 0.005, hours), 0.9, 1.0)
    erab_setup_sr = np.clip(0.995 + rng.normal(0, 0.003, hours), 0.9, 1.0)
    erab_drop_rate = np.clip(rng.beta(1, 20, hours), 0.0, 0.05)
    ho_intra_sr = np.clip(0.98 + rng.normal(0, 0.01, hours), 0.9, 1.0)
    ho_inter_sr = np.clip(0.97 + rng.normal(0, 0.015, hours), 0.9, 1.0)
    ho_attempts = rng.integers(0, 100, hours)

    # VoLTE KPIs (LTE only)
    volte_traffic_erl = np.clip(rrc_users_avg * 0.3 * rng.beta(2, 2, hours), 0, 500)
    volte_cssr = np.clip(0.99 + rng.normal(0, 0.005, hours), 0.9, 1.0)
    volte_drop_rate = np.clip(rng.beta(1, 30, hours), 0.0, 0.05)
    srvcc_ratio = np.clip(rng.beta(5, 1, hours) * 0.1, 0.0, 0.1)

    # NR-specific metrics
    ul_bler = np.clip(rng.beta(1, 50, hours), 0.0, 0.1)
    sgnb_addition_sr = np.clip(0.99 + rng.normal(0, 0.005, hours), 0.9, 1.0)
    scg_drop_rate = np.clip(rng.beta(1, 40, hours), 0.0, 0.05)
    ue_tx_power_avg_dbm = np.clip(rng.normal(20, 3, hours), 10, 30)
    ss_rsrp_avg = rsrp + rng.normal(-2, 1, hours)

    # --- Missing samples (~0.5%) and counter glitches (~0.2%) ---
    # Use the same RNG so missing/glitch are reproducible per seed
    missing_mask = rng.random(hours) < MISSING_SAMPLE_RATE
    glitch_mask = rng.random(hours) < GLITCH_RATE

    def apply(arr: np.ndarray) -> np.ndarray:
        result = arr.astype(float).copy()
        result[missing_mask] = np.nan
        glitch_idx = np.where(glitch_mask)[0]
        if len(glitch_idx) == 0:
            return result
        glitch_vals = arr[glitch_idx]
        is_rate = np.abs(glitch_vals) <= 1.0
        is_neg = (glitch_vals < 0) & (~is_rate)
        result[glitch_idx] = np.where(
            is_rate,
            1.5,
            np.where(is_neg, 0.0, -1.0),
        )
        return result

    # Common columns (LTE + NR)
    data: Dict[str, List] = {
        "ts": timestamps,
        "meta": [{"dataset_id": "", "cell_name": cell.name}] * hours,
        "rsrp_avg": apply(rsrp).tolist(),
        "sinr_dl_avg": apply(sinr_dl).tolist(),
        "sinr_ul_pusch": apply(sinr_ul).tolist(),
        "ul_interference_dbm": apply(noise_floor).tolist(),
        "cqi_avg": apply(cqi_dl).tolist(),
        "prb_util_dl": apply(prb_util_dl).tolist(),
        "prb_util_ul": apply(prb_util_ul).tolist(),
        "rrc_users_avg": apply(rrc_users_avg).tolist(),
        "rrc_users_max": apply(rrc_users_max).tolist(),
        "dl_volume_gb": apply(dl_tput_mbps / 8).tolist(),
        "ul_volume_gb": apply(ul_tput_mbps / 8).tolist(),
        "user_dl_tput_mbps": apply(dl_tput_mbps).tolist(),
        "user_ul_tput_mbps": apply(ul_tput_mbps).tolist(),
        "ul_mcs_avg": apply(mcs_dl).tolist(),
        # Accessibility / retainability
        "rrc_setup_sr": apply(rrc_setup_sr).tolist(),
        "erab_setup_sr": apply(erab_setup_sr).tolist(),
        "erab_drop_rate": apply(erab_drop_rate).tolist(),
        # Mobility
        "ho_intra_sr": apply(ho_intra_sr).tolist(),
        "ho_inter_sr": apply(ho_inter_sr).tolist(),
        "ho_attempts": apply(ho_attempts).tolist(),
    }

    if cell.name.startswith("4G_"):
        # LTE-only columns
        data.update({
            "volte_traffic_erl": apply(volte_traffic_erl).tolist(),
            "volte_cssr": apply(volte_cssr).tolist(),
            "volte_drop_rate": apply(volte_drop_rate).tolist(),
            "srvcc_ratio": apply(srvcc_ratio).tolist(),
            # NR columns as NaN for LTE
            "ss_rsrp_avg": [np.nan] * hours,
            "ul_bler": [np.nan] * hours,
            "sgnb_addition_sr": [np.nan] * hours,
            "scg_drop_rate": [np.nan] * hours,
            "ue_tx_power_avg_dbm": [np.nan] * hours,
        })
    else:
        # NR-only columns
        data.update({
            "ss_rsrp_avg": apply(ss_rsrp_avg).tolist(),
            "ul_bler": apply(ul_bler).tolist(),
            "sgnb_addition_sr": apply(sgnb_addition_sr).tolist(),
            "scg_drop_rate": apply(scg_drop_rate).tolist(),
            "ue_tx_power_avg_dbm": apply(ue_tx_power_avg_dbm).tolist(),
            # LTE columns as NaN for NR
            "volte_traffic_erl": [np.nan] * hours,
            "volte_cssr": [np.nan] * hours,
            "volte_drop_rate": [np.nan] * hours,
            "srvcc_ratio": [np.nan] * hours,
        })

    return pd.DataFrame(data)


def generate_all_dataframes(config: GeneratorConfig) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Pure function: generate DataFrames for all cells, no pymongo.

    Returns (kpis_lte_df, kpis_nr_df).
    """
    rng = np.random.default_rng(config.seed)
    sites, all_cells = generate_topology(seed=config.seed)
    validate_topology(sites, all_cells)

    lte_docs: List[Dict] = []
    nr_docs: List[Dict] = []
    for site in sites.values():
        for cell in site.cells_lte:
            cell_seed = (config.seed + zlib.crc32(cell.name.encode())) % 2**31
            df = generate_kpi_series(cell, seed=cell_seed)
            df["site"] = cell.site
            df["area_type"] = cell.area_type
            df["duplex_mode"] = cell.duplex_mode
            df["tech"] = "lte"
            lte_docs.extend(df.to_dict("records"))
        for cell in site.cells_nr:
            cell_seed = (config.seed + zlib.crc32(cell.name.encode())) % 2**31
            df = generate_kpi_series(cell, seed=cell_seed)
            df["site"] = cell.site
            df["area_type"] = cell.area_type
            df["duplex_mode"] = cell.duplex_mode
            df["tech"] = "nr"
            nr_docs.extend(df.to_dict("records"))

    kpis_lte_df = pd.DataFrame(lte_docs)
    kpis_nr_df = pd.DataFrame(nr_docs)
    return kpis_lte_df, kpis_nr_df


def generate_dataset(config: GeneratorConfig, mongo_client) -> Dict:
    """Generate full dataset and insert into MongoDB time-series collections."""
    from pymongo import MongoClient as _MC
    assert isinstance(mongo_client, _MC)

    kpis_lte_df, kpis_nr_df = generate_all_dataframes(config)

    sites, all_cells = generate_topology(seed=config.seed)

    dataset_record = {
        "dataset_id": config.dataset_id,
        "seed": config.seed,
        "created_at": datetime.now(),
        "scenario_config": config.scenarios[0].dict() if config.scenarios else {},
        "counts": {
            "sites": len(sites),
            "lte_cells": len(kpis_lte_df["cell_name"].unique()) if len(kpis_lte_df) else 0,
            "nr_cells": len(kpis_nr_df["cell_name"].unique()) if len(kpis_nr_df) else 0,
        },
        "date_range": {
            "start": (datetime.now() + timedelta(hours=21)).isoformat(),
            "end": (datetime.now() + timedelta(hours=1029)).isoformat(),
        },
    }
    mongo_client[config.dataset_id].insert_one(dataset_record)

    lte_collection = mongo_client[config.dataset_id].collection("kpis_lte")
    nr_collection = mongo_client[config.dataset_id].collection("kpis_nr")

    lte_docs: List[Dict] = kpis_lte_df.to_dict("records")
    nr_docs: List[Dict] = kpis_nr_df.to_dict("records")

    lte_collection.insert_many(lte_docs)
    nr_collection.insert_many(nr_docs)

    return {
        "dataset_id": config.dataset_id,
        "lte_docs": len(lte_docs),
        "nr_docs": len(nr_docs),
        "status": "generated",
    }
