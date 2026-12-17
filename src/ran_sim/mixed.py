"""Resolve a scenario file with a `randomize` block into an ordinary ScenarioFile.

The dataset seed also generates the topology, so targets cannot be written down as cell names.
They are drawn here, together with start days and onset hours, from the seed. Events are placed
so that no two share a cell, counting spill and handover sources.
"""
import math
import zlib
from typing import Any, Dict, List, Mapping, Set

import numpy as np

from .injectors import build_injections
from .models import CellConfig
from .scenarios import DatasetSpec, DriftParams, ScenarioFile
from .topology import generate_topology


def _draw(value: Any, rng: np.random.Generator) -> Any:
    if isinstance(value, Mapping) and "range" in value:
        lo, hi = value["range"]
        if isinstance(lo, int) and isinstance(hi, int):
            return int(rng.integers(lo, hi + 1))
        return round(float(rng.uniform(lo, hi)), 2)
    return value


def _touched(record: Mapping[str, Any], scenario: Mapping[str, Any]) -> Set[str]:
    cells = {*record["cell_names"], *record["spill_cells"], *scenario["target"].get("cells", [])}
    partner = record["params"].get("confused_with")
    return cells | ({partner} if partner else set())


def _eligible(cells: List[CellConfig], select: Mapping[str, Any]) -> List[str]:
    prefix = {"lte": "4G_", "nr": "5G_"}[select["tech"]]
    return sorted(
        c.name for c in cells
        if c.name.startswith(prefix)
        and select.get("duplex") in (None, c.duplex_mode)
        and select.get("area_type") in (None, c.area_type)
    )


def _effective_db(cell: CellConfig, params: Mapping[str, Any]) -> float:
    decay = params.get("inland_decay_km", DriftParams.model_fields["inland_decay_km"].default)
    return float(params["peak_db"] * cell.facing_sea * math.exp(-cell.distance_to_coast_km / decay))


def _partners(
    name: str, cells: List[CellConfig], select: Mapping[str, Any], used: Set[str]
) -> List[str]:
    """Free cells matching `select` at the same site as `name`, best exposed to the sea first."""
    by_name = {c.name: c for c in cells}
    here = [
        n for n in _eligible(cells, select)
        if by_name[n].site == by_name[name].site and n not in used and by_name[n].facing_sea > 0
    ]
    return sorted(here, key=lambda n: (-by_name[n].facing_sea, n))


def resolve(raw: Mapping[str, Any]) -> ScenarioFile:
    dataset = DatasetSpec.model_validate(raw["dataset"])
    _, cells = generate_topology(dataset.seed)
    first_day, last_day = raw["randomize"]["start_days"]

    scenarios: List[Dict[str, Any]] = []
    used: Set[str] = set()
    seen: Dict[str, int] = {}
    by_name = {c.name: c for c in cells}
    for event in raw["randomize"]["events"]:
        kind = event["type"]
        for i in range(event["count"]):
            seen[kind] = seen.get(kind, 0) + 1
            event_id = f"{kind}_{seen[kind]:02d}"
            rng = np.random.default_rng([dataset.seed, zlib.crc32(event_id.encode())])
            params = {k: _draw(v, rng) for k, v in event["params"].items()}
            hour = int(rng.choice(event["start_hours"]))
            params["start_hour"] = hour
            if "event_hours" in event:
                params["hours"] = [hour, hour + event["event_hours"]]
            if i < event.get("unlogged", 0):
                params["logged"] = False
            latest = min(last_day, dataset.days - 1 - params["duration_days"])
            scenario: Dict[str, Any] = {
                "id": event_id, "type": kind, "params": params,
                "start_day": int(rng.integers(first_day, latest + 1)),
            }
            if event.get("all_cells"):
                scenario["target"] = dict(event["select"])
                scenarios.append(scenario)
                continue
            candidates = [n for n in _eligible(cells, event["select"]) if n not in used]
            for name in rng.permutation(candidates):
                if "min_effective_db" in event:
                    if _effective_db(by_name[str(name)], params) < event["min_effective_db"]:
                        continue
                partners: List[str] = []
                if "cosited_with" in event:
                    partners = _partners(str(name), cells, event["cosited_with"], used)
                    if not partners:
                        continue
                    scenario["params"] = {**params, "weather": event_id}
                scenario["target"] = {"cells": [str(name)]}
                trial = ScenarioFile.model_validate({"dataset": dataset, "scenarios": [scenario]})
                try:
                    record = build_injections(trial, cells).ground_truth[0]
                except ValueError:
                    continue  # for example a handover target that no cell lists as a neighbour
                touched = _touched(record, scenario)
                fits = len(touched) <= event.get("max_cells", len(touched))
                if record["severity"] > 0 and fits and not touched & used:
                    used |= touched
                    scenarios.append(scenario)
                    if partners:
                        used.add(partners[0])
                        scenarios.append({
                            **scenario, "id": f"{event_id}_cosited", "target": {"cells": partners[:1]},
                        })
                    break
            else:
                if event.get("allow_fewer"):
                    continue
                raise ValueError(f"{event_id}: no cell left that keeps events disjoint")
    return ScenarioFile.model_validate({"dataset": dataset, "scenarios": scenarios})
