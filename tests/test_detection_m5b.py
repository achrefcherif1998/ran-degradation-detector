"""Scoring definitions added by docs/M5B_PROTOCOL.md, on hand-made detector output."""
import numpy as np
import pandas as pd
import pytest

from ran_detect.rules import TYPES
from ran_eval import detection_m5b as m5b

T0 = pd.Timestamp("2024-07-01")
H = pd.Timedelta(hours=1)


def scored(*alerts, cells=("4G_a", "4G_b", "4G_fdd", "5G_a", "5G_b"), windows=20):
    """A quiet grid of window ends; each alert is (cell, first window, last window, {column: value})."""
    frames = []
    for cell in cells:
        frames.append(pd.DataFrame({
            "seed": 1, "cell_name": cell, "tech": "lte" if cell.startswith("4G") else "nr",
            "window_end": [T0 + 6 * H * i for i in range(windows)],
            "alert": False, "hidden": False, "status": "none", "severity": 0.0,
            **{f"score__{t}": 0.0 for t in TYPES},
        }))
    out = pd.concat(frames, ignore_index=True)
    for cell, first, last, values in alerts:
        at = (out.cell_name == cell) & out.window_end.between(T0 + 6 * H * first, T0 + 6 * H * last)
        out.loc[at, ["alert", "status"]] = [True, "typed"]
        for column, value in values.items():
            out.loc[at, column] = value
    return out


def truth(*events):
    rows = []
    for i, (kind, cells, params) in enumerate(events):
        rows.append({
            "seed": 1, "scenario_id": f"e{i}", "scenario_type": kind, "cell_names": list(cells),
            "spill_cells": {}, "params": params, "severity": params.pop("severity", 0.5),
            "start": T0 + 12 * H, "end": T0 + 90 * H,
        })
    return pd.DataFrame(rows)


CELLS = pd.DataFrame({
    "seed": 1,
    "cell_name": ["4G_a", "4G_b", "4G_fdd", "5G_a", "5G_b"],
    "site": ["X", "Y", "X", "X", "Y"],
    "duplex_mode": ["TDD", "TDD", "FDD", "TDD", "TDD"],
    "anchor_lte_cell": [None, None, None, "4G_a", "4G_b"],
})


class TestTimeToWorklist:
    def test_hours_from_onset_to_the_first_worklist_window(self):
        s = scored(("4G_a", 7, 10, {}))
        out = m5b.time_to_worklist(s, truth(("step_change", ["4G_a"], {})))
        assert list(out) == [30.0]

    def test_watch_and_pending_and_hidden_do_not_count(self):
        for column, value in [("status", "watch"), ("status", "cause_pending"), ("hidden", True)]:
            s = scored(("4G_a", 7, 10, {column: value}))
            assert np.isinf(m5b.time_to_worklist(s, truth(("step_change", ["4G_a"], {})))).all()

    def test_an_alert_after_the_event_does_not_count(self):
        s = scored(("4G_a", 17, 19, {}))
        assert np.isinf(m5b.time_to_worklist(s, truth(("step_change", ["4G_a"], {})))).all()


class TestDriftByEffectiveDb:
    def test_detection_is_over_events_from_2_db(self):
        t = truth(("interference_drift", ["4G_a"], {"severity": 0.3}),
                  ("interference_drift", ["4G_b"], {"severity": 0.05}))
        out = m5b.drift_by_effective_db(scored(("4G_a", 7, 15, {"score__interference_drift": 0.9})), t)
        assert out["detected__drift_2db"] == 1.0 and out["events__drift_2db"] == 1

    def test_typing_is_over_events_from_4_db(self):
        t = truth(("interference_drift", ["4G_a"], {"severity": 0.3}),
                  ("interference_drift", ["4G_b"], {"severity": 0.15}))
        out = m5b.drift_by_effective_db(scored(("4G_a", 7, 15, {"score__interference_drift": 0.9})), t)
        assert out["typed__drift_4db"] == 1.0 and out["events__drift_4db"] == 1


class TestCositedPairs:
    events = staticmethod(lambda: truth(("interference_drift", ["5G_a"], {"weather": "w"}),
                                        ("interference_drift", ["4G_a"], {"weather": "w"})))

    def test_linked_when_both_are_on_the_worklist_at_one_window(self):
        s = scored(("4G_a", 5, 9, {}), ("5G_a", 8, 12, {}))
        assert m5b.cosited_pairs(s, self.events()) == (1, 1)

    def test_not_linked_when_they_never_overlap(self):
        s = scored(("4G_a", 5, 7, {}), ("5G_a", 9, 12, {}))
        assert m5b.cosited_pairs(s, self.events()) == (0, 1)


