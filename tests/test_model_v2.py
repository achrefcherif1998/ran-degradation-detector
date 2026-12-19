"""The second traffic and noise model (docs/M7_PROTOCOL.md section 4 and amendment 1).

Simulator checks only, on seeds 1-3. Nothing here computes a feature or runs a detector.
"""
import zlib
from datetime import date
from typing import Any, Dict

import numpy as np
import pandas as pd
import pytest

from ran_sim import model_v2
from ran_sim.generator import (
    GLITCH_SENTINEL,
    calendar_factors,
    generate_ho_relations,
    generate_kpi_series,
)
from ran_sim.injectors import build_injections
from ran_sim.scenarios import DatasetSpec, ScenarioFile
from ran_sim.topology import _load_topology_config, generate_topology

SEEDS = [1, 2, 3]
AREA = _load_topology_config()["area_params"]


def v1_shape(area: str) -> np.ndarray:
    return np.array([AREA[area]["diurnal_shape"].get(h, 0.8) for h in range(24)])


def cell_seed(seed: int, name: str) -> int:
    return (seed + zlib.crc32(name.encode())) % 2**31


def spec(seed: int, model: str, scenarios=()) -> ScenarioFile:
    return ScenarioFile.model_validate({
        "dataset": {"id": "t", "seed": seed, "start": date(2024, 6, 3), "model": model},
        "scenarios": list(scenarios),
    })


@pytest.fixture(scope="module")
def datasets():
    """Healthy series of every cell for seeds 1-3, under both models."""
    out = {}
    for seed in SEEDS:
        _, cells = generate_topology(seed)
        out[seed] = {
            c.name: (c, generate_kpi_series(c, seed=cell_seed(seed, c.name), day_seed=seed),
                     generate_kpi_series(c, seed=cell_seed(seed, c.name), day_seed=seed, model="v2"))
            for c in cells
        }
    return out


def frames(datasets, model: int):
    return [(c, pair[model - 1]) for per in datasets.values() for c, *pair in per.values()]


def kpi_values(df: pd.DataFrame) -> pd.DataFrame:
    return df.drop(columns=["ts", "meta"])


# --- the model switch ---

def test_model_defaults_to_v1_and_stays_out_of_a_v1_dump() -> None:
    plain = DatasetSpec(id="t", seed=1, start=date(2024, 6, 3))
    assert plain.model == "v1" and "model" not in plain.model_dump()
    assert DatasetSpec(id="t", seed=1, start=date(2024, 6, 3), model="v2").model_dump()["model"] == "v2"


def test_injections_pass_the_model_to_every_cell_only_for_v2() -> None:
    _, cells = generate_topology(1)
    assert build_injections(spec(1, "v1"), cells).hooks == {}
    hooks = build_injections(spec(1, "v2"), cells).hooks
    assert set(hooks) == {c.name for c in cells} and all(h["model"] == "v2" for h in hooks.values())


def test_v1_series_are_the_same_with_the_default_and_explicit_model() -> None:
    _, cells = generate_topology(1)
    pd.testing.assert_frame_equal(
        generate_kpi_series(cells[0], seed=5, day_seed=1),
        generate_kpi_series(cells[0], seed=5, day_seed=1, model="v1"),
    )


# --- daily shape, noise, day factor ---

@pytest.mark.parametrize("area", sorted(AREA))
def test_daily_shape_has_the_v1_mean_and_two_weekday_peaks(area: str) -> None:
    weekday, weekend = model_v2.day_profiles(v1_shape(area), shift=0.0)
    for profile in (weekday, weekend):
        assert profile.mean() == pytest.approx(v1_shape(area).mean(), rel=1e-6)
    peaks = [h for h in range(24) if weekday[h] > weekday[h - 1] and weekday[h] >= weekday[(h + 1) % 24]]
    assert len(peaks) == 2 and abs(peaks[0] - 11) <= 1 and abs(peaks[1] - 21) <= 1
    assert int(weekend.argmax()) == 19


