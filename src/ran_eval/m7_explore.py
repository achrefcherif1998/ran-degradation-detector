"""Exploratory study after Milestone 7, on seeds 1-10: in-sample and descriptive.

    python -m ran_eval.m7_explore build --workers 6
    python -m ran_eval.m7_explore report

Each ingredient of the second model switched on alone, and the stress tests and ablations of
protocol section 9. No rule, feature or threshold changes: the ablations switch off a step of the
feature layer, or blank the features of one family, inside this study only. Nothing here carries
a mark or changes the held-out result.
"""
import argparse
import json
import math
import os
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor, as_completed
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import yaml

from ran_detect import features, flags
from ran_detect.rules import load_rules, score_table
from ran_sim.model_v2 import INGREDIENTS
from ran_sim.scenarios import ScenarioFile, load_scenario_file
from ran_sim.topology import generate_topology

from . import detection, m7
from .feature_dataset import build_inputs

SEEDS = range(1, 11)
CACHE = Path("results/m7/explore")
BASELINE = Path("results/m7/rehearsal")  # arm A on seeds 1-10, built at the run commit
RESULTS = Path("docs/M7_EXPLORATORY.md")
NUMBERS = Path("docs/m7/exploratory.json")
PART_OF_DAY_FEATURES = [
    "dev_night", "dev_morning", "dev_afternoon", "dev_evening", "afternoon_night_contrast", "dev_peak_hour",
    "load_peak_hour", "peak_hour_minus_load", "corr_load_within_hour", "ul_int_aft_72h", "ul_int_aft_7d",
]
MIXED, HEALTHY, LOW = "m4_mixed", "m5_healthy", "m5_low"
INLAND = "inland_duct"
KINDS = ("step_change", "coverage_hole", "handover_cluster", "congestion", "interference_drift")


@dataclass(frozen=True)
class Variant:
    name: str
    families: Tuple[str, ...]
    what: str


INGREDIENT_VARIANTS = [
    Variant("v1", (HEALTHY, LOW), "first simulator (arm A)"),
    Variant("load_shape", (HEALTHY, LOW), "daily load shape and per-cell phase shift only"),
    Variant("t_noise", (HEALTHY, LOW), "Student-t hourly noise only"),
    Variant("ar1", (HEALTHY, LOW), "AR(1) load and UL noise floor only (Gaussian innovations)"),
    Variant("day_factor", (HEALTHY, LOW), "6% shared day-to-day load factor only"),
    Variant("counted", (HEALTHY, LOW), "counted rates only"),
    Variant("wider_ranges", (LOW,), "wider event ranges only (healthy datasets have no events)"),
    Variant("v2", (HEALTHY, LOW), "all of the above (arm B)"),
]
STRESS_VARIANTS = [
    Variant("v1", (MIXED, HEALTHY), "no stress (arm A)"),
    Variant("overlap", (MIXED,), "events moved onto cells that already have one"),
    Variant("noise_2x", (MIXED, HEALTHY), "hourly noise of load, RSRP, DL SINR and noise floor doubled"),
    Variant("missing_5pct", (MIXED, HEALTHY), "5% of hours missing instead of 0.5%"),
    Variant("warmup_14d", (MIXED, HEALTHY), "first 7 days withheld: 14 days of history at the same window ends"),
    Variant("no_common_mode", (MIXED, HEALTHY), "ablation: without common-mode removal"),
    Variant("no_part_of_day", (MIXED, HEALTHY), "ablation: part-of-day features blank"),
]
# Variants that score the baseline datasets again instead of building their own.
REUSE_BASELINE = {("v1", f) for f in (MIXED, HEALTHY, LOW)} | {("no_part_of_day", f) for f in (MIXED, HEALTHY)}


# --- scenarios and transforms ---

def overlap_events(spec: ScenarioFile) -> ScenarioFile:
    """Move the i-th event of one type onto the cells and start day of the i-th event of another.

    Congestion goes onto the drift cells and coverage holes onto the handover-cluster cells, so two
    faults run on the same cell at once.
    """
    by_type: Dict[str, List[Any]] = {}
    for s in spec.scenarios:
        by_type.setdefault(s.type, []).append(s)
    moved = {}
    for guest_type, host_type in (("congestion", "interference_drift"), ("coverage_hole", "handover_cluster")):
        for guest, host in zip(by_type.get(guest_type, []), by_type.get(host_type, []), strict=False):
            last = spec.dataset.days - 1 - guest.params.duration_days
            moved[guest.id] = guest.model_copy(update={"target": host.target,
                                                       "start_day": min(host.start_day, last)})
    return ScenarioFile(dataset=spec.dataset, scenarios=[moved.get(s.id, s) for s in spec.scenarios])


