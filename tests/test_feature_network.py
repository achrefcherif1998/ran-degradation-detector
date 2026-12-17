"""Milestone 5 features: network-wide load shift and the warm-up traffic percentile."""
import numpy as np
import pandas as pd
import pytest

from ran_detect.features import network_load_shift, traffic_percentile

START = pd.Timestamp("2024-06-03")
NAMES = [f"c{i:02d}" for i in range(20)]


def kpis(factor_by_day: dict[int, float] | None = None, one_cell: bool = False) -> pd.DataFrame:
    ts = pd.date_range(START, periods=35 * 24, freq="h")
    rng = np.random.default_rng(0)
    day = (ts - START).days
    frames = []
    for i, name in enumerate(NAMES):
        prb = 40 + 15 * np.sin(2 * np.pi * ts.hour / 24) + rng.normal(0, 2, len(ts))
        for d, f in (factor_by_day or {}).items():
            if not one_cell or i == 0:
                prb = np.where(day == d, prb * f, prb)
        frames.append(pd.DataFrame({"cell_name": name, "ts": ts, "prb_util_dl": prb}))
    return pd.concat(frames, ignore_index=True)


def shift_at(df: pd.DataFrame, day: int) -> float:
    end = START + pd.Timedelta(days=day)
    return float(network_load_shift(df, [end], window_hours=72)[end])


def test_quiet_network() -> None:
    assert abs(shift_at(kpis(), 31)) < 1


def test_a_holiday_moves_it_down() -> None:
    assert shift_at(kpis({29: 0.6}), 31) < -3


def test_a_network_wide_surge_moves_it_up() -> None:
    assert shift_at(kpis({29: 1.5}), 31) > 3


def test_one_cell_spiking_does_not_move_it() -> None:
    assert abs(shift_at(kpis({29: 2.5}, one_cell=True), 31)) < 1


def test_a_day_outside_the_window_is_not_seen() -> None:
    assert abs(shift_at(kpis({26: 0.6}), 31)) < 1.5


def test_nothing_at_or_after_the_window_end_is_read() -> None:
    assert shift_at(kpis({31: 0.3}), 31) == shift_at(kpis(), 31)


# --- traffic percentile ---


def traffic(late_factor: float = 1.0) -> pd.DataFrame:
    ts = pd.date_range(START, periods=30 * 24, freq="h")
    frames = []
    for i, name in enumerate(NAMES[:4]):
        level = np.full(len(ts), float(i + 1))
        if i == 3:
            level[ts >= START + pd.Timedelta(days=21)] *= late_factor
        frames.append(pd.DataFrame({
            "cell_name": name, "ts": ts, "rrc_users_avg": 10 * level, "dl_volume_gb": level,
        }))
    return pd.concat(frames, ignore_index=True)


def test_ranked_by_users_and_volume() -> None:
    out = traffic_percentile(traffic(), START, warmup_days=21)
    assert list(out[NAMES[:4]]) == pytest.approx([0.25, 0.5, 0.75, 1.0])


def test_losing_traffic_after_warmup_changes_nothing() -> None:
    out = traffic_percentile(traffic(late_factor=0.01), START, warmup_days=21)
    assert out[NAMES[3]] == 1.0


def test_glitches_are_ignored() -> None:
    df = traffic()
    df.loc[df.index[:5], ["rrc_users_avg", "dl_volume_gb"]] = -9999.0
    out = traffic_percentile(df, START, warmup_days=21)
    assert list(out[NAMES[:4]]) == pytest.approx([0.25, 0.5, 0.75, 1.0])
