"""One feature row per cell and window.

A window ending at T covers the hours in [T - window_hours, T), with `context_days` more
before it for onset, step and slope features. Nothing at or after T is read: the deviation
scores are causal, and every other input is cut at T.
"""
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict
from scipy.stats import rankdata

from .baseline import GLITCH_SENTINEL, BaselineConfig, Deviations, compute_deviations, load_config
from .flags import CausalDeviations, FlagConfig, causal_deviations
from .guard import ATTEMPTS_SUFFIX

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "features.yaml"

# Added for the Milestone 5 rules. The Milestone 4 notebooks leave them out of their tables.
M5_FEATURES = [
    "ho_conflict_pair_fail", "ho_conflict_fail_since_h", "cm_load_shift", "traffic_pct",
    # Added for the Milestone 5b rules.
    "ul_int_aft_72h", "ul_int_aft_7d",
    "multi2_3s_h", "multi3_3s_h", "multi2_5s_h", "multi3_5s_h",
    "ho_isolated_fail", "ho_isolated_fail_since_h", "ho_target_radio_z",
    "ho_target_site_fail_share", "ho_no_pci_change",
]


class FeatureConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window_hours: int
    context_days: int
    step_hours: int
    first_day: int
    warmup_days: int
    flags: FlagConfig
    aggregated_kpis: List[str]
    aggregate_hours: List[int]
    significant_ho_share: float
    min_pair_attempts: int
    pair_fail_threshold: float
    affected_share: float


def load_feature_config(path: Path | str = DEFAULT_CONFIG_PATH) -> FeatureConfig:
    with open(path) as f:
        return FeatureConfig.model_validate(yaml.safe_load(f))


@dataclass(frozen=True)
class Inputs:
    """What the detector is allowed to see. Ground truth is deliberately not part of it.

    kpis: technology ("lte", "nr") -> long frame with cell_name, ts and KPI columns.
    cells: cell_name, tech, site, area_type, duplex_mode, facing_sea, pci, neighbors.
    change_log: ts (naive UTC), cell_name, parameter, old_value, new_value.
    ho_relations: cell_name, neighbor, ts, attempts, successes.
    """

    kpis: Mapping[str, pd.DataFrame]
    cells: pd.DataFrame
    change_log: pd.DataFrame
    ho_relations: pd.DataFrame


def window_ends(
    start: pd.Timestamp, days: int = 42, config: Optional[FeatureConfig] = None
) -> List[pd.Timestamp]:
    config = config or load_feature_config()
    return list(pd.date_range(
        start + pd.Timedelta(days=config.first_day),
        start + pd.Timedelta(days=days),
        freq=pd.Timedelta(hours=config.step_hours),
    ))


@dataclass(frozen=True)
class _Scores:
    """Deviation scores of one technology as dense arrays, shape (cells, hours, kpis)."""

    cells: List[str]
    kpis: List[str]
    hours: pd.DatetimeIndex
    z: np.ndarray
    frozen: np.ndarray
    raw: Dict[str, np.ndarray]  # a few raw KPIs, shape (cells, hours)
    baseline: Optional[Deviations] = None  # the rolling median and MAD, only when asked for