def inland_spec(seed: int, count: int = 8) -> ScenarioFile:
    """A healthy network with duct-shaped UL interference on inland TDD cells, at full strength."""
    base = load_scenario_file("config/scenarios/m7/a/m5_healthy.yaml", seed=seed)
    _, cells = generate_topology(seed=seed)
    inland = sorted(c.name for c in cells
                    if c.name.startswith("4G_") and c.duplex_mode == "TDD" and c.area_type != "coastal")
    rng = np.random.default_rng([seed, zlib.crc32(INLAND.encode())])
    events = []
    for i, name in enumerate(rng.permutation(inland)[:count]):
        events.append({
            "id": f"inland_duct_{i + 1:02d}", "type": "interference_drift", "target": {"cells": [str(name)]},
            "start_day": int(rng.integers(24, 29)),
            "params": {
                "duration_days": int(rng.integers(9, 13)), "ramp_days": int(rng.integers(3, 9)),
                "peak_db": float(rng.uniform(12, 16)), "spill": 0.0, "exposure": 1.0,
                "start_hour": int(rng.choice([8, 9, 10, 11, 13, 14, 15])),
            },
        })
    return ScenarioFile.model_validate({"dataset": base.dataset.model_dump(), "scenarios": events})


def spec_for(variant: str, family: str, seed: int) -> ScenarioFile:
    if family == INLAND:
        return inland_spec(seed)
    arm = "b" if variant in ("v2", "wider_ranges") else "a"
    path = f"config/scenarios/m7/{arm}/{family}.yaml"
    if variant == "wider_ranges":
        with open(path) as f:
            raw = yaml.safe_load(f)
        del raw["dataset"]["model"]
        raw["dataset"]["seed"] = seed
        if "randomize" not in raw:
            return ScenarioFile.model_validate(raw)
        from ran_sim.mixed import resolve

        return resolve(raw)
    spec = load_scenario_file(path, seed=seed)
    extra: Dict[str, Any] = {}
    if variant in INGREDIENTS:
        extra["ingredients"] = (variant,)
    elif variant == "noise_2x":
        extra["noise_scale"] = 2.0
    elif variant == "missing_5pct":
        extra["missing_rate"] = 0.05
    if extra:
        return ScenarioFile(dataset=spec.dataset.model_copy(update=extra), scenarios=spec.scenarios)
    return overlap_events(spec) if variant == "overlap" else spec


def withhold_first_days(inputs: features.Inputs, start: pd.Timestamp, days: int) -> features.Inputs:
    cut = start + pd.Timedelta(days=days)

    def later(frame: pd.DataFrame) -> pd.DataFrame:
        return frame[frame["ts"] >= cut].reset_index(drop=True)

    return features.Inputs(
        kpis={t: later(f) for t, f in inputs.kpis.items()}, cells=inputs.cells,
        change_log=inputs.change_log, ho_relations=later(inputs.ho_relations),
    )


@contextmanager
def without_common_mode() -> Iterator[None]:
    original = flags.remove_common_mode
    flags.remove_common_mode = lambda z, cells, **_: z
    try:
        yield
    finally:
        flags.remove_common_mode = original


def blank_part_of_day(table: pd.DataFrame) -> pd.DataFrame:
    return table.assign(**{c: np.nan for c in PART_OF_DAY_FEATURES if c in table.columns})


# --- building ---

def build_one(variant: str, family: str, seed: int) -> Tuple[pd.DataFrame, pd.DataFrame]:
    spec = spec_for(variant, family, seed)
    inputs, truth = build_inputs(spec)
    start = pd.Timestamp(spec.dataset.start)
    ends = features.window_ends(start)
    if variant == "warmup_14d":
        inputs = withhold_first_days(inputs, start, 7)
        start = start + pd.Timedelta(days=7)
    if variant == "no_common_mode":
        with without_common_mode():
            table = features.build_feature_table(inputs, start, ends=ends)
    else:
        table = features.build_feature_table(inputs, start, ends=ends)
    table.insert(0, "seed", seed)
    if len(truth):
        truth.insert(0, "seed", seed)
        for column in ("start", "end"):
            truth[column] = pd.to_datetime(truth[column], utc=True).dt.tz_localize(None)
    return table, truth


def _paths(variant: str, family: str, seed: int) -> List[Path]:
    return [CACHE / variant / family / f"seed{seed}.{kind}.pkl" for kind in ("features", "truth")]


