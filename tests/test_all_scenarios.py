"""The combined scenario file: every type at once, checked on the whole dataset."""
import pandas as pd
import pytest

from ran_sim import GeneratorConfig, TopologyConfig
from ran_sim.generator import generate_all_dataframes
from ran_sim.injectors import build_injections
from ran_sim.scenarios import load_scenario_file
from ran_sim.topology import generate_topology

SPEC = load_scenario_file("config/scenarios/m2_all.yaml")
_, CELLS = generate_topology(seed=42)
INJ = build_injections(SPEC, CELLS)


def test_every_scenario_type_is_present_with_the_right_label():
    assert {r["scenario_type"]: r["label"] for r in INJ.ground_truth} == {
        "interference_drift": "degradation",
        "congestion": "degradation",
        "step_change": "degradation",
        "coverage_hole": "degradation",
        "handover_cluster": "degradation",
        "stadium_spike": "benign_event",
        "public_holiday": "benign_event",
    }


def test_no_cell_is_touched_by_two_scenarios():
    seen: dict[str, str] = {}
    for record in INJ.ground_truth:
        for name in [*record["cell_names"], *record["spill_cells"]]:
            assert name not in seen, f"{name}: {seen.get(name)} and {record['scenario_id']}"
            seen[name] = record["scenario_id"]


@pytest.fixture(scope="module")
def datasets():
    cfg = GeneratorConfig(
        topology=TopologyConfig(sites={}, area_params={}, scenarios=[]),
        scenarios=[], seed=42, dataset_id="t",
    )

    def cells(hooks):
        out = {}
        for df in generate_all_dataframes(cfg, start=SPEC.dataset.start, hooks=hooks):
            for name, g in df.groupby(df.meta.str["cell_name"]):
                out[name] = g.drop(columns="meta").dropna(axis=1, how="all").reset_index(drop=True)
        return out

    return cells(None), cells(INJ.hooks)


def test_cells_outside_every_scenario_are_unchanged(datasets):
    healthy, injected = datasets
    untouched = set(healthy) - set(INJ.hooks)
    assert len(untouched) > 200
    for name in untouched:
        pd.testing.assert_frame_equal(healthy[name], injected[name], check_exact=True)


@pytest.mark.parametrize("record", INJ.ground_truth, ids=lambda r: r["scenario_id"])
def test_kpis_change_on_every_recorded_cell_and_only_inside_its_window(datasets, record):
    healthy, injected = datasets
    start, end = (pd.Timestamp(record[k].replace(tzinfo=None)) for k in ("start", "end"))
    for name in [*record["cell_names"], *record["spill_cells"]]:
        a, b = healthy[name], injected[name]
        differs = ((a != b) & ~(a.isna() & b.isna())).any(axis=1)
        assert differs.any(), name
        assert a.ts[differs].min() >= start and a.ts[differs].max() < end, name
