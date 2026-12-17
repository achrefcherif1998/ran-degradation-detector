"""The rule scorer: mechanics on a toy config, and the shipped rules on hand-made feature rows."""
from typing import Any

import numpy as np
import pandas as pd
import pytest

from ran_detect.rules import TYPES, RulesConfig, load_rules, score_table


def toy(**overrides: Any) -> RulesConfig:
    empty = {"gate": [{"feature": "never", "ramp": [0, 1], "text": "never"}]}
    raw: dict[str, Any] = {
        "static_features": False,
        "pending_hours": 24,
        "alert": {"threshold": 0.2},
        "magnitude": [{"feature": "mag", "ramp": [0, 1]}],
        "persistence": [{"feature": "per", "ramp": [0, 1]}],
        "traffic_floor": 0.5,
        "age": ["age"],
        "benign": {"cutoff": 0.5, "items": []},
        "evidence": {"fired": 0.5, "report_score": 0.3},
        "types": {t: empty for t in TYPES},
    }
    raw["types"]["congestion"] = {
        "gate": [
            {"feature": "g1", "ramp": [0, 10], "text": "gate one {value:.0f}"},
            {"feature": "g2", "ramp": [0, 10], "text": "gate two {value:.0f}"},
        ],
        "support": [
            {"feature": "s1", "ramp": [0, 1], "weight": 3, "text": "support one {value:.1f}"},
            {"feature": "s2", "ramp": [0, 1], "weight": 1, "text": "support two {value:.1f}"},
            {"feature": "st", "ramp": [0, 1], "weight": 4, "static": True, "text": "coastal"},
        ],
        "contradict": [{"feature": "c1", "ramp": [0, 1], "penalty": 0.4, "text": "against one"}],
    }
    raw.update(overrides)
    return RulesConfig.model_validate(raw)


def row(**values: float) -> pd.DataFrame:
    base = {
        "cell_name": "a", "tech": "lte", "window_end": pd.Timestamp("2024-07-01"),
        "mag": 1.0, "per": 1.0, "age": 48.0, "traffic_pct": 1.0, "never": 0.0,
        "g1": 10.0, "g2": 10.0, "s1": 1.0, "s2": 1.0, "st": 0.0, "c1": 0.0,
    }
    return pd.DataFrame([{**base, **values}])


def score(config: RulesConfig | None = None, **values: float) -> "pd.Series[Any]":
    return score_table(row(**values), config or toy()).iloc[0]


# --- score = gate * clip(weighted support - penalties) ---

def test_full_support() -> None:
    assert score()["score__congestion"] == 1


def test_weighted_support() -> None:
    assert score(s2=0.0)["score__congestion"] == pytest.approx(0.75)


def test_gate_is_the_minimum_of_the_must_haves() -> None:
    assert score(g2=4.0)["score__congestion"] == pytest.approx(0.4)


def test_contradiction_subtracts_its_penalty() -> None:
    assert score(c1=1.0)["score__congestion"] == pytest.approx(0.6)


def test_score_does_not_go_below_zero() -> None:
    assert score(s1=0.0, s2=0.0, c1=1.0)["score__congestion"] == 0


def test_a_missing_feature_is_no_evidence() -> None:
    assert score(s1=np.nan)["score__congestion"] == pytest.approx(0.25)
    assert score(g1=np.nan)["score__congestion"] == 0


def test_descending_ramp() -> None:
    config = toy(magnitude=[{"feature": "mag", "ramp": [1, 0]}])
    assert score(config, mag=0.25)["severity"] == pytest.approx(0.75)


def test_scores_are_not_normalized_across_types() -> None:
    types = {t: {"gate": [{"feature": "g1", "ramp": [0, 10], "text": "x"}]} for t in TYPES}
    out = score(toy(types=types))
    assert [out[f"score__{t}"] for t in TYPES] == [1] * 5


# --- static features ---

def test_static_evidence_is_ignored_when_switched_off() -> None:
    assert score(st=0.0)["score__congestion"] == score(st=1.0)["score__congestion"] == 1


def test_static_evidence_counts_when_switched_on() -> None:
    assert score(toy(static_features=True), st=0.0)["score__congestion"] == pytest.approx(0.5)


# --- severity and alerts ---

def test_severity_is_magnitude_times_persistence_times_traffic_weight() -> None:
    out = score(mag=0.8, per=0.5, traffic_pct=0.5)
    assert out["severity"] == pytest.approx(0.8 * 0.5 * 0.75)


def test_magnitude_takes_the_strongest_of_its_items() -> None:
    config = toy(magnitude=[{"feature": "mag", "ramp": [0, 1]}, {"feature": "s2", "ramp": [0, 1]}])
    assert score(config, mag=0.1, s2=0.9)["severity"] == pytest.approx(0.9)


def test_traffic_does_not_decide_whether_a_cell_alerts() -> None:
    out = score(mag=0.5, per=0.5, traffic_pct=0.0)
    assert out["severity"] == pytest.approx(0.125)
    assert bool(out["alert"])


