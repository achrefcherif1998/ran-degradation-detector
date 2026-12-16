"""Routine parameter changes, mixed into the change_log alongside the injected ones.

In a real network most configuration changes are planned work that harms nothing. Without
them, "this cell had a config change" would identify the injected cells on its own.

Routine changes are drawn from the dataset seed, cover every parameter an injector can log
(over the same value ranges, hours and revert pattern), and have no effect on any KPI.

Routine PCI changes only create conflicts that would be harmless on air: the PCI is reused
from a cell far outside neighbour range, and any new mod-3 conflict is with a neighbour that
carries little of the handover traffic.
"""
import math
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
# Well beyond the longest neighbour relation in the topology (about 31 km).
PCI_REUSE_MIN_KM = 35.0
# Neighbour lists are ordered by handover traffic. From this rank on (0-based), a relation
# carries about 6% of a cell's handovers or less, which counts as weak overlap.
WEAK_NEIGHBOR_RANK = 5
# How many of the routine PCI changes should add a weak mod-3 conflict, where one is possible.
WEAK_MOD3_CHANGES = PCI_CHANGES // 2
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


def _km(a: CellConfig, b: CellConfig) -> float:
    east = (a.lon - b.lon) * 111 * math.cos(math.radians((a.lat + b.lat) / 2))
    return math.hypot((a.lat - b.lat) * 111, east)


def _new_mod3_ranks(cell: CellConfig, pci: int, cells: Sequence[CellConfig]) -> List[int]:
    """Ranks of the neighbour relations on which giving `cell` this PCI adds a mod-3 conflict."""
    ranks: List[int] = []
    for other in cells:
        if other.pci % 3 != pci % 3 or other.pci % 3 == cell.pci % 3:
            continue
        if other.name in cell.neighbors:
            ranks.append(cell.neighbors.index(other.name))
        if cell.name in other.neighbors:
            ranks.append(other.neighbors.index(cell.name))
    return ranks


def _harmless_pci_donors(
    cell: CellConfig, cells: Sequence[CellConfig], taken: Set[str]
) -> Tuple[List[CellConfig], List[CellConfig]]:
    """Cells whose PCI `cell` could reuse harmlessly: (no new mod-3 conflict, weak ones only)."""
    listed_with: Set[str] = set(cell.neighbors)
    for other in cells:
        if cell.name in other.neighbors:
            listed_with.add(other.name)
            listed_with.update(other.neighbors)
    clean: List[CellConfig] = []
    weak: List[CellConfig] = []
    for c in cells:
        if (
            c.name == cell.name
            or c.name in taken
            or c.name in listed_with
            or cell.name in c.neighbors
            or c.name[:2] != cell.name[:2]
            or _km(c, cell) < PCI_REUSE_MIN_KM
        ):
            continue
        ranks = _new_mod3_ranks(cell, c.pci, cells)
        if not ranks:
            clean.append(c)
        elif min(ranks) >= WEAK_NEIGHBOR_RANK:
            weak.append(c)
    return clean, weak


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
    order_of_cells = rng.permutation(len(cells))
    # Cells that can take a weak mod-3 conflict are rare, so they are searched for first.
    for want_weak, target in ((True, WEAK_MOD3_CHANGES), (False, PCI_CHANGES)):
        for i in order_of_cells:
            if changed >= target:
                break
            cell = cells[i]
            if cell.name in taken:
                continue
            clean, weak = _harmless_pci_donors(cell, cells, taken)
            donors = weak if want_weak else clean or weak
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