def _write(frame: pd.DataFrame, path: Path) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    frame.to_pickle(temporary)
    for attempt in range(10):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:  # a scanner holding the new file, as in the held-out run
            time.sleep(1 + attempt)
    os.replace(temporary, path)


def cache_one(variant: str, family: str, seed: int) -> None:
    paths = _paths(variant, family, seed)
    if all(p.exists() for p in paths):
        return
    paths[0].parent.mkdir(parents=True, exist_ok=True)
    for frame, path in zip(build_one(variant, family, seed), paths, strict=True):
        _write(frame, path)


def jobs() -> List[Tuple[str, str, int]]:
    wanted = {(v.name, f) for v in INGREDIENT_VARIANTS + STRESS_VARIANTS for f in v.families}
    wanted.add((INLAND, INLAND))
    return [(v, f, s) for v, f in sorted(wanted - REUSE_BASELINE) for s in SEEDS]


def build(workers: int) -> None:
    todo = jobs()
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"
    failed = 0
    with ProcessPoolExecutor(workers) as pool:
        futures = {pool.submit(cache_one, *job): job for job in todo}
        for done, future in enumerate(as_completed(futures), 1):
            error = future.exception()
            failed += error is not None
            state = "built" if error is None else f"FAILED {error!r}"
            print(f"{done}/{len(todo)} {' '.join(map(str, futures[future]))} {state}", file=sys.stderr, flush=True)
    if failed:
        sys.exit(f"error: {failed} datasets failed; run again to retry them")


# --- report ---

def load(variant: str, family: str, seed: int) -> Tuple[pd.DataFrame, pd.DataFrame]:
    if (variant, family) in REUSE_BASELINE:
        table, truth = m7.load_staged(BASELINE, "a", family, seed)
        return (blank_part_of_day(table) if variant == "no_part_of_day" else table), truth
    paths = _paths(variant, family, seed)
    return pd.read_pickle(paths[0]), pd.read_pickle(paths[1])


def measure(variant: str, family: str, rules: Any) -> Tuple[Dict[str, float], Dict[str, Tuple[float, float]]]:
    """The marked quantities of one family on seeds 1-10, with bootstrap intervals."""
    parts, drift = [], np.zeros(3, dtype=int)
    for seed in SEEDS:
        table, truth = load(variant, family, seed)
        scored = score_table(table, rules)
        parts.append(m7.dataset_stats(family, scored, truth, seed))
        if family == MIXED:
            drift += drift_counts(detection.event_outcomes(scored, truth))
    values = m7.combine(parts)
    if family == MIXED:  # the marks cover only drift from 2 dB (detected) and 4 dB (typed)
        values["mixed/detected__interference_drift"] = float(drift[0] / drift[2])
        values["mixed/typed__interference_drift"] = float(drift[1] / drift[2])
    return values, m7.bootstrap(parts)


def drift_counts(outcomes: pd.DataFrame) -> Tuple[int, int, int]:
    """(detected, typed, events) over every interference drift event."""
    drift = outcomes[outcomes["scenario_type"] == "interference_drift"]
    return int(drift["detected"].sum()), int(drift["typed"].sum()), int(len(drift))


def measure_inland(rules: Any) -> Dict[str, Any]:
    outcomes, total, windows = [], 0, 0
    for seed in SEEDS:
        table, truth = load(INLAND, INLAND, seed)
        scored = score_table(table, rules)
        outcomes.append(detection.event_outcomes(scored, truth))
        listed = detection.episodes(scored, truth)
        total += int((listed["kind"] == "false").sum())
        windows += int((detection.window_classes(scored, truth) == "false").sum())
    every = pd.concat(outcomes, ignore_index=True)
    return {
        "events": int(len(every)), "detected": int(every["detected"].sum()), "typed": int(every["typed"].sum()),
        "false_per_100_cells_week": 100 * total / (windows / detection.WINDOWS_PER_WEEK),
    }


def collect() -> Dict[str, Any]:
    rules = load_rules("config/rules_v2.yaml", static_features=False)
    out: Dict[str, Any] = {"seeds": list(SEEDS), "label": "exploratory, in-sample", "ingredients": {}, "stress": {}}
    for group, variants in (("ingredients", INGREDIENT_VARIANTS), ("stress", STRESS_VARIANTS)):
        for v in variants:
            values: Dict[str, float] = {}
            intervals: Dict[str, Tuple[float, float]] = {}
            for family in v.families:
                got, spread = measure(v.name, family, rules)
                values.update(got)
                intervals.update(spread)
            out[group][v.name] = {"what": v.what, "values": values, "intervals": intervals}
            print(f"measured {group} {v.name}", file=sys.stderr, flush=True)
    out["inland_duct"] = measure_inland(rules)
    return out