def test_below_the_threshold_is_no_alert() -> None:
    out = score(mag=0.3, per=0.5)
    assert not out["alert"] and out["status"] == "none"


# --- pending ---

@pytest.mark.parametrize("age,status", [
    (6, "cause_pending"), (23.9, "cause_pending"), (24, "typed"), (np.nan, "cause_pending"),
])
def test_status_by_estimated_age(age: float, status: str) -> None:
    assert score(age=age)["status"] == status


def test_age_uses_the_first_available_estimate() -> None:
    config = toy(age=["pair_age", "age"])
    assert score(config, pair_age=6.0, age=100.0)["status"] == "cause_pending"
    assert score(config, pair_age=np.nan, age=100.0)["status"] == "typed"


# --- benign guard ---

BENIGN = {"cutoff": 0.5, "items": [{"name": "short and over", "all": [
    {"feature": "rec", "ramp": [0, 1]}, {"feature": "dur", "ramp": [48, 12]},
]}]}


def test_benign_item_needs_all_its_conditions() -> None:
    out = score(toy(benign=BENIGN), rec=1.0, dur=100.0)
    assert out["benign_likelihood"] == 0 and not out["hidden"]


def test_benign_multiplies_severity_down_and_hides() -> None:
    out = score(toy(benign=BENIGN), rec=1.0, dur=12.0)
    assert out["benign_likelihood"] == 1 and out["severity"] == 0 and bool(out["hidden"])


def test_hiding_does_not_remove_the_alert() -> None:
    assert bool(score(toy(benign=BENIGN), rec=1.0, dur=12.0)["alert"])


# --- evidence strings ---

def test_evidence_is_rendered_from_the_items_that_fired() -> None:
    text = score(s2=0.2)["evidence"]
    assert text == ["congestion: gate one 10, gate two 10, support one 1.0"]


def test_a_fired_contradiction_is_shown_as_against() -> None:
    assert "against: against one" in score(c1=1.0)["evidence"][0]


def test_switched_off_static_evidence_is_never_mentioned() -> None:
    assert "coastal" not in " ".join(score(st=1.0)["evidence"])


def test_no_evidence_for_a_type_below_the_reporting_score() -> None:
    assert score(g1=1.0)["evidence"] == []


def test_no_evidence_without_an_alert() -> None:
    assert score(mag=0.0)["evidence"] == []


# --- the shipped rules ---

RULES = load_rules()


def shipped(**values: float) -> "pd.Series[Any]":
    base: dict[str, Any] = {
        "cell_name": "a", "tech": "lte", "window_end": pd.Timestamp("2024-07-01"),
        "traffic_pct": 0.5, "cm_load_shift": 0.0, "hours_since_onset": 72.0,
        "duration_h": 72.0, "recovered": 0.0, "share_hours_beyond": 0.6,
        "ho_conflict_pair_fail": 0.0, "ho_conflict_fail_since_h": np.nan,
        "pci_confusion_ho": 0.0, "ho_worst_pair_fail": 0.02,
    }
    return score_table(pd.DataFrame([{**base, **values}]), RULES).iloc[0]


def test_every_type_has_rules() -> None:
    assert set(RULES.types) == set(TYPES)


def test_static_features_are_off_in_the_system_under_test() -> None:
    assert not RULES.static_features


def test_static_switch_on_the_loader() -> None:
    assert load_rules(static_features=True).static_features


def test_no_rule_uses_raw_prb_correlation() -> None:
    assert "corr_prb" not in RULES.model_dump_json()
    assert "corr_users" not in RULES.model_dump_json()


def test_only_drift_has_static_evidence() -> None:
    for name, rule in RULES.types.items():
        items = [*rule.gate, *rule.support, *rule.contradict]
        if name != "interference_drift":
            assert not any(i.static for i in items)


def test_handover_fires_with_conflict_and_failures_on_that_pair() -> None:
    out = shipped(pci_confusion_ho=1.0, ho_conflict_pair_fail=0.30, ho_worst_pair_fail=0.30,
                  ho_conflict_fail_since_h=72.0)
    assert out["score__handover_cluster"] >= 0.5


def test_handover_does_not_fire_on_failures_toward_another_neighbour() -> None:
    out = shipped(pci_confusion_ho=1.0, ho_conflict_pair_fail=0.02, ho_worst_pair_fail=0.40)
    assert out["score__handover_cluster"] == 0


def test_handover_does_not_fire_on_failures_without_a_conflict() -> None:
    out = shipped(pci_confusion_ho=0.0, ho_worst_pair_fail=0.40)
    assert out["score__handover_cluster"] == 0


def test_handover_does_not_fire_on_a_conflict_without_failures() -> None:
    assert shipped(pci_confusion_ho=1.0)["score__handover_cluster"] == 0


