"""Weekly load pattern, load-dependent SINR, UL/DL ratio, glitches, per-technology columns."""
import numpy as np
import pandas as pd
import pytest

from ran_sim import generator as gen
from ran_sim.generator import GLITCH_SENTINEL, calendar_factors, generate_kpi_series
from ran_sim.topology import _load_topology_config, generate_topology

_, CELLS = generate_topology(seed=42)
LTE = [c for c in CELLS if c.name.startswith("4G_")]
NR = [c for c in CELLS if c.name.startswith("5G_")]
AREAS = ["urban", "suburban", "rural", "coastal"]
CONFIG = _load_topology_config()["area_params"]


@pytest.fixture(scope="module")
def frames():
    return {c.name: generate_kpi_series(c, seed=1000 + i, day_seed=42) for i, c in enumerate(CELLS)}


def _valid(df):
    kpis = df.drop(columns=["ts", "meta"])
    return df[kpis.notna().all(axis=1) & (kpis != GLITCH_SENTINEL).all(axis=1)]


# --- item 3: weekday/weekend and shared day-level variation ---

@pytest.mark.parametrize("area", AREAS)
def test_weekend_load_differs_by_configured_factor(area):
    cells = [c for c in LTE if c.area_type == area]
    ratios = []
    for cell in cells:
        df = _valid(generate_kpi_series(cell, seed=11, day_seed=7))
        day = df["ts"].dt.day_of_year - 1
        shared = calendar_factors(area, day_seed=7, hours=1008, weekend=False)[df.index]
        load = df["prb_util_dl"] / shared  # take out the day-level noise
        weekend = df["ts"].dt.day_of_week >= 5
        ratios.append(load[weekend].mean() / load[~weekend].mean())
        assert day.nunique() == 42
    expected = CONFIG[area]["weekend_factor"]
    assert np.median(ratios) == pytest.approx(expected, rel=0.03)


@pytest.mark.parametrize("area", AREAS)
def test_configured_weekend_factor_is_not_neutral(area):
    assert abs(CONFIG[area]["weekend_factor"] - 1) >= 0.05


def test_day_variation_is_small_and_constant_within_a_day():
    f = calendar_factors("urban", day_seed=7, hours=1008, weekend=False).reshape(42, 24)
    assert (f == f[:, :1]).all()
    assert 0.01 < f[:, 0].std() < 0.06


def test_day_variation_is_shared_within_an_area_and_differs_between_areas():
    a = calendar_factors("urban", day_seed=7, hours=1008)
    np.testing.assert_array_equal(a, calendar_factors("urban", day_seed=7, hours=1008))
    b = calendar_factors("rural", day_seed=7, hours=1008, weekend=False)
    assert not np.allclose(calendar_factors("urban", day_seed=7, hours=1008, weekend=False), b)


def test_two_cells_in_one_area_see_the_same_day_effects():
    """Different cells and cell seeds, same day_seed: daily load deviations correlate."""
    cells = [c for c in LTE if c.area_type == "suburban"][:16]

    def daily(day_seed):
        out = []
        for i, cell in enumerate(cells):
            df = _valid(generate_kpi_series(cell, seed=300 + i, day_seed=day_seed))
            d = df.groupby(df["ts"].dt.date)["prb_util_dl"].mean()
            weekday = pd.to_datetime(d.index).day_of_week < 5
            out.append((d[weekday] / d[weekday].mean()).to_numpy())
        return np.corrcoef(out)[np.triu_indices(len(cells), 1)].mean()

    assert daily(day_seed=7) > 0.5


# --- item 4: DL SINR vs load, UL/DL throughput ---

def test_dl_sinr_falls_with_prb_utilization(frames):
    corr = np.array([
        _valid(df)["prb_util_dl"].corr(_valid(df)["sinr_dl_avg"]) for df in frames.values()
    ])
    assert -0.5 <= np.median(corr) <= -0.2
    in_band = ((corr >= -0.5) & (corr <= -0.2)).mean()
    assert in_band >= 0.95, f"{in_band:.0%} of cells in band; range {corr.min():.2f} {corr.max():.2f}"


def test_user_ul_throughput_is_15_to_35_percent_of_dl(frames):
    ratios = []
    for df in frames.values():
        v = _valid(df)
        ratios.append((v["user_ul_tput_mbps"] / v["user_dl_tput_mbps"]).median())
    assert 0.15 <= np.median(ratios) <= 0.35, f"median UL/DL {np.median(ratios):.2f}"


# --- item 5: glitch sentinel ---

def test_glitch_sentinel_is_far_outside_every_kpi_range():
    assert GLITCH_SENTINEL <= -9999


def test_glitched_rows_carry_the_sentinel_in_every_kpi(frames):
    glitched = 0
    for df in frames.values():
        is_sentinel = df.drop(columns=["ts", "meta"]) == GLITCH_SENTINEL
        rows = is_sentinel.any(axis=1)
        assert is_sentinel[rows].all(axis=None)
        glitched += int(rows.sum())
    assert glitched > 0


def test_glitch_and_missing_rates_pooled(frames):
    pooled = pd.concat([df["prb_util_dl"] for df in frames.values()])
    assert (pooled == GLITCH_SENTINEL).mean() == pytest.approx(gen.GLITCH_RATE, rel=0.2)
    assert pooled.isna().mean() == pytest.approx(gen.MISSING_SAMPLE_RATE, rel=0.2)


def test_no_old_sentinels(frames):
    for df in frames.values():
        kpis = df.drop(columns=["ts", "meta"])
        real = kpis[kpis != GLITCH_SENTINEL]
        assert not (real["prb_util_dl"] < 0).any()
        for col in [c for c in kpis if c.endswith(("_sr", "_rate", "_cssr"))]:
            assert not (real[col] > 1).any(), col


# --- item 6: per-technology columns ---

@pytest.mark.parametrize("cell", [LTE[0], LTE[-1]], ids=["fdd", "tdd"])
def test_lte_columns(cell):
    cols = set(generate_kpi_series(cell, seed=1).columns)
    assert {"rsrp_avg", "erab_drop_rate", "erab_setup_sr", "volte_cssr"} <= cols
    assert not cols & set(gen.NR_ONLY_COLS)


@pytest.mark.parametrize("cell", [NR[0], NR[-1]], ids=["fdd", "tdd"])
def test_nr_columns(cell):
    cols = set(generate_kpi_series(cell, seed=1).columns)
    assert "ss_rsrp_avg" in cols and "rsrp_avg" not in cols
    assert not {c for c in cols if c.startswith(("erab_", "volte_", "srvcc"))}


def test_no_all_empty_columns(frames):
    for name, df in frames.items():
        assert list(df.columns[df.isna().all()]) == [], name
