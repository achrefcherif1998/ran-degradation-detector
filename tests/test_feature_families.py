"""Each feature family on series where the right answer is known."""
import numpy as np
import pytest

from ran_detect.features import (
    episode,
    hour_resolved_step,
    longest_run,
    part_of_day,
    peak_slope,
    spearman,
    step_sharpness,
    within_hour_coupling,
)

H = 240  # 10 days: a 72h window plus 7 days of context


def flat(value: float = 0.0) -> np.ndarray:
    return np.full((1, H), value)


def one(values: np.ndarray) -> float:
    assert values.shape == (1,)
    return float(values[0])


# --- step sharpness: largest 24h-to-24h shift as a share of the whole range ---

@pytest.mark.parametrize("onset", [100, 131, 149])
def test_a_step_is_sharp_wherever_it_starts(onset: int) -> None:
    x = flat()
    x[:, onset:] = 6
    assert one(step_sharpness(x)) > 0.95


def test_a_week_long_ramp_is_not_sharp() -> None:
    x = flat()
    x[0, 48:216] = np.linspace(0, 6, 168)
    x[0, 216:] = 6
    assert one(step_sharpness(x)) < 0.3


def test_a_downward_step_counts_too() -> None:
    x = flat(6)
    x[:, 120:] = 0
    assert one(step_sharpness(x)) > 0.95


def test_a_flat_series_has_no_step() -> None:
    assert one(step_sharpness(flat(2.0))) == 0


# --- Theil-Sen slope of the daily peak ---

def test_slope_of_a_growing_daily_peak() -> None:
    x = flat()
    for day in range(10):
        x[0, day * 24 + 14 : day * 24 + 18] = 0.5 * day
    assert one(peak_slope(x)) == pytest.approx(0.5)


def test_one_outlier_day_does_not_make_a_slope() -> None:
    x = flat()
    x[0, 5 * 24 + 14 : 5 * 24 + 18] = 9
    assert one(peak_slope(x)) == pytest.approx(0)


def test_slope_tolerates_a_day_with_no_data() -> None:
    x = flat()
    for day in range(10):
        x[0, day * 24 : day * 24 + 24] = day
    x[0, 96:120] = np.nan
    assert one(peak_slope(x)) == pytest.approx(1)


# --- persistence ---

def test_longest_run() -> None:
    bad = np.zeros((2, 72), dtype=bool)
    bad[0, 5:9] = True
    bad[0, 20:31] = True
    np.testing.assert_array_equal(longest_run(bad), [11, 0])


# --- episode: onset, duration, recovery, censoring ---

def bad_hours(*spans: tuple[int, int]) -> np.ndarray:
    out = np.zeros((1, H), dtype=bool)
    for a, b in spans:
        out[0, a:b] = True
    return out


def test_a_short_event_that_ended() -> None:
    e = episode(bad_hours((160, 164)))
    assert one(e["duration_h"]) == 4
    assert one(e["hours_since_onset"]) == 80
    assert one(e["recovered"]) == 1
    assert one(e["censored"]) == 0


def test_an_ongoing_fault() -> None:
    e = episode(bad_hours((170, H)))
    assert one(e["duration_h"]) == 70
    assert one(e["recovered"]) == 0


def test_a_daily_fault_is_one_episode() -> None:
    e = episode(bad_hours(*[(d * 24 + 14, d * 24 + 18) for d in range(6, 10)]))
    assert one(e["hours_since_onset"]) == H - (6 * 24 + 14)
    assert one(e["recovered"]) == 0


def test_only_the_most_recent_episode_counts() -> None:
    e = episode(bad_hours((30, 34), (200, 206)))
    assert one(e["duration_h"]) == 6


def test_an_episode_that_reaches_the_start_of_the_span_is_censored() -> None:
    e = episode(bad_hours((0, H)))
    assert one(e["censored"]) == 1


def test_an_isolated_bad_hour_is_not_an_episode() -> None:
    e = episode(bad_hours((100, 101)))
    assert one(e["duration_h"]) == 0
    assert np.isnan(one(e["hours_since_onset"]))


# --- part of day and peak hour ---

def window_with(hours: range, value: float = 6.0) -> tuple[np.ndarray, np.ndarray]:
    hod = np.arange(72) % 24
    z = np.where(np.isin(hod, list(hours)), value, 0.0)[None, :]
    return z, hod


def test_afternoon_deviation() -> None:
    p = part_of_day(*window_with(range(12, 18)))
    assert one(p["dev_afternoon"]) == 6
    assert one(p["dev_night"]) == 0
    assert one(p["afternoon_night_contrast"]) == 6


