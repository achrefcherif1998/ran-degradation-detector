"""Each feature family on series where the right answer is known."""
import numpy as np
import pytest

from ran_detect.features import (
    episode,
    longest_run,
    part_of_day,
    peak_slope,
    spearman,
    step_sharpness,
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
