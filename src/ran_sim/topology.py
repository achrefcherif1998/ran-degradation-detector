import math
import os
from typing import Callable, Dict, List, Tuple

import numpy as np
import yaml

from .models import CellConfig, SiteConfig
from .seeds import check_dataset_seed

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "config", "topology.yaml")


def _load_topology_config() -> Dict:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


# Geography: a synthetic Cap Bon-like peninsula. The coastline and urban centres are
# defined in config/topology.yaml; everything else is derived from them.

_KM_PER_DEG_LAT = 111.2

# How many sites to place in each sampling zone. Area type is not assigned from the
# zone: it is classified from the final position by classify_location().
_URBAN_SITES_PER_CENTRE = 2
_COASTAL_BAND_SITES = 14
_TOTAL_SITES = 40
_MIN_SITE_SPACING_KM = 2.0
_MIN_COAST_MARGIN_KM = 0.3


class Position:
    @staticmethod
    def distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        lat1, lon1 = math.radians(lat1), math.radians(lon1)
        lat2, lon2 = math.radians(lat2), math.radians(lon2)
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
        return 6371 * c


def _geography() -> Dict:
    geo: Dict = _load_topology_config()["geography"]
    return geo


def coastline() -> List[Tuple[float, float]]:
    """Sea-facing boundary of the peninsula as (lat, lon) points."""
    return [(lat, lon) for lat, lon in _geography()["coastline"]]


def land_polygon() -> List[Tuple[float, float]]:
    """Closed outline of the land: the coastline plus the landward border."""
    return coastline() + [(lat, lon) for lat, lon in _geography()["land_border"]]


def _on_land(lat: float, lon: float, polygon: List[Tuple[float, float]]) -> bool:
    inside = False
    for (a1, o1), (a2, o2) in zip(polygon, polygon[1:] + polygon[:1], strict=True):
        if (a1 > lat) != (a2 > lat) and lon < o1 + (lat - a1) * (o2 - o1) / (a2 - a1):
            inside = not inside
    return inside


def nearest_coast(
    lat: float, lon: float, line: List[Tuple[float, float]] | None = None
) -> Tuple[float, float]:
    """(distance in km, bearing in degrees) from a point to the closest point of the coastline."""
    line = line or coastline()
    km_per_deg_lon = _KM_PER_DEG_LAT * math.cos(math.radians(lat))
    best = (math.inf, 0.0)
    for (a1, o1), (a2, o2) in zip(line, line[1:], strict=False):
        # Local flat projection centred on the point: x east, y north, in km.
        x1, y1 = (o1 - lon) * km_per_deg_lon, (a1 - lat) * _KM_PER_DEG_LAT
        x2, y2 = (o2 - lon) * km_per_deg_lon, (a2 - lat) * _KM_PER_DEG_LAT
        dx, dy = x2 - x1, y2 - y1
        u = min(1.0, max(0.0, -(x1 * dx + y1 * dy) / (dx * dx + dy * dy)))
        x, y = x1 + u * dx, y1 + u * dy
        d = math.hypot(x, y)
        if d < best[0]:
            best = (d, math.degrees(math.atan2(x, y)) % 360)
    return best


def classify_location(lat: float, lon: float) -> Tuple[str, float]:
    """(area_type, distance_to_coast_km) for a point. Urban takes precedence over coastal."""
    geo = _geography()
    dist_coast, _ = nearest_coast(lat, lon)
    dist_urban = min(Position.distance(lat, lon, a, b) for a, b in geo["urban_centres"])
    if dist_urban <= geo["urban_radius_km"]:
        return "urban", dist_coast
    if dist_coast <= geo["coastal_band_km"]:
        return "coastal", dist_coast
    if dist_urban <= geo["suburban_radius_km"]:
        return "suburban", dist_coast
    return "rural", dist_coast


def facing_sea_score(azimuth: float, bearing: float) -> float:
    """1 when the antenna points at the coast, 0.5 side-on, 0 when it points inland."""
    return (1 + math.cos(math.radians(azimuth - bearing))) / 2


