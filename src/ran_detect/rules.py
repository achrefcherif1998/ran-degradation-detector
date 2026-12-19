"""Layer 3: match scores, severity, status and the benign guard, from one feature row each.

Everything is read from the feature table, so a detection can only depend on what was available
at its window end (the `watch` status also counts the cell's earlier window ends). Ramps, weights,
gates and thresholds live in config/rules_v1.yaml and config/rules_v2.yaml.

    score = gate * clip( sum(w_i * e_i) / sum(w_i) - sum(p_j * c_j), 0, 1 )
"""
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

TYPES = ["interference_drift", "congestion", "coverage_hole", "step_change", "handover_cluster"]
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "rules_v1.yaml"
# What the detector job scores with unless told otherwise. v1 stays the reference for Milestone 5.
DETECTOR_CONFIG_PATH = DEFAULT_CONFIG_PATH.with_name("rules_v2.yaml")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Ramp(_Strict):
    """A feature mapped to [0, 1]: 0 at ramp[0], 1 at ramp[1], linear between. ramp[0] > ramp[1] descends.

    `feature` may be a list, in which case the first one with a value is used (LTE and NR
    name RSRP differently). A missing value has strength `missing`, by default no evidence.
    """

    feature: Union[str, List[str]]
    ramp: Tuple[float, float]
    abs: bool = False
    missing: float = Field(default=0.0, ge=0.0, le=1.0)

    def value(self, table: pd.DataFrame) -> np.ndarray:
        names = [self.feature] if isinstance(self.feature, str) else self.feature
        out = np.full(len(table), np.nan)
        for name in names:
            if name in table.columns:
                out = np.where(np.isnan(out), table[name].to_numpy(dtype=float), out)
        return out

    def strength(self, table: pd.DataFrame) -> np.ndarray:
        x = self.value(table)
        if self.abs:
            x = np.abs(x)
        lo, hi = self.ramp
        return np.nan_to_num(np.clip((x - lo) / (hi - lo), 0.0, 1.0), nan=self.missing)


class Evidence(Ramp):
    text: str
    static: bool = False
    # Evidence that exists for one technology only is left out of the other's score altogether.
    tech: Optional[Literal["lte", "nr"]] = None

    def applies(self, table: pd.DataFrame) -> np.ndarray:
        if self.tech is None:
            return np.ones(len(table), dtype=bool)
        return np.asarray(table["tech"] == self.tech, dtype=bool)


class Support(Evidence):
    weight: float = Field(gt=0)


class Contradiction(Evidence):
    penalty: float = Field(gt=0)


class TypeRule(_Strict):
    gate: List[Evidence] = Field(min_length=1)
    support: List[Support] = []
    contradict: List[Contradiction] = []
    # Mentioned in the evidence string when they fire; no part of the score.
    notes: List[Evidence] = []


class WatchRule(_Strict):
    """Persistence for weak single-KPI alerts: an alert that matches no type waits for its
    `windows`-th consecutive window end, unless a `fast` ramp is at full strength."""

    windows: int = Field(ge=2)
    explained: float = Field(default=0.5, gt=0, le=1)
    step_hours: float = 6
    fast: List[Ramp] = Field(min_length=1)


class AlertRule(_Strict):
    threshold: float = Field(gt=0, le=1)


class BenignItem(_Strict):
    name: str
    all: List[Ramp] = Field(min_length=1)


class BenignRule(_Strict):
    cutoff: float = Field(gt=0, le=1)
    items: List[BenignItem]


class EvidenceRule(_Strict):
    fired: float  # an item is mentioned from this strength
    report_score: float  # a type gets an evidence string from this score


class RulesConfig(_Strict):
    scorer: str = "rules_v1"
    static_features: bool
    # Score counted rates against their attempts (guard.py). Acts when the features are built.
    volume_guard: bool = False
    pending_hours: float
    alert: AlertRule
    magnitude: List[Ramp] = Field(min_length=1)
    persistence: List[Ramp] = Field(min_length=1)
    traffic_floor: float = Field(ge=0, le=1)
    age: List[str] = Field(min_length=1)  # hours-since-onset estimates, first available wins
    # A cell with no onset estimate counts as older than pending_hours if any of these is at
    # full strength. Meant for window medians, which cannot be high for less than half a window.
    sustained: List[Ramp] = []
    watch: Optional[WatchRule] = None
    benign: BenignRule
    evidence: EvidenceRule
    types: Dict[str, TypeRule]


def load_rules(
    path: Path | str = DEFAULT_CONFIG_PATH, *, static_features: Optional[bool] = None
) -> RulesConfig:
    with open(path) as f:
        raw = yaml.safe_load(f)
    if static_features is not None:
        raw["static_features"] = static_features
    config = RulesConfig.model_validate(raw)
    if set(config.types) != set(TYPES):
        raise ValueError(f"rules must cover exactly {TYPES}, got {sorted(config.types)}")
    return config


def _strongest(items: Sequence[Ramp], table: pd.DataFrame) -> np.ndarray:
    return np.asarray(np.max([i.strength(table) for i in items], axis=0))


