"""Layer 3: match scores, severity, status and the benign guard, from one feature row each.

Everything is read from the feature table, so a detection can only depend on what was available
at its window end. Ramps, weights, gates and thresholds live in config/rules_v1.yaml.

    score = gate * clip( sum(w_i * e_i) / sum(w_i) - sum(p_j * c_j), 0, 1 )
"""
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd
import yaml
from pydantic import BaseModel, ConfigDict, Field

TYPES = ["interference_drift", "congestion", "coverage_hole", "step_change", "handover_cluster"]
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "rules_v1.yaml"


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


class Support(Evidence):
    weight: float = Field(gt=0)


class Contradiction(Evidence):
    penalty: float = Field(gt=0)


class TypeRule(_Strict):
    gate: List[Evidence] = Field(min_length=1)
    support: List[Support] = []
    contradict: List[Contradiction] = []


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
    pending_hours: float
    alert: AlertRule
    magnitude: List[Ramp] = Field(min_length=1)
    persistence: List[Ramp] = Field(min_length=1)
    traffic_floor: float = Field(ge=0, le=1)
    age: List[str] = Field(min_length=1)  # hours-since-onset estimates, first available wins
    # A cell with no onset estimate counts as older than pending_hours if any of these is at
    # full strength. Meant for window medians, which cannot be high for less than half a window.
    sustained: List[Ramp] = []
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

        positive = usable([*rule.gate, *rule.support])
        negative = usable(rule.contradict)
        for k, row in enumerate(rows):
            if scores[name][row] < config.evidence.report_score:
                continue

            def fired(items: List[Tuple[Any, np.ndarray, np.ndarray]], k: int = k) -> List[str]:
                return [
                    i.text.format(value=value[k])
                    for i, strength, value in items if strength[k] >= config.evidence.fired
                ]

            text = ", ".join(fired(positive))
            against = fired(negative)
            if against:
                text += "; against: " + ", ".join(against)
            out[row].append(f"{name}: {text}")
    return out


def score_table(features: pd.DataFrame, config: RulesConfig) -> pd.DataFrame:
    """One output row per feature row, in the same order."""
    out = features[["cell_name", "tech", "window_end"]].copy()
    if "seed" in features.columns:
        out.insert(0, "seed", features["seed"])

    scores: Dict[str, np.ndarray] = {}
    for name in TYPES:
        rule = config.types[name]
        gate = np.min([g.strength(features) for g in rule.gate], axis=0)
        support = [s for s in rule.support if config.static_features or not s.static]
        total = np.ones(len(features))
        if support:
            weights = np.array([s.weight for s in support])
            strengths = np.stack([s.strength(features) for s in support])
            total = weights @ strengths / weights.sum()
        for c in rule.contradict:
            if config.static_features or not c.static:
                total = total - c.penalty * c.strength(features)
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
    out["status"] = np.where(~alert, "none", np.where(old_enough, "typed", "cause_pending"))
    out["evidence"] = _evidence_strings(features, config, scores, alert)
    return out