def test_textbook_duct() -> None:
    out = shipped(
        z_med__ul_interference_dbm=5.0, z_med__sinr_ul_pusch=4.0, z_med__rsrp_avg=0.1,
        dev_evening=1.0, dev_afternoon=7.0, afternoon_night_contrast=6.0, peak_slope=0.8,
        step_sharpness_hourly=0.3,
    )
    assert out["score__interference_drift"] >= 0.5
    assert out["score__congestion"] < 0.5 and out["score__coverage_hole"] < 0.5


def test_textbook_congestion() -> None:
    out = shipped(
        z_med__prb_util_dl=3.5, z_med__user_dl_tput_mbps=2.5, z_med__rrc_users_avg=3.0,
        x_prb_up_tput_down=4.0, dev_evening=6.0, corr_load_within_hour=0.7,
        z_med__rsrp_avg=0.0, z_med__sinr_dl_avg=0.5, z_med__ul_interference_dbm=0.2,
        z_med__sinr_ul_pusch=0.0, step_sharpness_hourly=0.3,
    )
    assert out["score__congestion"] >= 0.5
    assert out["score__interference_drift"] < 0.5


def test_textbook_coverage_hole() -> None:
    out = shipped(
        z_med__rsrp_avg=8.0, z_med__sinr_dl_avg=5.0, step_sharpness_hourly=0.9, change_24h=1.0,
        z_med__ul_interference_dbm=0.0, z_med__sinr_ul_pusch=3.0,
    )
    assert out["score__coverage_hole"] >= 0.5
    assert out["score__interference_drift"] < 0.5


def test_step_needs_to_have_lasted_a_day() -> None:
    assert shipped(step_sharpness_hourly=0.95, duration_h=12.0)["score__step_change"] == 0


def test_textbook_step() -> None:
    out = shipped(step_sharpness_hourly=0.95, peak_slope=0.0, dev_median=6.0, dev_night=6.0)
    assert out["score__step_change"] >= 0.5


def test_short_recovered_spike_is_hidden() -> None:
    out = shipped(duration_h=6.0, recovered=1.0, z_med__rsrp_avg=0.0, z_med__sinr_ul_pusch=0.0,
                  dev_evening=5.0)
    assert bool(out["hidden"])


def test_holiday_is_hidden() -> None:
    out = shipped(cm_load_shift=-6.0, duration_h=24.0, z_med__rsrp_avg=0.0, z_med__sinr_ul_pusch=0.0,
                  z_med__ul_interference_dbm=0.0)
    assert bool(out["hidden"])


def test_an_ongoing_coverage_hole_during_a_holiday_is_not_hidden() -> None:
    out = shipped(cm_load_shift=-6.0, z_med__rsrp_avg=8.0, z_med__sinr_dl_avg=5.0, dev_median=7.0)
    assert not out["hidden"]


def test_an_ongoing_fault_is_not_hidden() -> None:
    out = shipped(z_med__rsrp_avg=8.0, dev_median=7.0)
    assert bool(out["alert"]) or out["benign_likelihood"] == 0
    assert not out["hidden"]


@pytest.mark.parametrize("kind", ["congestion", "step"])
def test_a_week_old_fault_is_not_hidden_by_a_holiday_in_its_window(kind: str) -> None:
    signal = {"dev_evening": 10.0} if kind == "congestion" else {"dev_median": 3.0}
    out = shipped(cm_load_shift=-5.0, duration_h=170.0, z_med__rsrp_avg=0.0,
                  z_med__sinr_ul_pusch=0.0, z_med__ul_interference_dbm=0.0, **signal)
    assert not out["hidden"]


def test_holiday_is_hidden_on_nr_which_has_no_handover_features() -> None:
    out = shipped(tech="nr", cm_load_shift=-6.0, duration_h=24.0, z_med__ss_rsrp_avg=0.0,  # type: ignore[arg-type]
                  z_med__ul_interference_dbm=0.0, ho_conflict_pair_fail=np.nan,
                  pci_confusion_ho=np.nan, ho_worst_pair_fail=np.nan)
    assert bool(out["hidden"])


def test_short_recovered_spike_is_hidden_on_nr() -> None:
    out = shipped(tech="nr", duration_h=6.0, recovered=1.0, z_med__ss_rsrp_avg=0.0,  # type: ignore[arg-type]
                  ho_conflict_pair_fail=np.nan)
    assert bool(out["hidden"])


def test_missing_radio_measurements_do_not_hide_a_cell() -> None:
    assert not shipped(cm_load_shift=-6.0, duration_h=24.0)["hidden"]


# A 72h median above a level means half the window was above it, so the deviation is older
# than a day even when no single hour crossed the threshold that the onset estimate needs.
SUSTAINED = [{"feature": "med", "ramp": [0.4, 0.5]}]


@pytest.mark.parametrize("age,med,status", [
    (np.nan, 0.6, "typed"), (np.nan, 0.45, "cause_pending"), (np.nan, np.nan, "cause_pending"),
    (6.0, 0.6, "cause_pending"),
])
def test_sustained_deviation_without_an_onset_estimate(age: float, med: float, status: str) -> None:
    assert score(toy(sustained=SUSTAINED), age=age, med=med)["status"] == status
