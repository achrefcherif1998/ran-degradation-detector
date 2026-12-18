"""Turn a scenario file into per-cell latent hooks plus ground_truth and change_log records.

Injectors only build inputs for `generate_kpi_series`. They never see or edit output KPIs.
"""
import math
import zlib
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from typing import Any, Dict, List, Sequence

import numpy as np

from .handover import class_failures
from .models import CellConfig
from .scenarios import (
    CellTarget,
    Congestion,
    CoverageHole,
    DatasetSpec,
    HandoverCluster,
    HandoverDecoy,
    InterferenceDrift,
    PublicHoliday,
    Scenario,
    ScenarioFile,
    StadiumSpike,
    StepChange,
)

# A UL noise rise of this many dB counts as severity 1.
DRIFT_FULL_SEVERITY_DB = 20.0


@dataclass
class Injections:
    # cell name -> keyword arguments for generate_kpi_series (one value per hour)
    hooks: Dict[str, Dict[str, np.ndarray]] = field(default_factory=dict)
    # cell name -> neighbour name -> added handover failure probability per hour
    ho_pairs: Dict[str, Dict[str, np.ndarray]] = field(default_factory=dict)
    ground_truth: List[Dict[str, Any]] = field(default_factory=list)
    change_log: List[Dict[str, Any]] = field(default_factory=list)


def _midnight(dataset: DatasetSpec, day: int) -> datetime:
    return datetime.combine(dataset.start + timedelta(days=day), time(), tzinfo=timezone.utc)


def _tech(cell_name: str) -> str:
    return "lte" if cell_name.startswith("4G_") else "nr"


def _rng(dataset: DatasetSpec, scenario: Scenario) -> np.random.Generator:
    # Keyed by scenario id, so adding or removing one scenario does not reshuffle the others.
    return np.random.default_rng([dataset.seed, zlib.crc32(scenario.id.encode())])


def _resolve_targets(
    scenario: Scenario, cells: Sequence[CellConfig], rng: np.random.Generator
) -> List[CellConfig]:
    by_name = {c.name: c for c in cells}
    target = scenario.target
    if isinstance(target, CellTarget):
        unknown = sorted(set(target.cells) - set(by_name))
        if unknown:
            raise ValueError(f"{scenario.id}: unknown cells {unknown}")
        chosen = [by_name[n] for n in sorted(set(target.cells))]
        if len({_tech(c.name) for c in chosen}) > 1:
            raise ValueError(f"{scenario.id}: one scenario targets one technology")
        return chosen

    eligible = sorted(
        (
            c for c in cells
            if _tech(c.name) == target.tech
            and target.duplex in (None, c.duplex_mode)
            and target.area_type in (None, c.area_type)
            and c.facing_sea >= target.min_facing_sea
        ),
        key=lambda c: c.name,
    )
    if target.count is None:
        if not eligible:
            raise ValueError(f"{scenario.id}: no eligible cells match the target")
        return eligible
    if len(eligible) < target.count:
        raise ValueError(
            f"{scenario.id}: {target.count} cells requested but only {len(eligible)} eligible"
        )
    picked = sorted(rng.choice(len(eligible), size=target.count, replace=False))
    return [eligible[i] for i in picked]


def _envelope(dataset: DatasetSpec, scenario: InterferenceDrift | Congestion) -> np.ndarray:
    """Per-day factor: 0 outside the window, linear ramp to 1 over ramp_days inside it."""
    p = scenario.params
    env = np.zeros(dataset.days)
    k = np.arange(p.duration_days)
    env[scenario.start_day : scenario.start_day + p.duration_days] = np.minimum(
        1.0, (k + 1) / p.ramp_days
    )
    return env


def duct_shape(hour: np.ndarray) -> np.ndarray:
    """Daytime duct profile, 0-1: rise 07-14h, plateau 14-17h, decay 17-23h, zero overnight."""
    h = np.asarray(hour, dtype=float)
    out = np.zeros_like(h)
    rise = (h > 7) & (h < 14)
    out[rise] = 0.5 - 0.5 * np.cos(math.pi * (h[rise] - 7) / 7)
    out[(h >= 14) & (h <= 17)] = 1.0
    decay = (h > 17) & (h < 23)
    out[decay] = 0.5 + 0.5 * np.cos(math.pi * (h[decay] - 17) / 6)
    return out


