"""Split a cell's handover traffic over its neighbour relations."""
from typing import Dict, Mapping

import numpy as np

from .models import CellConfig


def pair_weights(cell: CellConfig) -> np.ndarray:
    """Share of the cell's handover attempts per neighbour. Nearer neighbours get more."""
    w = 1 / np.arange(1, len(cell.neighbors) + 1)
    return w / w.sum()


def handover_class(cell: CellConfig, neighbor: CellConfig) -> str:
    return "intra" if neighbor.band == cell.band else "inter"


def class_failures(
    cell: CellConfig,
    by_name: Mapping[str, CellConfig],
    pair_failure: Mapping[str, np.ndarray],
) -> Dict[str, np.ndarray]:
    """Cell-level added failure probability per class, from per-pair failure probabilities."""
    weights = pair_weights(cell)
    out: Dict[str, np.ndarray] = {}
    for cls in ("intra", "inter"):
        members = [
            (n, w) for n, w in zip(cell.neighbors, weights, strict=True)
            if handover_class(cell, by_name[n]) == cls
        ]
        hit = [(n, w) for n, w in members if n in pair_failure]
        if hit:
            out[f"ho_{cls}_failure"] = np.asarray(
                sum(w * pair_failure[n] for n, w in hit) / sum(w for _, w in members)
            )
    return out
