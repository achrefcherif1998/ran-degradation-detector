"""Context features: neighbours, same-site cells, change_log and PCI relations."""
import numpy as np
import pandas as pd
import pytest

from ran_detect.features import (
    change_within_24h,
    load_feature_config,
    neighbor_share,
    other_technology_share,
    pair_features,
    volte_share_on_tdd,
)

CONFIG = load_feature_config()
T = pd.Timestamp("2024-07-01 06:00")
NEIGHBORS = [f"n{i}" for i in range(8)]


def cells(**pci: int) -> pd.DataFrame:
    """Source cell `s` with 8 neighbours, ordered by handover traffic. PCIs can be overridden."""
    pcis = {"s": 100, **{n: 200 + i for i, n in enumerate(NEIGHBORS)}, **pci}
    return pd.DataFrame([
        {"cell_name": n, "tech": "lte", "pci": p, "neighbors": NEIGHBORS if n == "s" else []}
        for n, p in pcis.items()
    ])


def relations(fail: dict[str, float] | None = None) -> pd.DataFrame:
    weights = 1 / np.arange(1, 9)
    weights = weights / weights.sum()
    ts = pd.date_range(T - pd.Timedelta(days=7), T, freq="h", inclusive="left")
    frames = []
    for name, w in zip(NEIGHBORS, weights, strict=True):
        attempts = float(round(100 * w))
        rate = (fail or {}).get(name, 0.01)
        frames.append(pd.DataFrame({
            "cell_name": "s", "neighbor": name, "ts": ts,
            "attempts": attempts, "successes": attempts * (1 - rate),
        }))
    return pd.concat(frames, ignore_index=True)


def log(*events: tuple[str, str, int, int, float]) -> pd.DataFrame:
    """(cell, parameter, old, new, hours before T)"""
    return pd.DataFrame(
        [{"cell_name": c, "parameter": p, "old_value": o, "new_value": n,
          "ts": T - pd.Timedelta(hours=h)} for c, p, o, n, h in events],
        columns=["cell_name", "parameter", "old_value", "new_value", "ts"],
    ).astype({"ts": "datetime64[ns]"})


def confusion(table: pd.DataFrame, changes: pd.DataFrame) -> float:
    out = pair_features(table, changes, relations(), T, CONFIG)
    return float(out.loc["s", "pci_confusion_ho"])


# --- PCI: a conflict counts only on a relation with significant handover traffic ---

def test_no_conflict() -> None:
    assert confusion(cells(), log()) == 0


def test_same_pci_on_two_strong_neighbours() -> None:
    assert confusion(cells(n0=300, n1=300), log()) == 1


def test_same_pci_on_one_strong_and_one_weak_neighbour() -> None:
    assert confusion(cells(n1=300, n7=300), log()) == 1


def test_same_pci_on_two_weak_neighbours_does_not_count() -> None:
    assert confusion(cells(n6=300, n7=300), log()) == 0


def test_neighbour_with_the_source_cells_own_pci_is_a_collision() -> None:
    assert confusion(cells(n0=100), log()) == 1


def test_mod3_conflict_alone_is_not_a_confusion() -> None:
    # 400 is unused, and 400 % 3 == 100 % 3
    assert confusion(cells(n0=400), log()) == 0


def test_a_logged_change_creates_the_conflict_from_its_timestamp_on() -> None:
    assert confusion(cells(), log(("n0", "pci", 200, 201, 5))) == 1


def test_a_change_at_or_after_t_does_not_exist_yet() -> None:
    assert confusion(cells(), log(("n0", "pci", 200, 201, 0))) == 0
    assert confusion(cells(), log(("n0", "pci", 200, 201, -3))) == 0


def test_a_reverted_change_no_longer_conflicts() -> None:
    changes = log(("n0", "pci", 200, 201, 100), ("n0", "pci", 201, 200, 5))
    assert confusion(cells(), changes) == 0


# --- handover failures per relation ---

def test_worst_pair_failure_rate() -> None:
    out = pair_features(cells(), log(), relations({"n1": 0.30}), T, CONFIG)
    assert out.loc["s", "ho_worst_pair_fail"] == pytest.approx(0.30, abs=0.01)


