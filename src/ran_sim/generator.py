import zlib
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from pymongo import MongoClient
from scipy.signal import lfilter

from . import model_v2
from .change_log import build_change_log
from .handover import handover_class, pair_weights
from .injectors import Injections, build_injections
from .models import CellConfig, GeneratorConfig, TopologyConfig
from .scenarios import ScenarioFile
from .seeds import check_dataset_seed
from .topology import (
    _load_topology_config,
    create_latent_parameters,
    generate_topology,
    validate_topology,
)

# Fraction of hourly samples to mark missing
MISSING_SAMPLE_RATE = 0.005
# Fraction of hourly counter glitches. Every KPI in a glitched hour is set to the sentinel,
# which is outside the valid range of all of them (including dB and dBm values).
GLITCH_RATE = 0.002
GLITCH_SENTINEL = -9999.0

# Peak UL link rate relative to DL, calibrated so that median user UL throughput is
# about a quarter of DL.
UL_PEAK_FACTOR = 0.21

# NR uplink power control. The average UE aims for a nominal power set by the cell's usual path
# loss, raises it by OPEN_LOOP_ALPHA per dB of extra path loss (fractional compensation) and by
# CLOSED_LOOP_GAIN per dB of UL noise above the cell's usual floor, and cannot exceed the UE
# maximum (power class 3). Demand beyond the maximum shows up as UL BLER.
UE_MAX_POWER_DBM = 23.0
OPEN_LOOP_ALPHA = 0.8
CLOSED_LOOP_GAIN = 0.8
UE_POWER_KNEE_DB = 1.0
UL_BLER_PER_DB_SHORT = 0.004
# Added SgNB addition failures and SCG drops per dB of coverage loss.
SGNB_FAILURE_PER_DB = 0.003
SCG_DROPS_PER_DB = 0.0006

# Target within-cell correlation between DL PRB utilization and DL SINR: a busy cell
# sits among busy neighbours, so inter-cell interference rises with load.
DL_SINR_LOAD_CORRELATION = -0.30

class DatasetConflictError(ValueError):
    """A dataset with the same id but a different configuration already exists."""


# 1 Mbps sustained for one hour = 3600 Mbit = 0.45 GB
MBPS_TO_GB_PER_HOUR = 3600 / 8 / 1000

# KPI columns that exist for one technology only
LTE_ONLY_COLS = [
    "rsrp_avg", "erab_setup_sr", "erab_drop_rate",
    "volte_traffic_erl", "volte_cssr", "volte_drop_rate", "srvcc_ratio",
]
NR_ONLY_COLS = [
    "ss_rsrp_avg", "ul_bler", "sgnb_addition_sr", "scg_drop_rate", "ue_tx_power_avg_dbm",
]


