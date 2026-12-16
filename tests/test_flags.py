"""Flags for baseline exclusion: raised from a frozen reference, released after an expiry."""
import numpy as np
import pandas as pd

from ran_detect.baseline import compute_deviations, load_config
from ran_detect.flags import FlagConfig, causal_deviations, flag_days

START = pd.Timestamp("2024-06-03")
TS = pd.date_range(START, periods=42 * 24, freq="h")
DAYS = 42
CONFIG = load_config().with_kpis({"ul_interference_dbm": {"direction": "up", "mad_floor": 0.35}})
FLAGS = FlagConfig(kpis=["ul_interference_dbm"], min_hours=3, expiry_days=14, max_gap_days=2)


def series(shift: np.ndarray | float = 0.0) -> pd.DataFrame:
    rng = np.random.default_rng(1)
    values = -105 + rng.normal(0, 1, len(TS)) + shift
    return pd.DataFrame({"cell_name": "c1", "ts": TS, "ul_interference_dbm": values})


def step_from(day: int, size: float = 8.0) -> np.ndarray:
    out = np.zeros(len(TS))
    out[day * 24 :] = size
    return out


def days_table(flagged_days: list[int]) -> pd.DataFrame:
    hot = pd.DataFrame(False, index=["c1"], columns=range(DAYS))
    hot.loc["c1", flagged_days] = True
    return hot


# --- the release rule on its own ---

def test_short_episode_is_never_released():
    out = flag_days(days_table(list(range(22, 27))), FLAGS)
    assert list(out.day) == list(range(22, 27))
    assert (out.release_day >= DAYS).all()


def test_long_episode_is_released_the_day_after_its_14th_flagged_day():
    out = flag_days(days_table(list(range(21, 42))), FLAGS)
    assert (out.release_day == 35).all()


def test_short_gaps_do_not_restart_the_count():
    flagged = [d for d in range(21, 42) if d not in (25, 26, 31)]
    out = flag_days(days_table(flagged), FLAGS)
    assert (out.release_day == flagged[13] + 1).all()


def test_a_long_gap_starts_a_new_episode():
    flagged = [*range(21, 31), *range(34, 42)]
    out = flag_days(days_table(flagged), FLAGS)
    assert (out.release_day >= DAYS).all()


# --- the baseline honours the release day ---

def test_flagged_hours_are_excluded_before_release_and_used_from_it():
    df = series(step_from(21))
    flagged = pd.DataFrame({"cell_name": "c1", "ts": TS[21 * 24 : 35 * 24]})
    never = compute_deviations(df, CONFIG, flagged=flagged).median
    released = compute_deviations(
        df, CONFIG, flagged=flagged.assign(until=START + pd.Timedelta(days=35))
    ).median
    before = slice(None, TS[35 * 24 - 1])
    pd.testing.assert_frame_equal(never.loc["c1"].loc[before], released.loc["c1"].loc[before])
    tuesday = TS[36 * 24 + 15]
    assert never.loc[("c1", tuesday), "ul_interference_dbm"] < -103
    assert released.loc[("c1", tuesday), "ul_interference_dbm"] > -99


# --- end to end, on a permanent step change ---

def test_permanent_step_is_flagged_then_absorbed_while_the_frozen_reference_keeps_it():
    result = causal_deviations(series(step_from(21)), START, CONFIG, FLAGS)
    k = "ul_interference_dbm"

    def median_z(frame: pd.DataFrame, days: range) -> float:
        s = frame.loc["c1", k]
        day = (s.index.normalize() - START).days
        return float(s[day.isin(days)].median())

    flagged = result.flags.query("cell_name == 'c1'")
    assert flagged.day.min() == 21
    assert (flagged.release_day == 35).all()
    # before expiry: the step stays out of the rolling baseline and is scored in full
    assert median_z(result.rolling.z, range(28, 35)) > 4
    # after expiry: the rolling baseline has moved to the new level
    assert abs(median_z(result.rolling.z, range(35, 42))) < 1.5
    # the frozen reference never moves
    assert median_z(result.frozen.z, range(35, 42)) > 4


def test_healthy_series_is_not_flagged():
    result = causal_deviations(series(), START, CONFIG, FLAGS)
    assert result.flags.empty


def test_warm_up_days_are_never_flagged():
    shift = np.zeros(len(TS))
    shift[16 * 24 : 19 * 24] = 8
    result = causal_deviations(series(shift), START, CONFIG, FLAGS)
    assert result.flags.empty or result.flags.day.min() >= 21
