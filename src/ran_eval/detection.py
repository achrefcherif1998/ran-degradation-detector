"""Scoring of detector output against ground truth. Every definition is in docs/M5_PROTOCOL.md.

`scored` is the output of ran_detect.rules.score_table with a `seed` column; `truth` is ground
truth with a `seed` column and naive timestamps.
"""
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Mapping, Set, Tuple

import numpy as np
import pandas as pd

from ran_detect.rules import TYPES

from .separation import auc

TAIL = pd.Timedelta(hours=72)
STEP_LIKE = {"step_change": {"coverage_hole", "handover_cluster"},
             "coverage_hole": {"step_change"}, "handover_cluster": {"step_change"}}
BENIGN = ["stadium_spike", "public_holiday"]
SCORE_COLUMNS = [f"score__{t}" for t in TYPES]
WINDOWS_PER_WEEK = 28


@dataclass(frozen=True)
class Mark:
    threshold: float
    at_least: bool = True


def _type_marks() -> Dict[str, Mark]:
    table = {
        "step_change": (0.90, 0.75, 24), "coverage_hole": (0.95, 0.80, 24),
        "handover_cluster": (0.85, 0.80, 24), "interference_drift": (0.90, 0.80, 96),
        "congestion": (0.90, 0.80, 96),
    }
    out: Dict[str, Mark] = {}
    for name, (detected, typed, delay) in table.items():
        out[f"detected__{name}"] = Mark(detected)
        out[f"typed__{name}"] = Mark(typed)
        out[f"delay__{name}"] = Mark(delay, at_least=False)
    return out


MARKS: Dict[str, Mark] = {
    **_type_marks(),
    "precision": Mark(0.80),
    "false_per_100_cells_week": Mark(2.0, at_least=False),
    "precision_at_10": Mark(0.80),
    "stadium_kept_off": Mark(0.90),
    "holiday_share": Mark(0.01, at_least=False),
}


def check_marks(values: Mapping[str, float]) -> pd.DataFrame:
    rows = []
    for name, mark in MARKS.items():
        value = float(values.get(name, np.nan))
        passes = value >= mark.threshold if mark.at_least else value <= mark.threshold
        rows.append({"metric": name, "value": value, "mark": f"{'>=' if mark.at_least else '<='} {mark.threshold:g}",
                     "passes": bool(passes)})
    return pd.DataFrame(rows)


def _touched(event: Mapping[str, Any]) -> Set[str]:
    partner = (event["params"] or {}).get("confused_with")
    return {*event["cell_names"], *event["spill_cells"], *([partner] if partner else [])}


def _events(truth: pd.DataFrame) -> List[Dict[str, Any]]:
    return [{str(k): v for k, v in r.items()} for r in truth.to_dict("records")]


def window_classes(scored: pd.DataFrame, truth: pd.DataFrame) -> np.ndarray:
    """'true', 'neutral' or 'false' for every row of `scored`."""
    true = np.zeros(len(scored), dtype=bool)
    neutral = np.zeros(len(scored), dtype=bool)
    seed, cell, t = scored["seed"].to_numpy(), scored["cell_name"], scored["window_end"]
    for e in _events(truth):
        if e["scenario_type"] not in TYPES:
            continue
        here = seed == e["seed"]
        with_tail = here & ((t > e["start"]) & (t <= e["end"] + TAIL)).to_numpy()
        active = here & ((t > e["start"]) & (t <= e["end"])).to_numpy()
        own = cell.isin(list(e["cell_names"])).to_numpy()
        true |= active & own
        neutral |= with_tail & own & ~active
        neutral |= with_tail & cell.isin(list(_touched(e) - set(e["cell_names"]))).to_numpy()
    return np.where(true, "true", np.where(neutral, "neutral", "false"))


def on_worklist(scored: pd.DataFrame) -> np.ndarray:
    return np.asarray(scored["alert"] & (scored["status"] == "typed") & ~scored["hidden"], dtype=bool)


