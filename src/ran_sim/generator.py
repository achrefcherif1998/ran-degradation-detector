from datetime import datetime, timedelta
from typing import Dict

import numpy as np
import pandas as pd
from pymongo import MongoClient

from .models import GeneratorConfig
from .topology import create_latent_parameters, generate_topology, validate_topology


def generate_kpi_series(cell, seed: int, hours: int = 1008) -> pd.DataFrame:
    """Generate hourly KPIs from latent variables for one cell"""
    params = create_latent_parameters(cell, seed)
    rng = np.random.default_rng(seed)

    timestamps = pd.date_range(start=datetime.now(), periods=hours, freq='H')

    diurnal_profile = params["diurnal_mult"] * np.random.normal(1, 0.05, hours)
    diurnal_profile = np.clip(diurnal_profile, 0.5, 2.0)

    base_users = params["base_load"] * 100
    user_counts = np.clip(base_users * diurnal_profile * params["diurnal_mult"], 0, 500).astype(int)

    path_loss_drift = rng.normal(0, 0.02 * np.arange(hours))
    rsrp = np.clip(params["rsrp_mu"] + rng.normal(0, params["rsrp_sigma"], hours) + path_loss_drift, -120, -50)

    noise_floor = np.clip(params["noise_floor_mu"] + rng.normal(0, params["noise_floor_sigma"], hours), -120, -70)
    sinr_ul = np.clip(rsrp - noise_floor, -20, 30)
    sinr_dl = np.clip(params["sinr_mu"] + rng.normal(0, params["sinr_sigma"], hours) + path_loss_drift, -20, 30)

    cqi_dl = np.clip(np.round(1 + (sinr_dl - (-10)) / 2), 0, 15)

    prb_util_dl = np.minimum(user_counts / 75 * 100, 100)
    prb_util_ul = np.minimum(user_counts / 75 * 100, 100)

    dl_tput = user_counts * (sinr_dl / 10) * (prb_util_dl / 100) * 1.5
    ul_tput = user_counts * (sinr_ul / 10) * (prb_util_ul / 100) * 0.8

    rrc_users = np.maximum(user_counts - rng.integers(0, 20, hours), 0)
    mcs_dl = np.clip(np.round(cqi_dl * 0.8), 0, 15)

    df = pd.DataFrame({
        "ts": timestamps,
        "meta": [{"dataset_id": "", "cell_name": cell.name}] * hours,
        "rsrp_avg": rsrp,
        "sinr_dl_avg": sinr_dl,
        "sinr_ul_pusch": sinr_ul,
        "cqi_avg": cqi_dl,
        "prb_util_dl": prb_util_dl,
        "prb_util_ul": prb_util_ul,
        "rrc_users_avg": rrc_users,
        "rrc_users_max": user_counts,
        "dl_volume_gb": dl_tput / 8,
        "ul_volume_gb": ul_tput / 8,
        "ul_interference_dbm": noise_floor,
        "ul_mcs_avg": mcs_dl,
    })
    return df


def generate_dataset(config: GeneratorConfig, mongo_client: MongoClient) -> Dict:
    """Generate full dataset and insert into MongoDB"""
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
        }
    }
    mongo_client[config.dataset_id].insert_one(dataset_record)

    lte_collection = mongo_client[config.dataset_id].collection("kpis_lte")
    nr_collection = mongo_client[config.dataset_id].collection("kpis_nr")

    lte_docs = []
    nr_docs = []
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
