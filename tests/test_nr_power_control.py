"""NR uplink power control (Milestone 5b): open loop, closed loop, the UE cap, and BLER beyond it."""
import numpy as np
import pytest

from ran_sim import generator
from ran_sim.generator import UE_MAX_POWER_DBM, generate_kpi_series
from ran_sim.topology import generate_topology

HOURS = 1008


@pytest.fixture(scope="module")
def cell():
    _, cells = generate_topology(seed=7)
    return next(c for c in cells if c.name.startswith("5G_") and c.band == "n78")


def run(cell, **hooks):
    df = generate_kpi_series(cell, seed=11, **hooks)
    ok = df["ue_tx_power_avg_dbm"].notna() & (df["ue_tx_power_avg_dbm"] != generator.GLITCH_SENTINEL)
    return df[ok]


def mean_power(cell, **hooks):
    return float(run(cell, **hooks)["ue_tx_power_avg_dbm"].mean())


def test_open_loop_power_rises_with_path_loss(cell):
    rise = mean_power(cell, rsrp_offset_db=-4.0) - mean_power(cell)
    assert rise == pytest.approx(4.0 * generator.OPEN_LOOP_ALPHA, abs=0.7)


def test_open_loop_power_falls_when_the_link_improves(cell):
    assert mean_power(cell, rsrp_offset_db=4.0) < mean_power(cell) - 1.5


def test_closed_loop_power_rises_with_ul_noise(cell):
    rise = mean_power(cell, ul_noise_offset_db=4.0) - mean_power(cell)
    assert rise == pytest.approx(4.0 * generator.CLOSED_LOOP_GAIN, abs=0.7)


def test_closed_loop_follows_the_hours_that_are_noisy(cell):
    noise = np.where(np.arange(HOURS) % 24 >= 12, 6.0, 0.0)
    healthy, noisy = run(cell), run(cell, ul_noise_offset_db=noise)
    delta = noisy["ue_tx_power_avg_dbm"] - healthy["ue_tx_power_avg_dbm"]
    afternoon = delta.index % 24 >= 12
    assert delta[afternoon].mean() > 3.0
    assert delta[~afternoon].abs().max() < 1e-9


@pytest.mark.parametrize("hooks", [
    {"rsrp_offset_db": -30.0}, {"ul_noise_offset_db": 30.0},
    {"rsrp_offset_db": -15.0, "ul_noise_offset_db": 15.0},
])
def test_power_never_exceeds_the_ue_maximum(cell, hooks):
    power = run(cell, **hooks)["ue_tx_power_avg_dbm"]
    assert power.max() <= UE_MAX_POWER_DBM
    assert power.mean() > UE_MAX_POWER_DBM - 2.0


def test_power_saturates(cell):
    step_low = mean_power(cell, ul_noise_offset_db=4.0) - mean_power(cell)
    step_high = mean_power(cell, ul_noise_offset_db=28.0) - mean_power(cell, ul_noise_offset_db=24.0)
    assert step_high < 0.3 * step_low


def bler_from_the_cap(cell, monkeypatch, **hooks):
    with_cap = run(cell, **hooks)["ul_bler"]
    with monkeypatch.context() as m:
        m.setattr(generator, "UL_BLER_PER_DB_SHORT", 0.0)
        without = run(cell, **hooks)["ul_bler"]
    return with_cap - without


def test_no_extra_bler_while_the_ue_has_headroom(cell, monkeypatch):
    assert bler_from_the_cap(cell, monkeypatch, ul_noise_offset_db=2.0).abs().max() == 0


def test_bler_rises_once_the_cap_is_hit(cell, monkeypatch):
    assert bler_from_the_cap(cell, monkeypatch, ul_noise_offset_db=25.0).mean() > 0.01


def test_bler_keeps_rising_with_the_shortfall(cell, monkeypatch):
    near = bler_from_the_cap(cell, monkeypatch, rsrp_offset_db=-18.0, ul_noise_offset_db=6.0).mean()
    far = bler_from_the_cap(cell, monkeypatch, rsrp_offset_db=-18.0, ul_noise_offset_db=14.0).mean()
    assert far > near


def test_coverage_loss_hurts_sgnb_addition_and_scg_retention(cell):
    healthy, hole = run(cell), run(cell, rsrp_offset_db=-10.0)
    assert healthy["sgnb_addition_sr"].median() - hole["sgnb_addition_sr"].median() > 0.01
    assert hole["scg_drop_rate"].median() > 2 * healthy["scg_drop_rate"].median()
    assert healthy["ss_rsrp_avg"].median() - hole["ss_rsrp_avg"].median() == pytest.approx(10, abs=1)