def episodes(
    scored: pd.DataFrame, truth: pd.DataFrame, mask: "np.ndarray | None" = None
) -> pd.DataFrame:
    """Runs of consecutive window ends with a worklist alert (or with `mask`) on one cell."""
    keep = on_worklist(scored) if mask is None else mask
    rows = scored.loc[keep, ["seed", "cell_name", "tech", "window_end"]].copy()
    rows["cls"] = window_classes(scored, truth)[keep]
    rows = rows.sort_values(["seed", "cell_name", "window_end"])
    new = (
        (rows["seed"] != rows["seed"].shift()) | (rows["cell_name"] != rows["cell_name"].shift())
        | (rows["window_end"].diff() != pd.Timedelta(hours=6))
    )
    rows["episode"] = new.cumsum()
    out: List[Dict[str, Any]] = []
    for _, run in rows.groupby("episode"):
        kinds = set(run["cls"])
        kind = "true" if "true" in kinds else "false" if "false" in kinds else "neutral"
        first = run.iloc[0]
        out.append({"seed": first["seed"], "cell_name": first["cell_name"], "tech": first["tech"],
                    "first": first["window_end"], "last": run["window_end"].iloc[-1], "kind": kind})
    return pd.DataFrame(out, columns=["seed", "cell_name", "tech", "first", "last", "kind"])


def _typed_scores(at: pd.DataFrame) -> Dict[str, float]:
    listed = at[on_worklist(at)]
    if not len(listed):
        return {c: np.nan for c in SCORE_COLUMNS}
    return {c: float(listed[c].median()) for c in SCORE_COLUMNS}


def _is_typed(kind: str, scores: Mapping[str, float]) -> bool:
    if kind not in TYPES or not scores[f"score__{kind}"] >= 0.5:
        return False
    allowed = {kind, *STEP_LIKE.get(kind, set())}
    return not any(scores[f"score__{t}"] >= 0.5 for t in TYPES if t not in allowed)


def event_outcomes(scored: pd.DataFrame, truth: pd.DataFrame) -> pd.DataFrame:
    out = []
    by_seed = {s: f for s, f in scored.groupby("seed")}
    for e in _events(truth):
        frame = by_seed[e["seed"]]
        own = frame[frame["cell_name"].isin(list(e["cell_names"]))]
        t = own["window_end"]
        active = own[(t > e["start"]) & (t <= e["end"])]
        listed = active[on_worklist(active)]
        raised = active[np.asarray(active["alert"] & ~active["hidden"], dtype=bool)]
        hour = pd.Timedelta(hours=1)
        delay = (raised["window_end"].min() - e["start"]) / hour if len(raised) else np.inf
        time_to_typed = np.inf
        for end, at in listed.groupby("window_end"):
            if _is_typed(e["scenario_type"], _typed_scores(at)):
                time_to_typed = (end - e["start"]) / hour
                break
        ends = frame["window_end"]
        last = ends[ends <= e["end"]].max()
        at_last = own[own["window_end"] == last]
        scores = _typed_scores(at_last)
        after = own[(t > e["start"]) & (t <= e["end"] + TAIL)]
        out.append({
            "seed": e["seed"], "scenario_id": e["scenario_id"], "scenario_type": e["scenario_type"],
            "injected_severity": e["severity"], "detected": bool(len(listed)),
            "typed": _is_typed(e["scenario_type"], scores), "delay_h": float(delay),
            "time_to_typed_h": float(time_to_typed), "kept_off": not on_worklist(after).any(),
            "severity_at_end": float(at_last["severity"].max()), **scores,
        })
    return pd.DataFrame(out)


def confusion_matrix(outcomes: pd.DataFrame) -> pd.DataFrame:
    rows = {}
    for kind, group in outcomes.groupby("scenario_type"):
        row = {t: float((group[f"score__{t}"] >= 0.5).mean()) for t in TYPES}
        row["no worklist alert"] = float(group[SCORE_COLUMNS[0]].isna().mean())
        rows[kind] = row
    return pd.DataFrame(rows).T


