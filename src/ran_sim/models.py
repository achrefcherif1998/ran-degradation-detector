from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class CellConfig(BaseModel):
    name: str
    site: str
    cell_id: int
    pci: int
    duplex_mode: str
    band: str
    azimuth: float
    tilt: float
    lat: float
    lon: float
    area_type: str
    distance_to_coast_km: float
    facing_sea: float = Field(ge=0.0, le=1.0)
    neighbors: List[str]
    anchor_lte_cell: Optional[str] = None

class SiteConfig(BaseModel):
    name: str
    lat: float
    lon: float
    area_type: str
    distance_to_coast_km: float
    cells_lte: List[CellConfig]
    cells_nr: List[CellConfig]

class TopologyConfig(BaseModel):
    total_lte: int = Field(default=200)
    total_nr: int = Field(default=80)
    sites: Dict[str, SiteConfig]
    area_params: Dict[str, Dict]
    scenarios: List[Dict]


class ScenarioConfig(BaseModel):
    name: str
    type: str
    tech: str
    cell_names: List[str]
    start_hour: int
    duration_hours: int
    parameters: Dict[str, float] = Field(default_factory=dict)


class GeneratorConfig(BaseModel):
    topology: TopologyConfig
    scenarios: List[ScenarioConfig]
    seed: int = 42
    dataset_id: str = Field(default_factory=lambda: f"dataset_{__import__('datetime').datetime.now().strftime('%Y%m%d_%H%M%S')}")
