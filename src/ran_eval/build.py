"""Build feature tables for evaluation, one dataset at a time, cached on disk with timings.

    python -m ran_eval.build --scenario config/scenarios/m4_mixed.yaml --seeds 1-10 --cache DIR
"""
import argparse
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pandas as pd

from ran_detect import features
from ran_sim.scenarios import load_scenario_file

from .feature_dataset import build_inputs

Built = Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]


def parse_seeds(text: str) -> List[int]:
    seeds: List[int] = []
    for part in text.split(","):
        first, _, last = part.partition("-")
        seeds.extend(range(int(first), int(last or first) + 1))
    return seeds


def _build(scenario: str, seed: int) -> Built:
    timings: Dict[str, float] = {}
    timed = {
        "_score": "deviation_scores_s",
        "_window_features": "window_features_s",
        "_context": "context_features_s",
        "network_load_shift": "network_load_shift_s",
    }
    originals = {name: getattr(features, name) for name in timed}

    def wrap(name: str, key: str) -> Any:
        def inner(*args: Any, **kwargs: Any) -> Any:
            t0 = time.perf_counter()
            try:
                return originals[name](*args, **kwargs)
            finally:
                timings[key] = timings.get(key, 0.0) + time.perf_counter() - t0

        return inner

    began = time.perf_counter()
    spec = load_scenario_file(scenario, seed=seed)
    inputs, truth = build_inputs(spec)
    timings["generate_inputs_s"] = time.perf_counter() - began
    try:
        for name, key in timed.items():
            setattr(features, name, wrap(name, key))
        table = features.build_feature_table(inputs, pd.Timestamp(spec.dataset.start))
    finally:
        for name, original in originals.items():
            setattr(features, name, original)
    timings["total_s"] = time.perf_counter() - began

    table.insert(0, "seed", seed)
    if len(truth):
        truth.insert(0, "seed", seed)
        for column in ("start", "end"):
            truth[column] = pd.to_datetime(truth[column], utc=True).dt.tz_localize(None)
    return table, truth, {k: round(v, 1) for k, v in timings.items()}


def load_or_build(scenario: str, seed: int, cache: Path) -> Tuple[pd.DataFrame, pd.DataFrame]:
    folder = Path(cache) / Path(scenario).stem
    paths = [folder / f"seed{seed}.{kind}" for kind in ("features.pkl", "truth.pkl", "json")]
    if all(p.exists() for p in paths):
        return pd.read_pickle(paths[0]), pd.read_pickle(paths[1])
    table, truth, timings = _build(scenario, seed)
    folder.mkdir(parents=True, exist_ok=True)
    table.to_pickle(paths[0])
    truth.to_pickle(paths[1])
    paths[2].write_text(json.dumps(timings, indent=2))
    return table, truth


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--seeds", required=True, type=parse_seeds)
    parser.add_argument("--cache", required=True, type=Path)
    args = parser.parse_args()
    for seed in args.seeds:
        load_or_build(args.scenario, seed, args.cache)
        timings = (args.cache / Path(args.scenario).stem / f"seed{seed}.json").read_text()
        print(seed, json.loads(timings), flush=True)


if __name__ == "__main__":
    main()
