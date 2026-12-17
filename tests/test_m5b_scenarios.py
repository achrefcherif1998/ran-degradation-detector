"""NR faults, co-sited ducts and handover decoys (Milestone 5b simulator work)."""
import math
from datetime import date

import numpy as np
import pytest

from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile, load_scenario_file
from ran_sim.topology import generate_topology

SEED = 4
DATASET = {"id": "t", "seed": SEED, "start": date(2024, 6, 3)}
NR_FILE = "config/scenarios/m5b_nr.yaml"


@pytest.fixture(scope="module")
def cells():
    return generate_topology(seed=SEED)[1]


def inject(cells, *scenarios):
    return build_injections(ScenarioFile.model_validate({"dataset": DATASET, "scenarios": list(scenarios)}), cells)


def drift(name, cell, **params):
    return {"id": name, "type": "interference_drift", "start_day": 25, "target": {"cells": [cell]},
            "params": {"duration_days": 10, "ramp_days": 3, "peak_db": 14, "spill": 0.0, **params}}


def test_two_ducts_with_the_same_weather_key_share_heat_and_timing(cells):
    tdd = sorted(c.name for c in cells if c.duplex_mode == "TDD" and c.area_type == "coastal")
    lte = next(n for n in tdd if n.startswith("4G_"))
    nr = next(n for n in tdd if n.startswith("5G_"))
    inj = inject(cells, drift("a", lte, weather="w1"), drift("b", nr, weather="w1"))
    a, b = inj.hooks[lte]["ul_noise_offset_db"], inj.hooks[nr]["ul_noise_offset_db"]
    np.testing.assert_allclose(a / a.max(), b / b.max())
    other = inject(cells, drift("b", nr, weather="w2")).hooks[nr]["ul_noise_offset_db"]
    assert not np.allclose(b / b.max(), other / other.max())


def test_a_duct_without_a_weather_key_serializes_as_before(cells):
    spec = ScenarioFile.model_validate({"dataset": DATASET, "scenarios": [drift("a", "4G_x")]})
    assert "weather" not in spec.model_dump(mode="json")["scenarios"][0]["params"]


def decoy(cell, kind, **params):
    return {"id": "d", "type": "handover_decoy", "start_day": 25, "target": {"cells": [cell]},
            "params": {"duration_days": 6, "kind": kind, "failure_rate": 0.3, **params}}


@pytest.fixture(scope="module")
def listed_cell(cells):
    by_name = {c.name: c for c in cells}
    for c in cells:
        outside = [s for s in cells if c.name in s.neighbors and s.site != c.site]
        if c.name.startswith("4G_") and outside and len({by_name[n].site for n in c.neighbors}) > 1:
            return c
    raise AssertionError("no LTE cell is listed from another site")


def test_target_coverage_hole_fails_only_relations_towards_the_weak_cell(cells, listed_cell):
    inj = inject(cells, decoy(listed_cell.name, "target_coverage_hole", rsrp_loss_db=10))
    sources = {c.name for c in cells if listed_cell.name in c.neighbors}
    assert set(inj.ho_pairs) == sources
    assert all(set(pairs) == {listed_cell.name} for pairs in inj.ho_pairs.values())
    assert inj.hooks[listed_cell.name]["rsrp_offset_db"].min() == -10
    assert not any(r["parameter"] == "pci" for r in inj.change_log)


def test_x2_fault_fails_every_relation_towards_the_site_from_other_sites(cells, listed_cell):
    inj = inject(cells, decoy(listed_cell.name, "x2_fault"))
    site = {c.name: c.site for c in cells}
    expected = {}
    for c in cells:
        towards = {n for n in c.neighbors if site[n] == listed_cell.site}
        if c.name.startswith("4G_") and c.site != listed_cell.site and towards:
            expected[c.name] = towards
    assert {s: set(p) for s, p in inj.ho_pairs.items()} == expected
    assert not any("rsrp_offset_db" in h for h in inj.hooks.values())


def test_decoy_ground_truth_names_sources_and_kind(cells, listed_cell):
    (record,) = inject(cells, decoy(listed_cell.name, "x2_fault")).ground_truth
    assert record["scenario_type"] == "handover_decoy"
    assert record["params"]["kind"] == "x2_fault"
    assert record["params"]["sources"] and set(record["params"]["sources"]) == set(record["cell_names"])


@pytest.fixture(scope="module")
def resolved():
    return load_scenario_file(NR_FILE, seed=SEED)


def test_nr_file_has_the_registered_event_types(resolved):
    kinds = [s.type for s in resolved.scenarios]
    assert kinds.count("coverage_hole") == 6
    assert 1 <= kinds.count("handover_decoy") <= 6
    assert all(s.target.cells[0].startswith("5G_") for s in resolved.scenarios if s.type == "coverage_hole")


def test_cosited_ducts_share_site_weather_and_timing(resolved, cells):
    site = {c.name: c.site for c in cells}
    groups = {}
    for s in resolved.scenarios:
        if s.type == "interference_drift" and s.params.weather:
            groups.setdefault(s.params.weather, []).append(s)
    assert groups
    for pair in groups.values():
        assert sorted(s.target.cells[0][:2] for s in pair) == ["4G", "5G"]
        assert len({site[s.target.cells[0]] for s in pair}) == 1
        assert len({(s.start_day, s.params.start_hour, s.params.duration_days, s.params.ramp_days, s.params.peak_db) for s in pair}) == 1


def test_every_nr_duct_has_at_least_4_db_effective(resolved, cells):
    by_name = {c.name: c for c in cells}
    ducts = [s for s in resolved.scenarios if s.type == "interference_drift" and s.target.cells[0].startswith("5G_")]
    assert ducts
    for s in ducts:
        c = by_name[s.target.cells[0]]
        assert c.band == "n78" and c.area_type == "coastal"
        assert s.params.peak_db * c.facing_sea * math.exp(-c.distance_to_coast_km / s.params.inland_decay_km) >= 4


def test_events_do_not_share_cells(resolved, cells):
    seen = set()
    for record in build_injections(resolved, cells).ground_truth:
        touched = {*record["cell_names"], *record["spill_cells"], record["params"].get("target_cell")} - {None}
        assert not touched & seen
        seen |= touched


def test_allow_fewer_places_what_fits_instead_of_failing():
    raw = {
        "dataset": {"id": "t", "seed": 4, "start": "2024-06-03"},
        "randomize": {"start_days": [24, 36], "events": [{
            "type": "handover_decoy", "count": 60, "allow_fewer": True, "select": {"tech": "lte"},
            "max_cells": 28, "start_hours": [2],
            "params": {"kind": "x2_fault", "duration_days": 5, "failure_rate": 0.3},
        }]},
    }
    from ran_sim.mixed import resolve
    placed = resolve(raw).scenarios
    assert 0 < len(placed) < 60
    without = {**raw["randomize"]["events"][0]}
    without.pop("allow_fewer")
    with pytest.raises(ValueError, match="no cell left"):
        resolve({**raw, "randomize": {**raw["randomize"], "events": [without]}})


def test_m4_mixed_coverage_holes_may_be_fewer_on_a_crowded_topology():
    import yaml
    with open("config/scenarios/m4_mixed.yaml") as f:
        events = yaml.safe_load(f)["randomize"]["events"]
    assert next(e for e in events if e["type"] == "coverage_hole")["allow_fewer"] is True
