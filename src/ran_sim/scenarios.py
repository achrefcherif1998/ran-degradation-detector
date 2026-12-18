"""Schema for scenario files: one `dataset` block plus a list of `scenarios`."""
from datetime import date
from typing import Annotated, List, Literal, Optional, Tuple, Union

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .seeds import check_dataset_seed


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DatasetSpec(_Strict):
    id: str = Field(min_length=1)
    seed: int = 42

    @field_validator("seed")
    @classmethod
    def _not_held_out(cls, seed: int) -> int:
        check_dataset_seed(seed)
        return seed

    start: date
    # Traffic and noise model (docs/M7_PROTOCOL.md). Left out of dumps when it is the first one.
    model: Literal["v1", "v2"] = Field(default="v1", exclude_if=lambda m: m == "v1")
    # Exploratory switches (docs/M7_EXPLORATORY.md), left out of dumps at their defaults.
    ingredients: Tuple[Literal["load_shape", "t_noise", "ar1", "day_factor", "counted"], ...] = Field(
        default=(), exclude_if=lambda x: not x
    )
    noise_scale: float = Field(default=1.0, gt=0, exclude_if=lambda x: x == 1.0)
    missing_rate: Optional[float] = Field(default=None, ge=0, lt=1, exclude_if=lambda x: x is None)
    days: Literal[42] = 42
    warmup_days: int = Field(default=21, ge=21, lt=42)

    @model_validator(mode="after")
    def _starts_on_monday(self) -> "DatasetSpec":
        # The weekday/weekend load factors assume hour 0 is a Monday.
        if self.start.weekday() != 0:
            raise ValueError(f"dataset.start must be a Monday, got {self.start}")
        return self


class CellTarget(_Strict):
    cells: List[str] = Field(min_length=1)


class SelectorTarget(_Strict):
    tech: Literal["lte", "nr"]
    duplex: Optional[Literal["FDD", "TDD"]] = None
    area_type: Optional[Literal["urban", "suburban", "rural", "coastal"]] = None
    min_facing_sea: float = Field(default=0.0, ge=0.0, le=1.0)
    # Omit to target every matching cell.
    count: Optional[int] = Field(default=None, gt=0)


Target = Union[CellTarget, SelectorTarget]


class _OnsetParams(_Strict):
    duration_days: int = Field(gt=0)
    # Hour of day on start_day at which the scenario begins. Left out of dumps when 0, so
    # scenario files written before this field existed serialize unchanged.
    start_hour: int = Field(default=0, ge=0, le=23, exclude_if=lambda hour: hour == 0)


class DriftParams(_OnsetParams):
    ramp_days: int = Field(gt=0)
    peak_db: float = Field(gt=0)
    heat: Tuple[float, float] = (0.7, 1.2)
    jitter_h: float = Field(default=1.0, ge=0, le=1.0)
    inland_decay_km: float = Field(default=8.0, gt=0)
    spill: float = Field(default=0.3, ge=0, lt=1)
    spill_neighbor_sites: int = Field(default=3, ge=0)
    mitigation_day: Optional[int] = None
    # Overrides facing_sea x decay with distance, for a duct where there is no sea.
    exposure: Optional[float] = Field(default=None, ge=0, le=1, exclude_if=lambda x: x is None)
    mitigation_residual: float = Field(default=0.3, ge=0, lt=1)
    # Scenarios with the same key draw the same daily heat and timing (co-sited ducts).
    weather: Optional[str] = Field(default=None, exclude_if=lambda key: key is None)


class CongestionParams(_OnsetParams):
    ramp_days: int = Field(gt=0)
    peak_multiplier: float = Field(gt=1)
    hours: Tuple[int, int] = (17, 23)

    @model_validator(mode="after")
    def _hours_ordered(self) -> "CongestionParams":
        if not 0 <= self.hours[0] < self.hours[1] <= 24:
            raise ValueError("params.hours must be [from, to) with 0 <= from < to <= 24")
        return self


class _AbruptParams(_Strict):
    duration_days: int = Field(gt=0)
    # Hour of day of the change; the default is a typical maintenance window.
    start_hour: int = Field(default=3, ge=0, le=23)
    logged: bool = True


class StepParams(_AbruptParams):
    tx_power_offset_db: float = Field(default=0.0, le=0)
    bandwidth_factor: float = Field(default=1.0, gt=0, le=1)

    @model_validator(mode="after")
    def _changes_something(self) -> "StepParams":
        if self.tx_power_offset_db == 0 and self.bandwidth_factor == 1:
            raise ValueError("step_change must set tx_power_offset_db or bandwidth_factor")
        return self


class CoverageHoleParams(_AbruptParams):
    extra_downtilt_deg: float = Field(gt=0)
    rsrp_loss_db: float = Field(gt=0)
    users_lost: float = Field(default=0.25, ge=0, lt=1)
    absorbing_neighbors: int = Field(default=3, ge=0, le=8)
    neighbor_load_increase: float = Field(default=0.25, gt=0)