def test_relations_with_too_few_attempts_are_ignored() -> None:
    rel = relations()
    sparse = (rel.neighbor == "n7") & (rel.ts < T - pd.Timedelta(hours=2))
    rel.loc[sparse, ["attempts", "successes"]] = 0.0
    rel.loc[(rel.neighbor == "n7") & ~sparse, "successes"] = 0.0
    out = pair_features(cells(), log(), rel, T, CONFIG)
    assert out.loc["s", "ho_worst_pair_fail"] < 0.05


def test_glitched_counters_are_ignored() -> None:
    rel = relations()
    rel.loc[rel.index[:5], ["attempts", "successes"]] = -9999.0
    out = pair_features(cells(), log(), rel, T, CONFIG)
    assert 0 <= out.loc["s", "ho_worst_pair_fail"] < 0.05


# --- change_log ---

@pytest.mark.parametrize("hours,expected", [(1, 1), (24, 1), (25, 0), (0, 0), (-1, 0)])
def test_change_within_24h(hours: float, expected: int) -> None:
    out = change_within_24h(log(("a", "tilt", 4, 6, hours)), ["a", "b"], T)
    assert list(out) == [expected, 0]


# --- neighbours and same-site cells ---

def test_neighbor_share() -> None:
    table = cells()
    affected = pd.Series(False, index=table.cell_name)
    affected[["n0", "n1"]] = True
    out = neighbor_share(table, affected)
    assert out["s"] == 0.25
    assert np.isnan(out["n0"])


def test_other_technology_share() -> None:
    table = pd.DataFrame({
        "cell_name": ["4G_a", "4G_b", "5G_a", "4G_c"],
        "tech": ["lte", "lte", "nr", "lte"],
        "site": ["site_1", "site_1", "site_1", "site_2"],
    })
    share = pd.Series([0.1, 0.2, 0.7, 0.3], index=table.cell_name)
    out = other_technology_share(table, share)
    assert out["4G_a"] == 0.7 and out["4G_b"] == 0.7
    assert out["5G_a"] == 0.2
    assert np.isnan(out["4G_c"])


def test_volte_share_on_tdd() -> None:
    table = pd.DataFrame({
        "cell_name": ["a", "b", "c"], "site": ["site_1"] * 3,
        "duplex_mode": ["FDD", "TDD", "TDD"],
    })
    out = volte_share_on_tdd(table, pd.Series([60.0, 30.0, 10.0], index=table.cell_name))
    assert out["a"] == pytest.approx(0.4) and out["b"] == pytest.approx(0.4)


# --- Milestone 5: failures on the conflicting pair itself ---


def conflict_fail(table: pd.DataFrame, fail: dict[str, float]) -> float:
    out = pair_features(table, log(), relations(fail), T, CONFIG)
    return float(out.loc["s", "ho_conflict_pair_fail"])


def test_failures_on_the_conflicting_pair() -> None:
    assert conflict_fail(cells(n0=300, n1=300), {"n1": 0.30}) == pytest.approx(0.30, abs=0.02)


def test_conflict_with_one_neighbour_and_failures_toward_another_is_zero() -> None:
    out = pair_features(cells(n0=300, n1=300), log(), relations({"n2": 0.40}), T, CONFIG)
    assert out.loc["s", "pci_confusion_ho"] == 1
    assert out.loc["s", "ho_worst_pair_fail"] > 0.35
    assert out.loc["s", "ho_conflict_pair_fail"] < 0.05


def test_failures_without_any_conflict_are_zero() -> None:
    assert conflict_fail(cells(), {"n0": 0.40}) == 0


def test_failures_on_a_weak_conflicting_pair_do_not_count() -> None:
    assert conflict_fail(cells(n0=300, n7=300), {"n7": 0.40}) < 0.05


def test_hours_since_conflicting_pair_started_failing() -> None:
    rel = relations()
    late = (rel.neighbor == "n0") & (rel.ts >= T - pd.Timedelta(hours=18))
    rel.loc[late, "successes"] = rel.loc[late, "attempts"] * 0.6
    out = pair_features(cells(n0=300, n1=300), log(), rel, T, CONFIG)
    assert out.loc["s", "ho_conflict_fail_since_h"] == 18


def test_no_failing_conflicting_pair_has_no_onset() -> None:
    out = pair_features(cells(n0=300, n1=300), log(), relations(), T, CONFIG)
    assert np.isnan(out.loc["s", "ho_conflict_fail_since_h"])