def _place_sites(rng: np.random.Generator) -> List[Tuple[float, float]]:
    geo = _geography()
    polygon, line = land_polygon(), coastline()
    lats, lons = [p[0] for p in polygon], [p[1] for p in polygon]
    placed: List[Tuple[float, float]] = []

    def fits(lat: float, lon: float) -> bool:
        return (
            _on_land(lat, lon, polygon)
            and nearest_coast(lat, lon, line)[0] >= _MIN_COAST_MARGIN_KM
            and all(Position.distance(lat, lon, a, b) >= _MIN_SITE_SPACING_KM for a, b in placed)
        )

    def sample(accept: Callable[[float, float], bool], count: int) -> None:
        target = len(placed) + count
        for _ in range(500_000):
            if len(placed) == target:
                return
            lat, lon = rng.uniform(min(lats), max(lats)), rng.uniform(min(lons), max(lons))
            if fits(lat, lon) and accept(lat, lon):
                placed.append((lat, lon))
        raise RuntimeError("could not place all sites; check the geography configuration")

    for c_lat, c_lon in geo["urban_centres"]:
        def near(lat: float, lon: float, a: float = c_lat, b: float = c_lon) -> bool:
            return Position.distance(lat, lon, a, b) <= geo["urban_radius_km"]

        sample(near, _URBAN_SITES_PER_CENTRE)
    sample(lambda la, lo: classify_location(la, lo)[0] == "coastal", _COASTAL_BAND_SITES)
    sample(
        lambda la, lo: classify_location(la, lo)[0] in ("suburban", "rural"),
        _TOTAL_SITES - len(placed),
    )
    return placed


def generate_topology(seed: int = 42) -> Tuple[Dict[str, SiteConfig], List[CellConfig]]:
    check_dataset_seed(seed)
    """Generate topology: 200 LTE (120 FDD/80 TDD), 80 NR (20 FDD/60 TDD).
    Returns: sites dict, all cells list. Cells are co-located with their site.
    """
    rng = np.random.default_rng(seed)
    sites: Dict[str, SiteConfig] = {}
    all_cells: List[CellConfig] = []

    for site_num, (lat, lon) in enumerate(_place_sites(rng), start=1):
        area_type, dist = classify_location(lat, lon)
        sites[f"site_{site_num}"] = SiteConfig(
            name=f"site_{site_num}",
            lat=lat,
            lon=lon,
            area_type=area_type,
            distance_to_coast_km=dist,
            cells_lte=[],
            cells_nr=[],
        )

    def make_cell(
        site: SiteConfig, name: str, cell_id: int, pci: int, duplex: str, band: str,
        tilt_range: Tuple[float, float], anchor: str | None = None,
    ) -> CellConfig:
        azimuth = rng.uniform(0, 360)
        _, bearing = nearest_coast(site.lat, site.lon)
        cell = CellConfig(
            name=name, site=site.name, cell_id=cell_id, pci=pci, duplex_mode=duplex, band=band,
            azimuth=azimuth, tilt=rng.uniform(*tilt_range), lat=site.lat, lon=site.lon,
            area_type=site.area_type, distance_to_coast_km=site.distance_to_coast_km,
            facing_sea=facing_sea_score(azimuth, bearing), neighbors=[], anchor_lte_cell=anchor,
        )
        all_cells.append(cell)
        return cell

    site_list = list(sites.values())

    # LTE FDD: one per sector x 3 sectors x 40 sites = 120
    for i, site in enumerate(site_list):
        for sector in range(3):
            idx = i * 3 + sector + 1
            site.cells_lte.append(
                make_cell(site, f"4G_cell_{idx}", idx, idx % 504, "FDD", "B20", (5, 15))
            )

    # LTE TDD: 2 per site = 80
    for i, site in enumerate(site_list):
        for j in range(2):
            idx = 120 + i * 2 + j + 1
            site.cells_lte.append(
                make_cell(site, f"4G_cell_{idx}", idx, idx % 504, "TDD", "B40", (5, 15))
            )

    # NR: 80 cells (20 FDD + 60 TDD), at most one per sector
    sector_pairs = [(i, sector) for i in range(_TOTAL_SITES) for sector in range(3)]
    rng.shuffle(sector_pairs)
    for nr_idx, (i, sector) in enumerate(sector_pairs[:80], start=1):
        duplex, band = ("FDD", "n28") if nr_idx <= 20 else ("TDD", "n78")
        site = site_list[i]
        site.cells_nr.append(
            make_cell(
                site, f"5G_cell_{nr_idx}", 1000 + nr_idx, (500 + nr_idx) % 1008, duplex, band,
                (8, 18), anchor=f"4G_cell_{i * 3 + sector + 1}",
            )
        )

    # Neighbours: from each of the 8 nearest other sites, the same-technology cell whose
    # antenna points most directly back at this one.
    for cell in all_cells:
        others = sorted(
            (s for s in site_list if s.name != cell.site),
            key=lambda s: Position.distance(cell.lat, cell.lon, s.lat, s.lon),
        )
        neighbors: List[str] = []
        for other in others:
            candidates = other.cells_lte if cell.name.startswith("4G_") else other.cells_nr
            if not candidates:
                continue
            back = math.degrees(math.atan2(
                (cell.lon - other.lon) * math.cos(math.radians(cell.lat)), cell.lat - other.lat
            ))
            best = max(candidates, key=lambda c: math.cos(math.radians(c.azimuth - back)))
            neighbors.append(best.name)
            if len(neighbors) == 8:
                break
        cell.neighbors = neighbors

    return sites, all_cells