def _false_rate(n_episodes: int, false_windows: int) -> float:
    return 100 * n_episodes / (false_windows / WINDOWS_PER_WEEK) if false_windows else np.nan


def worklist_metrics(scored: pd.DataFrame, truth: pd.DataFrame) -> Dict[str, float]:
    classes = window_classes(scored, truth)
    listed = episodes(scored, truth)
    true, false = int((listed.kind == "true").sum()), listed[listed.kind == "false"]
    out = {
        "precision": true / (true + len(false)) if true + len(false) else 0.0,
        "true_episodes": float(true), "false_episodes": float(len(false)),
        "false_per_100_cells_week": _false_rate(len(false), int((classes == "false").sum())),
    }
    tech = scored["tech"].to_numpy()
    for name in ("lte", "nr"):
        out[f"false_per_100_cells_week_{name}"] = _false_rate(
            int((false.tech == name).sum()), int(((classes == "false") & (tech == name)).sum())
        )
    pending = np.asarray(
        scored["alert"] & (scored["status"] == "cause_pending") & ~scored["hidden"], dtype=bool
    )
    waiting = episodes(scored, truth, pending)
    out["pending_false_per_100_cells_week"] = _false_rate(
        int((waiting.kind == "false").sum()), int((classes == "false").sum())
    )
    return out


def precision_at_10(scored: pd.DataFrame, truth: pd.DataFrame) -> float:
    classes = window_classes(scored, truth)
    listed = scored[on_worklist(scored) & (classes != "neutral")].assign(
        cls=classes[on_worklist(scored) & (classes != "neutral")]
    )
    values = []
    for _, frame in scored.groupby("seed"):
        first = frame["window_end"].min()
        for offset in (4, 11):  # windows start on day 24, so these are days 28 and 35
            at = listed[(listed["seed"] == frame["seed"].iloc[0]) & (listed["window_end"] == first + pd.Timedelta(days=offset))]
            top = at.sort_values(["severity", "cell_name"], ascending=[False, True]).head(10)
            values.append(float((top["cls"] == "true").mean()) if len(top) else 0.0)
    return float(np.mean(values))


def holiday_counts(scored: pd.DataFrame, truth: pd.DataFrame) -> Tuple[int, int]:
    """(cells with a worklist episode starting during a holiday or the day after, cells considered)."""
    listed = episodes(scored, truth)
    events = _events(truth)
    hit = total = 0
    for e in events:
        if e["scenario_type"] != "public_holiday":
            continue
        others: Set[str] = set()
        for o in events:
            if o["seed"] == e["seed"] and o["scenario_type"] != "public_holiday":
                others |= _touched(o)
        cells = set(e["cell_names"]) - others
        here = listed[(listed["seed"] == e["seed"]) & listed["cell_name"].isin(list(cells))]
        starts = here[(here["first"] > e["start"]) & (here["first"] <= e["end"] + pd.Timedelta(hours=24))]
        hit += starts["cell_name"].nunique()
        total += len(cells)
    return hit, total


def summarize(scored: pd.DataFrame, truth: pd.DataFrame) -> Dict[str, float]:
    """Point estimates for every mark, plus the reported worklist rates."""
    out = worklist_metrics(scored, truth)
    if not len(truth):
        return out
    outcomes = event_outcomes(scored, truth)
    for name in TYPES:
        events = outcomes[outcomes.scenario_type == name]
        if len(events):
            out[f"detected__{name}"] = float(events.detected.mean())
            out[f"typed__{name}"] = float(events.typed.mean())
            out[f"delay__{name}"] = float(np.median(events.delay_h))
            out[f"time_to_typed__{name}"] = float(np.median(events.time_to_typed_h))
    stadium = outcomes[outcomes.scenario_type == "stadium_spike"]
    if len(stadium):
        out["stadium_kept_off"] = float(stadium.kept_off.mean())
    hit, total = holiday_counts(scored, truth)
    if total:
        out["holiday_share"] = hit / total
    out["precision_at_10"] = precision_at_10(scored, truth)
    faults = outcomes[outcomes.scenario_type.isin(TYPES)]
    out["severity_spearman"] = float(faults["severity_at_end"].corr(faults["injected_severity"], method="spearman"))
    return out