def calendar_factors(
    area_type: str, day_seed: int, hours: int, *, weekend: bool = True, model: str = "v1"
) -> np.ndarray:
    """Hourly load multiplier shared by all cells of an area type.

    A small random factor per day (same for every cell in the area), times the area's
    configured weekend factor on Saturdays and Sundays. Hour 0 is a Monday.
    """
    cfg = _load_topology_config()["area_params"][area_type]
    days = -(-hours // 24)
    rng = np.random.default_rng([day_seed, zlib.crc32(area_type.encode())])
    sigma, clip = cfg["day_variation_sigma"], (0.9, 1.1)
    if model == "v2":
        sigma, clip = model_v2.DAY_SIGMA, model_v2.DAY_CLIP
    daily = np.clip(rng.normal(1.0, sigma, days), *clip)
    if weekend:
        daily[np.arange(days) % 7 >= 5] *= cfg["weekend_factor"]
    return np.repeat(daily, 24)[:hours]


def _sinr_response(sinr_db: np.ndarray, *, floor: float, span: float, midpoint: float) -> np.ndarray:
    """Failure ratio that rises smoothly from `floor` towards `floor + span` as SINR falls."""
    return floor + span / (1 + np.exp((sinr_db - midpoint) / 4))


def generate_kpi_series(
    cell: CellConfig,
    seed: int,
    hours: int = 1008,
    *,
    day_seed: int | None = None,
    start: date | str = "2024-01-01",
    ul_noise_offset_db: float | np.ndarray = 0.0,
    rsrp_offset_db: float | np.ndarray = 0.0,
    load_multiplier: float | np.ndarray = 1.0,
    tx_power_offset_db: float | np.ndarray = 0.0,
    bandwidth_factor: float | np.ndarray = 1.0,
    ho_intra_failure: float | np.ndarray = 0.0,
    ho_inter_failure: float | np.ndarray = 0.0,
    model: str = "v1",
    ingredients: Sequence[str] = (),
    noise_scale: float = 1.0,
    missing_rate: float = MISSING_SAMPLE_RATE,
) -> pd.DataFrame:
    """Generate hourly KPIs from latent variables for one cell.

    All KPIs derive from shared physical latent variables (path loss drift,
    RSRP, SINR, noise floor, load, diurnal shape) so relationships between KPIs
    are physically plausible rather than independently sampled.

    Reliability KPIs (drop/failure rates) rise mildly with low SINR, low RSRP
    margin and high load, but stay low in healthy conditions so injectors can
    push them into degraded territory.

    day_seed selects the day-level load variation shared by all cells of an area; pass
    the dataset seed. It defaults to `seed`.

    Injection hooks (scalar or one value per hour); the defaults give a healthy cell.
    They do not change the random draws, so a run is directly comparable to the
    healthy run with the same cell and seed.

    - rsrp_offset_db: added to path loss (negative = coverage loss). Propagates to
      DL and UL SINR, CQI, UL MCS, throughput and the reliability KPIs.
    - ul_noise_offset_db: added to the UL noise floor (positive = more interference).
      Propagates to UL SINR, UL MCS, UL user throughput, UL volume and, on NR, UL BLER.
    - load_multiplier: scales offered load. Propagates to users, PRB utilization,
      volume and per-user throughput.
    - tx_power_offset_db: change in DL transmit power. Propagates to RSRP, DL SINR and
      what depends on them. Unlike rsrp_offset_db it does not touch the uplink.
    - bandwidth_factor: scales PRB capacity and peak link rates.
    - ho_intra_failure / ho_inter_failure: added handover failure probability.
    """
    params = create_latent_parameters(cell, seed)
    rng = np.random.default_rng(seed)

    timestamps = pd.date_range(start=start, periods=hours, freq="h")
    # `v2` draws from its own generator: the `v1` stream below is consumed either way.
    on = model_v2.switched_on(model, ingredients)
    extra = np.random.default_rng([seed, zlib.crc32(cell.name.encode()), 22])

    # --- Latent variables ---
    # Base diurnal: night low (~0.6), busy hour high (~1.4)
    base_diurnal = params["diurnal_mult"]
    # Per-hour noise: small so diurnal shape stays realistic
    load_sigma = 0.03 * noise_scale
    load_noise = rng.normal(1, load_sigma, hours)
    if "load_shape" in on:
        base_diurnal = model_v2.daily_shape(
            base_diurnal[:24], seed if day_seed is None else day_seed, cell.name, hours
        )

    def correlated() -> Optional[np.ndarray]:
        """Unit noise for load and the UL noise floor, where an ingredient changes it."""
        if "ar1" in on:
            return (model_v2.ar1_t if "t_noise" in on else model_v2.ar1_gaussian)(extra, hours)
        return model_v2.t_noise(extra, hours) if "t_noise" in on else None

    changed = correlated()
    if changed is not None:
        load_noise = 1 + load_sigma * changed
    diurnal_profile = base_diurnal[:hours] * load_noise
    diurnal_profile = np.clip(diurnal_profile, 0.2, 2.5)
    if day_seed is not None:
        check_dataset_seed(day_seed)
    calendar = calendar_factors(
        cell.area_type, seed if day_seed is None else day_seed, hours,
        model="v2" if "day_factor" in on else "v1",
    )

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
        base_users * diurnal_profile * calendar * load_multiplier, 0, 500
    ).astype(int)

    # Slow, mean-reverting path loss variation (AR(1), stationary std 2 dB). A healthy
    # cell must look the same in the warm-up and in the window where faults are injected.
    phi = 0.9
    drift_std = 2.0
    innovations = rng.normal(0, np.sqrt(1 - phi**2), hours)
    innovations[0] = rng.normal(0, 1)
    path_loss_drift = drift_std * lfilter([1.0], [1.0, -phi], innovations)
    path_loss = path_loss_drift + rsrp_offset_db
    # The uplink sees path loss only; the reported (DL) RSRP also sees transmit power.
    rsrp_sigma = params["rsrp_sigma"] * noise_scale
    rsrp_noise = rng.normal(0, rsrp_sigma, hours)
    if "t_noise" in on:
        rsrp_noise = rsrp_sigma * model_v2.t_noise(extra, hours)
    rsrp_path = params["rsrp_mu"] + rsrp_noise + path_loss
    rsrp = np.clip(rsrp_path + tx_power_offset_db, -120, -50)

    # DL interference as latent variable. Not wired into any KPI yet; the draw is kept
    # so the random stream stays stable.
    dl_interference = np.clip(  # noqa: F841
        params["noise_floor_mu"] - rng.normal(5, 3, hours),
        -120,
        -70,
    )

    floor_sigma = params["noise_floor_sigma"] * noise_scale
    floor_noise = rng.normal(0, floor_sigma, hours)
    changed = correlated()
    if changed is not None:
        floor_noise = floor_sigma * changed
    noise_floor = np.clip(
        params["noise_floor_mu"]
        + floor_noise
        + ul_noise_offset_db,
        -120,
        -70,
    )
    # No ducting here: the healthy baseline must not depend on facing_sea. Duct
    # interference is added only by the Milestone 2 injector, on TDD cells.
    # PRB capacity: B40 (40 MHz) = 150 PRBs, B20/B3/B1/n28 (20 MHz) = 75 PRBs
    prb_capacity_dl = 150 if cell.band in ("B40", "B38", "n78") else 75
    prb_util_dl = np.clip(user_counts / (prb_capacity_dl * bandwidth_factor) * 100, 0, 100)

    # DL SINR loss from inter-cell interference, linear in PRB utilization. The slope is
    # set from the cell's healthy load profile (never from load_multiplier), so that the
    # within-cell correlation lands near DL_SINR_LOAD_CORRELATION for quiet and busy cells.
    healthy_prb = np.clip(base_users * base_diurnal[:hours] * calendar / prb_capacity_dl * 100, 0, 100)
    sinr_noise_std = params["sinr_sigma"] * 0.5
    other_sinr_std = np.hypot(sinr_noise_std, drift_std * 0.5)
    r = DL_SINR_LOAD_CORRELATION
    db_per_prb = -r / np.sqrt(1 - r**2) * other_sinr_std / max(float(healthy_prb.std()), 1.0)

    sinr_ul = np.clip(np.clip(rsrp_path, -120, -50) - noise_floor, -20, 30)
    dl_sigma = sinr_noise_std * noise_scale
    dl_noise = rng.normal(0, dl_sigma, hours)
    if "t_noise" in on:
        dl_noise = dl_sigma * model_v2.t_noise(extra, hours)
    sinr_dl = np.clip(
        params["sinr_mu"]
        + dl_noise
        + (path_loss + tx_power_offset_db) * 0.5
        - db_per_prb * (prb_util_dl - healthy_prb.mean()),
        -20,
        30,
    )

    # CQI from DL SINR (monotonic mapping)
    # cqi_avg is an hourly average of CQI reports, so it is not an integer.
    cqi_dl = np.clip(1 + (sinr_dl - (-10)) / 2, 0, 15)

    # PRB utilization: base_load * diurnal scaled to realistic range
    # Target busy-hour: p10 20-25%, median 40-45%, p90 60-70%, p99 < 85%
    # PRB capacity: B40 (40 MHz) = 150 PRBs, B20/B3/B1/n28 (20 MHz) = 75 PRBs
    ul_load_ratio = np.clip(rng.normal(0.55, 0.06, hours), 0.3, 0.8)
    prb_util_ul = prb_util_dl * ul_load_ratio

    # Two different throughputs:
    #   cell throughput = peak * SE_factor(SINR) * PRB_util     -> rises with load, gives volume
    #   user throughput = peak * SE_factor(SINR) * free share   -> falls with load
    # SE_factor maps SINR (dB) to a 0..1 fraction of peak spectral efficiency. The free
    # share is a processor-sharing approximation, floored so a full cell still serves users.
    bandwidth_mhz = 40.0 if cell.band in ("B40", "B38", "n78") else 20.0
    peak_se_bps_hz = 4.0
    cell_peak_mbps = bandwidth_mhz * bandwidth_factor * peak_se_bps_hz
    dl_link_mbps = cell_peak_mbps * np.clip((sinr_dl + 5.0) / 25.0, 0.05, 1.0)
    ul_link_mbps = cell_peak_mbps * UL_PEAK_FACTOR * np.clip((sinr_ul + 5.0) / 25.0, 0.05, 1.0)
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
    ho_intra_sr = (
        np.clip(0.990 + rng.normal(0, 0.005, hours) - stress * 0.005, 0.9, 1.0) - ho_intra_failure
    )
    ho_inter_sr = (
        np.clip(0.985 + rng.normal(0, 0.005, hours) - stress * 0.005, 0.9, 1.0) - ho_inter_failure
    )
    ho_attempts = rng.integers(0, 100, hours)

    # VoLTE KPIs (LTE only)
    volte_traffic_erl = np.clip(rrc_users_avg * 0.3 * rng.beta(2, 2, hours), 0, 500)
    srvcc_ratio = np.clip(rng.beta(5, 1, hours) * 0.1, 0.0, 0.1)

    # NR-specific metrics
    # UL BLER follows UL SINR and SCG drops follow DL SINR, both along a logistic curve with
    # no threshold. The square root damps the multiplicative hour-to-hour noise.
    bler_noise = np.sqrt(rng.beta(2, 200, hours) / (2 / 202))
    ul_bler = np.clip(_sinr_response(sinr_ul, floor=0.001, span=0.02, midpoint=3) * bler_noise, 0.0, 0.1)
    sgnb_addition_sr = np.clip(0.99 + rng.normal(0, 0.003, hours) - stress * 0.004, 0.9, 1.0)
    scg_noise = np.sqrt(rng.beta(2, 100, hours) / (2 / 102))
    scg_drop_rate = np.clip(_sinr_response(sinr_dl, floor=0.0005, span=0.01, midpoint=5) * scg_noise, 0.0, 0.05)
    # One standard normal per hour of UE mix noise, from the draw this column has always used.
    ue_mix = (rng.normal(20, 3, hours) - 20) / 3
    nominal_dbm = np.clip(10 + 0.5 * (-90 - params["rsrp_mu"]), 6, 13)
    slow_demand = nominal_dbm - OPEN_LOOP_ALPHA * path_loss
    demand = (
        slow_demand + CLOSED_LOOP_GAIN * (noise_floor - params["noise_floor_mu"]) + 0.8 * ue_mix
    )
    # Soft minimum of demand and the maximum: the hourly average over UEs, some of which cap first.
    ue_tx_power_avg_dbm = UE_MAX_POWER_DBM - UE_POWER_KNEE_DB * np.logaddexp(
        0.0, (UE_MAX_POWER_DBM - demand) / UE_POWER_KNEE_DB
    )
    # The shortfall is taken without hour-to-hour noise: only a sustained excess costs BLER.
    shortfall_db = np.maximum(
        slow_demand + CLOSED_LOOP_GAIN * ul_noise_offset_db - UE_MAX_POWER_DBM, 0.0
    )
    ul_bler = np.clip(ul_bler + UL_BLER_PER_DB_SHORT * shortfall_db, 0.0, 0.1)
    coverage_loss_db = np.maximum(-np.asarray(rsrp_offset_db, dtype=float), 0.0)
    sgnb_addition_sr = np.clip(sgnb_addition_sr - SGNB_FAILURE_PER_DB * coverage_loss_db, 0.0, 1.0)
    scg_drop_rate = np.clip(scg_drop_rate + SCG_DROPS_PER_DB * coverage_loss_db, 0.0, 0.05)
    ss_rsrp_avg = rsrp + rng.normal(-2, 1, hours)

    # --- Missing samples (~0.5%) and counter glitches (~0.2%) ---
    # Use the same RNG so missing/glitch are reproducible per seed
    missing_mask = rng.random(hours) < missing_rate
    glitch_mask = rng.random(hours) < GLITCH_RATE

    smooth_ho = None
    attempts: Dict[str, np.ndarray] = {}
    if "counted" in on:
        users = rrc_users_avg.astype(float)
        ho_attempts = extra.poisson(users)
        smooth_ho = model_v2.SmoothRates(intra=ho_intra_sr.copy(), inter=ho_inter_sr.copy())
        rates = {
            "rrc_setup_sr": rrc_setup_sr, "erab_setup_sr": erab_setup_sr,
            "erab_drop_rate": erab_drop_rate, "volte_cssr": volte_cssr,
            "volte_drop_rate": volte_drop_rate, "ho_intra_sr": ho_intra_sr,
            "ho_inter_sr": ho_inter_sr, "sgnb_addition_sr": sgnb_addition_sr,
            "scg_drop_rate": scg_drop_rate,
        }
        for name, p in rates.items():
            rates[name], attempts[name] = model_v2.counted_with_attempts(extra, p, users, model_v2.ATTEMPTS_PER_USER[name])
        rrc_setup_sr, erab_setup_sr = rates["rrc_setup_sr"], rates["erab_setup_sr"]
        erab_drop_rate, scg_drop_rate = rates["erab_drop_rate"], rates["scg_drop_rate"]
        volte_cssr, volte_drop_rate = rates["volte_cssr"], rates["volte_drop_rate"]
        ho_intra_sr, ho_inter_sr = rates["ho_intra_sr"], rates["ho_inter_sr"]
        sgnb_addition_sr = rates["sgnb_addition_sr"]

    def apply(arr: np.ndarray) -> np.ndarray:
        result = arr.astype(float).copy()
        result[missing_mask] = np.nan
        result[glitch_mask] = GLITCH_SENTINEL
        return result

    is_lte = cell.name.startswith("4G_")
    kpis: Dict[str, np.ndarray] = {}
    if is_lte:
        kpis["rsrp_avg"] = rsrp
    else:
        kpis["ss_rsrp_avg"] = ss_rsrp_avg
    kpis.update({
        "sinr_dl_avg": sinr_dl,
        "sinr_ul_pusch": sinr_ul,
        "ul_interference_dbm": noise_floor,
        "cqi_avg": cqi_dl,
        "prb_util_dl": prb_util_dl,
        "prb_util_ul": prb_util_ul,
        "rrc_users_avg": rrc_users_avg,
        "rrc_users_max": rrc_users_max,
        "dl_volume_gb": dl_cell_mbps * MBPS_TO_GB_PER_HOUR,
        "ul_volume_gb": ul_cell_mbps * MBPS_TO_GB_PER_HOUR,
        "user_dl_tput_mbps": dl_tput_mbps,
        "user_ul_tput_mbps": ul_tput_mbps,
        "ul_mcs_avg": ul_mcs,
        "rrc_setup_sr": rrc_setup_sr,
        "ho_intra_sr": ho_intra_sr,
        "ho_inter_sr": ho_inter_sr,
        "ho_attempts": ho_attempts,
    })
    if is_lte:
        kpis.update({
            "erab_setup_sr": erab_setup_sr,
            "erab_drop_rate": erab_drop_rate,
            "volte_traffic_erl": volte_traffic_erl,
            "volte_cssr": volte_cssr,
            "volte_drop_rate": volte_drop_rate,
            "srvcc_ratio": srvcc_ratio,
        })
    else:
        kpis.update({
            "ul_bler": ul_bler,
            "sgnb_addition_sr": sgnb_addition_sr,
            "scg_drop_rate": scg_drop_rate,
            "ue_tx_power_avg_dbm": ue_tx_power_avg_dbm,
        })
    # Attempt counts of the counted rates (docs/M8_PLAN.md), after every column that was there before.
    kpis.update({f"{name}_att": n for name, n in attempts.items() if name in kpis})

    data: Dict[str, Any] = {
        "ts": timestamps,
        "meta": [{"dataset_id": "", "cell_name": cell.name}] * hours,
        **{name: apply(values) for name, values in kpis.items()},
    }

    frame = pd.DataFrame(data)
    if smooth_ho is not None:
        frame.attrs["ho_smooth"] = smooth_ho
    return frame


