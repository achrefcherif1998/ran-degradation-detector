from datetime import datetime
from typing import Dict

import numpy as np
import pandas as pd
from pydantic import BaseModel


# Physical parameters per area type (loaded from config/topology.yaml)
class PhysicalParams(BaseModel):
    rsrp_base: float  # dBm
    rsrp_std: float   # dB
    sinr_base: float  # dB
    sinr_std: float   # dB
    noise_floor_base: float  # dBm
    noise_floor_std: float   # dB
    load_factor: float  # 0-1 multiplier for PRB utilization
    diurnal_shape: Dict[int, float]  # hour -> multiplier (0-23)
    tdd_load_multiplier: float = 2.0  # TDD carries more traffic
    coastal_interference_factor: float = 3.0  # dB boost for facing_sea cells

class CellLatent(BaseModel):
    cell_id: int
    site_id: int
    tech: str  # "lte" or "nr"
    duplex_mode: str  # "FDD" or "TDD"
    band: str
    area_type: str
    facing_sea: bool
    distance_to_coast_km: float

    rsrp_mu: float
    rsrp_sigma: float
    sinr_mu: float
    sinr_sigma: float
    noise_floor_mu: float
    noise_floor_sigma: float
    base_load: float  # Expected average load (0-1)
    diurnal_mult: np.ndarray  # Hourly multipliers (length 1008)

    prb_capacity_dl: float = 75  # PRBs used at 100% load
    prb_capacity_ul: float = 75

    def generate_kpi_series(self, seed: int, hours: int = 1008) -> pd.DataFrame:
        """Generate hourly KPIs from latent variables"""
        rng = np.random.default_rng(seed)

        timestamps = pd.date_range(
            start=datetime.now(), periods=hours, freq='H'
        )

        # Diurnal modulation
        diurnal_profile = self.diurnal_mult * np.random.normal(1, 0.05, hours)
        diurnal_profile = np.clip(diurnal_profile, 0.5, 2.0)

        # User count (Poisson around base load)
        base_users = self.base_load * 100  # users per PRB equivalent
        user_counts = (base_users * diurnal_profile * self.diurnal_mult).astype(int)
        user_counts = np.maximum(user_counts, 0)
        user_counts = np.minimum(user_counts, 500)

        # Path loss drift
        path_loss_drift = rng.normal(0, 0.02 * np.arange(hours))

        # RSRP with path loss
        rsrp = self.rsrp_mu + rng.normal(0, self.rsrp_sigma, hours) + path_loss_drift
        rsrp = np.clip(rsrp, -120, -50)

        # UL noise floor (coastal adjustment)
        noise_floor = self.noise_floor_mu + rng.normal(0, self.noise_floor_sigma, hours)
        if self.facing_sea:
            noise_floor += rng.normal(0, self.coastal_interference_factor, hours)
        noise_floor = np.clip(noise_floor, -120, -70)

        # SINR calculations
        sinr_ul = rsrp - noise_floor
        sinr_ul = np.clip(sinr_ul, -20, 30)

        sinr_dl = self.sinr_mu + rng.normal(0, self.sinr_sigma, hours) + path_loss_drift
        sinr_dl = np.clip(sinr_dl, -20, 30)

        # CQI from SINR (monotonic)
        cqi_dl = 1 + (sinr_dl - (-10)) / 2
        cqi_dl = np.clip(np.round(cqi_dl), 0, 15)

        # PRB utilization
        prb_util_dl = np.minimum(user_counts / self.prb_capacity_dl * 100, 100)
        prb_util_ul = np.minimum(user_counts / self.prb_capacity_ul * 100, 100)

        # Throughput (GB per hour)
        dl_tput = user_counts * (sinr_dl / 10) * (prb_util_dl / 100) * 1.5
        ul_tput = user_counts * (sinr_ul / 10) * (prb_util_ul / 100) * 0.8

        # RRC users (slightly higher than instantaneous)
        rrc_users = np.maximum(user_counts - rng.integers(0, 20, hours), 0)

        # MCS from CQI
        mcs_dl = np.round(cqi_dl * 0.8)
        mcs_dl = np.clip(mcs_dl, 0, 15)

        df = pd.DataFrame({
            "ts": timestamps,
            "meta": [{"dataset_id": "", "cell_name": ""}] * hours,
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

# Load area parameters from config
try:
    from config import topology as topology_config
    AREA_PARAMS = topology_config["area_params"]
except Exception:
    # Fallback for testing
    AREA_PARAMS = {
        "urban": PhysicalParams(rsrp_base=45, rsrp_std=8, sinr_base=15, sinr_std=5, noise_floor_base=-95, noise_floor_std=5, load_factor=0.8, diurnal_shape={0:0.8,6:1.2,12:0.8,18:1.0,24:0.8}),
        "suburban": PhysicalParams(rsrp_base=50, rsrp_std=6, sinr_base=18, sinr_std=4, noise_floor_base=-100, noise_floor_std=4, load_factor=0.6, diurnal_shape={0:0.7,6:1.3,12:0.7,18:1.1,24:0.7}),
        "rural": PhysicalParams(rsrp_base=55, rsrp_std=5, sinr_base=20, sinr_std=3, noise_floor_base=-105, noise_floor_std=3, load_factor=0.4, diurnal_shape={0:0.6,6:1.4,12:0.6,18:1.2,24:0.6}),
        "coastal": PhysicalParams(rsrp_base=48, rsrp_std=7, sinr_base=14, sinr_std=5, noise_floor_base=-92, noise_floor_std=6, load_factor=0.7, diurnal_shape={0:0.9,6:1.1,12:0.9,18:1.0,24:0.9}),
    }
