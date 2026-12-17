"""Rules engine additions for Milestone 5b, and the behaviour of config/rules_v2.yaml."""
from pathlib import Path

import pandas as pd
import pytest

from ran_detect.rules import TYPES, RulesConfig, load_rules, score_table

T0 = pd.Timestamp("2024-07-01")


def config(**overrides):
    """A minimal rule set: alerts on `dev`, coverage_hole explained by `cov`."""
    never = {"gate": [{"feature": "none", "ramp": [0, 1], "text": "-"}]}
    types = {t: never for t in TYPES}
    types["coverage_hole"] = {
        "gate": [{"feature": "cov", "ramp": [0, 1], "text": "coverage"}],
        "support": [
            {"feature": "both", "ramp": [0, 1], "weight": 1, "text": "both"},
            {"feature": "nr_kpi", "ramp": [0, 1], "weight": 1, "text": "nr only", "tech": "nr"},
        ],
        "notes": [{"feature": "flag", "ramp": [0, 1], "text": "no PCI change on record"}],
    }
    raw = {
        "scorer": "test", "static_features": False, "pending_hours": 24,
        "alert": {"threshold": 0.5},
        "magnitude": [{"feature": "dev", "ramp": [0, 1]}],
        "persistence": [{"feature": "dev", "ramp": [0, 1]}],
        "traffic_floor": 1.0, "age": ["age"],
        "benign": {"cutoff": 0.5, "items": []},
        "evidence": {"fired": 0.5, "report_score": 0.3},
        "watch": {"windows": 3, "fast": [{"feature": "multi", "ramp": [0, 3]}]},
        "types": types,
    }
    return RulesConfig.model_validate({**raw, **overrides})


def rows(n=6, *, step_hours=6, tech="lte", cell="a", **columns):
    base = {"dev": 1.0, "age": 100.0, "multi": 0.0, "cov": 0.0, "both": 1.0, "nr_kpi": 0.0,
            "flag": 1.0, "none": 0.0}
    frame = pd.DataFrame({k: [columns.get(k, v)] * n if not isinstance(columns.get(k, v), list)
                          else columns[k] for k, v in base.items()})
    frame.insert(0, "window_end", [T0 + pd.Timedelta(hours=step_hours * i) for i in range(n)])
    frame.insert(0, "tech", tech)
    frame.insert(0, "cell_name", cell)
    return frame


def statuses(frame, **overrides):
    return list(score_table(frame, config(**overrides))["status"])


class TestWatch:
    def test_weak_unexplained_alert_waits_for_the_nth_window(self):
        assert statuses(rows(5)) == ["watch", "watch", "typed", "typed", "typed"]

    def test_fast_path_skips_the_wait(self):
        assert statuses(rows(4, multi=3.0)) == ["typed"] * 4

    def test_an_alert_that_matches_a_type_skips_the_wait(self):
        assert statuses(rows(4, cov=1.0)) == ["typed"] * 4

    def test_a_window_without_an_alert_restarts_the_count(self):
        frame = rows(6, dev=[1.0, 1.0, 0.0, 1.0, 1.0, 1.0])
        assert statuses(frame) == ["watch", "watch", "none", "watch", "watch", "typed"]

    def test_a_gap_in_the_windows_restarts_the_count(self):
        assert statuses(rows(3, step_hours=12)) == ["watch"] * 3

    def test_pending_comes_first_and_its_windows_count(self):
        frame = rows(4, age=[6.0, 12.0, 30.0, 36.0])
        assert statuses(frame) == ["cause_pending", "cause_pending", "typed", "typed"]

    def test_cells_are_counted_separately(self):
        frame = pd.concat([rows(2), rows(2, cell="b")], ignore_index=True)
        assert statuses(frame) == ["watch"] * 4

    def test_seeds_are_counted_separately(self):
        frame = pd.concat([rows(2).assign(seed=1), rows(2).assign(seed=2)], ignore_index=True)
        assert statuses(frame) == ["watch"] * 4

    def test_row_order_does_not_matter(self):
        frame = rows(5).iloc[::-1].reset_index(drop=True)
        assert statuses(frame) == ["typed", "typed", "typed", "watch", "watch"]

    def test_later_windows_do_not_change_earlier_ones(self):
        assert statuses(rows(5))[:2] == statuses(rows(2))

    def test_without_a_watch_rule_nothing_waits(self):
        assert statuses(rows(3), watch=None) == ["typed"] * 3


class TestTechnologySpecificEvidence:
    def test_nr_support_is_not_in_the_lte_denominator(self):
        out = score_table(rows(1, cov=1.0), config())
        assert out["score__coverage_hole"].iloc[0] == 1.0

    def test_nr_support_counts_on_nr(self):
        out = score_table(rows(1, cov=1.0, tech="nr"), config())
        assert out["score__coverage_hole"].iloc[0] == 0.5