def test_phase_shift_is_within_two_hours_stable_and_differs_between_cells() -> None:
    shifts = [model_v2.phase_shift(1, f"4G_cell_{i}") for i in range(200)]
    assert -2 <= min(shifts) < -1.5 and 1.5 < max(shifts) <= 2
    assert model_v2.phase_shift(1, "4G_cell_7") == shifts[7] != model_v2.phase_shift(2, "4G_cell_7")


def test_weekend_days_use_the_weekend_shape() -> None:
    profile = model_v2.daily_shape(v1_shape("urban"), 1, "4G_cell_1", 24 * 14).reshape(14, 24)
    np.testing.assert_array_equal(profile[0], profile[4])
    np.testing.assert_array_equal(profile[5], profile[13])
    assert not np.allclose(profile[0], profile[5])


def test_t_noise_has_unit_variance_and_heavy_tails() -> None:
    x = model_v2.t_noise(np.random.default_rng(0), 400_000)
    assert x.std() == pytest.approx(1.0, rel=0.05)
    assert (np.abs(x) > 4).mean() > 10 * 6.3e-5  # a normal's share beyond 4 standard deviations


def test_ar1_noise_is_autocorrelated_with_unit_variance() -> None:
    x = model_v2.ar1_t(np.random.default_rng(0), 400_000)
    assert x.std() == pytest.approx(1.0, rel=0.05)
    assert np.corrcoef(x[1:], x[:-1])[0, 1] == pytest.approx(0.6, abs=0.03)


def test_day_factor_is_wider_in_v2() -> None:
    days = 24 * 3000
    v1 = calendar_factors("urban", 7, days, weekend=False)[::24]
    v2 = calendar_factors("urban", 7, days, weekend=False, model="v2")[::24]
    assert v1.std() == pytest.approx(0.03, rel=0.1) and v2.std() == pytest.approx(0.06, rel=0.1)
    assert v2.min() >= 0.8 and v2.max() <= 1.2


# --- counted rates and handover attempts ---

def test_counted_rates_are_binomial_and_noisier_in_quiet_cells() -> None:
    rng = np.random.default_rng(0)
    p = np.full(100_000, 0.9)
    quiet = model_v2.counted(rng, p, np.full(p.size, 2.0), 2)
    busy = model_v2.counted(rng, p, np.full(p.size, 200.0), 2)
    for rates in (quiet, busy):
        assert rates.mean() == pytest.approx(0.9, abs=0.005) and rates.min() >= 0 and rates.max() <= 1
    assert quiet.std() > 5 * busy.std()


def test_a_cell_with_no_users_still_gets_one_attempt() -> None:
    rates = model_v2.counted(np.random.default_rng(0), np.full(1000, 0.5), np.zeros(1000), 4)
    assert set(np.unique(rates)) == {0.0, 1.0}


def test_handover_attempts_follow_users(datasets) -> None:
    for _, df in frames(datasets, 2)[::20]:
        ok = df[(df["ho_attempts"] != GLITCH_SENTINEL) & df["ho_attempts"].notna()]
        assert ok["ho_attempts"].mean() == pytest.approx(ok["rrc_users_avg"].mean(), rel=0.05)


def test_relations_draw_from_the_smooth_probability() -> None:
    _, cells = generate_topology(1)
    by_name = {c.name: c for c in cells}
    cell = next(c for c in cells if c.name.startswith("4G_") and c.neighbors)
    df = generate_kpi_series(cell, seed=9, day_seed=1, model="v2")
    rel = generate_ho_relations(cell, by_name, df, 9, hooks={"model": "v2"})  # type: ignore[dict-item]
    real = rel[rel["attempts"] != GLITCH_SENTINEL]
    assert (real["successes"] <= real["attempts"]).all() and (real["successes"] >= 0).all()
    assert 0.975 < real["successes"].sum() / real["attempts"].sum() < 0.995
    smooth = df.attrs["ho_smooth"]
    for rates in (smooth.intra, smooth.inter):
        assert np.nanmin(rates) >= 0.9 - 1e-9  # not the counted column, which reaches far lower


def test_series_still_concatenate() -> None:
    _, cells = generate_topology(1)
    two = [generate_kpi_series(c, seed=1, day_seed=1, model="v2").drop(columns=["meta"]) for c in cells[:2]]
    assert len(pd.concat(two, ignore_index=True)) == 2016


