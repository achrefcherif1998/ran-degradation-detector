import zlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd
from pymongo import MongoClient
from scipy.signal import lfilter

from .models import CellConfig, GeneratorConfig
from .topology import create_latent_parameters, generate_topology, validate_topology

# Fraction of hourly samples to mark missing
MISSING_SAMPLE_RATE = 0.005
# Fraction of hourly counter glitches (implausible sentinel values)
GLITCH_RATE = 0.002

# 1 Mbps sustained for one hour = 3600 Mbit = 0.45 GB
MBPS_TO_GB_PER_HOUR = 3600 / 8 / 1000

# LTE-only KPI columns
LTE_ONLY_COLS = [
    "volte_traffic_erl", "volte_cssr", "volte_drop_rate", "srvcc_ratio",
    "erab_setup_sr", "erab_drop_rate", "rrc_setup_sr",
]

# NR-only KPI columns
NR_ONLY_COLS = [
    "ss_rsrp_avg", "ul_bler", "sgnb_addition_sr", "scg_drop_rate", "ue_tx_power_avg_dbm",
]


def generate_kpi_series(
    cell: CellConfig,
    seed: int,
    hours: int = 1008,
    *,
    rsrp_offset_db: float | np.ndarray = 0.0,
    load_multiplier: float | np.ndarray = 1.0,
) -> pd.DataFrame:
    """Generate hourly KPIs from latent variables for one cell.

    All KPIs derive from shared physical latent variables (path loss drift,
    RSRP, SINR, noise floor, load, diurnal shape) so relationships between KPIs
    are physically plausible rather than independently sampled.

    Reliability KPIs (drop/failure rates) rise mildly with low SINR, low RSRP
    margin and high load, but stay low in healthy conditions so injectors can
    push them into degraded territory.

    Injection hooks (scalar or one value per hour); the defaults give a healthy cell.
    They do not change the random draws, so a run is directly comparable to the
    healthy run with the same cell and seed.

    - rsrp_offset_db: added to path loss (negative = coverage loss). Propagates to
      DL and UL SINR, CQI, UL MCS, throughput and the reliability KPIs.
    - load_multiplier: scales offered load. Propagates to users, PRB utilization,
      volume and per-user throughput.
    """
    params = create_latent_parameters(cell, seed)
    rng = np.random.default_rng(seed)

    timestamps = pd.date_range(start="2024-01-01", periods=hours, freq="h")

    # --- Latent variables ---
    # Base diurnal: night low (~0.6), busy hour high (~1.4)
    base_diurnal = params["diurnal_mult"]
    # Per-hour noise: small so diurnal shape stays realistic
    diurnal_profile = base_diurnal * rng.normal(1, 0.03, hours)
    diurnal_profile = np.clip(diurnal_profile, 0.2, 2.5)

    # TDD capacity layer carries more traffic than FDD
    tdd_mult = params.get("tdd_load_multiplier", 2.0) if cell.duplex_mode == "TDD" else 1.0

    # Per-cell load heterogeneity factor (clipped normal around 1.0; a lognormal tail
    # is too long to hold p90 60-70% and p99 < 85% at the same time).
    # Spreads busy-hour PRB utilization across cells so p10/p50/p90 differ.
    # Keyed by cell name as well as seed, so cells sharing a seed still differ.
    spread_rng = np.random.default_rng([seed, zlib.crc32(cell.name.encode())])
    cell_load_spread = float(np.clip(spread_rng.normal(1.0, params["cell_load_sigma"]), 0.3, 1.9))

    # user_scale is calibrated per area type in config/topology.yaml against the
    # cross-cell busy-hour PRB targets (p10 20-25%, p50 40-45%, p90 60-70%).
    base_users = params["base_load"] * params["user_scale"] * tdd_mult * cell_load_spread
    user_counts = np.clip(
        base_users * diurnal_profile * load_multiplier, 0, 500
    ).astype(int)

    # Slow, mean-reverting path loss variation (AR(1), stationary std 2 dB). A healthy
    # cell must look the same in the warm-up and in the window where faults are injected.
    phi = 0.9
    drift_std = 2.0
    innovations = rng.normal(0, np.sqrt(1 - phi**2), hours)
    innovations[0] = rng.normal(0, 1)
    path_loss_drift = drift_std * lfilter([1.0], [1.0, -phi], innovations)
    path_loss = path_loss_drift + rsrp_offset_db
    rsrp = np.clip(
        params["rsrp_mu"]
        + rng.normal(0, params["rsrp_sigma"], hours)
        + path_loss,
        -120,
        -50,
    )

    # DL interference as latent variable. Not wired into any KPI yet; the draw is kept
    # so the random stream stays stable.
    dl_interference = np.clip(  # noqa: F841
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
        params["sinr_mu"] + rng.normal(0, params["sinr_sigma"] * 0.5, hours) + path_loss * 0.5,
        -20,
        30,
    )

    # CQI from DL SINR (monotonic mapping)
    # cqi_avg is an hourly average of CQI reports, so it is not an integer.
    cqi_dl = np.clip(1 + (sinr_dl - (-10)) / 2, 0, 15)

    # PRB utilization: base_load * diurnal scaled to realistic range
    # Target busy-hour: p10 20-25%, median 40-45%, p90 60-70%, p99 < 85%
    # PRB capacity: B40 (40 MHz) = 150 PRBs, B20/B3/B1/n28 (20 MHz) = 75 PRBs
    prb_capacity_dl = 150 if cell.band in ("B40", "B38", "n78") else 75
    prb_util_dl = np.clip(user_counts / prb_capacity_dl * 100, 0, 100)
    ul_load_ratio = np.clip(rng.normal(0.55, 0.06, hours), 0.3, 0.8)
    prb_util_ul = prb_util_dl * ul_load_ratio

    # Two different throughputs:
    #   cell throughput = peak * SE_factor(SINR) * PRB_util     -> rises with load, gives volume
    #   user throughput = peak * SE_factor(SINR) * free share   -> falls with load
    # SE_factor maps SINR (dB) to a 0..1 fraction of peak spectral efficiency. The free
    # share is a processor-sharing approximation, floored so a full cell still serves users.
    bandwidth_mhz = 40.0 if cell.band in ("B40", "B38", "n78") else 20.0
    peak_se_bps_hz = 4.0
    cell_peak_mbps = bandwidth_mhz * peak_se_bps_hz
    dl_link_mbps = cell_peak_mbps * np.clip((sinr_dl + 5.0) / 25.0, 0.05, 1.0)
    ul_link_mbps = cell_peak_mbps * np.clip((sinr_ul + 5.0) / 25.0, 0.05, 1.0)
    dl_cell_mbps = dl_link_mbps * prb_util_dl / 100
    ul_cell_mbps = ul_link_mbps * prb_util_ul / 100
    dl_tput_mbps = dl_link_mbps * np.maximum(1 - prb_util_dl / 100, 0.05)
    ul_tput_mbps = ul_link_mbps * np.maximum(1 - prb_util_ul / 100, 0.05)

    rrc_users_avg = np.maximum(user_counts - rng.integers(0, 20, hours), 0)
    rrc_users_max = user_counts

    # UL MCS index (0-28) follows UL link quality.
    ul_mcs = np.clip(np.round((sinr_ul + 6.0) * 0.8), 0, 28)

    # --- Reliability KPIs with load/SINR/RSRP dependency ---
    # Healthy baseline targets:
    #   erab_drop_rate  median ~0.35%, p95 < 1%
    #   volte_drop_rate median ~0.4%, p95 < 1.5%
    #   volte_cssr      median ~99.6%, p5 > 99%
    #   rrc_setup_sr    median ~99.7%
    #   erab_setup_sr   median ~99.7%
    #   ho_intra_sr     median ~99.0%
    #
    # Dependency: drop rates rise when SINR < 10 dB, RSRP < -95 dBm, or load > 70%

    sinr_low_mask = (sinr_dl < 10).astype(float)
    rsrp_low_mask = (rsrp < -95).astype(float)
    load_high_mask = (prb_util_dl > 70).astype(float)
    stress = np.clip(sinr_low_mask + rsrp_low_mask + load_high_mask, 0, 3)

    # ERAB drop rate: beta base ~0.4%, boosted by stress
    erab_drop_base = rng.beta(3, 50, hours) * 0.04  # median ~0.4%
    erab_drop_rate = np.clip(erab_drop_base * (1 + stress * 0.5), 0.0, 0.05)

    # VoLTE drop rate: beta base ~0.4%, boosted by stress
    volte_drop_base = rng.beta(3, 60, hours) * 0.06  # median ~0.4%
    volte_drop_rate = np.clip(volte_drop_base * (1 + stress * 0.6), 0.0, 0.05)

    # VoLTE CSSR: high ~99.6%, slightly reduced by stress
    volte_cssr = np.clip(0.996 + rng.normal(0, 0.002, hours) - stress * 0.002, 0.9, 1.0)

    # RRC setup SR: high ~99.7%, reduced by stress
    rrc_setup_sr = np.clip(0.997 + rng.normal(0, 0.002, hours) - stress * 0.003, 0.9, 1.0)

    # ERAB setup SR: high ~99.7%, reduced by stress
    erab_setup_sr = np.clip(0.997 + rng.normal(0, 0.002, hours) - stress * 0.002, 0.9, 1.0)

    # HO intra SR: high ~99.0%, reduced by stress
    ho_intra_sr = np.clip(0.990 + rng.normal(0, 0.005, hours) - stress * 0.005, 0.9, 1.0)
    ho_inter_sr = np.clip(0.985 + rng.normal(0, 0.005, hours) - stress * 0.005, 0.9, 1.0)
    ho_attempts = rng.integers(0, 100, hours)

    # VoLTE KPIs (LTE only)
    volte_traffic_erl = np.clip(rrc_users_avg * 0.3 * rng.beta(2, 2, hours), 0, 500)
    srvcc_ratio = np.clip(rng.beta(5, 1, hours) * 0.1, 0.0, 0.1)

    # NR-specific metrics
    ul_bler = np.clip(rng.beta(2, 200, hours) * 0.02 + stress * 0.01, 0.0, 0.1)
    sgnb_addition_sr = np.clip(0.99 + rng.normal(0, 0.003, hours) - stress * 0.004, 0.9, 1.0)
    scg_drop_rate = np.clip(rng.beta(2, 100, hours) * 0.01 + stress * 0.005, 0.0, 0.05)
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
        "dl_volume_gb": apply(dl_cell_mbps * MBPS_TO_GB_PER_HOUR).tolist(),
        "ul_volume_gb": apply(ul_cell_mbps * MBPS_TO_GB_PER_HOUR).tolist(),
        "user_dl_tput_mbps": apply(dl_tput_mbps).tolist(),
        "user_ul_tput_mbps": apply(ul_tput_mbps).tolist(),
        "ul_mcs_avg": apply(ul_mcs).tolist(),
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