# Hooks that scale a latent input combine by multiplication; offsets combine by addition.
_MULTIPLICATIVE_HOOKS = {"load_multiplier", "bandwidth_factor"}


def _window(dataset: DatasetSpec, scenario: Scenario) -> slice:
    first = scenario.start_day * 24 + getattr(scenario.params, "start_hour", 0)
    return slice(first, first + scenario.params.duration_days * 24)


def _step(dataset: DatasetSpec, scenario: Scenario, value: float, neutral: float) -> np.ndarray:
    values = np.full(dataset.days * 24, float(neutral))
    values[_window(dataset, scenario)] = value
    return values


def _log_change(
    inj: Injections,
    dataset: DatasetSpec,
    scenario: Scenario,
    cell: str,
    parameter: str,
    old: float,
    new: float,
) -> None:
    """Log a change at the start of the window, and its revert if that is inside the dataset."""
    window = _window(dataset, scenario)
    changes = [(window.start, old, new), (window.stop, new, old)]
    for hour, before, after in changes:
        if hour < dataset.days * 24:
            inj.change_log.append({
                "dataset_id": dataset.id,
                "ts": _midnight(dataset, 0) + timedelta(hours=hour),
                "tech": _tech(cell),
                "cell_name": cell,
                "parameter": parameter,
                "old_value": before,
                "new_value": after,
            })


def _add_hook(inj: Injections, cell: str, name: str, values: np.ndarray) -> None:
    hooks = inj.hooks.setdefault(cell, {})
    if name not in hooks:
        hooks[name] = values.copy()
    elif name in _MULTIPLICATIVE_HOOKS:
        hooks[name] = hooks[name] * values
    else:
        hooks[name] = hooks[name] + values


def _record(
    dataset: DatasetSpec,
    scenario: Scenario,
    cell_severity: Dict[str, float],
    spill_cells: Dict[str, float],
) -> Dict[str, Any]:
    names = sorted(cell_severity)
    window = _window(dataset, scenario)
    return {
        "dataset_id": dataset.id,
        "scenario_id": scenario.id,
        "scenario_type": scenario.type,
        "label": (
            "benign_event" if isinstance(scenario, (StadiumSpike, PublicHoliday)) else "degradation"
        ),
        "tech": _tech(names[0]),
        "cell_names": names,
        "start": _midnight(dataset, 0) + timedelta(hours=window.start),
        "end": _midnight(dataset, 0) + timedelta(hours=window.stop),
        "severity": max(cell_severity.values()),
        "cell_severity": {n: cell_severity[n] for n in names},
        "spill_cells": {n: spill_cells[n] for n in sorted(spill_cells)},
        "params": scenario.params.model_dump(mode="json"),
    }


