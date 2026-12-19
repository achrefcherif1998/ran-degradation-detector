"""The volume-aware guard of `rules_v3` (docs/M8_PLAN.md section 2). Hand-made series, and at the end one
simulated dataset per arm through the whole feature build."""
import logging
from typing import Any, List, Optional

import numpy as np
import pandas as pd
import pytest
from scipy.stats import binom, norm

from ran_detect import runner
from ran_detect.baseline import BaselineConfig, compute_deviations
from ran_detect.features import _with_aggregates, build_feature_table, load_feature_config
from ran_detect.guard import binomial_deviate
from ran_detect.rules import load_rules
from ran_eval.feature_dataset import build_inputs
from ran_sim.scenarios import load_scenario_file

GLITCH = -9999.0
START = pd.Timestamp("2024-06-03")  # a Monday
DAYS = 28
RATES = ["rrc_setup_sr", "erab_setup_sr", "erab_drop_rate", "volte_cssr", "volte_drop_rate",
         "ho_intra_sr", "ho_inter_sr", "sgnb_addition_sr", "scg_drop_rate"]


def config(**kpis: str) -> BaselineConfig:
    return BaselineConfig.model_validate({
        "history_days": 21, "min_history_days": 14, "pool_hours": 2,
        "kpis": {name: {"direction": direction, "mad_floor": 0.0007} for name, direction in kpis.items()},
    })


def series(kpi: str, rate: float, attempts: Optional[float] = 10) -> pd.DataFrame:
    hours = DAYS * 24
    frame = pd.DataFrame({
        "cell_name": "4G_a", "ts": pd.date_range(START, periods=hours, freq="h"), kpi: np.full(hours, rate),
    })
    if attempts is not None:
        frame[f"{kpi}_att"] = float(attempts)
    return frame


def at(day: int, hour: int) -> int:
    return day * 24 + hour


def history_days(day: int) -> int:
    """Days before `day` of the same day type, among the most recent 21."""
    weekend = (START + pd.Timedelta(days=day)).day_of_week >= 5
    return sum(((START + pd.Timedelta(days=d)).day_of_week >= 5) == weekend for d in range(max(0, day - 21), day))


# --- the deviate ---


@pytest.mark.parametrize("attempts,expected", [(1, 2.97), (4, 2.51), (10, 2.17), (30, 1.70), (100, 1.04)])
def test_one_failure_scores_as_in_the_plan_table(attempts: int, expected: float) -> None:
    z = binomial_deviate(np.array([1.0]), np.array([float(attempts)]), np.array([0.003]))
    assert z[0] == pytest.approx(expected, abs=0.005)


def test_it_is_the_mid_p_upper_tail() -> None:
    failures, attempts, p0 = 3.0, 40.0, 0.02
    tail = binom.sf(failures, attempts, p0) + 0.5 * binom.pmf(failures, attempts, p0)
    z = binomial_deviate(np.array([failures]), np.array([attempts]), np.array([p0]))
    assert z[0] == pytest.approx(norm.isf(tail), rel=1e-9)


def test_fewer_failures_than_expected_is_negative() -> None:
    z = binomial_deviate(np.array([0.0]), np.array([100.0]), np.array([0.2]))
    assert -50 <= z[0] < -5


def test_the_score_is_capped_at_50() -> None:
    z = binomial_deviate(np.array([5000.0, 0.0]), np.array([5000.0, 100000.0]), np.array([0.001, 0.9]))
    assert z.tolist() == [50.0, -50.0]


def test_zero_attempts_or_no_baseline_is_missing() -> None:
    z = binomial_deviate(np.array([0.0, 1.0]), np.array([0.0, 5.0]), np.array([0.01, np.nan]))
    assert np.isnan(z).all()


# --- in the baseline layer ---


def test_success_rate_is_scored_on_its_failures_with_a_jeffreys_baseline() -> None:
    frame = series("rrc_setup_sr", 1.0)
    frame.loc[at(24, 9), "rrc_setup_sr"] = 0.9  # one failure in ten
    z = compute_deviations(frame, config(rrc_setup_sr="down"), volume_guard=True).z["rrc_setup_sr"]
    p0 = 0.5 / (10 * history_days(24) + 1)
    expected = binomial_deviate(np.array([1.0]), np.array([10.0]), np.array([p0]))[0]
    assert z.iloc[at(24, 9)] == pytest.approx(expected, rel=1e-12)
    assert z.iloc[at(24, 10)] < 0  # no failure