def validate_topology(sites: Dict[str, SiteConfig], all_cells: List[CellConfig]) -> bool:
    """Validate topology matches specification."""
    lte_count = sum(len(s.cells_lte) for s in sites.values())
    nr_count = sum(len(s.cells_nr) for s in sites.values())
    assert lte_count == 200, f"Expected 200 LTE cells, got {lte_count}"
    assert nr_count == 80, f"Expected 80 NR cells, got {nr_count}"

    fdd_count = sum(1 for c in all_cells if c.duplex_mode == "FDD" and c.name.startswith("4G_"))
    tdd_count = sum(1 for c in all_cells if c.duplex_mode == "TDD" and c.name.startswith("4G_"))
    assert fdd_count == 120, f"Expected 120 FDD LTE cells, got {fdd_count}"
    assert tdd_count == 80, f"Expected 80 TDD LTE cells, got {tdd_count}"

    nr_fdd = sum(1 for c in all_cells if c.duplex_mode == "FDD" and c.name.startswith("5G_"))
    nr_tdd = sum(1 for c in all_cells if c.duplex_mode == "TDD" and c.name.startswith("5G_"))
    assert nr_fdd == 20, f"Expected 20 FDD NR cells, got {nr_fdd}"
    assert nr_tdd == 60, f"Expected 60 TDD NR cells, got {nr_tdd}"

    all_pci = set()
    for cell in all_cells:
        assert cell.pci not in all_pci, f"Duplicate PCI {cell.pci}"
        all_pci.add(cell.pci)

    lte_names = {c.name for c in all_cells if c.name.startswith("4G_")}
    for cell in all_cells:
        if cell.name.startswith("5G_"):
            assert cell.anchor_lte_cell, f"NR cell {cell.name} missing anchor"
            assert cell.anchor_lte_cell in lte_names, f"Anchor {cell.anchor_lte_cell} not found"

    return True


def generate_diurnal_multiplier(area_type: str) -> np.ndarray:
    """Generate hourly diurnal multiplier from config."""
    topo_cfg = _load_topology_config()
    diurnal = topo_cfg["area_params"][area_type]["diurnal_shape"]
    hours = np.arange(1008)
    mult = np.array([diurnal.get(h % 24, 0.8) for h in hours])
    return mult


def create_latent_parameters(cell: CellConfig, seed: int) -> Dict:
    """Create latent parameters for a cell from topology config."""
    topo_cfg = _load_topology_config()
    area_params = topo_cfg["area_params"][cell.area_type]
    rng = np.random.default_rng(seed)

    rsrp_mu = area_params["rsrp_base"] + rng.normal(0, area_params["rsrp_std"])
    rsrp_mu = np.clip(rsrp_mu, -120, -50)

    sinr_mu = area_params["sinr_base"] + rng.normal(0, area_params["sinr_std"])
    sinr_mu = np.clip(sinr_mu, -10, 30)

    noise_floor_mu = area_params["noise_floor_base"] + rng.normal(0, area_params["noise_floor_std"])
    noise_floor_mu = np.clip(noise_floor_mu, -120, -70)

    base_load = area_params["load_factor"]
    base_load = np.clip(base_load, 0.1, 0.9)

    diurnal_mult = generate_diurnal_multiplier(cell.area_type)

    return {
        "rsrp_mu": rsrp_mu,
        "rsrp_sigma": area_params["rsrp_std"] * 0.3,
        "sinr_mu": sinr_mu,
        "sinr_sigma": area_params["sinr_std"] * 0.3,
        "noise_floor_mu": noise_floor_mu,
        "noise_floor_sigma": area_params["noise_floor_std"] * 0.3,
        "base_load": base_load,
        "diurnal_mult": diurnal_mult,
        "tdd_load_multiplier": area_params["tdd_load_multiplier"],
        "user_scale": area_params["user_scale"],
        "cell_load_sigma": area_params["cell_load_sigma"],
    }