def _inject_interference_drift(
    inj: Injections,
    dataset: DatasetSpec,
    scenario: InterferenceDrift,
    cells: Sequence[CellConfig],
) -> None:
    p = scenario.params
    rng = _rng(dataset, scenario)
    targets = _resolve_targets(scenario, cells, rng)
    not_tdd = [c.name for c in targets if c.duplex_mode != "TDD"]
    if not_tdd:
        raise ValueError(f"{scenario.id}: interference_drift targets TDD cells only, got {not_tdd}")

    # Weather is regional: heat and timing are drawn once per day and shared by all cells.
    weather = rng
    if p.weather is not None:
        weather = np.random.default_rng([dataset.seed, zlib.crc32(p.weather.encode())])
    heat = weather.uniform(*p.heat, dataset.days)
    jitter = weather.uniform(-p.jitter_h, p.jitter_h, dataset.days)
    day_factor = _envelope(dataset, scenario) * heat
    if p.mitigation_day is not None:
        day_factor[p.mitigation_day :] *= p.mitigation_residual

    hours = np.arange(dataset.days * 24)
    day = hours // 24
    window = _window(dataset, scenario)
    inside = (hours >= window.start) & (hours < window.stop)
    profile = day_factor[day] * duct_shape(hours % 24 - jitter[day])
    if p.start_hour:
        profile = profile * inside

    def offset(c: CellConfig) -> np.ndarray:
        if p.exposure is not None:
            return p.peak_db * p.exposure * profile
        # Multiplied in this order: regrouping changes the last bit of the output.
        return p.peak_db * c.facing_sea * math.exp(-c.distance_to_coast_km / p.inland_decay_km) * profile

    offsets = {c.name: offset(c) for c in targets}

    # Spill: the other TDD cells of the same technology at each target's nearest neighbour sites.
    by_name = {c.name: c for c in cells}
    spill: Dict[str, np.ndarray] = {}
    for target in targets:
        sites = list(dict.fromkeys(by_name[n].site for n in target.neighbors))
        for c in cells:
            if (
                c.site in sites[: p.spill_neighbor_sites]
                and c.duplex_mode == "TDD"
                and _tech(c.name) == _tech(target.name)
                and c.name not in offsets
            ):
                weaker = p.spill * offsets[target.name]
                spill[c.name] = np.maximum(spill.get(c.name, 0.0), weaker)

    def severity(values: np.ndarray) -> float:
        return round(min(1.0, float(values.max()) / DRIFT_FULL_SEVERITY_DB), 4)

    spill = {n: v for n, v in spill.items() if v.any()}
    for name, values in {**offsets, **spill}.items():
        _add_hook(inj, name, "ul_noise_offset_db", values)

    inj.ground_truth.append(
        _record(
            dataset, scenario,
            {n: severity(v) for n, v in offsets.items()},
            {n: severity(v) for n, v in spill.items()},
        )
    )
    if p.mitigation_day is not None:
        for c in targets:
            inj.change_log.append({
                "dataset_id": dataset.id,
                "ts": _midnight(dataset, p.mitigation_day),
                "tech": _tech(c.name),
                "cell_name": c.name,
                "parameter": "tdd_special_subframe_config",
                "old_value": 7,
                "new_value": 5,
            })