def _cell(block: Mapping[str, Any], key: str, digits: int = 2, interval: bool = False) -> str:
    value = block["values"].get(key)
    if value is None or math.isnan(value):
        return "-"
    text = "never" if math.isinf(value) else f"{value:.{digits}f}"
    ci = block["intervals"].get(key)
    if interval and ci:
        text += " (" + " to ".join("never" if math.isinf(x) else f"{x:.{digits}f}" for x in ci) + ")"
    return text


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> List[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(r) + " |" for r in rows), ""]


def markdown(numbers: Mapping[str, Any]) -> str:
    lines = [
        "# Milestone 7, exploratory and in-sample: seeds 1-10", "",
        "**Everything here is exploratory and in-sample.** The rules were tuned on seeds 1-10, the variants were "
        "chosen after the held-out result was known, and nothing carries a mark. It cannot change the result in "
        "[`M7_RESULTS.md`](M7_RESULTS.md). All data is synthetic. `rules_v2`, unchanged; 10 datasets per family; "
        "95% bootstrap intervals over datasets. Numbers: [`m7/exploratory.json`](m7/exploratory.json).", "",
        "## Each `v2` ingredient switched on alone", "",
    ]
    rows = []
    for name, block in numbers["ingredients"].items():
        rows.append([
            f"`{name}`", block["what"],
            _cell(block, "healthy/false_per_100_cells_week", interval=True),
            _cell(block, "low/precision", 3, interval=True),
            _cell(block, "low/false_per_100_cells_week"),
        ])
    lines += _table(["Variant", "Switched on", "Healthy false episodes /100 cells/week", "Low-density precision",
                     "Low-density false episodes"], rows)
    lines += [
        "A single ingredient is added to the first simulator. Effects need not add up: ingredients can matter only "
        "together. `ar1` alone uses Gaussian innovations; with `t_noise` also on they are Student-t, as in `v2`.", "",
        "## Stress tests and ablations", "",
    ]
    rows = []
    for name, block in numbers["stress"].items():
        rows.append([
            f"`{name}`", block["what"],
            _cell(block, "healthy/false_per_100_cells_week"),
            _cell(block, "mixed/false_per_100_cells_week"),
            _cell(block, "mixed/precision", 3),
            _cell(block, "mixed/precision_at_10", 3),
        ])
    lines += _table(["Variant", "Change", "Healthy false", "Mixed false", "Mixed precision", "Precision@10"], rows)
    for title, key in (("Detected", "detected"), ("Typed", "typed"), ("Median delay, hours", "delay")):
        digits = 1 if key == "delay" else 3
        rows = [[f"`{name}`"] + [_cell(block, f"mixed/{key}__{kind}", digits) for kind in KINDS]
                for name, block in numbers["stress"].items()]
        lines += [f"### {title}, per injected type (m4_mixed)", ""] + _table(["Variant", *KINDS], rows)
    lines += [
        "Drift columns cover every injected drift event. `no_part_of_day` blanks the features; the rule items "
        "that read them then take their value for a missing feature.", "",
    ]
    inland = numbers["inland_duct"]
    lines += [
        "## Inland duct", "",
        "Duct-shaped UL interference at full strength on eight inland TDD cells per dataset, on an otherwise "
        f"healthy network: {inland['events']} events, **{inland['detected']} detected, {inland['typed']} typed as "
        f"interference drift**; {inland['false_per_100_cells_week']:.2f} false episodes per 100 cells per week on "
        "the other cell-windows. The interference injected is a real uplink rise, and `rules_v2` has no static "
        "feature that tells an inland cell from a coastal one.", "",
    ]
    return "\n".join(lines).rstrip() + "\n"


def report() -> None:
    numbers = collect()
    NUMBERS.write_text(json.dumps(numbers, indent=1), encoding="utf-8", newline="\n")
    RESULTS.write_text(markdown(numbers), encoding="utf-8", newline="\n")
    print(f"wrote {RESULTS} and {NUMBERS}")


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build", "report"])
    parser.add_argument("--workers", type=int, default=6)
    args = parser.parse_args(argv)
    os.environ["PYTHONHASHSEED"] = "0"
    if args.command == "build":
        build(args.workers)
    else:
        report()


if __name__ == "__main__":
    main()
