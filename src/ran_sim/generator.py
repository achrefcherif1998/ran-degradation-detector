from datetime import datetime, timedelta
from typing import Dict, List

import numpy as np
import pandas as pd
from pymongo import MongoClient

from .models import CellConfig, GeneratorConfig
from .topology import create_latent_parameters, generate_topology, validate_topology

# Fraction of hourly samples to mark missing
MISSING_SAMPLE_RATE = 0.005
# Fraction of hourly counter glitches (implausible spikes)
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


def generate_kpi_series(cell: CellConfig, seed: int, hours: int = 1008) -> pd.DataFrame:
    """Generate hourly KPIs from latent variables for one cell.

    All KPIs derive from shared physical latent variables (path loss drift,
    RSRP, SINR, noise floor, load, diurnal shape) so relationships between KPIs
    are physically plausible rather than independently sampled.
    """
    params = create_latent_parameters(cell, seed)
    rng = np.random.default_rng(seed)

    timestamps = pd.date_range(start=datetime.now(), periods=hours, freq="h")

    # --- Latent variables ---
    diurnal_profile = params["diurnal_mult"] * np.random.normal(1, 0.05, hours)
    diurnal_profile = np.clip(diurnal_profile, 0.5, 2.0)

    base_users = params["base_load"] * 100
    user_counts = np.clip(
        base_users * diurnal_profile * params["diurnal_mult"], 0, 500
    ).astype(int)

    path_loss_drift = rng.normal(0, 0.02 * np.arange(hours))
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
        params["sinr_mu"] + rng.normal(0, params["sinr_sigma"], hours) + path_loss_drift,
        -20,
        30,
    )

    # CQI from DL SINR (monotonic mapping)
    cqi_dl = np.clip(np.round(1 + (sinr_dl - (-10)) / 2), 0, 15)

    # PRB utilization and throughput from PRB capacity
    prb_util_dl = np.minimum(user_counts / 75 * 100, 100)
    prb_util_ul = np.minimum(user_counts / 75 * 100, 100)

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

    # --- Missing samples (~0.5%) ---
    missing_mask = rng.random(hours) < MISSING_SAMPLE_RATE

    # --- Counter glitches ---
    glitch_mask = rng.random(hours) < GLITCH_RATE

    def apply_missing_and_glitch(arr: np.ndarray) -> np.ndarray:
        result = arr.astype(float).copy()
        result[missing_mask] = np.nan
        glitch_idx = np.where(glitch_mask)[0]
        if len(glitch_idx) == 0:
            return result
        # Counter glitch: replace with implausible sentinel values
        # Rates/proportions (> 1): set to 1.5
        # dBm metrics (negative): set to 0 dBm (implausibly strong signal)
        # Positive metrics (counts/throughput): set to -1 (invalid negative)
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
    data = {
        "ts": timestamps,
        "meta": [{"dataset_id": "", "cell_name": cell.name}] * hours,
        "rsrp_avg": apply_missing_and_glitch(rsrp),
        "sinr_dl_avg": apply_missing_and_glitch(sinr_dl),
        "sinr_ul_pusch": apply_missing_and_glitch(sinr_ul),
        "ul_interference_dbm": apply_missing_and_glitch(noise_floor),
        "cqi_avg": apply_missing_and_glitch(cqi_dl),
        "prb_util_dl": apply_missing_and_glitch(prb_util_dl),
        "prb_util_ul": apply_missing_and_glitch(prb_util_ul),
        "rrc_users_avg": apply_missing_and_glitch(rrc_users_avg),
        "rrc_users_max": apply_missing_and_glitch(rrc_users_max),
        "dl_volume_gb": apply_missing_and_glitch(dl_tput_mbps / 8),
        "ul_volume_gb": apply_missing_and_glitch(ul_tput_mbps / 8),
        "user_dl_tput_mbps": apply_missing_and_glitch(dl_tput_mbps),
        "user_ul_tput_mbps": apply_missing_and_glitch(ul_tput_mbps),
        "ul_mcs_avg": apply_missing_and_glitch(mcs_dl),
        # Accessibility / retainability
        "rrc_setup_sr": apply_missing_and_glitch(rrc_setup_sr),
        "erab_setup_sr": apply_missing_and_glitch(erab_setup_sr),
        "erab_drop_rate": apply_missing_and_glitch(erab_drop_rate),
        # Mobility
        "ho_intra_sr": apply_missing_and_glitch(ho_intra_sr),
        "ho_inter_sr": apply_missing_and_glitch(ho_inter_sr),
        "ho_attempts": apply_missing_and_glitch(ho_attempts),
    }

    if cell.name.startswith("4G_"):
        # LTE-only columns
        data.update({
            "volte_traffic_erl": apply_missing_and_glitch(volte_traffic_erl),
            "volte_cssr": apply_missing_and_glitch(volte_cssr),
            "volte_drop_rate": apply_missing_and_glitch(volte_drop_rate),
            "srvcc_ratio": apply_missing_and_glitch(srvcc_ratio),
            # NR columns as NaN for LTE
            "ss_rsrp_avg": np.full(hours, np.nan),
            "ul_bler": np.full(hours, np.nan),
            "sgnb_addition_sr": np.full(hours, np.nan),
            "scg_drop_rate": np.full(hours, np.nan),
            "ue_tx_power_avg_dbm": np.full(hours, np.nan),
        })
    else:
        # NR-only columns
        data.update({
            "ss_rsrp_avg": apply_missing_and_glitch(ss_rsrp_avg),
            "ul_bler": apply_missing_and_glitch(ul_bler),
            "sgnb_addition_sr": apply_missing_and_glitch(sgnb_addition_sr),
            "scg_drop_rate": apply_missing_and_glitch(scg_drop_rate),
            "ue_tx_power_avg_dbm": apply_missing_and_glitch(ue_tx_power_avg_dbm),
            # LTE columns as NaN for NR
            "volte_traffic_erl": np.full(hours, np.nan),
            "volte_cssr": np.full(hours, np.nan),
            "volte_drop_rate": np.full(hours, np.nan),
            "srvcc_ratio": np.full(hours, np.nan),
        })

    return pd.DataFrame(data)