def _inject_congestion(
    inj: Injections, dataset: DatasetSpec, scenario: Congestion, cells: Sequence[CellConfig]
) -> None:
    p = scenario.params
    targets = _resolve_targets(scenario, cells, _rng(dataset, scenario))

    hours = np.arange(dataset.days * 24)
    in_hours = (hours % 24 >= p.hours[0]) & (hours % 24 < p.hours[1])
    env = _envelope(dataset, scenario)[hours // 24]
    if p.start_hour:
        window = _window(dataset, scenario)
        in_hours &= (hours >= window.start) & (hours < window.stop)
    multiplier = 1 + (p.peak_multiplier - 1) * env * in_hours

    for c in targets:
        _add_hook(inj, c.name, "load_multiplier", multiplier)

    # Severity is the realised peak extra load: +100% or more counts as 1.
    severity = round(min(1.0, float(multiplier.max()) - 1), 4)
    inj.ground_truth.append(_record(dataset, scenario, {c.name: severity for c in targets}, {}))


def _inject_step_change(
    inj: Injections, dataset: DatasetSpec, scenario: StepChange, cells: Sequence[CellConfig]
) -> None:
    p = scenario.params
    targets = _resolve_targets(scenario, cells, _rng(dataset, scenario))
    # 15 dB of power loss, or losing all bandwidth, counts as severity 1.
    severity = round(min(1.0, max(-p.tx_power_offset_db / 15, 1 - p.bandwidth_factor)), 4)
    for c in targets:
        for hook, value, neutral in (
            ("tx_power_offset_db", p.tx_power_offset_db, 0.0),
            ("bandwidth_factor", p.bandwidth_factor, 1.0),
        ):
            if value != neutral:
                _add_hook(inj, c.name, hook, _step(dataset, scenario, value, neutral))
                if p.logged:
                    _log_change(inj, dataset, scenario, c.name, hook, neutral, value)
    inj.ground_truth.append(_record(dataset, scenario, {c.name: severity for c in targets}, {}))


def _inject_coverage_hole(
    inj: Injections, dataset: DatasetSpec, scenario: CoverageHole, cells: Sequence[CellConfig]
) -> None:
    p = scenario.params
    targets = _resolve_targets(scenario, cells, _rng(dataset, scenario))
    target_names = {c.name for c in targets}
    absorbing: set[str] = set()
    for c in targets:
        _add_hook(inj, c.name, "rsrp_offset_db", _step(dataset, scenario, -p.rsrp_loss_db, 0.0))
        if p.users_lost:
            _add_hook(
                inj, c.name, "load_multiplier", _step(dataset, scenario, 1 - p.users_lost, 1.0)
            )
        others = [n for n in c.neighbors if n not in target_names]
        absorbing.update(others[: p.absorbing_neighbors])
        if p.logged:
            tilt = round(c.tilt, 1)
            _log_change(
                inj, dataset, scenario, c.name, "tilt", tilt, round(tilt + p.extra_downtilt_deg, 1)
            )
    for name in sorted(absorbing):
        _add_hook(
            inj, name, "load_multiplier", _step(dataset, scenario, 1 + p.neighbor_load_increase, 1.0)
        )

    # 20 dB of coverage loss counts as severity 1; a neighbour's is its extra load.
    severity = round(min(1.0, p.rsrp_loss_db / 20), 4)
    spill = round(min(severity / 2, p.neighbor_load_increase / 2), 4)
    inj.ground_truth.append(
        _record(
            dataset, scenario,
            {c.name: severity for c in targets},
            {n: spill for n in absorbing},
        )
    )


def _inject_handover_cluster(
    inj: Injections, dataset: DatasetSpec, scenario: HandoverCluster, cells: Sequence[CellConfig]
) -> None:
    p = scenario.params
    (changed,) = _resolve_targets(scenario, cells, _rng(dataset, scenario))
    by_name = {c.name: c for c in cells}
    listing = [c for c in cells if changed.name in c.neighbors]

    # The cell it gets confused with: the one that shares the most neighbour lists with it.
    shared: Dict[str, int] = {}
    for source in listing:
        for n in source.neighbors:
            if n != changed.name:
                shared[n] = shared.get(n, 0) + 1
    if not shared:
        raise ValueError(f"{scenario.id}: no cell has {changed.name} as a neighbour")
    other = by_name[max(sorted(shared), key=shared.__getitem__)]
    pair_names = sorted([changed.name, other.name])
    sources = sorted(c.name for c in listing if other.name in c.neighbors)

    failure = _step(dataset, scenario, p.failure_rate, 0.0)
    for source_name in sources:
        pairs = {n: failure.copy() for n in pair_names}
        existing = inj.ho_pairs.setdefault(source_name, {})
        for n, values in pairs.items():
            existing[n] = existing.get(n, 0) + values
        for hook, values in class_failures(by_name[source_name], by_name, pairs).items():
            _add_hook(inj, source_name, hook, values)
    if p.logged:
        _log_change(inj, dataset, scenario, changed.name, "pci", changed.pci, other.pci)

    severity = round(min(1.0, p.failure_rate / 0.5), 4)
    record = _record(dataset, scenario, {s: severity for s in sources}, {})
    record["params"].update({
        "confused_with": other.name,
        "pairs": [[s, n] for s in sources for n in pair_names],
    })
    inj.ground_truth.append(record)


def _inject_handover_decoy(
    inj: Injections, dataset: DatasetSpec, scenario: HandoverDecoy, cells: Sequence[CellConfig]
) -> None:
    p = scenario.params
    (target,) = _resolve_targets(scenario, cells, _rng(dataset, scenario))
    by_name = {c.name: c for c in cells}
    if p.kind == "x2_fault":
        # Handovers inside a site do not use X2.
        failing = {c.name for c in cells if c.site == target.site and _tech(c.name) == "lte"}
        candidates = [c for c in cells if _tech(c.name) == "lte" and c.site != target.site]
    else:
        failing = {target.name}
        candidates = [c for c in cells if _tech(c.name) == "lte"]
        _add_hook(inj, target.name, "rsrp_offset_db", _step(dataset, scenario, -p.rsrp_loss_db, 0.0))
        _add_hook(inj, target.name, "load_multiplier", _step(dataset, scenario, 0.75, 1.0))

    failure = _step(dataset, scenario, p.failure_rate, 0.0)
    sources = []
    for source in sorted(candidates, key=lambda c: c.name):
        pairs = {n: failure.copy() for n in source.neighbors if n in failing}
        if not pairs:
            continue
        sources.append(source.name)
        existing = inj.ho_pairs.setdefault(source.name, {})
        for n, values in pairs.items():
            existing[n] = existing.get(n, 0) + values
        for hook, values in class_failures(source, by_name, pairs).items():
            _add_hook(inj, source.name, hook, values)
    if not sources:
        raise ValueError(f"{scenario.id}: no cell has a relation towards {target.name}")

    own = [target.name] if p.kind == "target_coverage_hole" else []
    severity = round(min(1.0, p.failure_rate / 0.5), 4)
    record = _record(dataset, scenario, {n: severity for n in [*sources, *own]}, {})
    record["params"].update({"sources": sorted([*sources, *own]), "target_cell": target.name})
    inj.ground_truth.append(record)


def _inject_stadium_spike(
    inj: Injections, dataset: DatasetSpec, scenario: StadiumSpike, cells: Sequence[CellConfig]
) -> None:
    p = scenario.params
    targets = _resolve_targets(scenario, cells, _rng(dataset, scenario))
    multiplier = np.ones((dataset.days, 24))
    for offset in p.event_days:
        multiplier[scenario.start_day + offset, p.hours[0] : p.hours[1]] = p.peak_multiplier
    for c in targets:
        _add_hook(inj, c.name, "load_multiplier", multiplier.ravel())
    severity = round(min(1.0, p.peak_multiplier - 1), 4)
    inj.ground_truth.append(_record(dataset, scenario, {c.name: severity for c in targets}, {}))


def _inject_public_holiday(
    inj: Injections, dataset: DatasetSpec, scenario: PublicHoliday, cells: Sequence[CellConfig]
) -> None:
    p = scenario.params
    targets = _resolve_targets(scenario, cells, _rng(dataset, scenario))
    for c in targets:
        _add_hook(inj, c.name, "load_multiplier", _step(dataset, scenario, p.load_factor, 1.0))
    severity = round(1 - p.load_factor, 4)
    inj.ground_truth.append(_record(dataset, scenario, {c.name: severity for c in targets}, {}))


def build_injections(spec: ScenarioFile, cells: Sequence[CellConfig]) -> Injections:
    inj = Injections()
    for scenario in spec.scenarios:
        if isinstance(scenario, InterferenceDrift):
            _inject_interference_drift(inj, spec.dataset, scenario, cells)
        elif isinstance(scenario, CoverageHole):
            _inject_coverage_hole(inj, spec.dataset, scenario, cells)
        elif isinstance(scenario, HandoverCluster):
            _inject_handover_cluster(inj, spec.dataset, scenario, cells)
        elif isinstance(scenario, HandoverDecoy):
            _inject_handover_decoy(inj, spec.dataset, scenario, cells)
        elif isinstance(scenario, StadiumSpike):
            _inject_stadium_spike(inj, spec.dataset, scenario, cells)
        elif isinstance(scenario, PublicHoliday):
            _inject_public_holiday(inj, spec.dataset, scenario, cells)
        elif isinstance(scenario, StepChange):
            _inject_step_change(inj, spec.dataset, scenario, cells)
        else:
            _inject_congestion(inj, spec.dataset, scenario, cells)
    # The generator takes the model and the switches with the other per-cell arguments.
    switches = spec.dataset.model_dump(include={"model", "ingredients", "noise_scale", "missing_rate"})
    if switches:
        for cell in cells:
            inj.hooks.setdefault(cell.name, {}).update(switches)
    return inj
