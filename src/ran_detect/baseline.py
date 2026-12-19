"""Per-cell KPI baselines and signed robust deviations.

For every cell, KPI and hour the baseline is built from that cell's own past:

- median: same hour of day and same day type (weekday or weekend), over the most recent
  `history_days` days in which that cell-hour was not flagged as degraded.
- MAD: median absolute residual from those medians, pooled over +-`pool_hours` hours and
  both day types. A single bucket is too small for a stable MAD (about 6 samples on
  weekends). Includes small-sample corrections and a per-KPI floor.
- z = sign * (x - median) / (1.4826 * MAD), with sign chosen so that positive is worse.

Only days strictly before the scored day are used.

With `volume_guard` (rules_v3), a counted rate that comes with its attempts is scored on its failure
count instead (guard.py). Median and MAD are computed as before.
"""
import logging
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Literal, Mapping, Optional, Tuple

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

from .guard import ATTEMPTS_SUFFIX, baseline_probability, binomial_deviate, is_counted_rate

LOG = logging.getLogger(__name__)
GLITCH_SENTINEL = -9999.0
MAD_TO_SIGMA = 1.4826
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "baseline.yaml"


class KpiRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: Literal["up", "down", "neutral"]
    mad_floor: float = Field(gt=0)
    # What remove_common_mode subtracts: the median of the cell's own area type ("area"), or
    # of the other area types of its technology ("technology"), which an event confined to
    # the cell's area cannot move.
    common_mode: Literal["area", "technology"] = "area"

    @property
    def sign(self) -> int:
        return -1 if self.direction == "down" else 1


class BaselineConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    history_days: int = Field(gt=0)
    min_history_days: int = Field(gt=0)
    pool_hours: int = Field(ge=0, lt=12)
    kpis: Dict[str, KpiRule]

    def with_kpis(self, kpis: Mapping[str, Any]) -> "BaselineConfig":
        return BaselineConfig.model_validate({**self.model_dump(), "kpis": dict(kpis)})


def load_config(path: Path | str = DEFAULT_CONFIG_PATH) -> BaselineConfig:
    with open(path) as f:
        return BaselineConfig.model_validate(yaml.safe_load(f))


@dataclass(frozen=True)
class Deviations:
    """Frames indexed by (cell_name, ts) on a complete hourly grid, one column per KPI."""

    median: pd.DataFrame
    mad: pd.DataFrame  # as used in z: corrected and floored
    z: pd.DataFrame  # positive = worse


def _cell_names(df: pd.DataFrame) -> pd.Series:
    if "cell_name" in df.columns:
        return df["cell_name"]
    return df["meta"].str["cell_name"]


def _to_grid(
    df: pd.DataFrame, kpis: list[str]
) -> Tuple[pd.MultiIndex, Dict[str, np.ndarray]]:
    """Long frame -> complete (cell_name, ts) index and one (cells, days, 24) array per KPI."""
    cells = pd.Index(sorted(_cell_names(df).unique()), name="cell_name")
    first = df["ts"].min().normalize()
    days = (df["ts"].max().normalize() - first).days + 1
    hours = pd.date_range(first, periods=days * 24, freq="h", name="ts")
    index = pd.MultiIndex.from_product([cells, hours])

    rows = index.get_indexer(pd.MultiIndex.from_arrays([_cell_names(df), df["ts"]]))
    if (rows < 0).any():
        raise ValueError("timestamps must fall on whole hours")
    if len(np.unique(rows)) != len(rows):
        raise ValueError("duplicate (cell_name, ts) rows; pass one dataset at a time")

    arrays: Dict[str, np.ndarray] = {}
    for kpi in kpis:
        values = df[kpi].to_numpy(dtype=float)
        flat = np.full(len(index), np.nan)
        flat[rows] = np.where(values == GLITCH_SENTINEL, np.nan, values)
        arrays[kpi] = flat.reshape(len(cells), days, 24)
    return index, arrays


def _flag_mask(flagged: Optional[pd.DataFrame], index: pd.MultiIndex) -> np.ndarray:
    mask = np.zeros(len(index), dtype=bool)
    if flagged is not None and len(flagged):
        rows = index.get_indexer(pd.MultiIndex.from_arrays([flagged["cell_name"], flagged["ts"]]))
        mask[rows[rows >= 0]] = True
    return mask


