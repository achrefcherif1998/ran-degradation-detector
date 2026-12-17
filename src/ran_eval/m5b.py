"""Run the Milestone 5b evaluation of docs/M5B_PROTOCOL.md for one split.

    python -m ran_eval.m5b --split tune     --cache DIR --out docs/m5b
    python -m ran_eval.m5b --split validate --cache DIR --out docs/m5b

`validate` is the single pre-registered run on seeds 101-110 and needs RAN_ALLOW_RESERVED_SEEDS=1.
It refuses to start with uncommitted changes to code or configuration, and records the commit it
ran at. Feature tables are built `--workers` datasets at a time and cached in `--cache`.
"""
import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, Sequence, Tuple

import pandas as pd

from ran_detect.rules import RulesConfig, load_rules, score_table
from ran_sim.topology import generate_topology

from . import detection
from . import detection_m5b as m5b
from .build import load_or_build

SCENARIOS = {"mixed": "m4_mixed", "nr": "m5b_nr", "healthy": "m5_healthy", "low": "m5_low"}
SEEDS = {"tune": list(range(1, 11)), "validate": list(range(101, 111))}
RULES = {name: f"config/{name}.yaml" for name in ("rules_v2", "rules_v1")}


def _path(scenario: str) -> str:
    return f"config/scenarios/{scenario}.yaml"


def _build_one(job: Tuple[str, int, str]) -> str:
    scenario, seed, cache = job
    load_or_build(_path(scenario), seed, Path(cache))
    return f"{scenario} seed {seed}"


def build_all(seeds: Sequence[int], cache: Path, workers: int) -> None:
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"
    jobs = [(s, seed, str(cache)) for s in SCENARIOS.values() for seed in seeds]
    with ProcessPoolExecutor(workers) as pool:
        futures = [pool.submit(_build_one, j) for j in jobs]
        for done, future in enumerate(as_completed(futures), 1):
            print(f"  {done}/{len(jobs)} {future.result()} ready", file=sys.stderr, flush=True)


def _load(scenario: str, seeds: Sequence[int], cache: Path) -> Tuple[pd.DataFrame, pd.DataFrame]:
    loaded = [load_or_build(_path(scenario), seed, cache) for seed in seeds]
    truths = [t for _, t in loaded if len(t)]
    return (
        pd.concat([f for f, _ in loaded], ignore_index=True),
        pd.concat(truths, ignore_index=True) if truths else pd.DataFrame(),
    )


def _cells(seeds: Sequence[int]) -> pd.DataFrame:
    return pd.DataFrame([
        {"seed": seed, "cell_name": c.name, "site": c.site, "duplex_mode": c.duplex_mode,
         "anchor_lte_cell": c.anchor_lte_cell}
        for seed in seeds for c in generate_topology(seed)[1]
    ])


def _rate(hit_total: Tuple[int, int]) -> float:
    hit, total = hit_total
    return hit / total if total else float("nan")


