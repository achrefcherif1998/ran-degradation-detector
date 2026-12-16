"""Routine parameter changes, mixed into the change_log alongside the injected ones.

In a real network most configuration changes are planned work that harms nothing. Without
them, "this cell had a config change" would identify the injected cells on its own.

Routine changes are drawn from the dataset seed, cover every parameter an injector can log
(over the same value ranges, hours and revert pattern), and have no effect on any KPI.
"""
import zlib
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable, Dict, List, Sequence, Set, Tuple

import numpy as np

from .models import CellConfig
from .scenarios import DatasetSpec

Record = Dict[str, Any]
Draw = Callable[[CellConfig, np.random.Generator], Tuple[Any, Any]]

REVERT_PROBABILITY = 0.5
REVERT_AFTER_DAYS = (3, 17)
MAINTENANCE_HOURS = (0, 6)


def _tilt(cell: CellConfig, rng: np.random.Generator) -> Tuple[float, float]:
    old = round(cell.tilt, 1)
    delta = round(float(rng.uniform(0.5, 8.0)), 1) * int(rng.choice([-1, 1]))
    if old + delta < 0:
        delta = -delta
    return old, round(old + delta, 1)


def _tx_power(cell: CellConfig, rng: np.random.Generator) -> Tuple[float, float]:
    return 0.0, float(rng.choice([*range(-10, 0), 1, 2, 3]))


def _bandwidth(cell: CellConfig, rng: np.random.Generator) -> Tuple[float, float]:
    return 1.0, float(rng.choice([0.5, 0.75]))


def _a3_offset(cell: CellConfig, rng: np.random.Generator) -> Tuple[float, float]:
    return 3.0, float(rng.choice([1, 2, 4, 5]))


# parameter -> (number of cells changed per dataset, how to draw old and new value)
SINGLE_CELL_CHANGES: Dict[str, Tuple[int, Draw]] = {
    "tilt": (45, _tilt),
    "tx_power_offset_db": (25, _tx_power),
    "bandwidth_factor": (12, _bandwidth),
    "a3_offset_db": (30, _a3_offset),
}
PCI_CHANGES = 15
# TDD frame changes are rolled out to a group of cells on the same night.
TDD_ROLLOUTS = 5
TDD_ROLLOUT_CELLS = (4, 9)


def _record(
    dataset: DatasetSpec, cell: str, ts: datetime, parameter: str, old: Any, new: Any
) -> Record:
    return {
        "dataset_id": dataset.id,
        "ts": ts,
        "tech": "lte" if cell.startswith("4G_") else "nr",
        "cell_name": cell,
        "parameter": parameter,
        "old_value": old,
        "new_value": new,
    }


def _harmless_pci_donors(
    cell: CellConfig, cells: Sequence[CellConfig], taken: Set[str]
) -> List[CellConfig]:
    """Cells whose PCI `cell` could reuse without a collision or a confusion."""
    listed_with: Set[str] = set(cell.neighbors)
    for other in cells:
        if cell.name in other.neighbors:
            listed_with.add(other.name)
            listed_with.update(other.neighbors)
    return [
        c for c in cells
        if c.name != cell.name
        and c.name not in taken
        and c.name not in listed_with
        and cell.name not in c.neighbors
        and c.name[:2] == cell.name[:2]
    ]


def build_change_log(
    dataset: DatasetSpec, cells: Sequence[CellConfig], injected: Sequence[Record]
) -> List[Record]:
    """Injected records plus routine ones, in an order that says nothing about which is which."""
    rng = np.random.default_rng([dataset.seed, zlib.crc32(b"routine_changes")])
    start = datetime.combine(dataset.start, time(), tzinfo=timezone.utc)
    end = start + timedelta(days=dataset.days)
    reserved = {(r["cell_name"], r["parameter"]) for r in injected}
    out: List[Record] = list(injected)

    def add(cell: str, parameter: str, old: Any, new: Any) -> None:
        ts = start + timedelta(
            days=int(rng.integers(dataset.days)), hours=int(rng.integers(*MAINTENANCE_HOURS))
        )
        out.append(_record(dataset, cell, ts, parameter, old, new))
        revert = ts + timedelta(days=int(rng.integers(*REVERT_AFTER_DAYS)))
        if rng.random() < REVERT_PROBABILITY and revert < end:
            out.append(_record(dataset, cell, revert, parameter, new, old))

    for parameter, (count, draw) in SINGLE_CELL_CHANGES.items():
        free = [c for c in cells if (c.name, parameter) not in reserved]
        for i in rng.choice(len(free), size=count, replace=False):
            add(free[i].name, parameter, *draw(free[i], rng))

    # Each donor is used once, and a cell that changed or donated a PCI is left alone after.
    taken = {name for name, parameter in reserved if parameter == "pci"}
    injected_pcis = {r[k] for r in injected if r["parameter"] == "pci"
                     for k in ("old_value", "new_value")}
    taken |= {c.name for c in cells if c.pci in injected_pcis}
    changed = 0
    for i in rng.permutation(len(cells)):
        if changed == PCI_CHANGES:
            break
        cell = cells[i]
        if cell.name in taken:
            continue
        donors = _harmless_pci_donors(cell, cells, taken)
        if not donors:
            continue
        donor = donors[int(rng.integers(len(donors)))]
        taken |= {cell.name, donor.name}
        add(cell.name, "pci", cell.pci, donor.pci)
        changed += 1

    parameter = "tdd_special_subframe_config"
    free_tdd = [
        c.name for c in cells
        if c.duplex_mode == "TDD" and c.name.startswith("4G_") and (c.name, parameter) not in reserved
    ]
    order = [free_tdd[i] for i in rng.permutation(len(free_tdd))]
    for _ in range(TDD_ROLLOUTS):
        size = min(int(rng.integers(*TDD_ROLLOUT_CELLS)), len(order))
        group, order = order[:size], order[size:]
        ts = start + timedelta(days=int(rng.integers(dataset.days)))
        out.extend(_record(dataset, name, ts, parameter, 7, 5) for name in sorted(group))

    return sorted(out, key=lambda r: (r["ts"], r["cell_name"], r["parameter"]))