def intervals(scored: pd.DataFrame, truth: pd.DataFrame, *, n: int = 1000, seed: int = 0) -> Dict[str, Tuple[float, float]]:
    """95% bootstrap intervals: events within type for per-event metrics, datasets for rates."""
    rng = np.random.default_rng(seed)
    out: Dict[str, Tuple[float, float]] = {}

    def percentile(draws: List[float]) -> Tuple[float, float]:
        ordered = np.sort(np.asarray(draws))  # no interpolation: delays can be infinite
        return float(ordered[int(0.025 * (len(ordered) - 1))]), float(ordered[int(np.ceil(0.975 * (len(ordered) - 1)))])

    if len(truth):
        outcomes = event_outcomes(scored, truth)
        columns: List[Tuple[str, pd.Series, Callable[[np.ndarray], Any]]] = []
        for name in TYPES:
            events = outcomes[outcomes.scenario_type == name]
            columns += [(f"detected__{name}", events.detected, np.mean), (f"typed__{name}", events.typed, np.mean),
                        (f"delay__{name}", events.delay_h, np.median)]
        columns.append(("stadium_kept_off", outcomes[outcomes.scenario_type == "stadium_spike"].kept_off, np.mean))
        for key, series, statistic in columns:
            x = series.to_numpy(dtype=float)
            if len(x):
                out[key] = percentile([float(statistic(rng.choice(x, len(x)))) for _ in range(n)])

    parts = []
    listed = episodes(scored, truth)
    classes = window_classes(scored, truth)
    for s, frame in scored.groupby("seed"):
        t = truth[truth["seed"] == s] if len(truth) else truth
        mine = listed[listed["seed"] == s]
        hit, total = holiday_counts(frame, t) if len(t) else (0, 0)
        parts.append([
            float((mine.kind == "true").sum()), float((mine.kind == "false").sum()),
            float((classes[(scored["seed"] == s).to_numpy()] == "false").sum()),
            precision_at_10(frame, t) if len(t) else 0.0, float(hit), float(total),
        ])
    per_seed = np.asarray(parts)
    draws: Dict[str, List[float]] = {k: [] for k in ("precision", "false_per_100_cells_week", "precision_at_10", "holiday_share")}
    for _ in range(n):
        pick = per_seed[rng.integers(0, len(per_seed), len(per_seed))]
        true, false, windows = pick[:, 0].sum(), pick[:, 1].sum(), pick[:, 2].sum()
        draws["precision"].append(true / (true + false) if true + false else 0.0)
        draws["false_per_100_cells_week"].append(_false_rate(int(false), int(windows)))
        draws["precision_at_10"].append(float(pick[:, 3].mean()))
        draws["holiday_share"].append(pick[:, 4].sum() / pick[:, 5].sum() if pick[:, 5].sum() else 0.0)
    for key, values in draws.items():
        out[key] = percentile(values)
    return out


def _untouched(events: List[Dict[str, Any]], seed: Any) -> Set[str]:
    out: Set[str] = set()
    for e in events:
        if e["seed"] == seed and e["scenario_type"] != "public_holiday":
            out |= _touched(e)
    return out