def evaluate_mixed(
    features: pd.DataFrame, truth: pd.DataFrame, rules: RulesConfig
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    scored = score_table(features, rules)
    values = detection.summarize(scored, truth)
    values.update(m5b.off_worklist_false_rates(scored, truth))
    values.update(m5b.drift_by_effective_db(scored, truth))
    for name in detection.TYPES:
        events = truth[truth["scenario_type"] == name]
        values[f"time_to_worklist__{name}"] = float(pd.Series(m5b.time_to_worklist(scored, events)).median())
    outside, limit = detection.placebo(scored, truth, draw=0)
    values["placebo_over_limit"] = float(outside - limit)
    outcomes = detection.event_outcomes(scored, truth)
    details = {
        "intervals": detection.intervals(scored, truth),
        "placebo": {"outside": outside, "limit": limit},
        "confusion": detection.confusion_matrix(outcomes).to_dict("index"),
        "by_age": detection.by_age(scored, truth).to_dict("records"),
        "events": outcomes.groupby("scenario_type").size().to_dict(),
    }
    return values, details


def evaluate_nr(
    features: pd.DataFrame, truth: pd.DataFrame, rules: RulesConfig, cells: pd.DataFrame
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    scored = score_table(features, rules)
    values: Dict[str, float] = {}
    on_nr = truth["cell_names"].map(lambda names: names[0].startswith("5G_"))
    counts: Dict[str, Any] = {}
    for key, kind in (("duct", "interference_drift"), ("coverage_hole", "coverage_hole")):
        events = truth[on_nr & (truth["scenario_type"] == kind)]
        outcomes = detection.event_outcomes(scored, events)
        values[f"detected__{key}"] = float(outcomes["detected"].mean())
        values[f"typed__{key}"] = float(outcomes["typed"].mean())
        values[f"delay__{key}"] = float(outcomes["delay_h"].median())
        values[f"time_to_worklist__{key}"] = float(pd.Series(m5b.time_to_worklist(scored, events)).median())
        counts[key] = len(events)
    ratios = {
        "cosited_linked": m5b.cosited_pairs(scored, truth),
        "anchor_listed": m5b.anchors_listed(scored, truth, cells),
        "fdd_listed": m5b.fdd_at_ducted_sites(scored, truth, cells),
    }
    decoys = m5b.decoys_typed(scored, truth)
    ratios["decoys_typed"] = (sum(h for h, _ in decoys.values()), sum(t for _, t in decoys.values()))
    for key, pair in ratios.items():
        values[key] = _rate(pair)
        counts[key] = list(pair)
    counts["decoys_by_kind"] = {k: list(v) for k, v in decoys.items()}
    return values, {"counts": counts}


def evaluate(split: str, cache: Path, rules: RulesConfig) -> Dict[str, Any]:
    seeds = SEEDS[split]
    values: Dict[str, float] = {}
    details: Dict[str, Any] = {}

    def add(part: str, part_values: Dict[str, float], part_details: Dict[str, Any]) -> None:
        values.update({f"{part}/{k}": v for k, v in part_values.items()})
        details[part] = part_details

    add("mixed", *evaluate_mixed(*_load(SCENARIOS["mixed"], seeds, cache), rules))
    add("nr", *evaluate_nr(*_load(SCENARIOS["nr"], seeds, cache), rules, _cells(seeds)))

    healthy, _ = _load(SCENARIOS["healthy"], seeds, cache)
    scored = score_table(healthy, rules)
    part = detection.worklist_metrics(scored, pd.DataFrame())
    part.update(m5b.off_worklist_false_rates(scored, pd.DataFrame()))
    changed, tested = m5b.routine_pci_changes(healthy, rules)
    part["routine_pci_changes"] = float(changed)
    add("healthy", part, {
        "interval": detection.intervals(scored, pd.DataFrame())["false_per_100_cells_week"],
        "routine_pci_cell_windows_tested": tested,
    })

    low, low_truth = _load(SCENARIOS["low"], seeds, cache)
    scored = score_table(low, rules)
    part = detection.worklist_metrics(scored, low_truth)
    part.update(m5b.off_worklist_false_rates(scored, low_truth))
    ci = detection.intervals(scored, low_truth)
    add("low", part, {"intervals": {k: ci[k] for k in ("precision", "false_per_100_cells_week")}})

    return {"values": values, "details": details}


def _commit() -> str:
    dirty = subprocess.check_output(
        ["git", "status", "--porcelain", "--", "src", "config", "docs/M5B_PROTOCOL.md"], text=True
    ).strip()
    if dirty:
        sys.exit(f"error: the validation run needs a clean tree; uncommitted:\n{dirty}")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", required=True, choices=sorted(SEEDS))
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    path = args.out / f"{args.split}.json"
    result: Dict[str, Any] = {"split": args.split, "seeds": SEEDS[args.split]}
    if args.split == "validate":
        if path.exists():
            sys.exit(f"error: {path} exists; the validation run happens once")
        result["commit"] = _commit()

    build_all(SEEDS[args.split], args.cache, args.workers)
    for name, rules_path in RULES.items():
        result[name] = evaluate(args.split, args.cache, load_rules(rules_path, static_features=False))
    marks = m5b.check_marks(result["rules_v2"]["values"])
    result["marks"] = marks.to_dict("records")

    args.out.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, default=float))
    v1 = m5b.check_marks(result["rules_v1"]["values"]).set_index("metric")["value"]
    marks.insert(2, "rules_v1", marks["metric"].map(v1))
    with pd.option_context("display.width", 160):
        print(marks.round(3).to_string(index=False))
    print(f"{int(marks['passes'].sum())} of {len(marks)} marks pass; wrote {path}")


if __name__ == "__main__":
    main()
