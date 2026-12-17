"""Run the Milestone 5 evaluation of docs/M5_PROTOCOL.md for one split.

    python -m ran_eval.m5 --split tune     --cache DIR --out docs/m5
    python -m ran_eval.m5 --split validate --cache DIR --out docs/m5

`validate` is the single pre-registered run. It refuses to start with uncommitted changes to
code or configuration, and records the commit it ran at.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Sequence, Tuple

import pandas as pd

from ran_detect.rules import load_rules, score_table

from . import detection
from .build import load_or_build

MIXED = "config/scenarios/m4_mixed.yaml"
HEALTHY = "config/scenarios/m5_healthy.yaml"
LOW = "config/scenarios/m5_low.yaml"
HEALTHY_MARK = 1.0
VARIANTS = {"static_off": False, "static_on": True}


def _load(scenario: str, seeds: Sequence[int], cache: Path) -> Tuple[pd.DataFrame, pd.DataFrame]:
    loaded = []
    for seed in seeds:
        loaded.append(load_or_build(scenario, seed, cache))
        print(f"  {Path(scenario).stem} seed {seed} ready", file=sys.stderr, flush=True)
    truths = [t for _, t in loaded if len(t)]
    return (
        pd.concat([f for f, _ in loaded], ignore_index=True),
        pd.concat(truths, ignore_index=True) if truths else pd.DataFrame(),
    )


def evaluate_mixed(features: pd.DataFrame, truth: pd.DataFrame, static: bool) -> Dict[str, Any]:
    scored = score_table(features, load_rules(static_features=static))
    values = detection.summarize(scored, truth)
    outcomes = detection.event_outcomes(scored, truth)
    outside, limit = detection.placebo(scored, truth, draw=0)
    further = [detection.placebo(scored, truth, draw=d) for d in range(1, 31)]
    return {
        "values": values,
        "intervals": detection.intervals(scored, truth),
        "marks": detection.check_marks(values).to_dict("records"),
        "placebo": {
            "outside": outside, "limit": limit, "passes": outside <= limit,
            "further_draws": [{"outside": o, "limit": lim} for o, lim in further],
        },
        "confusion": detection.confusion_matrix(outcomes).to_dict("index"),
        "by_age": detection.by_age(scored, truth).to_dict("records"),
        "events": outcomes.groupby("scenario_type").size().to_dict(),
    }


def evaluate_healthy(features: pd.DataFrame) -> Dict[str, Any]:
    out = {}
    for name, static in VARIANTS.items():
        scored = score_table(features, load_rules(static_features=static))
        values = detection.worklist_metrics(scored, pd.DataFrame())
        interval = detection.intervals(scored, pd.DataFrame())["false_per_100_cells_week"]
        out[name] = {
            "values": values, "interval": interval, "mark": f"<= {HEALTHY_MARK:g}",
            "passes": values["false_per_100_cells_week"] <= HEALTHY_MARK,
        }
    return out


def evaluate_low(features: pd.DataFrame, truth: pd.DataFrame) -> Dict[str, Any]:
    out = {}
    for name, static in VARIANTS.items():
        scored = score_table(features, load_rules(static_features=static))
        outcomes = detection.event_outcomes(scored, truth)
        ci = detection.intervals(scored, truth)
        out[name] = {
            "values": detection.worklist_metrics(scored, truth),
            "intervals": {k: ci[k] for k in ("precision", "false_per_100_cells_week")},
            "detected": outcomes.groupby("scenario_type")["detected"].mean().to_dict(),
            "typed": outcomes.groupby("scenario_type")["typed"].mean().to_dict(),
        }
    return out


def _commit() -> str:
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--", "src", "config", "docs/M5_PROTOCOL.md"], text=True
    ).strip()
    if dirty:
        sys.exit(f"error: the validation run needs a clean tree; uncommitted:\n{dirty}")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", required=True, choices=["tune", "validate"])
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    result: Dict[str, Any] = {"split": args.split}
    seeds = list(range(1, 11)) if args.split == "tune" else list(range(11, 21))
    if args.split == "validate":
        if (args.out / "validate.json").exists():
            sys.exit(f"error: {args.out / 'validate.json'} exists; the validation run happens once")
        result["commit"] = _commit()
    features, truth = _load(MIXED, seeds, args.cache)
    result["seeds"] = seeds
    result["mixed"] = {name: evaluate_mixed(features, truth, s) for name, s in VARIANTS.items()}
    if args.split == "validate":
        result["healthy"] = evaluate_healthy(_load(HEALTHY, list(range(1, 11)), args.cache)[0])
        result["low_density"] = evaluate_low(*_load(LOW, seeds, args.cache))

    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.split}.json"
    path.write_text(json.dumps(result, indent=2, default=float))
    primary = result["mixed"]["static_off"]
    print(pd.DataFrame(primary["marks"]).to_string(index=False))
    print("placebo:", {k: v for k, v in primary["placebo"].items() if k != "further_draws"})
    if args.split == "validate":
        print("healthy:", result["healthy"]["static_off"])
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
