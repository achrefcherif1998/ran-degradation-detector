"""Publish evaluation results to MongoDB for the dashboard (`eval_runs`, `eval_events`).

    python -m ran_eval.publish --tune-cache DIR --validate-cache DIR --allow-spent [--dump FILE]
    python -m ran_eval.publish --load docs/m5b/eval_published.json docs/m7/eval_published.json

Nothing here is a new validation. Each run is the committed evaluation of Milestone 5b, scored
again from its cached feature tables with the frozen rules. If any number differs from
`docs/m5b/{tune,validate}.json` the step stops and publishes nothing.
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import numpy as np
import pandas as pd

from ran_api.ranges import seed_status
from ran_detect.rules import TYPES, RulesConfig, load_rules, score_table

from . import detection, m5b
from . import detection_m5b as marks_m5b

RUNS_DIR = Path(__file__).resolve().parents[2] / "docs" / "m5b"
CALIBRATION_BINS = np.linspace(0.0, 1.0, 6)
TOLERANCE = 1e-9


def effective_db(scenario_type: str, severity: float) -> Optional[float]:
    return severity * marks_m5b.DRIFT_DB_PER_SEVERITY if scenario_type == "interference_drift" else None


def _finite(value: float) -> Optional[float]:
    return float(value) if math.isfinite(value) else None


def event_rows(
    run_id: str, scored: pd.DataFrame, truth: pd.DataFrame, scenario: str = ""
) -> List[Dict[str, Any]]:
    """One row per ground-truth event: what the detector did with it. Order follows `truth`."""
    outcomes = detection.event_outcomes(scored, truth)
    to_worklist = marks_m5b.time_to_worklist(scored, truth)
    tech = truth["cell_names"].map(lambda names: "nr" if names[0].startswith("5G_") else "lte").tolist()
    rows = []
    for outcome, ttw, t in zip(outcomes.to_dict("records"), to_worklist, tech, strict=True):
        kind = outcome["scenario_type"]
        rows.append({
            "run_id": run_id, "scenario": scenario, "seed": int(outcome["seed"]), "scenario_id": outcome["scenario_id"],
            "scenario_type": kind, "tech": t, "injected_severity": float(outcome["injected_severity"]),
            "effective_db": effective_db(kind, float(outcome["injected_severity"])),
            "detected": bool(outcome["detected"]), "typed": bool(outcome["typed"]),
            "delay_h": _finite(outcome["delay_h"]), "time_to_worklist_h": _finite(float(ttw)),
        })
    return rows


def calibration(scored: pd.DataFrame, truth: pd.DataFrame) -> Dict[str, Any]:
    """Reliability of the top match score on worklist alerts: the share that sit on an event of that type.

    Descriptive only; no pass mark refers to it.
    """
    listed = scored[detection.on_worklist(scored)].copy()
    columns = [f"score__{t}" for t in TYPES]
    listed["top"] = listed[columns].idxmax(axis=1).str.removeprefix("score__")
    listed["p"] = listed[columns].max(axis=1)
    listed["hit"] = False
    for e in detection._events(truth):
        on = (
            (listed["seed"] == e["seed"]) & listed["cell_name"].isin(list(e["cell_names"]))
            & (listed["window_end"] > e["start"]) & (listed["window_end"] <= e["end"] + detection.TAIL)
            & (listed["top"] == e["scenario_type"])
        )
        listed.loc[on, "hit"] = True
    brier = float(((listed["p"] - listed["hit"].astype(float)) ** 2).mean()) if len(listed) else None
    bins = []
    for lo, hi in zip(CALIBRATION_BINS[:-1], CALIBRATION_BINS[1:], strict=True):
        part = listed[(listed["p"] >= lo) & ((listed["p"] < hi) | (hi == 1.0))]
        bins.append({
            "lo": float(lo), "hi": float(hi), "n": int(len(part)),
            "mean_score": _finite(float(part["p"].mean())) if len(part) else None,
            "observed": _finite(float(part["hit"].mean())) if len(part) else None,
        })
    return {"bins": bins, "brier": brier, "alerts": int(len(listed))}


def run_document(
    run_id: str, *, split: str, rules_name: str, values: Mapping[str, float], details: Mapping[str, Any],
    confusion: Mapping[str, Any], calib: Mapping[str, Any], commit: Optional[str],
) -> Dict[str, Any]:
    seeds = m5b.SEEDS[split]
    marks = marks_m5b.check_marks(values).to_dict("records")
    drift_events = details["mixed"]["events"]["interference_drift"]
    note = "rules_v2 marks" if rules_name == "rules_v2" else "rules_v2 marks applied to rules_v1, for comparison"
    return {
        "run_id": run_id, "label": f"Milestone 5b, {rules_name} ({note})", "rules": rules_name, "split": split,
        "seeds": [seeds[0], seeds[-1]], "range": f"{seeds[0]}-{seeds[-1]}", "status": seed_status(seeds[0]),
        "commit": commit, "marks": marks,
        "values": {k: _finite(float(v)) for k, v in values.items()},
        "intervals": details["mixed"]["intervals"],
        "drift_all": {
            "events": int(drift_events), "detected": float(values["mixed/detected__interference_drift"]),
            "typed": float(values["mixed/typed__interference_drift"]),
        },
        "confusion": confusion, "calibration": calib,
    }


def check_against_committed(split: str, rules_name: str, values: Mapping[str, float]) -> List[str]:
    """Metrics whose recomputed value differs from the committed JSON."""
    committed = json.loads((RUNS_DIR / f"{split}.json").read_text())[rules_name]["values"]
    problems = []
    for key, want in committed.items():
        got = values.get(key)
        same = (want is None and got is None) or (
            got is not None and want is not None and (
                (math.isnan(want) and math.isnan(got)) or abs(got - want) <= TOLERANCE
            )
        )
        if not same:
            problems.append(f"{key}: committed {want}, recomputed {got}")
    problems += [f"{k}: not in the committed file" for k in values if k not in committed]
    return problems


def collect(split: str, rules_name: str, rules: RulesConfig, cache: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    seeds = m5b.SEEDS[split]
    run_id = f"m5b-{split}-{rules_name}"
    result = m5b.evaluate(split, cache, rules)
    problems = check_against_committed(split, rules_name, result["values"])
    if problems:
        raise SystemExit(f"{run_id} does not reproduce the committed numbers:\n  " + "\n  ".join(problems))
    events: List[Dict[str, Any]] = []
    parts: Dict[str, Tuple[pd.DataFrame, pd.DataFrame]] = {}
    for part in ("mixed", "nr"):
        features, truth = m5b._load(m5b.SCENARIOS[part], seeds, cache)
        scored = score_table(features, rules)
        parts[part] = (scored, truth)
        events += event_rows(run_id, scored, truth, m5b.SCENARIOS[part])
    scored, truth = parts["mixed"]
    confusion = detection.confusion_matrix(detection.event_outcomes(scored, truth)).to_dict("index")
    commit = json.loads((RUNS_DIR / f"{split}.json").read_text()).get("commit")
    doc = run_document(
        run_id, split=split, rules_name=rules_name, values=result["values"], details=result["details"],
        confusion=confusion, calib=calibration(scored, truth), commit=commit,
    )
    return doc, events


def publish(db: Any, runs: List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]) -> None:
    for doc, events in runs:
        db.eval_runs.replace_one({"run_id": doc["run_id"]}, doc, upsert=True)
        db.eval_events.delete_many({"run_id": doc["run_id"]})
        if events:
            db.eval_events.insert_many(events)
    db.eval_events.create_index([("run_id", 1), ("scenario_type", 1)])


def dump(runs: List[Tuple[Dict[str, Any], List[Dict[str, Any]]]], path: Path) -> None:
    """Write the verified runs to a file, so a stack without the feature caches can load them."""
    path.write_text(json.dumps([{"run": d, "events": e} for d, e in runs], indent=1, sort_keys=True))


def load(path: Path) -> List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    return [(r["run"], r["events"]) for r in json.loads(path.read_text())]


def main() -> None:
    from pymongo import MongoClient

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tune-cache", type=Path)
    parser.add_argument("--validate-cache", type=Path)
    parser.add_argument("--dump", type=Path, help="also write the runs to this file")
    parser.add_argument("--load", type=Path, nargs="+", help="publish the runs in these files")
    parser.add_argument("--allow-spent", action="store_true",
                        help="re-score the spent validation range 101-110 (scoring only, no tuning)")
    parser.add_argument("--mongo-uri", default=os.getenv(
        "MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin"))
    parser.add_argument("--database", default="ran")
    args = parser.parse_args()
    client: Any = MongoClient(args.mongo_uri)
    if args.load:
        for path in args.load:
            publish(client[args.database], load(path))
            print(f"published the runs in {path}")
        return
    if not (args.tune_cache and args.validate_cache):
        sys.exit("error: give --tune-cache and --validate-cache, or --load")
    if not args.allow_spent:
        sys.exit("error: seeds 101-110 are spent; pass --allow-spent to re-score them (no tuning)")
    os.environ["RAN_ALLOW_RESERVED_SEEDS"] = "1"

    runs = []
    for split, cache in (("tune", args.tune_cache), ("validate", args.validate_cache)):
        for rules_name, path in m5b.RULES.items():
            runs.append(collect(split, rules_name, load_rules(path, static_features=False), cache))
            print(f"{runs[-1][0]['run_id']}: {len(runs[-1][1])} events, reproduces the committed numbers")
    if args.dump:
        dump(runs, args.dump)
    publish(client[args.database], runs)
    print(f"published {len(runs)} runs")


if __name__ == "__main__":
    main()