class HandoverParams(_AbruptParams):
    failure_rate: float = Field(gt=0, le=0.6)


class DecoyParams(_AbruptParams):
    kind: Literal["target_coverage_hole", "x2_fault"]
    failure_rate: float = Field(gt=0, le=0.6)
    # Coverage loss of the target-side cell; used by target_coverage_hole only.
    rsrp_loss_db: float = Field(default=10.0, gt=0)


class StadiumParams(_OnsetParams):
    event_days: List[int]  # offsets from start_day
    hours: Tuple[int, int] = (19, 23)
    peak_multiplier: float = Field(gt=1)

    @model_validator(mode="after")
    def _check(self) -> "StadiumParams":
        if not self.event_days or not all(0 <= d < self.duration_days for d in self.event_days):
            raise ValueError("params.event_days must be offsets within duration_days")
        if not 0 <= self.hours[0] < self.hours[1] <= 24:
            raise ValueError("params.hours must be [from, to) with 0 <= from < to <= 24")
        return self


class HolidayParams(_OnsetParams):
    load_factor: float = Field(gt=0, lt=1)


class _Scenario(_Strict):
    id: str = Field(min_length=1)
    target: Target
    start_day: int


class InterferenceDrift(_Scenario):
    type: Literal["interference_drift"]
    params: DriftParams

    @model_validator(mode="after")
    def _check(self) -> "InterferenceDrift":
        if isinstance(self.target, SelectorTarget) and self.target.duplex != "TDD":
            raise ValueError(f"{self.id}: interference_drift targets TDD cells only")
        day = self.params.mitigation_day
        if day is not None and not self.start_day < day < self.start_day + self.params.duration_days:
            raise ValueError(f"{self.id}: mitigation_day {day} is not inside the scenario window")
        return self


class Congestion(_Scenario):
    type: Literal["congestion"]
    params: CongestionParams


class StepChange(_Scenario):
    type: Literal["step_change"]
    params: StepParams


class CoverageHole(_Scenario):
    type: Literal["coverage_hole"]
    params: CoverageHoleParams


class HandoverCluster(_Scenario):
    """PCI confusion: the target cell is given the PCI of one of its co-neighbours."""

    type: Literal["handover_cluster"]
    params: HandoverParams

    @model_validator(mode="after")
    def _check(self) -> "HandoverCluster":
        t = self.target
        if not (isinstance(t, CellTarget) and len(t.cells) == 1 and t.cells[0].startswith("4G_")):
            raise ValueError(f"{self.id}: handover_cluster targets exactly one LTE cell")
        return self


class HandoverDecoy(_Scenario):
    """Handover failures that are not a PCI problem. The target is the cell (or a cell of the
    site) that the failing relations point at."""

    type: Literal["handover_decoy"]
    params: DecoyParams

    @model_validator(mode="after")
    def _check(self) -> "HandoverDecoy":
        t = self.target
        if not (isinstance(t, CellTarget) and len(t.cells) == 1 and t.cells[0].startswith("4G_")):
            raise ValueError(f"{self.id}: handover_decoy targets exactly one LTE cell")
        return self


class StadiumSpike(_Scenario):
    type: Literal["stadium_spike"]
    params: StadiumParams


class PublicHoliday(_Scenario):
    type: Literal["public_holiday"]
    params: HolidayParams


Scenario = Annotated[
    Union[
        InterferenceDrift, Congestion, StepChange, CoverageHole, HandoverCluster,
        HandoverDecoy, StadiumSpike, PublicHoliday,
    ],
    Field(discriminator="type"),
]


class ScenarioFile(_Strict):
    dataset: DatasetSpec
    scenarios: List[Scenario] = []

    @model_validator(mode="after")
    def _check_scenarios(self) -> "ScenarioFile":
        ids = [s.id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError(f"scenario ids must be unique, got {ids}")
        for s in self.scenarios:
            if s.start_day < self.dataset.warmup_days:
                raise ValueError(
                    f"{s.id}: start_day {s.start_day} is inside the warm-up "
                    f"(first allowed day is {self.dataset.warmup_days})"
                )
            end = (s.start_day + s.params.duration_days) * 24 + getattr(s.params, "start_hour", 0)
            if end > self.dataset.days * 24:
                raise ValueError(f"{s.id}: ends at hour {end}, past the end of the dataset")
        return self


def load_scenario_file(path: str, *, seed: Optional[int] = None) -> ScenarioFile:
    """Load a scenario file. `seed` overrides dataset.seed.

    A file with a `randomize` block has its targets and onsets drawn from the final seed.
    """
    with open(path) as f:
        raw = yaml.safe_load(f)
    if seed is not None:
        raw["dataset"]["seed"] = seed
    if "randomize" in raw:
        from .mixed import resolve  # imported here: mixed builds on this module

        return resolve(raw)
    return ScenarioFile.model_validate(raw)
