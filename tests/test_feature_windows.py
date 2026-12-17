"""The window runner, and the guarantee that features only use data before the window end."""
import zlib
from typing import Any

import numpy as np
import pandas as pd
import pytest

from ran_detect.features import Inputs, build_feature_table, window_ends
from ran_sim.change_log import build_change_log
from ran_sim.generator import generate_ho_relations, generate_kpi_series
from ran_sim.scenarios import DatasetSpec
from ran_sim.topology import generate_topology

SEED = 1  # a dev seed
START = pd.Timestamp("2024-06-03")


def small_network() -> Inputs:
    """Six sites of the seed-1 topology, healthy, with KPIs, relations and a change log."""
    sites, all_cells = generate_topology(seed=SEED)
    keep = {f"site_{i}" for i in range(1, 7)}
    cells = [c for c in all_cells if c.site in keep]
    by_name = {c.name: c for c in all_cells}
    kpis: dict[str, list[pd.DataFrame]] = {"lte": [], "nr": []}
    relations = []
    for cell in cells:
        cell_seed = (SEED + zlib.crc32(cell.name.encode())) % 2**31
        df = generate_kpi_series(cell, seed=cell_seed, day_seed=SEED, start=START.date())
        tech = "lte" if cell.name.startswith("4G_") else "nr"
        kpis[tech].append(df.drop(columns=["meta"]).assign(cell_name=cell.name))
        if tech == "lte":
            rel = generate_ho_relations(cell, by_name, df, cell_seed)
            relations.append(rel.assign(cell_name=cell.name))
    table = pd.DataFrame([{
        "cell_name": c.name, "tech": "lte" if c.name.startswith("4G_") else "nr",
        "site": c.site, "area_type": c.area_type, "duplex_mode": c.duplex_mode,
        "facing_sea": c.facing_sea, "pci": c.pci, "neighbors": list(c.neighbors),
    } for c in cells])
    log = pd.DataFrame(build_change_log(DatasetSpec(id="t", seed=SEED, start=START.date()), all_cells, []))
    log["ts"] = log["ts"].dt.tz_localize(None)
    return Inputs(
        kpis={t: pd.concat(f, ignore_index=True) for t, f in kpis.items() if f},
        cells=table, change_log=log, ho_relations=pd.concat(relations, ignore_index=True),
    )


@pytest.fixture(scope="module")
def inputs() -> Inputs:
    return small_network()


def scrambled_from(inputs: Inputs, t: pd.Timestamp) -> Inputs:
    """The same inputs with everything at or after `t` replaced by nonsense."""
    rng = np.random.default_rng(0)
    kpis = {}
    for tech, df in inputs.kpis.items():
        out = df.copy()
        later = out["ts"] >= t
        for col in out.columns.drop(["ts", "cell_name"]):
            out[col] = out[col].astype(float)
            out.loc[later, col] = rng.normal(500, 100, int(later.sum()))
        kpis[tech] = out
    rel = inputs.ho_relations.copy()
    later = rel["ts"] >= t
    rel.loc[later, "attempts"] = 10_000.0
    rel.loc[later, "successes"] = 0.0
    lte = inputs.cells.query("tech == 'lte'")
    future: list[dict[str, Any]] = [
        {"ts": t + pd.Timedelta(hours=h), "cell_name": row.cell_name, "parameter": "pci",
         "old_value": row.pci, "new_value": int(lte.pci.iloc[0])}
        for h in (0, 5) for row in lte.itertuples()
    ]
    log = pd.concat([inputs.change_log, pd.DataFrame(future)], ignore_index=True)
    return Inputs(kpis=kpis, cells=inputs.cells, change_log=log, ho_relations=rel)


def test_windows_end_every_6_hours_from_day_24_to_day_42() -> None:
    ends = window_ends(START)
    assert len(ends) == 73
    assert ends[0] == START + pd.Timedelta(days=24)
    assert ends[-1] == START + pd.Timedelta(days=42)
    assert (pd.Series(ends).diff().dropna() == pd.Timedelta(hours=6)).all()


def test_one_row_per_cell_and_window(inputs: Inputs) -> None:
    ends = window_ends(START)[10:13]
    table = build_feature_table(inputs, START, ends=ends)
    assert len(table) == 3 * len(inputs.cells)
    assert not table.duplicated(["cell_name", "window_end"]).any()


@pytest.mark.parametrize("hours", [27 * 24 + 6, 33 * 24 + 18, 39 * 24])
def test_no_lookahead(inputs: Inputs, hours: int) -> None:
    t = START + pd.Timedelta(hours=hours)
    clean = build_feature_table(inputs, START, ends=[t])
    dirty = build_feature_table(scrambled_from(inputs, t), START, ends=[t])
    pd.testing.assert_frame_equal(clean, dirty)


def test_the_scramble_would_be_noticed_by_a_later_window(inputs: Inputs) -> None:
    t = START + pd.Timedelta(days=30)
    later = [t + pd.Timedelta(hours=12)]
    clean = build_feature_table(inputs, START, ends=later)
    dirty = build_feature_table(scrambled_from(inputs, t), START, ends=later)
    assert not clean.equals(dirty)


def test_deterministic(inputs: Inputs) -> None:
    ends = window_ends(START)[-2:]
    pd.testing.assert_frame_equal(
        build_feature_table(inputs, START, ends=ends), build_feature_table(inputs, START, ends=ends)
    )


def test_no_lookahead_when_later_windows_are_built_in_the_same_run(inputs: Inputs) -> None:
    # Scores are computed once for all windows, so the earlier rows must not move
    # when the data behind a later window changes.
    t, last = START + pd.Timedelta(hours=30 * 24 + 6), START + pd.Timedelta(days=41)
    alone = build_feature_table(inputs, START, ends=[t])
    together = build_feature_table(scrambled_from(inputs, t), START, ends=[t, last])
    earlier = together[together.window_end == t].reset_index(drop=True)
    pd.testing.assert_frame_equal(alone, earlier[alone.columns])