def generate_ho_relations(
    cell: CellConfig,
    by_name: Mapping[str, CellConfig],
    df: pd.DataFrame,
    seed: int,
    *,
    hooks: Mapping[str, np.ndarray] | None = None,
    pair_failure: Mapping[str, np.ndarray] | None = None,
) -> pd.DataFrame:
    """Hourly attempts and successes for each of the cell's neighbour relations.

    `df` is the cell's series from generate_kpi_series and `hooks` the hooks it was generated
    with. Attempts split the cell's ho_attempts; a pair succeeds at the cell's healthy success
    rate for that handover class, minus the pair's own entry in `pair_failure`.
    """
    hooks = hooks or {}
    pair_failure = pair_failure or {}
    attempts_raw = df["ho_attempts"].to_numpy()
    present = ~np.isnan(attempts_raw)
    glitched = attempts_raw == GLITCH_SENTINEL
    total = np.where(present & ~glitched, attempts_raw, 0).astype(int)
    split_rng = np.random.default_rng([seed, zlib.crc32(b"ho_split")])
    split = split_rng.multinomial(total, pair_weights(cell))

    frames = []
    for j, name in enumerate(cell.neighbors):
        cls = handover_class(cell, by_name[name])
        # In `v2` the column is a counted rate; relations draw from the probability behind it.
        observed = (
            getattr(df.attrs["ho_smooth"], cls)
            if "counted" in model_v2.switched_on(str(hooks.get("model", "v1")), tuple(hooks.get("ingredients", ())))
            else df[f"ho_{cls}_sr"].to_numpy()
        )
        healthy_sr = observed + hooks.get(f"ho_{cls}_failure", 0.0)
        sr = healthy_sr - pair_failure.get(name, 0.0)
        sr = np.clip(np.where(present & ~glitched, sr, 1.0), 0.0, 1.0)
        # One stream per pair, so a failure on one pair leaves the other pairs' draws alone.
        rng = np.random.default_rng([seed, zlib.crc32(name.encode())])
        attempts = split[:, j].astype(float)
        successes = rng.binomial(split[:, j], sr).astype(float)
        attempts[glitched] = GLITCH_SENTINEL
        successes[glitched] = GLITCH_SENTINEL
        frames.append(pd.DataFrame({
            "ts": df["ts"].to_numpy()[present],
            "neighbor": name,
            "attempts": attempts[present],
            "successes": successes[present],
        }))
    return pd.concat(frames, ignore_index=True)