def generate_dataset(config: GeneratorConfig, mongo_client: MongoClient) -> Dict:
    """Generate full dataset and insert into MongoDB time-series collections."""
    rng = np.random.default_rng(config.seed)
    sites, all_cells = generate_topology(seed=config.seed)
    validate_topology(sites, all_cells)

    dataset_record = {
        "dataset_id": config.dataset_id,
        "seed": config.seed,
        "created_at": datetime.now(),
        "scenario_config": config.scenarios[0].dict() if config.scenarios else {},
        "counts": {
            "sites": len(sites),
            "lte_cells": sum(len(s.cells_lte) for s in sites.values()),
            "nr_cells": sum(len(s.cells_nr) for s in sites.values()),
        },
        "date_range": {
            "start": (datetime.now() + timedelta(hours=21)).isoformat(),
            "end": (datetime.now() + timedelta(hours=1029)).isoformat(),
        },
    }
    mongo_client[config.dataset_id].insert_one(dataset_record)

    lte_collection = mongo_client[config.dataset_id].collection("kpis_lte")
    nr_collection = mongo_client[config.dataset_id].collection("kpis_nr")

    lte_docs: List[Dict] = []
    nr_docs: List[Dict] = []
    for site in sites.values():
        for cell in site.cells_lte:
            df = generate_kpi_series(cell, seed=config.seed + hash(cell.name))
            lte_docs.extend(df.to_dict("records"))
        for cell in site.cells_nr:
            df = generate_kpi_series(cell, seed=config.seed + hash(cell.name))
            nr_docs.extend(df.to_dict("records"))

    lte_collection.insert_many(lte_docs)
    nr_collection.insert_many(nr_docs)

    return {
        "dataset_id": config.dataset_id,
        "lte_docs": len(lte_docs),
        "nr_docs": len(nr_docs),
        "status": "generated",
    }