def test_drop_rate_is_scored_on_its_drops() -> None:
    frame = series("erab_drop_rate", 0.1, attempts=20)  # 2 drops every hour
    frame.loc[at(24, 9), "erab_drop_rate"] = 0.5
    z = compute_deviations(frame, config(erab_drop_rate="up"), volume_guard=True).z["erab_drop_rate"]
    n = history_days(24)
    p0 = (2 * n + 0.5) / (20 * n + 1)
    expected = binomial_deviate(np.array([10.0]), np.array([20.0]), np.array([p0]))[0]
    assert z.iloc[at(24, 9)] == pytest.approx(expected, rel=1e-12)


def test_an_hour_without_attempts_is_missing_and_stays_out_of_the_baseline() -> None:
    frame = series("rrc_setup_sr", 1.0)
    frame.loc[at(21, 9), "rrc_setup_sr_att"] = 0.0  # in the history of day 24
    frame.loc[at(22, 9), "rrc_setup_sr_att"] = GLITCH
    frame.loc[at(24, 9), "rrc_setup_sr"] = 0.9
    frame.loc[at(24, 11), "rrc_setup_sr_att"] = 0.0
    z = compute_deviations(frame, config(rrc_setup_sr="down"), volume_guard=True).z["rrc_setup_sr"]
    assert np.isnan(z.iloc[at(24, 11)])
    p0 = 0.5 / (10 * (history_days(24) - 2) + 1)
    assert z.iloc[at(24, 9)] == pytest.approx(binomial_deviate(np.array([1.0]), np.array([10.0]), np.array([p0]))[0])


def test_flagged_hours_stay_out_of_the_baseline_probability() -> None:
    frame = series("rrc_setup_sr", 1.0)
    frame.loc[at(21, 9), "rrc_setup_sr"] = 0.0  # ten failures, flagged
    frame.loc[at(24, 9), "rrc_setup_sr"] = 0.9
    flagged = pd.DataFrame({"cell_name": ["4G_a"], "ts": [START + pd.Timedelta(hours=at(21, 9))]})
    z = compute_deviations(frame, config(rrc_setup_sr="down"), flagged=flagged, volume_guard=True).z["rrc_setup_sr"]
    # The 21-day history reaches one weekday further back instead, so it has as many days as before.
    p0 = 0.5 / (10 * history_days(24) + 1)
    assert z.iloc[at(24, 9)] == pytest.approx(binomial_deviate(np.array([1.0]), np.array([10.0]), np.array([p0]))[0])
    unflagged = compute_deviations(frame, config(rrc_setup_sr="down"), volume_guard=True).z["rrc_setup_sr"]
    assert unflagged.iloc[at(24, 9)] < z.iloc[at(24, 9)] - 1  # the ten failures would have raised p0


def test_the_median_and_spread_are_those_of_the_unguarded_detector() -> None:
    frame = series("rrc_setup_sr", 1.0)
    frame.loc[at(24, 9), "rrc_setup_sr"] = 0.9
    plain = compute_deviations(frame, config(rrc_setup_sr="down"))
    guarded = compute_deviations(frame, config(rrc_setup_sr="down"), volume_guard=True)
    pd.testing.assert_frame_equal(plain.median, guarded.median, check_exact=True)
    pd.testing.assert_frame_equal(plain.mad, guarded.mad, check_exact=True)
    assert plain.z["rrc_setup_sr"].iloc[at(24, 9)] > 40  # what the guard is for


def test_without_the_guard_the_attempts_are_ignored() -> None:
    with_att, without = series("rrc_setup_sr", 0.99), series("rrc_setup_sr", 0.99, attempts=None)
    pd.testing.assert_frame_equal(compute_deviations(with_att, config(rrc_setup_sr="down")).z,
                                  compute_deviations(without, config(rrc_setup_sr="down")).z, check_exact=True)


def test_a_rate_without_attempts_falls_back_and_warns(caplog: pytest.LogCaptureFixture) -> None:
    frame = series("rrc_setup_sr", 1.0, attempts=None)
    frame.loc[at(24, 9), "rrc_setup_sr"] = 0.9
    with caplog.at_level(logging.WARNING):
        guarded = compute_deviations(frame, config(rrc_setup_sr="down"), volume_guard=True)
    assert "rrc_setup_sr" in caplog.text and "rrc_setup_sr_att" in caplog.text
    pd.testing.assert_frame_equal(guarded.z, compute_deviations(frame, config(rrc_setup_sr="down")).z, check_exact=True)