def _usable_from(flagged: Optional[pd.DataFrame], index: pd.MultiIndex) -> np.ndarray:
    """Per cell-hour, the first day (counted from the start of the grid) whose baseline may use it."""
    first = index.levels[1][0]
    never = np.iinfo(np.int64).max
    out = np.zeros(len(index), dtype=np.int64)
    if flagged is not None and len(flagged):
        rows = index.get_indexer(pd.MultiIndex.from_arrays([flagged["cell_name"], flagged["ts"]]))
        until = np.full(len(flagged), never)
        if "until" in flagged.columns:
            days = (flagged["until"] - first).dt.days
            until = np.where(days.isna(), never, days.fillna(0).astype(np.int64))
        out[rows[rows >= 0]] = until[rows >= 0]
    return out


def _recent(usable_from: np.ndarray, day: int, history_days: int) -> np.ndarray:
    """Which of the days before `day` are history: the most recent usable ones, per cell and hour."""
    usable = usable_from[:, :day] <= day
    rank = np.cumsum(usable[:, ::-1], axis=1)[:, ::-1]  # 1 = most recent usable day
    return np.asarray(usable & (rank <= history_days))


def _baseline_probability(
    failures: np.ndarray, attempts: np.ndarray, usable_from: np.ndarray, weekend: np.ndarray,
    config: BaselineConfig,
) -> np.ndarray:
    """Failure probability per (cell, day, hour), over the same history as the median."""
    p0 = np.full_like(failures, np.nan)
    for day in range(config.min_history_days, failures.shape[1]):
        same = (weekend[:day] == weekend[day])[None, :, None]
        history = _recent(usable_from, day, config.history_days) & same & np.isfinite(failures[:, :day])
        total = np.where(history, failures[:, :day], 0.0).sum(axis=1)
        tried = np.where(history, attempts[:, :day], 0.0).sum(axis=1)
        p0[:, day] = np.where(history.sum(axis=1) > 1, baseline_probability(total, tried), np.nan)
    return p0


def _baseline(
    x: np.ndarray, usable_from: np.ndarray, weekend: np.ndarray, config: BaselineConfig
) -> Tuple[np.ndarray, np.ndarray]:
    """Median and unfloored MAD for x of shape (cells, days, 24).

    Loops over days (a few dozen); everything across cells and hours is vectorized.
    """
    median = np.full_like(x, np.nan)
    mad = np.full_like(x, np.nan)
    shifts = range(-config.pool_hours, config.pool_hours + 1)

    for day in range(config.min_history_days, x.shape[1]):
        history = np.where(_recent(usable_from, day, config.history_days), x[:, :day], np.nan)

        residuals = []
        for is_weekend in (False, True):
            same = history[:, weekend[:day] == is_weekend]
            n = np.isfinite(same).sum(axis=1)
            centre = np.nanmedian(same, axis=1) if same.shape[1] else np.full(n.shape, np.nan)
            # Residuals from an estimated median are too small; n/(n-1) undoes that.
            inflate = np.sqrt(n / np.maximum(n - 1, 1))
            res = np.abs(same - centre[:, None]) * inflate[:, None]
            residuals.append(np.where(n[:, None] > 1, res, np.nan))
            if weekend[day] == is_weekend:
                median[:, day] = np.where(n > 1, centre, np.nan)
                # The median itself is uncertain, which widens the spread of x - median.
                widen = np.sqrt(1 + np.pi / (2 * np.maximum(n, 1)))

        pooled = np.concatenate(residuals, axis=1)
        pooled = np.concatenate([np.roll(pooled, s, axis=2) for s in shifts], axis=1)
        mad[:, day] = np.nanmedian(pooled, axis=1) * widen

    return median, mad


