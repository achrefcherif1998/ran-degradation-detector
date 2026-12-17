"""Scoring added for Milestone 5b. Definitions are in docs/M5B_PROTOCOL.md.

Everything that did not change since Milestone 5 comes from `ran_eval.detection`.
"""
from typing import Any, Dict, List, Mapping, Set, Tuple

import numpy as np
import pandas as pd

from ran_detect.rules import RulesConfig, score_table
from ran_eval.detection import (
    Mark,
    _events,
    _false_rate,
    _touched,
    episodes,
    event_outcomes,
    on_worklist,
    window_classes,
)

HOUR = pd.Timedelta(hours=1)
DRIFT_DB_PER_SEVERITY = 20.0


def _marks() -> Dict[str, Mark]:
    out = {
        "healthy/false_per_100_cells_week": Mark(1.30, at_least=False),
        "healthy/false_per_100_cells_week_nr": Mark(2.00, at_least=False),
        "low/false_per_100_cells_week": Mark(1.30, at_least=False),
        "low/precision": Mark(0.45),
        "mixed/false_per_100_cells_week": Mark(1.50, at_least=False),
        "mixed/precision": Mark(0.85),
    }
    lte = {  # detected, typed, median delay to alert, median time to worklist
        "step_change": (0.90, 0.75, 24, 42), "coverage_hole": (0.95, 0.80, 24, 36),
        "handover_cluster": (0.85, 0.90, 24, 36), "congestion": (0.90, 0.80, 96, 96),
    }
    for name, (detected, typed, delay, worklist) in lte.items():
        out[f"mixed/detected__{name}"] = Mark(detected)
        out[f"mixed/typed__{name}"] = Mark(typed)
        out[f"mixed/delay__{name}"] = Mark(delay, at_least=False)
        out[f"mixed/time_to_worklist__{name}"] = Mark(worklist, at_least=False)
    out.update({
        "mixed/delay__interference_drift": Mark(96, at_least=False),
        "mixed/time_to_worklist__interference_drift": Mark(132, at_least=False),
        "mixed/detected__drift_2db": Mark(0.90),
        "mixed/typed__drift_4db": Mark(0.75),
        "mixed/precision_at_10": Mark(0.80),
        "mixed/stadium_kept_off": Mark(0.90),
        "mixed/holiday_share": Mark(0.01, at_least=False),
        "mixed/placebo_over_limit": Mark(0, at_least=False),
        "nr/detected__duct": Mark(0.85),
        "nr/typed__duct": Mark(0.60),
        "nr/delay__duct": Mark(120, at_least=False),
        "nr/detected__coverage_hole": Mark(0.90),
        "nr/typed__coverage_hole": Mark(0.70),
        "nr/delay__coverage_hole": Mark(36, at_least=False),
        "nr/cosited_linked": Mark(0.70),
        "nr/anchor_listed": Mark(0.10, at_least=False),
        "nr/fdd_listed": Mark(0.05, at_least=False),
        "nr/decoys_typed": Mark(0.15, at_least=False),
        "healthy/routine_pci_changes": Mark(0, at_least=False),
    })
    return out


MARKS = _marks()


def check_marks(values: Mapping[str, float]) -> pd.DataFrame:
    rows = []
    for name, mark in MARKS.items():
        value = float(values.get(name, np.nan))
        passes = value >= mark.threshold if mark.at_least else value <= mark.threshold
        rows.append({"metric": name, "value": value,
                     "mark": f"{'>=' if mark.at_least else '<='} {mark.threshold:g}", "passes": bool(passes)})
    return pd.DataFrame(rows)


def _listed(scored: pd.DataFrame) -> pd.DataFrame:
    return scored[on_worklist(scored)]


def _during(frame: pd.DataFrame, event: Mapping[str, Any], cells: Any) -> pd.DataFrame:
    t = frame["window_end"]
    return frame[
        (frame["seed"] == event["seed"]) & frame["cell_name"].isin(list(cells))
        & (t > event["start"]) & (t <= event["end"])
    ]


def time_to_worklist(scored: pd.DataFrame, truth: pd.DataFrame) -> np.ndarray:
    """Hours from onset to the first worklist alert on a ground-truth cell, per event; inf if none."""
    listed = _listed(scored)
    out = []
    for e in _events(truth):
        at = _during(listed, e, e["cell_names"])
        out.append((at["window_end"].min() - e["start"]) / HOUR if len(at) else np.inf)
    return np.asarray(out, dtype=float)


def drift_by_effective_db(scored: pd.DataFrame, truth: pd.DataFrame) -> Dict[str, float]:
    drift = truth[truth["scenario_type"] == "interference_drift"]
    outcomes = event_outcomes(scored, drift)
    effective = outcomes["injected_severity"].to_numpy() * DRIFT_DB_PER_SEVERITY
    two, four = outcomes[effective >= 2], outcomes[effective >= 4]
    return {
        "detected__drift_2db": float(two["detected"].mean()), "events__drift_2db": float(len(two)),
        "typed__drift_4db": float(four["typed"].mean()), "events__drift_4db": float(len(four)),
    }