@pytest.mark.parametrize("peak", [3, 15, 20])
def test_peak_hour(peak: int) -> None:
    p = part_of_day(*window_with(range(peak - 1, peak + 2)))
    assert one(p["dev_peak_hour"]) == peak


def test_peak_hour_does_not_depend_on_where_the_window_starts() -> None:
    z, hod = window_with(range(14, 17))
    p = part_of_day(np.roll(z, -7, axis=1), np.roll(hod, -7))
    assert one(p["dev_peak_hour"]) == 15


# --- rank correlation ---

def test_spearman_matches_scipy_row_by_row() -> None:
    from scipy.stats import spearmanr

    rng = np.random.default_rng(0)
    a, b = rng.normal(size=(5, 72)), rng.normal(size=(5, 72))
    b[0] = a[0] ** 3
    a[1, 10:15] = np.nan
    expected = [spearmanr(x[~np.isnan(x)], y[~np.isnan(x)]).statistic for x, y in zip(a, b, strict=True)]
    np.testing.assert_allclose(spearman(a, b), expected, atol=1e-12)


def test_spearman_of_a_constant_is_nan() -> None:
    assert np.isnan(one(spearman(np.ones((1, 72)), np.arange(72.0)[None, :])))


# --- hour-resolved step sharpness: same-hour levels before and after a change point ---

@pytest.mark.parametrize("onset", [100, 131, 149])
def test_an_all_day_step_is_sharp_wherever_it_starts(onset: int) -> None:
    x = flat()
    x[:, onset:] = 6
    assert one(hour_resolved_step(x)) > 0.95


def test_a_downward_all_day_step_counts_too() -> None:
    x = flat(6)
    x[:, 120:] = 0
    assert one(hour_resolved_step(x)) > 0.95


@pytest.mark.parametrize("hours", [range(12, 19), range(17, 23)], ids=["duct", "evening"])
def test_a_daily_rise_that_appears_at_once_is_not_a_step(hours: range) -> None:
    x = flat()
    t = np.arange(H)
    x[0, (t >= 120) & np.isin(t % 24, list(hours))] = 6
    assert one(hour_resolved_step(x)) < 0.1


def test_an_all_day_ramp_over_a_week_is_not_sharp() -> None:
    x = flat()
    x[0, 48:216] = np.linspace(0, 6, 168)
    x[0, 216:] = 6
    assert one(hour_resolved_step(x)) < 0.5


def test_a_change_with_less_than_a_day_after_it_is_not_called_a_step() -> None:
    x = flat()
    x[:, H - 6 :] = 6
    assert one(hour_resolved_step(x)) < 0.1


def test_a_step_survives_noise_and_missing_hours() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(0, 0.5, (1, H))
    x[:, 125:] += 6
    x[0, rng.choice(H, 10, replace=False)] = np.nan
    assert one(hour_resolved_step(x)) > 0.8


def test_hour_resolved_step_of_a_flat_or_empty_series_is_zero() -> None:
    assert one(hour_resolved_step(flat(2.0))) == 0
    assert one(hour_resolved_step(flat(np.nan))) == 0


# --- within-hour load coupling ---

HOD = np.arange(H) % 24
DIURNAL = 40 + 30 * np.sin((HOD - 9) / 24 * 2 * np.pi)


def test_a_shared_daily_shape_alone_is_not_coupling() -> None:
    rng = np.random.default_rng(1)
    load = (DIURNAL + rng.normal(0, 5, H))[None, :]
    z = (DIURNAL / 10 + rng.normal(0, 0.7, H))[None, :]
    assert one(spearman(z, load)) > 0.8  # what the raw correlation sees
    assert abs(one(within_hour_coupling(z, load, HOD))) < 0.2


def test_deviation_that_follows_the_load_across_days_is_coupled() -> None:
    rng = np.random.default_rng(2)
    fluctuation = rng.normal(0, 8, H)
    load = (DIURNAL + fluctuation)[None, :]
    z = (fluctuation / 4 + rng.normal(0, 0.7, H))[None, :]
    assert one(within_hour_coupling(z, load, HOD)) > 0.7


def test_coupling_does_not_depend_on_the_hour_the_span_starts() -> None:
    rng = np.random.default_rng(3)
    z, load = rng.normal(size=(1, H)), rng.normal(size=(1, H))
    np.testing.assert_allclose(
        within_hour_coupling(z, load, HOD), within_hour_coupling(z, load, (HOD + 7) % 24)
    )


def test_coupling_of_a_constant_deviation_is_nan() -> None:
    load = np.random.default_rng(4).normal(size=(1, H))
    assert np.isnan(one(within_hour_coupling(flat(), load, HOD)))