def compute_deviations(
    kpis: pd.DataFrame,
    config: Optional[BaselineConfig] = None,
    *,
    flagged: Optional[pd.DataFrame] = None,
    volume_guard: bool = False,
) -> Deviations:
    """Baseline and signed robust z-score for every configured KPI present in `kpis`.

    kpis: long frame with `ts`, KPI columns and either `cell_name` or a `meta` column
        holding {"cell_name": ...}, as read from MongoDB or from generate_all_dataframes.
    flagged: optional frame with `cell_name` and `ts`, one row per cell-hour already known
        to be degraded. Flagged hours are kept out of every baseline but are still scored.
        An optional `until` column gives the date from which a flagged hour may be used again;
        without it the hour stays excluded.
    volume_guard: score each counted rate that has a `<kpi>_att` column as a binomial deviate of
        its failures; an hour without attempts is missing. A counted rate without the column is
        scored as without the guard, with a warning.
    """
    config = config or load_config()
    present = [k for k in kpis.columns if k in config.kpis]
    if not present:
        raise ValueError("none of the columns is a KPI listed in the baseline config")

    counted: list[str] = []
    if volume_guard:
        rates = [k for k in present if is_counted_rate(k)]
        counted = [k for k in rates if f"{k}{ATTEMPTS_SUFFIX}" in kpis.columns]
        if missing := [f"{k}{ATTEMPTS_SUFFIX}" for k in rates if k not in counted]:
            LOG.warning("volume guard: no %s; those rates are scored without the guard", ", ".join(missing))
    index, arrays = _to_grid(kpis, present + [f"{k}{ATTEMPTS_SUFFIX}" for k in counted])
    days = len(index.levels[1]) // 24
    shape = next(iter(arrays.values())).shape
    usable_from = _usable_from(flagged, index).reshape(shape)
    weekend = np.asarray(index.levels[1][::24].day_of_week >= 5)[:days]

    out: Dict[str, Dict[str, np.ndarray]] = {"median": {}, "mad": {}, "z": {}}
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice", category=RuntimeWarning)
        for kpi in present:
            x, rule = arrays[kpi], config.kpis[kpi]
            if kpi in counted:
                attempts = arrays[f"{kpi}{ATTEMPTS_SUFFIX}"]
                x = np.where((attempts > 0) & np.isfinite(x), x, np.nan)
            median, mad = _baseline(x, usable_from, weekend, config)
            mad = np.maximum(mad, rule.mad_floor)
            out["median"][kpi] = median.ravel()
            out["mad"][kpi] = mad.ravel()
            if kpi in counted:
                # For a rate where lower is worse, the failures are the attempts that did not succeed.
                failures = np.rint((x if rule.sign > 0 else 1 - x) * attempts)
                p0 = _baseline_probability(failures, attempts, usable_from, weekend, config)
                z = binomial_deviate(failures, attempts, p0)
            else:
                z = rule.sign * (x - median) / (MAD_TO_SIGMA * mad)
            out["z"][kpi] = z.ravel()

    return Deviations(**{name: pd.DataFrame(cols, index=index) for name, cols in out.items()})


def remove_common_mode(
    z: pd.DataFrame,
    cells: pd.DataFrame,
    *,
    flagged: Optional[pd.DataFrame] = None,
    config: Optional[BaselineConfig] = None,
) -> pd.DataFrame:
    """Subtract the per-hour deviation that a cell shares with its peers.

    What counts as peers is set per KPI by `common_mode` in the config:

    - "area": the median of the cells with the same technology and area type.
    - "technology": the median of the medians of the *other* area types of the same
      technology. A fault on a large share of the cell's own area type (a duct on the coast)
      is left in place, while a shift present in every area is still removed.

    KPIs not in the config use "area".

    cells: frame with `cell_name`, `tech` and `area_type`.
    flagged: cell-hours left out of the medians (they are still adjusted). If no cell is left
        to take a median from in some hour, nothing is subtracted for that hour.
    """
    config = config or load_config()
    info = cells.set_index("cell_name")
    names = z.index.get_level_values("cell_name")
    unknown = sorted(set(names) - set(info.index))
    if unknown:
        raise ValueError(f"cells missing from the cell table: {unknown[:5]}")

    tech = info["tech"].reindex(names).to_numpy()
    area = info["area_type"].reindex(names).to_numpy()
    ts = z.index.get_level_values("ts")
    contributing = z.mask(pd.Series(_flag_mask(flagged, z.index), index=z.index), axis=0)

    common = contributing.groupby([tech, area, ts]).transform("median")
    wide = [
        k for k in z.columns if k in config.kpis and config.kpis[k].common_mode == "technology"
    ]
    if wide:
        per_area = contributing[wide].groupby([tech, area, ts]).median()
        for own in np.unique(area):
            others = per_area[per_area.index.get_level_values(1) != own]
            reference = others.groupby(level=[0, 2]).median()
            in_area = area == own
            keys = pd.MultiIndex.from_arrays([tech[in_area], ts[in_area]])
            common.loc[in_area, wide] = reference.reindex(keys).to_numpy()
    return z - common.fillna(0.0)