class TestAnchors:
    def test_anchor_on_the_worklist_during_an_nr_only_fault(self):
        t = truth(("coverage_hole", ["5G_a"], {}), ("coverage_hole", ["5G_b"], {}))
        assert m5b.anchors_listed(scored(("4G_a", 5, 9, {})), t, CELLS) == (1, 2)

    def test_cosited_ducts_are_not_nr_only(self):
        t = truth(("interference_drift", ["5G_a"], {"weather": "w"}))
        assert m5b.anchors_listed(scored(), t, CELLS) == (0, 0)

    def test_an_anchor_touched_by_another_event_is_left_out(self):
        t = truth(("coverage_hole", ["5G_a"], {}), ("step_change", ["4G_a"], {}))
        assert m5b.anchors_listed(scored(("4G_a", 5, 9, {})), t, CELLS) == (0, 0)


class TestFddAtDuctedSites:
    def test_untouched_fdd_cell_on_the_worklist(self):
        t = truth(("interference_drift", ["4G_a"], {}))
        assert m5b.fdd_at_ducted_sites(scored(("4G_fdd", 5, 9, {})), t, CELLS) == (1, 1)

    def test_outside_the_duct_it_does_not_count(self):
        t = truth(("interference_drift", ["4G_a"], {}))
        assert m5b.fdd_at_ducted_sites(scored(("4G_fdd", 18, 19, {})), t, CELLS) == (0, 1)

    def test_an_fdd_cell_touched_by_an_event_is_left_out(self):
        t = truth(("interference_drift", ["4G_a"], {}), ("step_change", ["4G_fdd"], {}))
        assert m5b.fdd_at_ducted_sites(scored(), t, CELLS) == (0, 0)


class TestDecoys:
    decoy = staticmethod(lambda: truth(("handover_decoy", ["4G_a", "4G_b"], {"kind": "x2_fault"})))

    def test_typed_if_any_source_is_listed_with_a_handover_score(self):
        s = scored(("4G_b", 6, 6, {"score__handover_cluster": 0.7}))
        assert m5b.decoys_typed(s, self.decoy())["x2_fault"] == (1, 1)

    def test_an_alert_with_a_low_handover_score_is_fine(self):
        s = scored(("4G_b", 6, 9, {"score__handover_cluster": 0.4}))
        assert m5b.decoys_typed(s, self.decoy())["x2_fault"] == (0, 1)

    def test_a_high_score_off_the_worklist_is_fine(self):
        s = scored(("4G_b", 6, 9, {"score__handover_cluster": 0.9, "status": "watch"}))
        assert m5b.decoys_typed(s, self.decoy())["x2_fault"] == (0, 1)


def relation_row(**columns):
    """One LTE cell-window with handovers failing on one relation."""
    base = {
        "cell_name": "4G_a", "tech": "lte", "window_end": T0,
        "z_med__rsrp_avg": 0.0, "z_med__sinr_dl_avg": 0.0, "x_ho_down_radio_stable": 3.0,
        "ho_isolated_fail": 0.3, "ho_isolated_fail_since_h": 72.0, "ho_worst_pair_fail": 0.3,
        "pci_confusion_ho": 0.0, "ho_conflict_pair_fail": 0.0,
        "longest_run_h": 30.0, "dev_median": 4.0, "share_hours_beyond": 0.6, "hours_since_onset": 72.0,
    }
    return pd.DataFrame([{**base, **columns}])


class TestRoutinePci:
    def features(self):
        healthy = {"ho_isolated_fail": 0.0, "ho_isolated_fail_since_h": np.nan, "ho_worst_pair_fail": 0.02}
        return pd.concat([relation_row(**healthy), relation_row(), relation_row(**healthy)], ignore_index=True)

    def test_v2_changes_nothing(self):
        from ran_detect.rules import load_rules
        assert m5b.routine_pci_changes(self.features(), load_rules("config/rules_v2.yaml")) == (0, 2)

    def test_a_rule_that_scores_a_bare_conflict_is_caught(self):
        from ran_detect.rules import Evidence, load_rules
        rules = load_rules("config/rules_v2.yaml")
        bad = rules.types["handover_cluster"].model_copy(update={
            "gate": [Evidence(feature="pci_confusion_ho", ramp=(0, 1), text="pci")],
            "support": [], "contradict": [],
        })
        rules = rules.model_copy(update={"types": {**rules.types, "handover_cluster": bad}})
        assert m5b.routine_pci_changes(self.features(), rules) == (2, 2)


class TestMarks:
    def test_every_registered_mark_is_checked(self):
        assert len(m5b.MARKS) == 41

    @pytest.mark.parametrize("value,passes", [(1.30, True), (1.31, False), (np.nan, False)])
    def test_healthy_false_episode_mark(self, value, passes):
        table = m5b.check_marks({"healthy/false_per_100_cells_week": value}).set_index("metric")
        assert bool(table.loc["healthy/false_per_100_cells_week", "passes"]) is passes
