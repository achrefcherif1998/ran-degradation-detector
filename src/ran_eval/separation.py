"""How well a feature separates two classes of event. Definitions: docs/M4_PROTOCOL.md."""
import warnings
from typing import Sequence, Tuple

import numpy as np
import pandas as pd
from scipy.stats import rankdata

from ran_sim.seeds import check_dataset_seed

AGES = {"6h": 6, "24h": 24, "72h": 72}


def _check_seeds(*frames: pd.DataFrame) -> None:
    for frame in frames:
        for seed in frame["seed"].unique():
            check_dataset_seed(int(seed))


def _window_end(ends: np.ndarray, event: pd.Series, age: str) -> pd.Timestamp:
    if age == "mature":
        eligible = ends[ends <= np.datetime64(event["end"])]
        return pd.Timestamp(eligible.max())
    eligible = ends[ends >= np.datetime64(event["start"] + pd.Timedelta(hours=AGES[age]))]
    return pd.Timestamp(eligible.min())


def event_values(
    features: pd.DataFrame, truth: pd.DataFrame, age: str, columns: Sequence[str]
) -> pd.DataFrame:
    """One row per event: the median of each feature over the event's cells at its window."""
    _check_seeds(features, truth)
    indexed = features.set_index(["seed", "window_end", "cell_name"]).sort_index()
    ends = np.sort(features["window_end"].unique())
    rows = []
    for _, event in truth.iterrows():
        end = _window_end(ends, event, age)
        cells = indexed.loc[(event["seed"], end)].loc[list(event["cell_names"]), list(columns)]
        rows.append({
            "seed": event["seed"], "scenario_id": event["scenario_id"],
            "scenario_type": event["scenario_type"], "window_end": end,
            **cells.median().to_dict(),
        })
    return pd.DataFrame(rows)


def placebo_values(
    features: pd.DataFrame, truth: pd.DataFrame, age: str, columns: Sequence[str], *, seed: int
) -> pd.DataFrame:
    """As event_values, but each event is read from a random cell that no event touches."""
    _check_seeds(features, truth)
    rng = np.random.default_rng(seed)
    local = truth[truth["scenario_type"] != "public_holiday"].copy()
    for dataset_seed, events in local.groupby("seed"):
        touched = set().union(*events["cell_names"], *events["spill_cells"])
        free = sorted(set(features.loc[features["seed"] == dataset_seed, "cell_name"]) - touched)
        free = [c for c in free if not c.startswith("5G_")]
        for i in events.index:
            local.at[i, "cell_names"] = [str(rng.choice(free))]
    return event_values(features, local, age, columns)


def auc(positive: np.ndarray, negative: np.ndarray) -> float:
    """P(a positive event scores above a negative one), ties counting half."""
    values = np.concatenate([positive, negative]).astype(float)
    missing = np.isnan(values)
    if missing.all():
        return 0.5
    values[missing] = np.median(values[~missing])
    n = len(positive)
    ranks = rankdata(values)
    return float((ranks[:n].sum() - n * (n + 1) / 2) / (n * len(negative)))


def bootstrap_ci(
    positive: np.ndarray, negative: np.ndarray, *, n: int = 1000, seed: int = 0
) -> Tuple[float, float]:
    rng = np.random.default_rng(seed)
    draws = [
        auc(rng.choice(positive, len(positive)), rng.choice(negative, len(negative)))
        for _ in range(n)
    ]
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return float(lo), float(hi)


def spurious_count(
    x: np.ndarray, is_positive: np.ndarray, *, n: int = 1000, seed: int = 0
) -> Tuple[int, int]:
    """(features outside their 95% permutation band, 95th percentile of that count under permutation)."""
    filled = x.astype(float).copy()
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=RuntimeWarning)  # features with no values
        medians = np.nan_to_num(np.nanmedian(filled, axis=0))
    filled = np.where(np.isnan(filled), medians, filled)
    ranks = rankdata(filled, axis=0)
    k = int(is_positive.sum())

    def all_aucs(labels: np.ndarray) -> np.ndarray:
        return np.asarray((ranks[labels].sum(axis=0) - k * (k + 1) / 2) / (k * (len(x) - k)))

    rng = np.random.default_rng(seed)
    null = np.stack([all_aucs(rng.permutation(is_positive)) for _ in range(n)])
    low, high = np.percentile(null, [2.5, 97.5], axis=0)

    def outside(a: np.ndarray) -> np.ndarray:
        return np.asarray(((a < low) | (a > high)).sum(axis=-1))

    return int(outside(all_aucs(is_positive))), int(np.percentile(outside(null), 95))
