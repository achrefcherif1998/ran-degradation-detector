"""Which cell-hours to keep out of the rolling baseline.

Days are flagged against a frozen warm-up reference, because a rolling baseline learns a slow
fault before the fault is large enough to flag. A long episode of flagged days is released:
from then on the rolling baseline updates again, so a permanent change becomes the new normal.
The frozen scores are returned alongside and never move.

Everything here is causal. Whether a day is flagged depends on that day and earlier ones, and
a release takes effect only for days after the one that triggered it.
"""
from dataclasses import dataclass
from typing import List, Optional

import numpy as np
import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from .baseline import BaselineConfig, Deviations, compute_deviations, remove_common_mode

NEVER = 10**6


class FlagConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kpis: List[str] = Field(min_length=1)
    min_hours: int = Field(default=3, gt=0)
    threshold: float = 3.0
    expiry_days: int = Field(default=14, gt=0)
    # An episode survives up to this many unflagged days in a row.
    max_gap_days: int = Field(default=2, ge=0)


@dataclass(frozen=True)
class CausalDeviations:
    rolling: Deviations  # baseline excludes flagged days until they are released
    frozen: Deviations  # baseline is the warm-up only
    flags: pd.DataFrame  # cell_name, day, release_day


def flag_days(hot: pd.DataFrame, config: FlagConfig) -> pd.DataFrame:
    """Flagged cell-days with the day from which each may be used again.

    hot: boolean frame, one row per cell and one column per day number.
    """
    values = hot.to_numpy()
    days = hot.columns.to_numpy()
    n_cells = len(hot)
    episode = np.full(values.shape, -1)
    current = np.full(n_cells, -1)
    gap = np.full(n_cells, NEVER)
    count = np.zeros(n_cells, dtype=int)
    releases: dict[tuple[int, int], int] = {}
    for j, day in enumerate(days):
        on = values[:, j]
        fresh = on & (gap > config.max_gap_days)
        current = current + fresh
        count = np.where(fresh, 0, count) + on
        gap = np.where(on, 0, np.minimum(gap + 1, NEVER))
        episode[:, j] = np.where(on, current, -1)
        for i in np.flatnonzero(on & (count == config.expiry_days)):
            releases[int(i), int(current[i])] = int(day) + 1
    cell, col = np.nonzero(values)
    return pd.DataFrame({
        "cell_name": hot.index.to_numpy()[cell],
        "day": days[col],
        "release_day": [
            releases.get((int(i), int(e)), NEVER) for i, e in zip(cell, episode[cell, col], strict=True)
        ],
    })


def hot_days(z: pd.DataFrame, start: pd.Timestamp, warmup_days: int, config: FlagConfig) -> pd.DataFrame:
    """True where any flag KPI has at least `min_hours` hours beyond the threshold that day."""
    kpis = [k for k in config.kpis if k in z.columns]
    cell = z.index.get_level_values("cell_name")
    day = (z.index.get_level_values("ts").normalize() - start).days
    hours = (z[kpis] > config.threshold).groupby([cell, day]).sum()
    hot = (hours >= config.min_hours).any(axis=1).unstack(fill_value=False)
    hot.loc[:, hot.columns < warmup_days] = False
    return hot


def causal_deviations(
    kpis: pd.DataFrame,
    start: pd.Timestamp,
    config: BaselineConfig,
    flag_config: FlagConfig,
    *,
    cells: Optional[pd.DataFrame] = None,
    warmup_days: int = 21,
    volume_guard: bool = False,
) -> CausalDeviations:
    """Rolling and frozen deviations for one technology.

    cells: if given, common-mode removal is applied to both sets of scores.
    """

    def score(flagged: Optional[pd.DataFrame]) -> Deviations:
        result = compute_deviations(kpis, config, flagged=flagged, volume_guard=volume_guard)
        if cells is None:
            return result
        z = remove_common_mode(result.z, cells, config=config)
        return Deviations(median=result.median, mad=result.mad, z=z)

    names = kpis["cell_name"] if "cell_name" in kpis.columns else kpis["meta"].str["cell_name"]
    after = pd.date_range(
        start + pd.Timedelta(days=warmup_days), kpis["ts"].max().normalize() + pd.Timedelta(hours=23),
        freq="h",
    )
    everything_after = pd.MultiIndex.from_product(
        [sorted(names.unique()), after], names=["cell_name", "ts"]
    ).to_frame(index=False)
    frozen = score(everything_after)

    flags = flag_days(hot_days(frozen.z, start, warmup_days, flag_config), flag_config)
    hours = flags.loc[flags.index.repeat(24)].reset_index(drop=True)
    offset = hours["day"].to_numpy() * 24 + np.tile(np.arange(24), len(flags))
    release = hours["release_day"].where(hours["release_day"] < NEVER)
    flagged = pd.DataFrame({
        "cell_name": hours["cell_name"],
        "ts": start + pd.to_timedelta(offset, unit="h"),
        "until": start + pd.to_timedelta(release, unit="D"),
    })
    return CausalDeviations(rolling=score(flagged), frozen=frozen, flags=flags)
