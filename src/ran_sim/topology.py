import math
import os
from typing import Dict, List, Tuple

import numpy as np
import yaml

from .models import CellConfig, SiteConfig

_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "config", "topology.yaml")


def _load_topology_config() -> Dict:
    with open(_CONFIG_PATH) as f:
        return yaml.safe_load(f)


# Coast geometry: Cap Bon-like peninsula in north-east Tunisia.
# Peninsula spans roughly lat 37.3-37.5, lon 11.0-11.25 (about 25 x 25 km).
# Coast faces north-east toward Sicily/Italy.
# All sites within ~45 km of coast; coastal sites within ~5 km.
_COAST_LAT = 37.55
_COAST_LON = 11.30


def _bearing_to_coast(lat: float, lon: float) -> float:
    """Bearing (degrees) from a point to the coast reference point."""
    lat1, lon1 = math.radians(lat), math.radians(lon)
    lat2, lon2 = math.radians(_COAST_LAT), math.radians(_COAST_LON)
    dlon = lon2 - lon1
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    brng = math.degrees(math.atan2(y, x))
    return (brng + 360) % 360


def _facing_sea(azimuth: float, lat: float, lon: float) -> bool:
    """True if cell azimuth points toward the coast (within 45 degrees)."""
    bearing = _bearing_to_coast(lat, lon)
    diff = abs((azimuth - bearing + 180) % 360 - 180)
    return diff < 45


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


def generate_topology(seed: int = 42) -> Tuple[Dict[str, SiteConfig], List[CellConfig]]:
    """Generate topology: 200 LTE (120 FDD/80 TDD), 80 NR (20 FDD/60 TDD).
    Returns: sites dict, all cells list.
    """
    rng = np.random.default_rng(seed)
    sites: Dict[str, SiteConfig] = {}
    all_cells: List[CellConfig] = []

    # Create 40 sites spread over Cap Bon peninsula (~100 km across)
    # Site positions: lat 37.35-37.52, lon 11.05-11.25
    for site_num in range(1, 41):
        site_name = f"site_{site_num}"
        site_lat = 37.35 + (site_num - 1) * 0.005  # 37.35 to 37.54
        site_lon = 11.05 + (site_num - 1) * 0.005  # 11.05 to 11.24
        dist = Position.distance(site_lat, site_lon, _COAST_LAT, _COAST_LON)
        # Area type: coastal if within 8 km, suburban/rural inland
        if dist <= 5:
            area_type = "coastal"
        elif dist <= 15:
            area_type = "suburban"
        else:
            area_type = "rural"
        sites[site_name] = SiteConfig(
            name=site_name,
            area_type=area_type,
            distance_to_coast_km=dist,
            cells_lte=[],
            cells_nr=[],
        )

    # --- LTE FDD cells: 1 per sector × 3 sectors × 40 sites = 120 ---
    fdd_idx = 0
    for site_num in range(1, 41):
        site_name = f"site_{site_num}"
        site_lat = 37.35 + (site_num - 1) * 0.005
        site_lon = 11.05 + (site_num - 1) * 0.005
        for _sector in range(3):
            fdd_idx += 1
            azimuth = rng.uniform(0, 360)
            cell = CellConfig(
                name=f"4G_cell_{fdd_idx}",
                site=site_name,
                cell_id=fdd_idx,
                pci=fdd_idx % 504,
                duplex_mode="FDD",
                band="B20",
                azimuth=azimuth,
                tilt=rng.uniform(5, 15),
                lat=site_lat + rng.uniform(-0.01, 0.01),
                lon=site_lon + rng.uniform(-0.01, 0.01),
                area_type=sites[site_name].area_type,
                distance_to_coast_km=Position.distance(site_lat, site_lon, _COAST_LAT, _COAST_LON),
                facing_sea=_facing_sea(azimuth, site_lat, site_lon),
                neighbors=[],
            )
            all_cells.append(cell)
            sites[site_name].cells_lte.append(cell)

    # --- LTE TDD cells: 2 per site × 40 sites = 80 ---
    tdd_idx = 0
    for site_num in range(1, 41):
        site_name = f"site_{site_num}"
        site_lat = 37.35 + (site_num - 1) * 0.005
        site_lon = 11.05 + (site_num - 1) * 0.005
        for _j in range(2):  # 2 TDD cells per site = 80 total
            tdd_idx += 1
            cell_name = f"4G_cell_{120 + tdd_idx}"
            cell_id = 120 + tdd_idx
            azimuth = rng.uniform(0, 360)
            cell = CellConfig(
                name=cell_name,
                site=f"site_{site_num}",
                cell_id=cell_id,
                pci=cell_id % 504,
                duplex_mode="TDD",
                band="B40",
                azimuth=azimuth,
                tilt=rng.uniform(5, 15),
                lat=site_lat + rng.uniform(-0.01, 0.01),
                lon=site_lon + rng.uniform(-0.01, 0.01),
                area_type=sites[site_name].area_type,
                distance_to_coast_km=Position.distance(site_lat, site_lon, _COAST_LAT, _COAST_LON),
                facing_sea=_facing_sea(azimuth, site_lat, site_lon),
                neighbors=[],
            )
            all_cells.append(cell)
            sites[f"site_{site_num}"].cells_lte.append(cell)

    # --- NR cells: 80 total (20 FDD + 60 TDD), at most one per sector ---
    nr_idx = 0
    sector_pairs: List[Tuple[str, int]] = []
    for site_num in range(1, 41):
        for sector in range(3):
            sector_pairs.append((f"site_{site_num}", sector))

    rng.shuffle(sector_pairs)

    for site_name, sector in sector_pairs[:80]:
        nr_idx += 1
        duplex = "FDD" if nr_idx <= 20 else "TDD"
        band = "n28" if duplex == "FDD" else "n78"
        azimuth = rng.uniform(0, 360)
        site_num = int(site_name.split("_")[1])
        site_lat = 37.35 + (site_num - 1) * 0.005
        site_lon = 11.05 + (site_num - 1) * 0.005
        cell = CellConfig(
            name=f"5G_cell_{nr_idx}",
            site=site_name,
            cell_id=1000 + nr_idx,
            pci=(500 + nr_idx) % 1008,
            duplex_mode=duplex,
            band=band,
            azimuth=azimuth,
            tilt=rng.uniform(8, 18),
            lat=site_lat + rng.uniform(-0.01, 0.01),
            lon=site_lon + rng.uniform(-0.01, 0.01),
            area_type=sites[site_name].area_type,
            distance_to_coast_km=Position.distance(site_lat, site_lon, _COAST_LAT, _COAST_LON),
            facing_sea=_facing_sea(azimuth, site_lat, site_lon),
            anchor_lte_cell=f"4G_cell_{(site_num - 1) * 3 + sector + 1}",
            neighbors=[],
        )
        all_cells.append(cell)
        sites[site_name].cells_nr.append(cell)

    # --- Neighbor relations based on distance ---
    for cell in all_cells:
        neighbors: List[str] = []
        for other in all_cells:
            if cell.name == other.name:
                continue
            if len(neighbors) >= 8:
                break
            if Position.distance(cell.lat, cell.lon, other.lat, other.lon) < 2.0:
                neighbors.append(other.name)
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
    if cell.facing_sea:
        noise_floor_mu += rng.normal(0, area_params["coastal_interference_factor"])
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