def test_kpis_that_are_not_counted_rates_are_untouched(caplog: pytest.LogCaptureFixture) -> None:
    frame = series("ul_bler", 0.01, attempts=None)
    with caplog.at_level(logging.WARNING):
        guarded = compute_deviations(frame, config(ul_bler="up"), volume_guard=True)
    assert not caplog.text
    pd.testing.assert_frame_equal(guarded.z, compute_deviations(frame, config(ul_bler="up")).z, check_exact=True)


# --- the 6 h and 24 h drop-rate aggregates ---


def aggregates(volume_guard: bool, attempts: Optional[List[float]] = None) -> Any:
    frame = series("erab_drop_rate", 0.0, attempts=None)
    frame.loc[at(1, 0): at(1, 5), "erab_drop_rate"] = [0.5, 0.0, 0.0, 0.0, 0.0, 0.1]
    if attempts is not None:
        frame["erab_drop_rate_att"] = 10.0
        frame.loc[at(1, 0): at(1, 5), "erab_drop_rate_att"] = attempts
    return _with_aggregates(frame, load_feature_config(), config(erab_drop_rate="up"), volume_guard=volume_guard)[0]


def test_guarded_aggregates_sum_drops_and_attempts() -> None:
    row = aggregates(True, attempts=[2.0, 100.0, 100.0, 100.0, 100.0, 10.0]).iloc[at(1, 5)]
    assert row["erab_drop_rate_6h_att"] == 412
    assert row["erab_drop_rate_6h"] == pytest.approx(2 / 412)  # 1 drop of 2 and 1 of 10
    assert row["erab_drop_rate_24h_att"] == 412 + 18 * 10


def test_unguarded_aggregates_stay_the_mean_of_the_hourly_rates() -> None:
    out = aggregates(False, attempts=[2.0, 100.0, 100.0, 100.0, 100.0, 10.0])
    assert out.iloc[at(1, 5)]["erab_drop_rate_6h"] == pytest.approx(0.1)
    assert "erab_drop_rate_6h_att" not in out.columns


# --- the switch ---


def test_only_rules_v3_turns_the_guard_on() -> None:
    v2, v3 = load_rules("config/rules_v2.yaml"), load_rules("config/rules_v3.yaml")
    assert not load_rules("config/rules_v1.yaml").volume_guard and not v2.volume_guard
    assert v3.volume_guard and v3.scorer == "rules_v3"
    assert v3.model_copy(update={"scorer": v2.scorer, "volume_guard": False}) == v2


@pytest.mark.parametrize("rules_file,expected", [("rules_v2", False), ("rules_v3", True)])
def test_the_detector_job_passes_the_switch_on(monkeypatch: pytest.MonkeyPatch, rules_file: str, expected: bool) -> None:
    seen: List[bool] = []

    class StopHereError(Exception):
        pass

    def fake(*args: Any, **kwargs: Any) -> None:
        seen.append(kwargs["volume_guard"])
        raise StopHereError

    monkeypatch.setattr(runner, "load_inputs", lambda db, dataset_id: (None, START))
    monkeypatch.setattr(runner, "build_feature_table", fake)
    with pytest.raises(StopHereError):
        runner.run(None, "d", load_rules(f"config/{rules_file}.yaml"))
    assert seen == [expected]


# --- the whole feature build on one simulated dataset ---


@pytest.mark.parametrize("arm,changes", [("a", False), ("b", True)])
def test_the_feature_build_with_the_guard_on(arm: str, changes: bool) -> None:
    """With attempts (arm b) the guard reaches the features; without them (arm a) nothing moves."""
    spec = load_scenario_file(f"config/scenarios/m7/{arm}/m4_mixed.yaml", seed=1)
    inputs, _ = build_inputs(spec)
    start = pd.Timestamp(spec.dataset.start)
    ends = [start + pd.Timedelta(days=28)]
    plain = build_feature_table(inputs, start, ends=ends)
    guarded = build_feature_table(inputs, start, ends=ends, volume_guard=True)
    assert list(plain.columns) == list(guarded.columns)
    assert plain.equals(guarded) is not changes