def by_age(scored: pd.DataFrame, truth: pd.DataFrame) -> pd.DataFrame:
    """Alert rates on event cells by event age, next to date-matched negatives."""
    events = _events(truth)
    faults = [e for e in events if e["scenario_type"] in TYPES]
    rows = []
    for label, hours in [("6h", 6), ("24h", 24), ("72h", 72), ("last", None)]:
        alert, pending, negative = [], [], []
        for e in faults:
            frame = scored[scored["seed"] == e["seed"]]
            ends = frame["window_end"]
            if hours is None:
                end = ends[ends <= e["end"]].max()
            else:
                end = ends[ends >= e["start"] + pd.Timedelta(hours=hours)].min()
            at = frame[frame["window_end"] == end]
            own = at[at["cell_name"].isin(list(e["cell_names"]))]
            raised = own["alert"] & ~own["hidden"]
            alert.append(float(raised.mean()))
            pending.append(float((raised & (own["status"] == "cause_pending")).mean()))
            free = at[at["tech"].isin(own["tech"].unique()) & ~at["cell_name"].isin(list(_untouched(events, e["seed"])))]
            negative.append(float((free["alert"] & ~free["hidden"]).mean()))
        rows.append({"age": label, "events": len(faults), "alert_rate": float(np.mean(alert)),
                     "pending": float(np.mean(pending)), "negative_alert_rate": float(np.mean(negative))})
    return pd.DataFrame(rows)


def permute_within(labels: np.ndarray, groups: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    out = labels.copy()
    for g in np.unique(groups):
        rows = np.flatnonzero(groups == g)
        out[rows] = labels[rng.permutation(rows)]
    return out


def placebo(
    scored: pd.DataFrame, truth: pd.DataFrame, *, draw: int = 0, permutations: int = 1000
) -> Tuple[int, int]:
    """(statistics outside their 95% band, 95th percentile of that count under permutation)."""
    events = [e for e in _events(truth) if e["scenario_type"] != "public_holiday"]
    rng = np.random.default_rng(draw)
    columns = ["severity", *SCORE_COLUMNS]
    lookup = scored[scored["tech"] == "lte"].set_index(["seed", "window_end", "cell_name"])[columns].sort_index()
    ends = np.sort(scored["window_end"].unique())
    cells = {s: sorted(set(f.loc[f["tech"] == "lte", "cell_name"]) - _untouched(events, s)) for s, f in scored.groupby("seed")}
    values, kinds, dates = [], [], []
    for e in events:
        end = pd.Timestamp(ends[ends <= np.datetime64(e["end"])].max())
        cell = str(rng.choice(cells[e["seed"]]))
        values.append(lookup.loc[(e["seed"], end, cell)].to_numpy(dtype=float))
        kinds.append(e["scenario_type"])
        dates.append(end)
    x, kind, date = np.asarray(values), np.asarray(kinds), pd.factorize(pd.Series(dates))[0]

    gradual = ["interference_drift", "congestion"]
    step = ["step_change", "coverage_hole", "handover_cluster"]
    pairs = []
    for positive, negative in [(["congestion"], ["interference_drift"]), (step, gradual), (TYPES, ["stadium_spike"])]:
        rows = np.isin(kind, positive + negative)
        pairs.append((x[rows], np.isin(kind[rows], positive), date[rows]))

    def statistics(labels: List[np.ndarray]) -> np.ndarray:
        return np.asarray([
            auc(v[lab, c], v[~lab, c]) if lab.any() and (~lab).any() else 0.5
            for (v, _, _), lab in zip(pairs, labels, strict=True) for c in range(len(columns))
        ])

    observed = statistics([p[1] for p in pairs])
    shuffler = np.random.default_rng(0)
    null = np.stack([
        statistics([permute_within(p[1], p[2], shuffler) for p in pairs]) for _ in range(permutations)
    ])
    low, high = np.percentile(null, [2.5, 97.5], axis=0)
    eps = 1e-12

    def outside(a: np.ndarray) -> np.ndarray:
        return np.asarray(((a < low - eps) | (a > high + eps)).sum(axis=-1))

    return int(outside(observed)), int(np.percentile(outside(null), 95))
