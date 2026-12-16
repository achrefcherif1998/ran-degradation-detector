"""Peninsula layout, facing_sea, and the absence of ducting in the healthy baseline."""
from collections import Counter

import pandas as pd
import pytest

from ran_sim.generator import generate_kpi_series
from ran_sim.topology import (
    _load_topology_config,
    classify_location,
    create_latent_parameters,
    facing_sea_score,
    generate_topology,
    land_polygon,
)

SITES, CELLS = generate_topology(seed=42)


def _inside(lat, lon, polygon):
    inside = False
    for (a1, o1), (a2, o2) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if (a1 > lat) != (a2 > lat) and lon < o1 + (lat - a1) * (o2 - o1) / (a2 - a1):
            inside = not inside
    return inside


def test_sites_and_cells_lie_on_land():
    land = land_polygon()
    assert [s.name for s in SITES.values() if not _inside(s.lat, s.lon, land)] == []
    assert [c.name for c in CELLS if not _inside(c.lat, c.lon, land)] == []


def test_area_type_comes_from_geometry():
    for site in SITES.values():
        assert classify_location(site.lat, site.lon) == (
            site.area_type, pytest.approx(site.distance_to_coast_km)
        )
    for cell in CELLS:
        assert cell.area_type == SITES[cell.site].area_type


def test_area_mix():
    counts = Counter(s.area_type for s in SITES.values())
    assert len(SITES) == 40
    assert counts["urban"] >= 4
    assert counts["coastal"] >= 10
    assert counts["suburban"] > 0 and counts["rural"] > 0
    assert all(s.distance_to_coast_km <= 5 for s in SITES.values() if s.area_type == "coastal")


def test_urban_sites_form_3_or_4_centres():
    geo = _load_topology_config()["geography"]
    assert 3 <= len(geo["urban_centres"]) <= 4
    from ran_sim.topology import Position

    used = set()
    for s in SITES.values():
        if s.area_type == "urban":
            dists = [Position.distance(s.lat, s.lon, a, b) for a, b in geo["urban_centres"]]
            assert min(dists) <= geo["urban_radius_km"]
            used.add(dists.index(min(dists)))
    assert len(used) == len(geo["urban_centres"])


def test_layout_is_two_dimensional():
    xy = pd.DataFrame([(s.lon, s.lat) for s in SITES.values()], columns=["lon", "lat"])
    assert abs(xy.lon.corr(xy.lat)) < 0.85


def test_facing_sea_is_a_fraction():
    values = [c.facing_sea for c in CELLS]
    assert all(type(v) is float and 0.0 <= v <= 1.0 for v in values)
    assert len(set(values)) > 100


def test_facing_sea_score_endpoints():
    assert facing_sea_score(azimuth=40, bearing=40) == pytest.approx(1.0)
    assert facing_sea_score(azimuth=220, bearing=40) == pytest.approx(0.0)
    assert facing_sea_score(azimuth=130, bearing=40) == pytest.approx(0.5)


def test_enough_sea_facing_coastal_tdd_cells():
    hits = [
        c for c in CELLS
        if c.name.startswith("4G_") and c.duplex_mode == "TDD"
        and c.area_type == "coastal" and c.facing_sea >= 0.6
    ]
    assert len(hits) >= 8


def test_neighbours_include_other_sites():
    site_of = {c.name: c.site for c in CELLS}
    for c in CELLS:
        assert c.neighbors and all(site_of[n] != c.site for n in c.neighbors)


@pytest.mark.parametrize("duplex", ["FDD", "TDD"])
def test_healthy_kpis_do_not_depend_on_facing_sea(duplex):
    cell = next(c for c in CELLS if c.duplex_mode == duplex and c.area_type == "coastal")
    inland = generate_kpi_series(cell.model_copy(update={"facing_sea": 0.0}), seed=5)
    sea = generate_kpi_series(cell.model_copy(update={"facing_sea": 1.0}), seed=5)
    pd.testing.assert_frame_equal(inland, sea)


def test_coastal_noise_floor_matches_suburban():
    areas = _load_topology_config()["area_params"]
    for key in ("noise_floor_base", "noise_floor_std"):
        assert areas["coastal"][key] == areas["suburban"][key]
    for seed in range(20):
        coastal = CELLS[0].model_copy(update={"area_type": "coastal", "facing_sea": 1.0})
        suburban = CELLS[0].model_copy(update={"area_type": "suburban", "facing_sea": 0.0})
        assert (
            create_latent_parameters(coastal, seed)["noise_floor_mu"]
            == create_latent_parameters(suburban, seed)["noise_floor_mu"]
        )