class TestNotes:
    def test_note_is_in_the_evidence_string(self):
        out = score_table(rows(1, cov=1.0), config())
        assert "no PCI change on record" in out["evidence"].iloc[0][0]

    def test_note_does_not_change_the_score(self):
        with_note = score_table(rows(1, cov=1.0, flag=1.0), config())
        without = score_table(rows(1, cov=1.0, flag=0.0), config())
        assert with_note["score__coverage_hole"].iloc[0] == without["score__coverage_hole"].iloc[0]
        assert "no PCI" not in without["evidence"].iloc[0][0]


V2 = Path(__file__).resolve().parents[1] / "config" / "rules_v2.yaml"


def relation_row(**columns):
    base = {
        "cell_name": "4G_a", "tech": "lte", "window_end": T0,
        "z_med__rsrp_avg": 0.0, "z_med__sinr_dl_avg": 0.0, "x_ho_down_radio_stable": 3.0,
        "ho_isolated_fail": 0.3, "ho_isolated_fail_since_h": 72.0, "ho_target_radio_z": 0.0,
        "ho_target_site_fail_share": 0.3, "ho_no_pci_change": 1.0, "ho_worst_pair_fail": 0.3,
        "pci_confusion_ho": 0.0, "ho_conflict_pair_fail": 0.0, "ho_conflict_fail_since_h": float("nan"),
        "longest_run_h": 30.0, "dev_median": 4.0, "share_hours_beyond": 0.6, "hours_since_onset": 72.0,
    }
    return pd.DataFrame([{**base, **columns}])


class TestRulesV2Handover:
    def score(self, **columns):
        return score_table(relation_row(**columns), load_rules(V2))

    def test_isolated_failure_without_a_pci_conflict_is_typed(self):
        assert self.score()["score__handover_cluster"].iloc[0] >= 0.5

    def test_evidence_states_that_no_pci_change_is_on_record(self):
        text = " ".join(self.score()["evidence"].iloc[0])
        assert "no PCI change on record" in text

    def test_evidence_does_not_say_so_when_there_is_one(self):
        out = self.score(ho_no_pci_change=0.0, pci_confusion_ho=1.0, ho_conflict_pair_fail=0.3)
        text = " ".join(out["evidence"].iloc[0])
        assert "PCI conflict" in text and "no PCI change on record" not in text

    def test_weak_target_cell_blocks_the_type(self):
        assert self.score(ho_target_radio_z=4.0)["score__handover_cluster"].iloc[0] < 0.5

    def test_site_wide_failure_blocks_the_type(self):
        assert self.score(ho_target_site_fail_share=1.0)["score__handover_cluster"].iloc[0] < 0.5

    def test_unhealthy_source_radio_blocks_the_type(self):
        assert self.score(z_med__rsrp_avg=3.0)["score__handover_cluster"].iloc[0] < 0.5

    @pytest.mark.parametrize("quiet", [
        {"dev_median": 0.0, "longest_run_h": 0.0, "share_hours_beyond": 0.0, "x_ho_down_radio_stable": 0.0},
        {},
    ])
    def test_a_routine_pci_conflict_without_failures_changes_nothing(self, quiet):
        healthy = {**quiet, "ho_isolated_fail": 0.0, "ho_isolated_fail_since_h": float("nan"),
                   "ho_target_radio_z": float("nan"), "ho_target_site_fail_share": float("nan"),
                   "ho_worst_pair_fail": 0.02}
        off = self.score(**healthy, pci_confusion_ho=0.0)
        on = self.score(**healthy, pci_confusion_ho=1.0)
        for column in ("alert", "status", "hidden", "severity", "score__handover_cluster"):
            assert on[column].iloc[0] == off[column].iloc[0]
        assert on["score__handover_cluster"].iloc[0] == 0


class TestRulesV2Config:
    def test_loads_with_the_five_types_and_a_watch_rule(self):
        rules = load_rules(V2)
        assert rules.scorer == "rules_v2" and rules.watch is not None
        assert rules.watch.windows in (3, 4) and not rules.static_features

    def test_holiday_clause_does_not_apply_to_a_large_multi_kpi_shift(self):
        clause = {"cm_load_shift": -5.0, "duration_h": 30.0, "recovered": 0.0,
                  "z_med__ul_interference_dbm": 0.0, "ho_isolated_fail": 0.0}
        # A long run of bad hours on load KPIs is what a holiday looks like; several KPIs far out
        # together is not.
        load = score_table(relation_row(**clause, longest_run_h=16.0, multi3_5s_h=0.0), load_rules(V2))
        fault = score_table(relation_row(**clause, longest_run_h=16.0, multi3_5s_h=6.0), load_rules(V2))
        assert load["hidden"].iloc[0] and not fault["hidden"].iloc[0]