def _evidence_strings(
    table: pd.DataFrame, config: RulesConfig, scores: Dict[str, np.ndarray], alert: np.ndarray
) -> List[List[str]]:
    out: List[List[str]] = [[] for _ in range(len(table))]
    rows = np.flatnonzero(alert)
    if not len(rows):
        return out
    subset = table.iloc[rows]
    for name in TYPES:
        rule = config.types[name]

        def usable(items: Sequence[Any]) -> List[Tuple[Any, np.ndarray, np.ndarray]]:
            return [
                (i, i.strength(subset), i.value(subset))
                for i in items if config.static_features or not i.static
            ]

        positive = usable([*rule.gate, *rule.support, *rule.notes])
        negative = usable(rule.contradict)
        applies = {id(i): i.applies(subset) for i, _, _ in [*positive, *negative]}
        for k, row in enumerate(rows):
            if scores[name][row] < config.evidence.report_score:
                continue

            def fired(
                items: List[Tuple[Any, np.ndarray, np.ndarray]],
                k: int = k,
                applies: Dict[int, np.ndarray] = applies,
            ) -> List[str]:
                return [
                    i.text.format(value=value[k])
                    for i, strength, value in items
                    if strength[k] >= config.evidence.fired and applies[id(i)][k]
                ]

            text = ", ".join(fired(positive))
            against = fired(negative)
            if against:
                text += "; against: " + ", ".join(against)
            out[row].append(f"{name}: {text}")
    return out


def _run_length(table: pd.DataFrame, on: np.ndarray, step_hours: float) -> np.ndarray:
    """For each row, how many consecutive window ends up to and including it have `on` for its cell."""
    keys = [c for c in ("seed", "cell_name") if c in table.columns]
    frame = table[[*keys, "window_end"]].reset_index(drop=True)
    order = frame.sort_values([*keys, "window_end"])
    flags = pd.Series(on[order.index.to_numpy()], index=order.index)
    new = ~flags | (order["window_end"].diff() != pd.Timedelta(hours=step_hours))
    for key in keys:
        new |= order[key] != order[key].shift()
    run = flags.astype(int).groupby(new.cumsum()).cumsum()
    return np.asarray(run.sort_index().to_numpy())


def score_table(features: pd.DataFrame, config: RulesConfig) -> pd.DataFrame:
    """One output row per feature row, in the same order."""
    out = features[["cell_name", "tech", "window_end"]].copy()
    if "seed" in features.columns:
        out.insert(0, "seed", features["seed"])

    scores: Dict[str, np.ndarray] = {}
    for name in TYPES:
        rule = config.types[name]
        gate = np.min(
            [np.where(g.applies(features), g.strength(features), 1.0) for g in rule.gate], axis=0
        )
        support = [s for s in rule.support if config.static_features or not s.static]
        total = np.ones(len(features))
        if support:
            applies = np.stack([s.applies(features) for s in support])
            weights = np.array([s.weight for s in support])[:, None] * applies
            strengths = np.stack([s.strength(features) for s in support])
            denominator = weights.sum(axis=0)
            total = np.where(
                denominator > 0, (weights * strengths).sum(axis=0) / np.maximum(denominator, 1e-12), 1.0
            )
        for c in rule.contradict:
            if config.static_features or not c.static:
                total = total - c.penalty * c.strength(features) * c.applies(features)
        scores[name] = gate * np.clip(total, 0.0, 1.0)
        out[f"score__{name}"] = scores[name]

    core = _strongest(config.magnitude, features) * _strongest(config.persistence, features)
    traffic = np.full(len(features), 1.0)
    if "traffic_pct" in features.columns:
        pct = np.nan_to_num(features["traffic_pct"].to_numpy(dtype=float), nan=0.5)
        traffic = config.traffic_floor + (1 - config.traffic_floor) * pct

    benign = np.zeros(len(features))
    for item in config.benign.items:
        benign = np.maximum(benign, np.min([c.strength(features) for c in item.all], axis=0))

    age = np.full(len(features), np.nan)
    for column in config.age:
        if column in features.columns:
            age = np.where(np.isnan(age), features[column].to_numpy(dtype=float), age)

    alert = core >= config.alert.threshold
    old_enough = np.nan_to_num(age, nan=-1.0) >= config.pending_hours
    if config.sustained:
        old_enough |= np.isnan(age) & (_strongest(config.sustained, features) >= 1)
    out["benign_likelihood"] = benign
    out["severity"] = core * traffic * (1 - benign)
    out["alert"] = alert
    out["hidden"] = benign >= config.benign.cutoff
    status = np.where(~alert, "none", np.where(old_enough, "typed", "cause_pending"))
    if config.watch is not None:
        rule_ = config.watch
        run = _run_length(features, alert & ~out["hidden"].to_numpy(), rule_.step_hours)
        explained = np.max([scores[t] for t in TYPES], axis=0) >= rule_.explained
        fast = _strongest(rule_.fast, features) >= 1
        waiting = (status == "typed") & ~explained & ~fast & (run < rule_.windows)
        status = np.where(waiting & ~out["hidden"].to_numpy(), "watch", status)
    out["status"] = status
    out["evidence"] = _evidence_strings(features, config, scores, alert)
    return out