def _with_aggregates(
    df: pd.DataFrame, config: FeatureConfig, baseline: BaselineConfig, *, volume_guard: bool = False
) -> tuple[pd.DataFrame, BaselineConfig]:
    """Add trailing means of the drop-rate KPIs as KPIs of their own.

    With the volume guard, a drop rate that has its attempts is aggregated as summed drops over
    summed attempts instead, and the aggregate carries the attempts.
    """
    present = [k for k in config.aggregated_kpis if k in df.columns]
    out = df.sort_values(["cell_name", "ts"]).reset_index(drop=True)
    clean = out[present].where(out[present] != GLITCH_SENTINEL)
    rules = {k: r.model_dump() for k, r in baseline.kpis.items()}
    counted = [k for k in present if volume_guard and f"{k}{ATTEMPTS_SUFFIX}" in out.columns]
    counts = {}
    for k in counted:
        attempts = out[f"{k}{ATTEMPTS_SUFFIX}"].where(lambda n: n > 0).where(clean[k].notna())
        counts[f"drops_{k}"] = np.rint(clean[k] * attempts)
        counts[f"tried_{k}"] = attempts.where(counts[f"drops_{k}"].notna())

    def rolling(values: pd.DataFrame, hours: int) -> Any:
        return (
            values.assign(cell_name=out["cell_name"], ts=out["ts"])
            .set_index("ts").groupby("cell_name")[list(values.columns)]
            .rolling(f"{hours}h", min_periods=max(2, hours // 2))
        )

    for hours in config.aggregate_hours:
        means = rolling(clean, hours).mean()
        sums = rolling(pd.DataFrame(counts), hours).sum() if counted else None
        for k in present:
            name = f"{k}_{hours}h"
            if k in counted:
                assert sums is not None
                tried = sums[f"tried_{k}"].to_numpy()
                out[name] = sums[f"drops_{k}"].to_numpy() / tried
                out[f"{name}{ATTEMPTS_SUFFIX}"] = tried
            else:
                out[name] = means[k].to_numpy()
            rules[name] = {**rules[k], "mad_floor": rules[k]["mad_floor"] / np.sqrt(hours)}
    return out, baseline.with_kpis(rules)


def _score(
    df: pd.DataFrame, cells: pd.DataFrame, start: pd.Timestamp, config: FeatureConfig,
    *, keep_baseline: bool = False, volume_guard: bool = False,
) -> _Scores:
    frame, baseline = _with_aggregates(df, config, load_config(), volume_guard=volume_guard)
    result: CausalDeviations = causal_deviations(
        frame, start, baseline, config.flags, cells=cells, warmup_days=config.warmup_days,
        volume_guard=volume_guard,
    )
    index = result.rolling.z.index
    names = list(index.levels[0])
    hours = index.levels[1]
    kpis = list(result.rolling.z.columns)
    shape = (len(names), len(hours), len(kpis))
    raw = {}
    for k in ("prb_util_dl", "rrc_users_avg", "volte_traffic_erl"):
        if k in frame.columns:
            wide = frame.pivot(index="cell_name", columns="ts", values=k)
            wide = wide.reindex(index=names, columns=hours).to_numpy(dtype=float)
            raw[k] = np.where(wide == GLITCH_SENTINEL, np.nan, wide)
    return _Scores(
        cells=names, kpis=kpis, hours=hours,
        z=result.rolling.z.to_numpy().reshape(shape),
        frozen=result.frozen.z[kpis].to_numpy().reshape(shape),
        raw=raw,
        baseline=result.rolling if keep_baseline else None,
    )


def _cut(inputs: Inputs, end: pd.Timestamp) -> Inputs:
    """The inputs as they stood at `end`."""
    return Inputs(
        kpis={t: df[df["ts"] < end] for t, df in inputs.kpis.items()},
        cells=inputs.cells,
        change_log=inputs.change_log[inputs.change_log["ts"] < end],
        ho_relations=inputs.ho_relations[inputs.ho_relations["ts"] < end],
    )


# --- feature families. All take arrays with one row per cell and hours along axis 1. ---


def _rolling_mean(x: np.ndarray, width: int) -> np.ndarray:
    """NaN-aware mean over every run of `width` consecutive hours."""
    finite = np.isfinite(x)
    pad = np.zeros((len(x), 1))
    total = np.concatenate([pad, np.cumsum(np.where(finite, x, 0.0), axis=1)], axis=1)
    count = np.concatenate([pad, np.cumsum(finite, axis=1)], axis=1)
    n = count[:, width:] - count[:, :-width]
    with np.errstate(all="ignore"):
        return np.where(n > 0, (total[:, width:] - total[:, :-width]) / n, np.nan)


def step_sharpness(x: np.ndarray) -> np.ndarray:
    """Largest shift between adjacent 24h means, as a share of the range of the 24h means.

    Close to 1 for a step at any hour of day, about 1/n for a ramp lasting n days.
    """
    means = _rolling_mean(x, 24)
    with np.errstate(all="ignore"):
        jump = np.nanmax(np.abs(means[:, 24:] - means[:, :-24]), axis=1)
        spread = np.nanmax(means, axis=1) - np.nanmin(means, axis=1)
        return np.where(spread > 1e-9, jump / spread, 0.0)


def hour_resolved_step(x: np.ndarray) -> np.ndarray:
    """How much of the largest level change happened at once, at all hours of the day.

    For each candidate change point, the jump is the median over the 24 hours after it of the
    change since the same hour one day earlier. A rise confined to part of the day, such as a
    duct, leaves that median near zero. The largest jump is divided by the largest shift seen
    between up to 3 days before and after a change point, at its most affected hours, so a ramp
    spread over several days scores low. A change point needs a full day of data after it.
    """
    hours = x.shape[1]
    jump = np.zeros(len(x))
    shift = np.zeros(len(x))
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=RuntimeWarning)  # hours with no data
        for t in range(24, hours - 23):
            change = x[:, t : t + 24] - x[:, t - 24 : t]
            enough = np.isfinite(change).sum(axis=1) >= 18
            at_once = np.where(enough, np.abs(np.nanmedian(change, axis=1)), 0.0)
            jump = np.maximum(jump, np.nan_to_num(at_once))
            before_days, after_days = min(3, t // 24), min(3, (hours - t) // 24)
            before = x[:, t - 24 * before_days : t].reshape(len(x), before_days, 24)
            after = x[:, t : t + 24 * after_days].reshape(len(x), after_days, 24)
            by_hour = np.abs(np.nanmedian(after, axis=1) - np.nanmedian(before, axis=1))
            shift = np.maximum(shift, np.nan_to_num(np.nanpercentile(by_hour, 90, axis=1)))
    with np.errstate(all="ignore"):
        return np.where(shift > 1e-9, np.minimum(jump / shift, 1.0), 0.0)


def peak_slope(x: np.ndarray) -> np.ndarray:
    """Theil-Sen slope, per day, of each day's highest 3-hour mean."""
    days = x.shape[1] // 24
    blocks = x[:, -days * 24 :].reshape(len(x) * days, 24)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=RuntimeWarning)  # days with no data
        peaks = np.nanmax(_rolling_mean(blocks, 3), axis=1).reshape(len(x), days)
        i, j = np.triu_indices(days, k=1)
        return np.nanmedian((peaks[:, j] - peaks[:, i]) / (j - i), axis=1)


def longest_run(bad: np.ndarray) -> np.ndarray:
    count = np.cumsum(bad, axis=1)
    at_reset = np.maximum.accumulate(np.where(bad, 0, count), axis=1)
    return (count - at_reset).max(axis=1)


def episode(bad: np.ndarray, *, max_gap: int = 48) -> Dict[str, np.ndarray]:
    """Onset, duration and recovery of each cell's most recent episode of bad hours.

    A bad hour counts only as part of a run of at least two. Runs less than `max_gap` hours
    apart belong to the same episode, so a fault that shows every afternoon is one episode.
    """
    n, hours = bad.shape
    edge = np.zeros((n, 1), dtype=bool)
    left = np.concatenate([edge, bad[:, :-1]], axis=1)
    right = np.concatenate([bad[:, 1:], edge], axis=1)
    kept = bad & (left | right)

    t = np.arange(hours)
    last_seen = np.maximum.accumulate(np.where(kept, t, -10 * hours), axis=1)
    previous = np.concatenate([np.full((n, 1), -10 * hours), last_seen[:, :-1]], axis=1)
    starts = kept & (t - previous > max_gap)
    exists = kept.any(axis=1)
    onset = np.where(starts, t, -1).max(axis=1)
    last = np.where(kept, t, -1).max(axis=1)
    return {
        "duration_h": np.where(exists, last - onset + 1, 0).astype(float),
        "hours_since_onset": np.where(exists, hours - onset, np.nan),
        "recovered": (exists & (last < hours - 24)).astype(float),
        "censored": (exists & (onset < 24)).astype(float),
    }


PARTS_OF_DAY = {"night": (0, 6), "morning": (6, 12), "afternoon": (12, 18), "evening": (18, 24)}


def _peak_hour(x: np.ndarray, hour_of_day: np.ndarray) -> np.ndarray:
    """Hour of day at which the median profile of x, smoothed over 3 hours, is highest."""
    with np.errstate(all="ignore"):
        profile = np.stack(
            [np.nanmedian(x[:, hour_of_day == h], axis=1) for h in range(24)], axis=1
        )
    smooth = (np.roll(profile, 1, axis=1) + profile + np.roll(profile, -1, axis=1)) / 3
    valid = np.isfinite(smooth).any(axis=1)
    out = np.full(len(x), np.nan)
    out[valid] = np.nanargmax(smooth[valid], axis=1)
    return out


def part_of_day(z: np.ndarray, hour_of_day: np.ndarray) -> Dict[str, np.ndarray]:
    out: Dict[str, np.ndarray] = {}
    with np.errstate(all="ignore"):
        for name, (lo, hi) in PARTS_OF_DAY.items():
            mask = (hour_of_day >= lo) & (hour_of_day < hi)
            out[f"dev_{name}"] = np.nanmedian(z[:, mask], axis=1)
    out["afternoon_night_contrast"] = out["dev_afternoon"] - out["dev_night"]
    out["dev_peak_hour"] = _peak_hour(z, hour_of_day)
    return out


def spearman(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Row-wise rank correlation, using the hours where both series are present."""
    both = np.isfinite(a) & np.isfinite(b)
    ra = rankdata(np.where(both, a, np.nan), axis=1, nan_policy="omit")
    rb = rankdata(np.where(both, b, np.nan), axis=1, nan_policy="omit")
    with np.errstate(all="ignore"):
        ra = ra - np.nanmean(ra, axis=1, keepdims=True)
        rb = rb - np.nanmean(rb, axis=1, keepdims=True)
        denom = np.sqrt(np.nansum(ra**2, axis=1) * np.nansum(rb**2, axis=1))
        return np.where(denom > 0, np.nansum(ra * rb, axis=1) / denom, np.nan)


def within_hour_coupling(z: np.ndarray, load: np.ndarray, hour_of_day: np.ndarray) -> np.ndarray:
    """Rank correlation of deviation and load after removing each hour of day's median from both.

    What is left is how each hour differs from the same hour on other days, so two series that
    merely share a daily shape do not correlate.
    """

    def residual(x: np.ndarray) -> np.ndarray:
        out = np.full(x.shape, np.nan)
        for h in range(24):
            at = hour_of_day == h
            if at.any():
                out[:, at] = x[:, at] - np.nanmedian(x[:, at], axis=1, keepdims=True)
        return out

    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=RuntimeWarning)  # hours with no data
        return spearman(residual(z), residual(load))


def _primary(z: np.ndarray, candidates: List[int]) -> np.ndarray:
    """Per cell, the index of the candidate KPI with the worst 24h stretch."""
    n, hours, _ = z.shape
    worst = np.full((n, len(candidates)), -np.inf)
    for c, j in enumerate(candidates):
        means = _rolling_mean(np.clip(z[:, :, j], 0, None), min(24, hours))
        worst[:, c] = np.where(np.isfinite(means), means, -np.inf).max(axis=1)
    return np.asarray(candidates)[worst.argmax(axis=1)]


def _cross_kpi(s: _Scores, window: slice) -> Dict[str, np.ndarray]:
    def column(*names: str) -> np.ndarray:
        for name in names:
            if name in s.kpis:
                return s.z[:, window, s.kpis.index(name)]
        return np.full((len(s.cells), window.stop - window.start), np.nan)

    def med(x: np.ndarray) -> np.ndarray:
        return np.asarray(np.nanmedian(x, axis=1))

    def p75(x: np.ndarray) -> np.ndarray:
        return np.asarray(np.nanpercentile(x, 75, axis=1))

    with np.errstate(all="ignore"):
        rsrp = column("rsrp_avg", "ss_rsrp_avg")
        dl_sinr = column("sinr_dl_avg")
        ho = np.fmax(p75(column("ho_intra_sr")), p75(column("ho_inter_sr")))
        return {
            "x_rsrp_stable_ul_sinr_down": p75(column("sinr_ul_pusch")) - np.abs(med(rsrp)),
            "x_prb_up_tput_down": np.minimum(p75(column("prb_util_dl")), p75(column("user_dl_tput_mbps"))),
            "x_rsrp_down_dl_sinr_down": np.minimum(med(rsrp), med(dl_sinr)),
            "x_ho_down_radio_stable": ho - np.fmax(np.abs(med(rsrp)), np.abs(med(dl_sinr))),
        }


def _afternoon_ul(s: _Scores, stop: int) -> Dict[str, np.ndarray]:
    """Median UL interference deviation over 12:00-18:00, for the trailing 72h and 7 days."""
    out = {}
    for name, hours in (("ul_int_aft_72h", 72), ("ul_int_aft_7d", 168)):
        span = slice(max(0, stop - hours), stop)
        hour_of_day = np.asarray(s.hours[span].hour)
        afternoon = (hour_of_day >= 12) & (hour_of_day < 18)
        if "ul_interference_dbm" in s.kpis:
            z = s.z[:, span, s.kpis.index("ul_interference_dbm")]
            with np.errstate(all="ignore"):
                out[name] = np.nanmedian(z[:, afternoon], axis=1)
        else:
            out[name] = np.full(len(s.cells), np.nan)
    return out


def _multi_kpi(s: _Scores, window: slice) -> Dict[str, np.ndarray]:
    """Hours of the window in which at least 2 or 3 KPIs are beyond 3 or 5 sigma together.

    Hourly KPIs only: the trailing means of the drop rates are not KPIs of their own here, and
    KPIs with no worse direction (users, volumes) are left out.
    """
    rules = load_config().kpis
    columns = [j for j, k in enumerate(s.kpis) if k in rules and rules[k].direction != "neutral"]
    z = s.z[:, window][:, :, columns]
    out = {}
    for sigma in (3, 5):
        together = (z > sigma).sum(axis=2)
        for n in (2, 3):
            out[f"multi{n}_{sigma}s_h"] = (together >= n).sum(axis=1).astype(float)
    return out


def _window_features(
    s: _Scores, stop: int, config: FeatureConfig
) -> Dict[str, np.ndarray]:
    window = slice(stop - config.window_hours, stop)
    span = slice(max(0, window.start - config.context_days * 24), stop)
    rows = np.arange(len(s.cells))
    candidates = [s.kpis.index(k) for k in config.flags.kpis if k in s.kpis]

    in_window = _primary(s.z[:, window], candidates)
    in_span = _primary(s.z[:, span], candidates)
    z_window = s.z[rows, window, in_window]
    z_span = s.z[rows, span, in_span]
    frozen_span = s.frozen[rows, span, in_span]
    bad = z_window > config.flags.threshold
    hour_of_day = np.asarray(s.hours[window].hour)

    out: Dict[str, np.ndarray] = {"primary_kpi": np.asarray(s.kpis)[in_window]}
    out.update(_magnitude(s, window))
    with np.errstate(all="ignore"):
        frozen_median = np.nanmedian(s.frozen[:, window], axis=1)
        for j in candidates:
            out[f"frz_med__{s.kpis[j]}"] = frozen_median[:, j]
        out["dev_median"] = np.nanmedian(z_window, axis=1)
        out["frz_dev_median"] = np.nanmedian(s.frozen[rows, window, in_window], axis=1)
    out["step_sharpness"] = step_sharpness(z_span)
    out["step_sharpness_hourly"] = hour_resolved_step(z_span)
    out["peak_slope"] = peak_slope(z_span)
    out["frz_peak_slope"] = peak_slope(frozen_span)
    out.update(episode(z_span > config.flags.threshold))
    out["share_hours_beyond"] = bad.mean(axis=1)
    out["longest_run_h"] = longest_run(bad).astype(float)
    out.update(part_of_day(z_window, hour_of_day))

    prb = s.raw["prb_util_dl"][:, window]
    out["load_peak_hour"] = _peak_hour(prb, hour_of_day)
    gap = out["dev_peak_hour"] - out["load_peak_hour"]
    out["peak_hour_minus_load"] = (gap + 12) % 24 - 12
    out["corr_prb"] = spearman(z_window, prb)
    out["corr_users"] = spearman(z_window, s.raw["rrc_users_avg"][:, window])
    out["corr_load_within_hour"] = within_hour_coupling(
        z_span, s.raw["prb_util_dl"][:, span], np.asarray(s.hours[span].hour)
    )
    out.update(_cross_kpi(s, window))
    out.update(_afternoon_ul(s, stop))
    out.update(_multi_kpi(s, window))
    return out


# --- context ---


def change_within_24h(change_log: pd.DataFrame, names: Sequence[str], end: pd.Timestamp) -> np.ndarray:
    """1 for cells with any logged parameter change in the 24 hours before `end`."""
    recent = change_log[(change_log["ts"] >= end - pd.Timedelta(hours=24)) & (change_log["ts"] < end)]
    return np.isin(np.asarray(names), recent["cell_name"].unique()).astype(int)


def pair_features(
    cells: pd.DataFrame,
    change_log: pd.DataFrame,
    ho_relations: pd.DataFrame,
    end: pd.Timestamp,
    config: FeatureConfig,
) -> pd.DataFrame:
    """Per LTE cell: PCI confusion on a relation that matters, and its worst relation.

    pci_confusion_ho is 1 if two of the cell's neighbours share a PCI, or a neighbour has the
    cell's own PCI, and at least one relation involved carries `significant_ho_share` of the
    cell's handover attempts over the trailing week. PCIs are as configured just before `end`.
    A conflict is not a fault by itself; ho_worst_pair_fail says whether handovers fail on any
    relation, and ho_conflict_pair_fail whether they fail on a conflicting relation that carries
    significant traffic (0 if there is none). ho_conflict_fail_since_h is the number of hours
    since those relations started failing, or NaN if they are not.
    """
    lte = cells[cells["tech"] == "lte"]
    pci = dict(zip(lte["cell_name"], lte["pci"], strict=True))
    changes = change_log[(change_log["parameter"] == "pci") & (change_log["ts"] < end)]
    for row in changes.sort_values("ts").itertuples():
        if row.cell_name in pci:
            pci[row.cell_name] = int(row.new_value)

    rel = ho_relations
    rel = rel[(rel["ts"] < end) & (rel["ts"] >= end - pd.Timedelta(days=7))]
    rel = rel[(rel["attempts"] != GLITCH_SENTINEL) & (rel["successes"] != GLITCH_SENTINEL)]
    week = rel.groupby(["cell_name", "neighbor"])["attempts"].sum()
    share = week / week.groupby(level="cell_name").transform("sum")
    recent = (
        rel[rel["ts"] >= end - pd.Timedelta(hours=config.window_hours)]
        .groupby(["cell_name", "neighbor"])[["attempts", "successes"]].sum()
    )
    recent = recent[recent["attempts"] >= config.min_pair_attempts]
    failure = 1 - recent["successes"] / recent["attempts"]
    worst = failure.groupby(level="cell_name").max()

    strong = {pair for pair, value in share.items() if value >= config.significant_ho_share}
    confused = {}
    on_pair = {}
    since = {}
    for name, neighbors in zip(lte["cell_name"], lte["neighbors"], strict=True):
        seen = [pci.get(n) for n in neighbors]
        conflicting = [
            n for i, n in enumerate(neighbors)
            if (seen.count(seen[i]) > 1 or seen[i] == pci[name]) and (name, n) in strong
        ]
        confused[name] = float(bool(conflicting))
        rates = [failure[name, n] for n in conflicting if (name, n) in failure.index]
        on_pair[name] = float(max(rates, default=0.0))
        since[name] = np.nan
        if on_pair[name] > config.pair_fail_threshold:
            since[name] = _failing_since(rel, name, conflicting, end, config.pair_fail_threshold)
    out = pd.DataFrame({"pci_confusion_ho": pd.Series(confused, dtype=float)})
    out["ho_worst_pair_fail"] = worst.reindex(out.index)
    out["ho_conflict_pair_fail"] = pd.Series(on_pair, dtype=float)
    out["ho_conflict_fail_since_h"] = pd.Series(since, dtype=float)
    return out


def _failing_since(
    rel: pd.DataFrame, name: str, neighbors: List[str], end: pd.Timestamp, threshold: float
) -> float:
    """Hours since the failure rate on these relations rose above `threshold` (CUSUM onset)."""
    rows = rel[(rel["cell_name"] == name) & rel["neighbor"].isin(neighbors)]
    hourly = rows.groupby("ts")[["attempts", "successes"]].sum().sort_index()
    excess = (hourly["attempts"] - hourly["successes"] - threshold * hourly["attempts"]).to_numpy()
    onset = hourly.index[len(excess) - 1 - int(np.cumsum(excess[::-1]).argmax())]
    return float((end - onset) / pd.Timedelta(hours=1))


def relation_features(
    cells: pd.DataFrame,
    change_log: pd.DataFrame,
    ho_relations: pd.DataFrame,
    end: pd.Timestamp,
    config: FeatureConfig,
    rsrp_z: pd.Series,
) -> pd.DataFrame:
    """Per LTE cell: handover failures confined to one or two of its relations.

    ho_isolated_fail is the failure rate of the worst relation if one or two relations are
    failing, and 0 otherwise; ho_isolated_fail_since_h the hours since they started. For the
    failing targets: ho_target_radio_z is the worst window RSRP deviation among them (rsrp_z,
    positive = worse), and ho_target_site_fail_share the share of all relations, from any cell,
    towards the cells of a failing target's site that are failing too. ho_no_pci_change is 1
    unless a PCI change is logged for the cell or one of its failing targets.
    """
    lte = cells[cells["tech"] == "lte"]
    site = dict(zip(lte["cell_name"], lte["site"], strict=True))
    rel = ho_relations
    rel = rel[(rel["ts"] < end) & (rel["ts"] >= end - pd.Timedelta(days=7))]
    rel = rel[(rel["attempts"] != GLITCH_SENTINEL) & (rel["successes"] != GLITCH_SENTINEL)]
    recent = (
        rel[rel["ts"] >= end - pd.Timedelta(hours=config.window_hours)]
        .groupby(["cell_name", "neighbor"])[["attempts", "successes"]].sum()
    )
    recent = recent[recent["attempts"] >= config.min_pair_attempts]
    failure = 1 - recent["successes"] / recent["attempts"]
    failing = failure > config.pair_fail_threshold

    sources = failing.index.get_level_values("cell_name")
    targets = failing.index.get_level_values("neighbor")
    target_site = targets.map(site)
    inter_site = np.asarray(sources.map(site) != target_site)
    site_share = failing[inter_site].groupby(target_site[inter_site]).mean()

    pci_changed = set(
        change_log.loc[(change_log["parameter"] == "pci") & (change_log["ts"] < end), "cell_name"]
    )
    out = pd.DataFrame(index=pd.Index(lte["cell_name"], name=None))
    out["ho_isolated_fail"] = 0.0
    out["ho_isolated_fail_since_h"] = np.nan
    out["ho_target_radio_z"] = np.nan
    out["ho_target_site_fail_share"] = np.nan
    out["ho_no_pci_change"] = 1.0
    bad = failure[failing]
    for name, group in bad.groupby(level="cell_name"):
        if name not in out.index:
            continue
        names = list(group.index.get_level_values("neighbor"))
        if len(names) <= 2:
            out.loc[name, "ho_isolated_fail"] = float(group.max())
            out.loc[name, "ho_isolated_fail_since_h"] = _failing_since(
                rel, name, names, end, config.pair_fail_threshold
            )
        out.loc[name, "ho_target_radio_z"] = float(rsrp_z.reindex(names).max())
        shares = [float(site_share.get(site.get(n), np.nan)) for n in names]
        out.loc[name, "ho_target_site_fail_share"] = max(shares)
        out.loc[name, "ho_no_pci_change"] = float(not pci_changed & {name, *names})
    return out


def network_load_shift(
    kpis: pd.DataFrame, ends: Sequence[pd.Timestamp], *, window_hours: int
) -> Dict[pd.Timestamp, float]:
    """How far the whole technology's load moved from normal, in sigma, per window end.

    DL PRB deviations before common-mode removal, median over cells for each hour, then the
    24-hour mean within the window that is furthest from zero. Negative for a holiday.
    """
    visible = kpis.loc[kpis["ts"] < max(ends), ["cell_name", "ts", "prb_util_dl"]]
    z = compute_deviations(visible).z["prb_util_dl"]
    hourly = z.groupby(level="ts").median().sort_index()
    out = {}
    for end in ends:
        inside = hourly[(hourly.index >= end - pd.Timedelta(hours=window_hours)) & (hourly.index < end)]
        means = inside.rolling(24, min_periods=12).mean().to_numpy()
        finite = means[np.isfinite(means)]
        out[end] = float(finite[np.abs(finite).argmax()]) if len(finite) else np.nan
    return out


def traffic_percentile(kpis: pd.DataFrame, start: pd.Timestamp, *, warmup_days: int) -> pd.Series:
    """Per cell, the percentile of its warm-up users and DL volume among the given cells.

    Taken from the warm-up only, so that a fault which drives users away does not lower the
    cell's own priority.
    """
    warm = kpis[kpis["ts"] < start + pd.Timedelta(days=warmup_days)]
    values = warm[["rrc_users_avg", "dl_volume_gb"]]
    means = values.where(values != GLITCH_SENTINEL).groupby(warm["cell_name"]).mean()
    return means.rank(pct=True).mean(axis=1)


def neighbor_share(cells: pd.DataFrame, affected: pd.Series) -> pd.Series:
    """Share of each cell's neighbours that are affected; NaN for a cell with none."""
    pairs = cells.set_index("cell_name")["neighbors"].explode()
    values = pairs.map(affected.astype(float))
    return values.astype(float).groupby(level=0).mean().reindex(cells["cell_name"])


def other_technology_share(cells: pd.DataFrame, share: pd.Series) -> pd.Series:
    """Highest share of bad hours among the other technology's cells at the same site."""
    table = cells[["cell_name", "tech", "site"]].assign(share=cells["cell_name"].map(share))
    worst = table.groupby(["site", "tech"])["share"].max()
    other = table["tech"].map({"lte": "nr", "nr": "lte"})
    values = worst.reindex(pd.MultiIndex.from_arrays([table["site"], other])).to_numpy()
    return pd.Series(values, index=table["cell_name"])


def volte_share_on_tdd(cells: pd.DataFrame, volte: pd.Series) -> pd.Series:
    """Share of the site's VoLTE traffic that is carried by its TDD cells."""
    table = cells[["cell_name", "site", "duplex_mode"]].assign(erl=cells["cell_name"].map(volte))
    total = table.groupby("site")["erl"].sum()
    tdd = table[table["duplex_mode"] == "TDD"].groupby("site")["erl"].sum()
    share = tdd.reindex(total.index, fill_value=0.0) / total.where(total > 0)
    return pd.Series(table["site"].map(share).to_numpy(), index=table["cell_name"])


def _context(
    rows: pd.DataFrame,
    visible: Inputs,
    scores: Mapping[str, _Scores],
    end: pd.Timestamp,
    config: FeatureConfig,
) -> pd.DataFrame:
    cells = visible.cells[visible.cells["cell_name"].isin(rows["cell_name"])]
    share = rows.set_index("cell_name")["share_hours_beyond"]
    out = rows.set_index("cell_name")
    out["neighbor_share_affected"] = neighbor_share(cells, share >= config.affected_share)
    out["other_tech_share_beyond"] = other_technology_share(cells, share)
    out["change_24h"] = change_within_24h(visible.change_log, list(out.index), end)
    out = out.join(pair_features(cells, visible.change_log, visible.ho_relations, end, config))
    rsrp_z = out.get("z_med__rsrp_avg", pd.Series(np.nan, index=out.index))
    out = out.join(
        relation_features(cells, visible.change_log, visible.ho_relations, end, config, rsrp_z)
    )
    lte = scores.get("lte")
    volte = pd.Series(dtype=float)
    if lte is not None and "volte_traffic_erl" in lte.raw:
        stop = int(lte.hours.searchsorted(end))
        traffic = lte.raw["volte_traffic_erl"][:, stop - config.window_hours : stop]
        volte = pd.Series(np.nansum(traffic, axis=1), index=lte.cells)
    out["volte_share_tdd"] = volte_share_on_tdd(cells, volte)
    info = cells.set_index("cell_name")
    out["static__duplex_tdd"] = (info["duplex_mode"] == "TDD").astype(float)
    out["static__facing_sea"] = info["facing_sea"]
    for area in ("urban", "suburban", "rural", "coastal"):
        out[f"static__area_{area}"] = (info["area_type"] == area).astype(float)
    return out.reset_index()


def _magnitude(s: _Scores, window: slice) -> Dict[str, np.ndarray]:
    with np.errstate(all="ignore"):
        med = np.nanmedian(s.z[:, window], axis=1)
    return {f"z_med__{k}": med[:, j] for j, k in enumerate(s.kpis)}


def build_feature_table(
    inputs: Inputs,
    start: pd.Timestamp,
    *,
    ends: Optional[Sequence[pd.Timestamp]] = None,
    config: Optional[FeatureConfig] = None,
    baseline_out: Optional[Dict[str, Deviations]] = None,
    volume_guard: bool = False,
) -> pd.DataFrame:
    """Feature rows for every cell at every window end, sorted by window end and cell.

    baseline_out: if given, filled with the rolling baseline (median and MAD) each technology was
    scored against. Asking for it changes no feature.
    volume_guard: the rule set's switch of the same name (guard.py).
    """
    config = config or load_feature_config()
    ends = list(ends) if ends is not None else window_ends(start, config=config)
    # Scores are causal, so they can be computed once, on data cut at the last window end.
    visible = _cut(inputs, max(ends))
    scores = {
        tech: _score(df, inputs.cells.query("tech == @tech"), start, config,
                     keep_baseline=baseline_out is not None, volume_guard=volume_guard)
        for tech, df in visible.kpis.items()
    }
    if baseline_out is not None:
        for tech, s in scores.items():
            assert s.baseline is not None
            baseline_out[tech] = s.baseline

    shift = {
        tech: network_load_shift(df, ends, window_hours=config.window_hours)
        for tech, df in visible.kpis.items()
    }
    traffic = pd.concat([
        traffic_percentile(df, start, warmup_days=config.warmup_days) for df in visible.kpis.values()
    ])

    tables = []
    with warnings.catch_warnings():
        # Cells with no usable hours in a window give all-NaN slices; their features are NaN.
        warnings.filterwarnings("ignore", category=RuntimeWarning)
        for end in ends:
            rows = pd.concat(
                [
                    pd.DataFrame({
                        "cell_name": s.cells, "tech": tech, "window_end": end,
                        **_window_features(s, int(s.hours.searchsorted(end)), config),
                    })
                    for tech, s in scores.items()
                ],
                ignore_index=True,
            )
            table = _context(rows, visible, scores, end, config)
            table["cm_load_shift"] = table["tech"].map({t: v[end] for t, v in shift.items()})
            table["traffic_pct"] = table["cell_name"].map(traffic)
            tables.append(table)
    out = pd.concat(tables, ignore_index=True)
    return out.sort_values(["window_end", "cell_name"]).reset_index(drop=True)