# --- simulator sanity on seeds 1-3 (amendment 1) ---

LIMITS = {
    "rsrp_avg": (-120, -50), "sinr_dl_avg": (-20, 30), "sinr_ul_pusch": (-20, 30),
    "ul_interference_dbm": (-120, -70), "cqi_avg": (0, 15), "prb_util_dl": (0, 100),
    "prb_util_ul": (0, 100), "rrc_users_avg": (0, 500), "rrc_users_max": (0, 500),
}
RATES = [
    "rrc_setup_sr", "erab_setup_sr", "erab_drop_rate", "volte_cssr", "volte_drop_rate",
    "ho_intra_sr", "ho_inter_sr", "sgnb_addition_sr", "scg_drop_rate", "ul_bler",
]


def check_values(df: pd.DataFrame, v1: pd.DataFrame) -> None:
    values, reference = kpi_values(df), kpi_values(v1)
    # v2 also carries attempt counts (Milestone 8, tests/test_attempt_columns.py); compare what v1 has.
    assert all(c.endswith("_att") for c in values.columns.difference(reference.columns))
    values = values[list(reference.columns)]
    np.testing.assert_array_equal(values.isna().to_numpy(), reference.isna().to_numpy())
    glitched = (reference == GLITCH_SENTINEL).all(axis=1)
    np.testing.assert_array_equal((values == GLITCH_SENTINEL).to_numpy(),
                                  np.repeat(glitched.to_numpy()[:, None], values.shape[1], axis=1))
    real = values[~glitched].dropna()
    assert np.isfinite(real.to_numpy(dtype=float)).all()
    assert (real.drop(columns=[c for c in real if "rsrp" in c or "sinr" in c or "dbm" in c])
            >= 0).all(axis=None)
    for name, (low, high) in LIMITS.items():
        if name in real:
            assert real[name].between(low, high).all(), name
    for name in RATES:
        if name in real:
            assert real[name].between(0, 1).all(), name


def test_healthy_v2_values_are_possible(datasets) -> None:
    for per in datasets.values():
        for _, v1, v2 in per.values():
            check_values(v2, v1)
    missing = pd.concat([df["prb_util_dl"] for _, df in frames(datasets, 2)]).isna().mean()
    assert missing == pytest.approx(0.005, rel=0.1)


def test_injected_v2_values_are_possible() -> None:
    """The strongest arm B parameters of every injector that changes a KPI."""
    for seed in SEEDS:
        _, cells = generate_topology(seed)
        lte = [c for c in cells if c.name.startswith("4G_")]
        events = [
            ("coverage_hole", lte[0].name, {"duration_days": 8, "extra_downtilt_deg": 7.0, "rsrp_loss_db": 12.0}),
            ("step_change", lte[1].name, {"duration_days": 8, "tx_power_offset_db": -10.0}),
            ("congestion", lte[2].name, {"duration_days": 14, "ramp_days": 2, "peak_multiplier": 2.2}),
        ]
        scenarios = [{"id": f"e{i}", "type": kind, "target": {"cells": [name]}, "start_day": 25,
                      "params": params} for i, (kind, name, params) in enumerate(events)]
        hooks: Dict[str, Dict[str, Any]] = {
            m: dict(build_injections(spec(seed, m, scenarios), cells).hooks) for m in ("v1", "v2")
        }
        for name in hooks["v1"]:
            cell = next(c for c in cells if c.name == name)
            check_values(*[generate_kpi_series(cell, seed=cell_seed(seed, name), day_seed=seed,
                                               **hooks[m].get(name, {})) for m in ("v2", "v1")])


def test_spec_correlations_hold_in_v2(datasets) -> None:
    correlations, ratios = [], []
    for _, df in frames(datasets, 2):
        ok = df[kpi_values(df).notna().all(axis=1) & (df["prb_util_dl"] != GLITCH_SENTINEL)]
        correlations.append(ok["prb_util_dl"].corr(ok["sinr_dl_avg"]))
        ratios.append((ok["user_ul_tput_mbps"] / ok["user_dl_tput_mbps"]).median())
    assert -0.5 <= np.median(correlations) <= -0.2
    assert 0.15 <= np.median(ratios) <= 0.35
