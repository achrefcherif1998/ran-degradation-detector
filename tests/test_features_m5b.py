"""Features added for Milestone 5b."""
import numpy as np
import pandas as pd
import pytest

from ran_detect.features import (
    _afternoon_ul,
    _multi_kpi,
    _Scores,
    load_feature_config,
    relation_features,
)

END = pd.Timestamp("2024-07-01")
HOURS = pd.date_range(END - pd.Timedelta(days=10), END, freq="h", inclusive="left")
STOP = len(HOURS)


def scores(kpis, cells=("a",)):
    z = np.zeros((len(cells), STOP, len(kpis)))
    return _Scores(cells=list(cells), kpis=list(kpis), hours=HOURS, z=z, frozen=z.copy(), raw={})


class TestAfternoonUl:
    def test_afternoon_rise_shows_in_both_medians(self):
        s = scores(["ul_interference_dbm"])
        s.z[0, (HOURS.hour >= 12) & (HOURS.hour < 18), 0] = 2.0
        out = _afternoon_ul(s, STOP)
        assert out["ul_int_aft_72h"][0] == 2.0 and out["ul_int_aft_7d"][0] == 2.0

    def test_night_rise_does_not(self):
        s = scores(["ul_interference_dbm"])
        s.z[0, HOURS.hour < 6, 0] = 5.0
        out = _afternoon_ul(s, STOP)
        assert out["ul_int_aft_72h"][0] == 0.0 and out["ul_int_aft_7d"][0] == 0.0

    def test_three_bad_afternoons_move_the_72h_median_but_not_the_7_day_one(self):
        s = scores(["ul_interference_dbm"])
        s.z[0, -72:, 0] = 2.0
        out = _afternoon_ul(s, STOP)
        assert out["ul_int_aft_72h"][0] == 2.0 and out["ul_int_aft_7d"][0] == 0.0

    def test_hours_at_or_after_the_window_end_are_not_read(self):
        s = scores(["ul_interference_dbm"])
        stop = STOP - 72
        s.z[0, stop:, 0] = 9.0
        out = _afternoon_ul(s, stop)
        assert out["ul_int_aft_72h"][0] == 0.0 and out["ul_int_aft_7d"][0] == 0.0


class TestMultiKpi:
    window = slice(STOP - 72, STOP)
    kpis = ["rsrp_avg", "sinr_dl_avg", "cqi_avg", "erab_drop_rate_6h"]

    def test_counts_hours_in_which_several_kpis_are_beyond_together(self):
        s = scores(self.kpis)
        s.z[0, -10:, :3] = 6.0
        out = _multi_kpi(s, self.window)
        assert out["multi2_5s_h"][0] == 10 and out["multi3_5s_h"][0] == 10

    def test_the_same_kpis_in_different_hours_do_not_count(self):
        s = scores(self.kpis)
        for j in range(3):
            s.z[0, STOP - 60 + 10 * j : STOP - 50 + 10 * j, j] = 6.0
        out = _multi_kpi(s, self.window)
        assert out["multi2_5s_h"][0] == 0 and out["multi2_3s_h"][0] == 0

    def test_one_strong_kpi_is_single(self):
        s = scores(self.kpis)
        s.z[0, -48:, 0] = 12.0
        assert _multi_kpi(s, self.window)["multi2_3s_h"][0] == 0

    def test_three_sigma_is_counted_separately_from_five(self):
        s = scores(self.kpis)
        s.z[0, -5:, :2] = 4.0
        out = _multi_kpi(s, self.window)
        assert out["multi2_3s_h"][0] == 5 and out["multi2_5s_h"][0] == 0

    def test_trailing_means_are_not_kpis_of_their_own(self):
        s = scores(self.kpis)
        s.z[0, -5:, [0, 3]] = 6.0
        assert _multi_kpi(s, self.window)["multi2_5s_h"][0] == 0


class TestRelationFeatures:
    config = load_feature_config()

    def build(self, failing, changes=(), rsrp=None):
        """Source cell s with relations to t0..t3; `failing` maps a target to its failure rate."""
        targets = ["t0", "t1", "t2", "t3"]
        cells = pd.DataFrame({
            "cell_name": ["s", "s2", *targets], "tech": "lte",
            "site": ["S", "S2", "X", "X", "Y", "Z"], "pci": range(6),
            "neighbors": [targets, ["t0", "t1"], [], [], [], []],
        })
        rows = []
        for source, neighbors in (("s", targets), ("s2", ["t0", "t1"])):
            for n in neighbors:
                rate = failing.get((source, n), 0.01)
                for ts in pd.date_range(END - pd.Timedelta(days=7), END, freq="h", inclusive="left"):
                    bad = rate if ts >= END - pd.Timedelta(hours=72) else 0.01
                    rows.append((source, n, ts, 100.0, round(100 * (1 - bad))))
        rel = pd.DataFrame(rows, columns=["cell_name", "neighbor", "ts", "attempts", "successes"])
        log = pd.DataFrame(changes, columns=["ts", "cell_name", "parameter", "old_value", "new_value"])
        log["ts"] = pd.to_datetime(log["ts"])
        z = pd.Series(rsrp or {}, dtype=float).reindex(cells["cell_name"]).fillna(0.0)
        return relation_features(cells, log, rel, END, self.config, z).loc["s"]

    def test_healthy_relations(self):
        out = self.build({})
        assert out["ho_isolated_fail"] == 0 and np.isnan(out["ho_isolated_fail_since_h"])

    def test_one_failing_relation_is_isolated(self):
        out = self.build({("s", "t2"): 0.3})
        assert out["ho_isolated_fail"] == pytest.approx(0.3, abs=0.01)
        assert out["ho_isolated_fail_since_h"] == pytest.approx(72, abs=2)

    def test_two_failing_relations_are_isolated(self):
        out = self.build({("s", "t0"): 0.3, ("s", "t2"): 0.25})
        assert out["ho_isolated_fail"] == pytest.approx(0.3, abs=0.01)

    def test_three_failing_relations_are_not(self):
        out = self.build({("s", "t0"): 0.3, ("s", "t1"): 0.3, ("s", "t2"): 0.3})
        assert out["ho_isolated_fail"] == 0

    def test_radio_of_the_failing_target(self):
        out = self.build({("s", "t2"): 0.3}, rsrp={"t2": 4.0, "t3": 9.0})
        assert out["ho_target_radio_z"] == 4.0

    def test_every_relation_towards_the_target_site_failing(self):
        x2 = {(s, t): 0.3 for s in ("s", "s2") for t in ("t0", "t1")}
        assert self.build(x2)["ho_target_site_fail_share"] == 1.0

    def test_only_one_cell_of_the_target_site_failing(self):
        out = self.build({("s", "t0"): 0.3, ("s2", "t0"): 0.3})
        assert out["ho_target_site_fail_share"] == 0.5

    def test_no_pci_change_on_record(self):
        assert self.build({("s", "t2"): 0.3})["ho_no_pci_change"] == 1

    def test_pci_change_on_a_failing_target_is_on_record(self):
        change = [(END - pd.Timedelta(days=4), "t2", "pci", 4, 99)]
        assert self.build({("s", "t2"): 0.3}, change)["ho_no_pci_change"] == 0

    def test_pci_change_on_an_uninvolved_cell_is_not(self):
        change = [(END - pd.Timedelta(days=4), "t3", "pci", 5, 99)]
        assert self.build({("s", "t2"): 0.3}, change)["ho_no_pci_change"] == 1