def generate_all_dataframes(
    config: GeneratorConfig,
    *,
    start: date | str = "2024-01-01",
    hooks: Mapping[str, Mapping[str, np.ndarray]] | None = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Pure function: generate DataFrames for all cells, no pymongo.

    Returns (kpis_lte_df, kpis_nr_df). `hooks` maps a cell name to the injection keyword
    arguments for that cell; cells without an entry are generated healthy.
    """
    hooks = hooks or {}
    sites, all_cells = generate_topology(seed=config.seed)
    validate_topology(sites, all_cells)

    lte_docs: List[Dict] = []
    nr_docs: List[Dict] = []
    for site in sites.values():
        for cell in site.cells_lte:
            cell_seed = (config.seed + zlib.crc32(cell.name.encode())) % 2**31
            df = generate_kpi_series(
                cell, seed=cell_seed, day_seed=config.seed, start=start,
                **hooks.get(cell.name, {}),  # type: ignore[arg-type]
            )
            df["site"] = cell.site
            df["area_type"] = cell.area_type
            df["duplex_mode"] = cell.duplex_mode
            df["tech"] = "lte"
            lte_docs.extend(df.to_dict("records"))
        for cell in site.cells_nr:
            cell_seed = (config.seed + zlib.crc32(cell.name.encode())) % 2**31
            df = generate_kpi_series(
                cell, seed=cell_seed, day_seed=config.seed, start=start,
                **hooks.get(cell.name, {}),  # type: ignore[arg-type]
            )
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


def _insert_ho_relations(
    collection: Any,
    dataset_id: str,
    seed: int,
    lte_df: pd.DataFrame,
    by_name: Mapping[str, CellConfig],
    injections: Injections,
) -> int:
    """Generate and insert the neighbour-relation counters, one cell at a time."""
    total = 0
    for name, df in lte_df.groupby(lte_df["meta"].str["cell_name"], sort=False):
        relations = generate_ho_relations(
            by_name[name],
            by_name,
            df.reset_index(drop=True),
            (seed + zlib.crc32(name.encode())) % 2**31,
            hooks=injections.hooks.get(name),
            pair_failure=injections.ho_pairs.get(name),
        )
        docs = [
            {
                "ts": ts.to_pydatetime(),
                "meta": {"dataset_id": dataset_id, "cell_name": name, "neighbor": neighbor},
                "attempts": int(attempts),
                "successes": int(successes),
            }
            for ts, neighbor, attempts, successes in relations.itertuples(index=False)
        ]
        collection.insert_many(docs, ordered=False)
        total += len(docs)
    return total


def generate_dataset(
    spec: ScenarioFile, mongo_client: MongoClient, database: str = "ran"
) -> Dict[str, Any]:
    """Generate a dataset and insert it into MongoDB (layout: docs/SPEC.md section 4).

    Idempotent on `dataset.id`: if the dataset is already complete and was generated from
    the same configuration nothing is written; a different configuration is an error.
    """
    dataset_id = spec.dataset.id
    scenario_config = spec.model_dump(mode="json")
    db = mongo_client[database]

    existing_record = db.datasets.find_one({"dataset_id": dataset_id})
    if existing_record is not None:
        if existing_record["scenario_config"] != scenario_config:
            raise DatasetConflictError(
                f"dataset '{dataset_id}' already exists in '{database}' with a different "
                "configuration; change dataset.id or use another database"
            )
        return {"dataset_id": dataset_id, "status": "exists"}

    existing = set(db.list_collection_names())
    for name in ("kpis_lte", "kpis_nr", "ho_relations_lte"):
        if name not in existing:
            db.create_collection(
                name, timeseries={"timeField": "ts", "metaField": "meta", "granularity": "hours"}
            )

    # No dataset record, so anything stored under this id is left over from a failed run.
    for name in ("kpis_lte", "kpis_nr", "ho_relations_lte"):
        db[name].delete_many({"meta.dataset_id": dataset_id})
    for name in ("cells_lte", "cells_nr", "ground_truth", "change_log"):
        db[name].delete_many({"dataset_id": dataset_id})

    seed = spec.dataset.seed
    sites, all_cells = generate_topology(seed=seed)
    injections = build_injections(spec, all_cells)
    config = GeneratorConfig(
        topology=TopologyConfig(sites={}, area_params={}, scenarios=[]),
        scenarios=[],
        seed=seed,
        dataset_id=dataset_id,
    )
    kpis_lte_df, kpis_nr_df = generate_all_dataframes(
        config, start=spec.dataset.start, hooks=injections.hooks
    )

    counts = {"sites": len(sites)}
    doc_counts = {}
    for tech, prefix, df in (("lte", "4G_", kpis_lte_df), ("nr", "5G_", kpis_nr_df)):
        cells = [c for c in all_cells if c.name.startswith(prefix)]
        cell_docs = []
        for cell in cells:
            doc = cell.model_dump(exclude={"name", "site"}, exclude_none=True)
            cell_docs.append(
                {"dataset_id": dataset_id, "cell_name": cell.name, "site_name": cell.site, **doc}
            )
        db[f"cells_{tech}"].insert_many(cell_docs)
        kpi_docs = _kpi_documents(df, dataset_id)
        db[f"kpis_{tech}"].insert_many(kpi_docs, ordered=False)
        counts[f"{tech}_cells"] = len(cells)
        doc_counts[tech] = len(kpi_docs)

    _insert_ho_relations(
        db.ho_relations_lte, dataset_id, seed, kpis_lte_df,
        {c.name: c for c in all_cells}, injections,
    )

    # Copies, because insert_many adds an _id to the dicts it is given.
    if injections.ground_truth:
        db.ground_truth.insert_many([dict(r) for r in injections.ground_truth])
    change_log = build_change_log(spec.dataset, all_cells, injections.change_log)
    db.change_log.insert_many([dict(r) for r in change_log])

    # Written last: a dataset record means everything above is present.
    timestamps = pd.concat([kpis_lte_df["ts"], kpis_nr_df["ts"]])
    db.datasets.insert_one({
        "dataset_id": dataset_id,
        "seed": seed,
        "created_at": datetime.now(timezone.utc),
        "scenario_config": scenario_config,
        "counts": counts,
        "date_range": {
            "start": timestamps.min().to_pydatetime(),
            "end": timestamps.max().to_pydatetime(),
        },
    })

    return {
        "dataset_id": dataset_id,
        "lte_docs": doc_counts["lte"],
        "nr_docs": doc_counts["nr"],
        "ground_truth": len(injections.ground_truth),
        "change_log": len(change_log),
        "status": "generated",
    }
