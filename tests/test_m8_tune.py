"""The Milestone 8 tuning measurements (ran_eval.m8_tune): seeds 1-10 only, paired."""
import numpy as np
import pandas as pd
import pytest

from ran_detect.guard import binomial_deviate
from ran_eval import m8_tune


def test_only_the_tuning_seeds_can_be_built() -> None:
    assert list(m8_tune.SEEDS) == list(range(1, 11))
    with pytest.raises(ValueError, match="seeds 1-10"):
        m8_tune.build_one("b", "m5_healthy", 2001, "unused")


def test_the_arms_are_the_frozen_scenarios_and_the_counted_variant() -> None:
    assert m8_tune.spec_for("a", "m4_mixed", 1).dataset.model == "v1"
    counted = m8_tune.spec_for("a_counted", "m4_mixed", 1).dataset
    assert counted.model == "v1" and tuple(counted.ingredients) == ("counted",)
    assert m8_tune.spec_for("b", "m4_mixed", 1).dataset.model == "v2"


def test_a_partial_guard_keeps_only_its_own_attempt_columns() -> None:
    frame = pd.DataFrame(columns=["ts", "ho_intra_sr", "ho_intra_sr_att", "erab_drop_rate", "erab_drop_rate_att",
                                  "rrc_setup_sr", "rrc_setup_sr_att"])
    for config, kept in [("v3", 3), ("v3_ho", 1), ("v3_drop", 1), ("v3_setup", 1)]:
        out = m8_tune.attempts_for(config, frame)
        assert sum(c.endswith("_att") for c in out.columns) == kept
        assert {"ts", "ho_intra_sr", "erab_drop_rate", "rrc_setup_sr"} <= set(out.columns)
    assert list(m8_tune.attempts_for("v3_ho", frame).filter(like="_att")) == ["ho_intra_sr_att"]


def test_events_are_paired_and_lost_and_gained_ones_listed() -> None:
    def outcomes(detected: list, delays: list) -> pd.DataFrame:
        return pd.DataFrame({"seed": [1, 1, 2], "scenario_id": ["a", "b", "a"], "scenario_type": "congestion",
                             "detected": detected, "typed": detected, "delay_h": delays})

    out = m8_tune.paired_events(outcomes([True, True, False], [6.0, 12.0, np.inf]),
                                outcomes([True, False, True], [18.0, np.inf, 24.0]))
    assert out["lost"] == [{"seed": 1, "scenario_id": "b", "scenario_type": "congestion"}]
    assert out["gained"] == [{"seed": 2, "scenario_id": "a", "scenario_type": "congestion"}]
    assert out["by_type"]["congestion"] == {
        "events": 3, "detected_v2": 2, "detected_v3": 2, "typed_v2": 2, "typed_v3": 2,
        "alerted_in_both": 1, "median_delay_change_h": 12.0, "later": 1, "earlier": 0,
    }


def test_failures_needed_to_reach_a_score() -> None:
    k = m8_tune.failures_needed(1000, 0.001, 3.0)
    below, at = binomial_deviate(np.array([k - 1.0, float(k)]), np.array([1000.0, 1000.0]), np.array([0.001, 0.001]))
    assert below < 3.0 <= at
