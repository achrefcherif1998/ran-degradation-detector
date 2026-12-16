"""UL BLER and SCG drop rate must respond smoothly to SINR, with no threshold jump."""
import numpy as np
import pandas as pd
import pytest

from ran_sim.generator import GLITCH_SENTINEL, generate_kpi_series
from ran_sim.topology import generate_topology

# (KPI, the SINR it is driven by)
DRIVERS = [("ul_bler", "sinr_ul_pusch"), ("scg_drop_rate", "sinr_dl_avg")]


@pytest.fixture(scope="module")
def sweep() -> pd.DataFrame:
    """NR cells generated over a wide range of path loss, to cover a wide range of SINR."""
    _, cells = generate_topology(seed=42)
    nr = [c for c in cells if c.name.startswith("5G_")][:12]
    frames = [
        generate_kpi_series(cell, seed=42, rsrp_offset_db=float(offset))
        for cell in nr
        for offset in range(-30, 16, 3)
    ]
    df = pd.concat(frames, ignore_index=True).drop(columns=["ts", "meta"])
    return df[df.notna().all(axis=1) & (df != GLITCH_SENTINEL).all(axis=1)]


def _binned_median(df: pd.DataFrame, kpi: str, sinr: str) -> pd.Series:
    grouped = df.groupby(np.floor(df[sinr]))[kpi]
    return grouped.median()[grouped.size() >= 400]


@pytest.mark.parametrize("kpi,sinr", DRIVERS)
def test_no_jump_between_adjacent_1db_bins(sweep: pd.DataFrame, kpi: str, sinr: str) -> None:
    medians = _binned_median(sweep, kpi, sinr)
    assert len(medians) >= 10
    assert medians.index.min() < 8 and medians.index.max() > 12, "sweep must straddle 10 dB"
    ratio = medians.to_numpy()[1:] / medians.to_numpy()[:-1]
    adjacent = np.diff(medians.index.to_numpy()) == 1
    assert np.maximum(ratio, 1 / ratio)[adjacent].max() < 1.5


@pytest.mark.parametrize("kpi,sinr", DRIVERS)
def test_worse_sinr_means_a_higher_rate(sweep: pd.DataFrame, kpi: str, sinr: str) -> None:
    medians = _binned_median(sweep, kpi, sinr)
    assert medians.iloc[:3].mean() > 2 * medians.iloc[-3:].mean()
    assert sweep[kpi].corr(sweep[sinr], method="spearman") < -0.3


@pytest.mark.parametrize("kpi,sinr", DRIVERS)
def test_stays_a_small_ratio(sweep: pd.DataFrame, kpi: str, sinr: str) -> None:
    assert sweep[kpi].between(0, 0.1).all()