def _kpi_documents(df: pd.DataFrame, dataset_id: str) -> List[Dict[str, Any]]:
    """Time-series documents: ts, meta and the cell's KPI fields. Missing values are omitted."""
    kpis = df.drop(columns=["site", "area_type", "duplex_mode", "tech"])
    docs: List[Dict[str, Any]] = []
    for record in kpis.to_dict("records"):
        doc: Dict[str, Any] = {
            "ts": record.pop("ts").to_pydatetime(),
            "meta": {"dataset_id": dataset_id, "cell_name": record.pop("meta")["cell_name"]},
        }
        doc.update({str(k): v for k, v in record.items() if pd.notna(v)})
        docs.append(doc)
    return docs


def generate_dataset(
    config: GeneratorConfig, mongo_client: MongoClient, database: str = "ran"
) -> Dict[str, Any]:
    """Generate a full dataset and insert it into MongoDB (layout: docs/SPEC.md section 4)."""
    db = mongo_client[database]
    existing = set(db.list_collection_names())
    for name in ("kpis_lte", "kpis_nr"):
        if name not in existing:
            db.create_collection(
                name, timeseries={"timeField": "ts", "metaField": "meta", "granularity": "hours"}
            )

    kpis_lte_df, kpis_nr_df = generate_all_dataframes(config)
    sites, all_cells = generate_topology(seed=config.seed)

    counts = {"sites": len(sites)}
    doc_counts = {}
    for tech, prefix, df in (("lte", "4G_", kpis_lte_df), ("nr", "5G_", kpis_nr_df)):
        cells = [c for c in all_cells if c.name.startswith(prefix)]
        cell_docs = []
        for cell in cells:
            doc = cell.model_dump(exclude={"name", "site"}, exclude_none=True)
            cell_docs.append(
                {"dataset_id": config.dataset_id, "cell_name": cell.name, "site_name": cell.site,
                 **doc}
            )
        db[f"cells_{tech}"].insert_many(cell_docs)
        kpi_docs = _kpi_documents(df, config.dataset_id)
        db[f"kpis_{tech}"].insert_many(kpi_docs, ordered=False)
        counts[f"{tech}_cells"] = len(cells)
        doc_counts[tech] = len(kpi_docs)

    # Written last: a dataset record means its cells and KPIs are all present.
    timestamps = pd.concat([kpis_lte_df["ts"], kpis_nr_df["ts"]])
    db.datasets.insert_one({
        "dataset_id": config.dataset_id,
        "seed": config.seed,
        "created_at": datetime.now(timezone.utc),
        "scenario_config": config.scenarios[0].model_dump() if config.scenarios else {},
        "counts": counts,
        "date_range": {
            "start": timestamps.min().to_pydatetime(),
            "end": timestamps.max().to_pydatetime(),
        },
    })

    return {
        "dataset_id": config.dataset_id,
        "lte_docs": doc_counts["lte"],
        "nr_docs": doc_counts["nr"],
        "status": "generated",
    }