def _weather(event: Mapping[str, Any]) -> Any:
    return (event["params"] or {}).get("weather")


def cosited_pairs(scored: pd.DataFrame, truth: pd.DataFrame) -> Tuple[int, int]:
    """(pairs with both cells on the worklist at one window end at which both events are active, pairs)."""
    groups: Dict[Tuple[Any, str], List[Dict[str, Any]]] = {}
    for e in _events(truth):
        if _weather(e):
            groups.setdefault((e["seed"], _weather(e)), []).append(e)
    listed = _listed(scored)
    linked = 0
    for pair in groups.values():
        ends = [set(_during(listed, e, e["cell_names"])["window_end"]) for e in pair]
        linked += len(pair) == 2 and bool(ends[0] & ends[1])
    return linked, len(groups)


def _touched_by(events: List[Dict[str, Any]]) -> Dict[Any, Set[str]]:
    out: Dict[Any, Set[str]] = {}
    for e in events:
        target = (e["params"] or {}).get("target_cell")
        out.setdefault(e["seed"], set()).update(_touched(e) | ({target} if target else set()))
    return out


def anchors_listed(scored: pd.DataFrame, truth: pd.DataFrame, cells: pd.DataFrame) -> Tuple[int, int]:
    """(NR-only faults whose LTE anchor is on the worklist while they are active, NR-only faults)."""
    events = _events(truth)
    touched = _touched_by(events)
    anchor = cells.set_index(["seed", "cell_name"])["anchor_lte_cell"]
    listed = _listed(scored)
    hit = total = 0
    for e in events:
        name = e["cell_names"][0]
        nr_only = (
            e["scenario_type"] in ("interference_drift", "coverage_hole")
            and name.startswith("5G_") and not _weather(e)
        )
        if not nr_only:
            continue
        cell = anchor.get((e["seed"], name))
        if not isinstance(cell, str) or cell in touched.get(e["seed"], set()):
            continue
        total += 1
        hit += bool(len(_during(listed, e, [cell])))
    return hit, total


def fdd_at_ducted_sites(scored: pd.DataFrame, truth: pd.DataFrame, cells: pd.DataFrame) -> Tuple[int, int]:
    """(untouched FDD cells on the worklist while a duct at their site is active, such cells)."""
    events = _events(truth)
    touched = _touched_by(events)
    site = cells.set_index(["seed", "cell_name"])["site"]
    listed = _listed(scored)
    exposed: Dict[Tuple[Any, str], bool] = {}
    for e in events:
        if e["scenario_type"] != "interference_drift":
            continue
        here = site[e["seed"], e["cell_names"][0]]
        fdd = cells[(cells["seed"] == e["seed"]) & (cells["site"] == here) & (cells["duplex_mode"] == "FDD")]
        for name in set(fdd["cell_name"]) - touched.get(e["seed"], set()):
            key = (e["seed"], str(name))
            exposed[key] = exposed.get(key, False) or bool(len(_during(listed, e, [name])))
    return sum(exposed.values()), len(exposed)


def decoys_typed(scored: pd.DataFrame, truth: pd.DataFrame) -> Dict[str, Tuple[int, int]]:
    """Per kind: (decoys typed as handover on some cell at some active window end, decoys)."""
    listed = _listed(scored)
    listed = listed[listed["score__handover_cluster"] >= 0.5]
    out: Dict[str, Tuple[int, int]] = {}
    for e in _events(truth):
        if e["scenario_type"] != "handover_decoy":
            continue
        kind = e["params"]["kind"]
        hit, total = out.get(kind, (0, 0))
        out[kind] = (hit + bool(len(_during(listed, e, e["cell_names"]))), total + 1)
    return out


def routine_pci_changes(features: pd.DataFrame, rules: RulesConfig) -> Tuple[int, int]:
    """(cell-windows whose output changes with a PCI conflict switched on, cell-windows tested).

    Tested: LTE cell-windows in which no relation of the cell is failing.
    """
    failing = features["ho_worst_pair_fail"].fillna(0.0) > 0.10
    tested = ((features["tech"] == "lte") & ~failing).to_numpy()
    off = score_table(features.assign(pci_confusion_ho=0.0), rules)
    on = score_table(features.assign(pci_confusion_ho=np.where(tested, 1.0, 0.0)), rules)
    changed = np.zeros(len(features), dtype=bool)
    for column in ("alert", "status", "score__handover_cluster"):
        changed |= (on[column].to_numpy() != off[column].to_numpy())
    return int((changed & tested).sum()), int(tested.sum())


def off_worklist_false_rates(scored: pd.DataFrame, truth: pd.DataFrame) -> Dict[str, float]:
    """Episodes of `watch` and `cause_pending` alerts on false-class cell-windows."""
    classes = window_classes(scored, truth)
    out = {}
    for status in ("watch", "cause_pending"):
        mask = np.asarray(scored["alert"] & (scored["status"] == status) & ~scored["hidden"], dtype=bool)
        found = episodes(scored, truth, mask)
        out[f"{status}_false_per_100_cells_week"] = _false_rate(
            int((found["kind"] == "false").sum()), int((classes == "false").sum())
        )
    return out
