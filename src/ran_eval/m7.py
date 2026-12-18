"""The Milestone 7 held-out evaluation (docs/M7_PROTOCOL.md).

    python -m ran_eval.m7 rehearse-a                  # arm A on seeds 1-10, writes the reference hashes
    python -m ran_eval.m7 rehearse-b                  # arm B on seeds 1-10, prints completion only
    python -m ran_eval.m7 run [--accept-incomplete]   # the one run; needs RAN_ALLOW_HELDOUT_SEEDS=1

`run` stages every dataset before it computes any metric, and writes docs/m7/heldout.json once. If
a dataset fails to build it stops without writing, so that an allowed fix can be made and the run
resumed. `--accept-incomplete` records the failed family as the run's result instead.
"""
import argparse
import contextlib
import hashlib
import importlib.metadata
import io
import json
import os
import shutil
import subprocess
import sys
import traceback
import warnings
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Set, Tuple

import numpy as np
import pandas as pd

from ran_detect.rules import load_rules, score_table
from ran_sim.seeds import ALLOW_ENV, HELD_OUT_SEEDS

from . import build, detection, m5b, publish
from . import detection_m5b as marks_m5b

# Git object ids at commit bce4b66, from section 2 of the protocol.
FROZEN = {
    "src/ran_detect": "b008edc0dfd649c7521b55aabbfabfd381367f1d",
    "config/rules_v2.yaml": "118710310fffc6d5a4edca32e95909a01da27064",
    "config/rules_v1.yaml": "549e1356b821bbf2534e828eb35c939599f936aa",
    "config/baseline.yaml": "0a8e3a36b238a7e5ee8080d3061ed982051a85d6",
    "config/features.yaml": "2e2b3851c2b10718f8b0923f7d813429d9325c3b",
    "config/topology.yaml": "6c56ba3eb28d64259e8e27940e180a495c215816",
    "config/scenarios/m4_mixed.yaml": "e6b7f63568aeeb0ebc9abf720e27665cfda30e16",
    "config/scenarios/m5b_nr.yaml": "7b71ae5f9e699e89b3692ed696e6df9581a8d98f",
    "config/scenarios/m5_healthy.yaml": "be8d07096e8b84a7e94e5128c938f51282e15c25",
    "config/scenarios/m5_low.yaml": "ffa053c103c2a8afdb2f8be59d3db647120c0692",
    "src/ran_eval/build.py": "6505530270f3f7e9cf7dbc1437e2f641ec0dfe8e",
    "src/ran_eval/feature_dataset.py": "f8ac591d8eccd25e3143c204a5046e0e020c21ce",
    "src/ran_eval/detection.py": "4a747fdc5d1e9df4970ecf3090a755bab8705bf7",
    "src/ran_eval/detection_m5b.py": "d90b124676dd627bdf681d42c792056359415eaf",
    "src/ran_eval/m5b.py": "67257d82e2307e1fe6fbff0794952ca394cb100c",
}
# Fixed by the run commit rather than by bce4b66.
ADDED = ["src/ran_sim", "config/scenarios/m7"]
ARMS = ("a", "b")
# Scenario family -> the prefix of its marks.
FAMILIES = {"m4_mixed": "mixed", "m5b_nr": "nr", "m5_healthy": "healthy", "m5_low": "low"}
RULES = ("rules_v2", "rules_v1")

Builder = Callable[[str, int], Tuple[pd.DataFrame, pd.DataFrame]]
Stats = Dict[str, np.ndarray]


class StagingError(RuntimeError):
    pass


class IncompleteRunError(RuntimeError):
    pass


def scenario_path(arm: str, family: str) -> Path:
    return Path("config/scenarios/m7") / arm / f"{family}.yaml"


# --- frozen files ---

def _git(*args: str) -> str:
    return subprocess.check_output(["git", *args], text=True).strip()


def identity() -> Dict[str, str]:
    """Object ids of everything a staged dataset depends on, as committed."""
    return {path: _git("rev-parse", f"HEAD:{path}") for path in [*FROZEN, *ADDED]}


def frozen_differences() -> List[str]:
    """Frozen paths that differ from the protocol, in HEAD or in the working tree."""
    return [
        path for path, expected in FROZEN.items()
        if _git("rev-parse", f"HEAD:{path}") != expected or _git("status", "--porcelain", "--", path)
    ]


# --- staging ---

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_csv(frame: pd.DataFrame) -> str:
    return _sha256(frame.to_csv(index=False, lineterminator="\n").encode("utf-8"))


def _default_builder(path: str, seed: int) -> Tuple[pd.DataFrame, pd.DataFrame]:
    table, truth, _ = build._build(path, seed)
    return table, truth


def _folder(staging: Path, arm: str, family: str, seed: int) -> Path:
    return Path(staging) / arm / family / f"seed{seed}"


def stage_dataset(
    staging: Path, arm: str, family: str, seed: int, ids: Mapping[str, str],
    builder: Optional[Builder] = None,
) -> str:
    """Build one dataset and write it once. "kept" if it was already there under the same ids."""
    final = _folder(staging, arm, family, seed)
    if final.exists():
        manifest = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
        if manifest["ids"] != dict(ids):
            raise StagingError(f"{final} was staged under different frozen ids; it is not resumed")
        for name, expected in manifest["sha256"].items():
            if _sha256((final / name).read_bytes()) != expected:
                raise StagingError(f"{final / name} does not match its recorded sha256")
        return "kept"
    table, truth = (builder or _default_builder)(str(scenario_path(arm, family)), seed)
    temporary = final.with_name(f".{final.name}.{os.getpid()}")
    shutil.rmtree(temporary, ignore_errors=True)  # an unfinished write of this process
    temporary.mkdir(parents=True)
    table.to_pickle(temporary / "features.pkl")
    truth.to_pickle(temporary / "truth.pkl")
    hashes = {name: _sha256((temporary / name).read_bytes()) for name in ("features.pkl", "truth.pkl")}
    manifest = {"ids": dict(ids), "commit": _git("rev-parse", "HEAD"), "sha256": hashes}
    (temporary / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    temporary.rename(final)
    return "built"


def load_staged(staging: Path, arm: str, family: str, seed: int) -> Tuple[pd.DataFrame, pd.DataFrame]:
    folder = _folder(staging, arm, family, seed)
    return pd.read_pickle(folder / "features.pkl"), pd.read_pickle(folder / "truth.pkl")


def _stage_all(
    staging: Path, seeds: Sequence[int], ids: Mapping[str, str], workers: int,
    builder: Optional[Builder], arms: Sequence[str] = ARMS,
) -> Dict[str, Dict[str, str]]:
    """Stage every dataset. Returns, per arm, the families with a failure and its traceback."""
    jobs = [(arm, family, seed) for arm in arms for family in FAMILIES for seed in seeds]
    failed: Dict[str, Dict[str, str]] = {arm: {} for arm in arms}

    def note(job: Tuple[str, str, int], done: int, error: Optional[BaseException]) -> None:
        arm, family, seed = job
        if error is not None:
            failed[arm][family] = "".join(traceback.format_exception(error))
        state = "staged" if error is None else "FAILED"
        print(f"  {done}/{len(jobs)} arm {arm} {family} seed {seed} {state}", file=sys.stderr, flush=True)

    if workers == 1:
        for done, job in enumerate(jobs, 1):
            try:
                stage_dataset(staging, *job, ids, builder)
                note(job, done, None)
            except StagingError:
                raise
            except Exception as error:  # recorded; the other datasets are still staged
                note(job, done, error)
        return failed
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"
    with ProcessPoolExecutor(workers) as pool:
        futures = {pool.submit(stage_dataset, staging, *job, ids, builder): job for job in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            failure = future.exception()
            if isinstance(failure, StagingError):
                raise failure
            note(futures[future], done, failure)
    return failed


# --- statistics that combine over datasets, for the bootstrap ---

def _statistics() -> Dict[str, Tuple[str, ...]]:
    out: Dict[str, Tuple[str, ...]] = {}
    for part in ("healthy", "low", "mixed"):
        out[f"{part}/false_per_100_cells_week"] = ("false_rate", f"{part}/false", f"{part}/false_windows")
    out["healthy/false_per_100_cells_week_nr"] = ("false_rate", "healthy/false_nr", "healthy/false_windows_nr")
    for part in ("low", "mixed"):
        out[f"{part}/precision"] = ("precision", f"{part}/true", f"{part}/false")
    medians = ["mixed/delay__interference_drift", "mixed/time_to_worklist__interference_drift"]
    means = ["mixed/detected__drift_2db", "mixed/typed__drift_4db", "mixed/precision_at_10", "mixed/stadium_kept_off"]
    for name in ("step_change", "coverage_hole", "handover_cluster", "congestion"):
        means += [f"mixed/detected__{name}", f"mixed/typed__{name}"]
        medians += [f"mixed/delay__{name}", f"mixed/time_to_worklist__{name}"]
    for name in ("duct", "coverage_hole"):
        means += [f"nr/detected__{name}", f"nr/typed__{name}"]
        medians.append(f"nr/delay__{name}")
    out.update({key: ("mean", key) for key in means})
    out.update({key: ("median", key) for key in medians})
    out["mixed/holiday_share"] = ("ratio", "mixed/holiday_hit", "mixed/holiday_total")
    for key in ("cosited_linked", "anchor_listed", "fdd_listed", "decoys_typed"):
        out[f"nr/{key}"] = ("ratio", f"nr/{key}_hit", f"nr/{key}_total")
    return out


# Every mark except the placebo and the routine PCI count, which get no interval.
STATISTICS = _statistics()


def combine(parts: Sequence[Stats]) -> Dict[str, float]:
    """Mark values pooled over datasets, from their per-dataset statistics."""
    def joined(key: str) -> np.ndarray:
        return np.concatenate([p[key] for p in parts if key in p])

    present = {key for p in parts for key in p}
    out: Dict[str, float] = {}
    for metric, (kind, *keys) in STATISTICS.items():
        if not set(keys) <= present:
            continue
        if kind in ("mean", "median"):
            x = joined(keys[0])
            out[metric] = float(getattr(np, kind)(x)) if len(x) else float("nan")
            continue
        top, bottom = float(joined(keys[0]).sum()), float(joined(keys[1]).sum())
        if kind == "precision":
            out[metric] = top / (top + bottom) if top + bottom else 0.0
        elif kind == "false_rate":
            out[metric] = 100 * top / (bottom / detection.WINDOWS_PER_WEEK) if bottom else float("nan")
        else:
            out[metric] = top / bottom if bottom else float("nan")
    return out


def bootstrap(parts: Sequence[Stats], *, n: int = 1000, seed: int = 0) -> Dict[str, Tuple[float, float]]:
    """95% intervals from resampling datasets with replacement, percentiles without interpolation."""
    rng = np.random.default_rng(seed)
    draws: Dict[str, List[float]] = {}
    for _ in range(n):
        picked = [parts[i] for i in rng.integers(0, len(parts), len(parts))]
        for metric, value in combine(picked).items():
            draws.setdefault(metric, []).append(value)
    out = {}
    for metric, values in draws.items():
        ordered = np.sort(np.asarray(values)[~np.isnan(values)])
        if len(ordered):
            low, high = int(0.025 * (len(ordered) - 1)), int(np.ceil(0.975 * (len(ordered) - 1)))
            out[metric] = (float(ordered[low]), float(ordered[high]))
    return out


def dataset_stats(family: str, scored: pd.DataFrame, truth: pd.DataFrame, seed: int) -> Stats:
    """One dataset's share of every mark of its family."""
    part = FAMILIES[family]
    out: Dict[str, Any] = {}
    if family == "m5b_nr":
        on_nr = truth["cell_names"].map(lambda names: names[0].startswith("5G_"))
        for key, kind in (("duct", "interference_drift"), ("coverage_hole", "coverage_hole")):
            outcomes = detection.event_outcomes(scored, truth[on_nr & (truth["scenario_type"] == kind)])
            if len(outcomes):
                out[f"nr/detected__{key}"] = outcomes["detected"]
                out[f"nr/typed__{key}"] = outcomes["typed"]
                out[f"nr/delay__{key}"] = outcomes["delay_h"]
        cells = m5b._cells([seed])
        decoys = marks_m5b.decoys_typed(scored, truth)
        pairs = {
            "cosited_linked": marks_m5b.cosited_pairs(scored, truth),
            "anchor_listed": marks_m5b.anchors_listed(scored, truth, cells),
            "fdd_listed": marks_m5b.fdd_at_ducted_sites(scored, truth, cells),
            "decoys_typed": (sum(h for h, _ in decoys.values()), sum(t for _, t in decoys.values())),
        }
        for key, (hit, total) in pairs.items():
            out[f"nr/{key}_hit"], out[f"nr/{key}_total"] = [hit], [total]
    else:
        classes = detection.window_classes(scored, truth)
        listed = detection.episodes(scored, truth)
        false = listed[listed["kind"] == "false"]
        out[f"{part}/true"] = [int((listed["kind"] == "true").sum())]
        out[f"{part}/false"] = [len(false)]
        out[f"{part}/false_windows"] = [int((classes == "false").sum())]
        if family == "m5_healthy":
            out["healthy/false_nr"] = [int((false["tech"] == "nr").sum())]
            out["healthy/false_windows_nr"] = [int(((classes == "false") & (scored["tech"] == "nr")).sum())]
    if family == "m4_mixed":
        outcomes = detection.event_outcomes(scored, truth)
        to_worklist = marks_m5b.time_to_worklist(scored, truth)
        for name in ("step_change", "coverage_hole", "handover_cluster", "congestion", "interference_drift"):
            of_type = (outcomes["scenario_type"] == name).to_numpy()
            out[f"mixed/detected__{name}"] = outcomes.loc[of_type, "detected"]
            out[f"mixed/typed__{name}"] = outcomes.loc[of_type, "typed"]
            out[f"mixed/delay__{name}"] = outcomes.loc[of_type, "delay_h"]
            out[f"mixed/time_to_worklist__{name}"] = to_worklist[of_type]
        drift = outcomes[outcomes["scenario_type"] == "interference_drift"]
        effective = drift["injected_severity"] * marks_m5b.DRIFT_DB_PER_SEVERITY
        out["mixed/detected__drift_2db"] = drift.loc[effective >= 2, "detected"]
        out["mixed/typed__drift_4db"] = drift.loc[effective >= 4, "typed"]
        out["mixed/stadium_kept_off"] = outcomes.loc[outcomes["scenario_type"] == "stadium_spike", "kept_off"]
        out["mixed/precision_at_10"] = [detection.precision_at_10(scored, truth)]
        hit, total = detection.holiday_counts(scored, truth)
        out["mixed/holiday_hit"], out["mixed/holiday_total"] = [hit], [total]
    return {key: np.asarray(value, dtype=float) for key, value in out.items()}


# --- evaluation of staged datasets ---

def _family_values(
    family: str, features: pd.DataFrame, truth: pd.DataFrame, rules: Any, seeds: Sequence[int]
) -> Tuple[Dict[str, float], Dict[str, Any]]:
    """Point estimates, by the frozen functions, on the pooled datasets (as ran_eval.m5b does)."""
    if family == "m4_mixed":
        return m5b.evaluate_mixed(features, truth, rules)
    if family == "m5b_nr":
        return m5b.evaluate_nr(features, truth, rules, m5b._cells(seeds))
    scored = score_table(features, rules)
    values = detection.worklist_metrics(scored, truth)
    values.update(marks_m5b.off_worklist_false_rates(scored, truth))
    details: Dict[str, Any] = {}
    if family == "m5_healthy":
        changed, tested = marks_m5b.routine_pci_changes(features, rules)
        values["routine_pci_changes"] = float(changed)
        details["routine_pci_cell_windows_tested"] = tested
    return values, details


def _reported(scored: pd.DataFrame, truth: pd.DataFrame, report_score: float, family: str) -> Dict[str, Any]:
    """Quantities the protocol reports without marks."""
    listed = scored[detection.on_worklist(scored)]
    top = listed[detection.SCORE_COLUMNS].max(axis=1)
    out: Dict[str, Any] = {
        "worklist_rows": int(len(listed)),
        "worklist_rows_matching_no_type": int((top < report_score).sum()),
        "calibration": publish.calibration(scored, truth),
    }
    if len(truth):
        out["events"] = publish.event_rows("m7", scored, truth, family)
    return out


def evaluate(staging: Path, arm: str, families: Sequence[str], seeds: Sequence[int]) -> Dict[str, Any]:
    result: Dict[str, Any] = {name: {"values": {}, "details": {}, "reported": {}} for name in RULES}
    intervals: Dict[str, Tuple[float, float]] = {}
    mismatches: List[str] = []
    for family in families:
        part = FAMILIES[family]
        loaded = [load_staged(staging, arm, family, seed) for seed in seeds]
        features = pd.concat([f for f, _ in loaded], ignore_index=True)
        truths = [t for _, t in loaded if len(t)]
        truth = pd.concat(truths, ignore_index=True) if truths else pd.DataFrame()
        for name in RULES:
            rules = load_rules(f"config/{name}.yaml", static_features=False)
            values, details = _family_values(family, features, truth, rules, seeds)
            result[name]["values"].update({f"{part}/{k}": v for k, v in values.items()})
            result[name]["details"][part] = details
            scored = score_table(features, rules)
            result[name]["reported"][part] = _reported(scored, truth, rules.evidence.report_score, family)
            if name != "rules_v2":
                continue
            parts = [
                dataset_stats(family, scored[scored["seed"] == seed],
                              truth[truth["seed"] == seed] if len(truth) else truth, seed)
                for seed in seeds
            ]
            intervals.update(bootstrap(parts))
            for metric, value in combine(parts).items():
                if not np.isclose(value, result[name]["values"].get(metric, np.nan), equal_nan=True):
                    mismatches.append(metric)
    present = {FAMILIES[f] for f in families}
    result["marks"] = mark_table(result["rules_v2"]["values"], intervals, present)
    result["intervals"] = intervals
    result["interval_statistic_mismatches"] = mismatches
    return result


def mark_table(
    values: Mapping[str, float], intervals: Mapping[str, Tuple[float, float]], present: Set[str]
) -> List[Dict[str, Any]]:
    """The 41 marks with result and interval. A family that did not complete is not obtained."""
    rows = []
    for row in marks_m5b.check_marks(values).to_dict("records"):
        metric = str(row["metric"])
        obtained = metric.split("/")[0] in present
        interval = intervals.get(metric)
        threshold = marks_m5b.MARKS[metric].threshold
        passes = obtained and bool(row["passes"])
        rows.append({
            **row, "passes": passes,
            "result": ("pass" if passes else "miss") if obtained else "not obtained",
            "interval": list(interval) if interval else None,
            "narrow": bool(interval and interval[0] <= threshold <= interval[1]),
        })
    return rows


# --- the run ---

def run_heldout(
    out: Path, staging: Path, *, seeds: Sequence[int], ids: Mapping[str, str], workers: int,
    builder: Optional[Builder] = None, evaluate: Callable[..., Dict[str, Any]] = evaluate,
    accept_incomplete: bool = False,
) -> None:
    """Stage all datasets of both arms, then evaluate and write `out` once."""
    out = Path(out)
    if out.exists():
        raise StagingError(f"{out} exists; the run happens once")
    failed = _stage_all(staging, seeds, ids, workers, builder)
    if any(failed.values()) and not accept_incomplete:
        lines = [f"arm {a} {family}:\n{text}" for a, families in failed.items() for family, text in families.items()]
        raise IncompleteRunError("datasets failed to build; nothing was computed or written\n" + "\n".join(lines))
    arms = {}
    for arm in ARMS:
        families = [f for f in FAMILIES if f not in failed[arm]]
        arms[arm] = {**evaluate(staging, arm, families, seeds), "not_completed": failed[arm]}
    packages = {d.metadata["Name"]: d.version for d in importlib.metadata.distributions()}
    result = {
        "seeds": list(seeds), "commit": _git("rev-parse", "HEAD"), "identity": dict(ids),
        "packages": dict(sorted(packages.items())), "arms": arms,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=1, default=float), encoding="utf-8")
    temporary.rename(out)


# --- rehearsals ---

def rehearse_b_one(family: str, seed: int) -> None:
    """Run the whole arm B pipeline on one dataset, in memory."""
    features, truth = _default_builder(str(scenario_path("b", family)), seed)
    for name in RULES:
        rules = load_rules(f"config/{name}.yaml", static_features=False)
        _family_values(family, features, truth, rules, [seed])
        scored = score_table(features, rules)
        _reported(scored, truth, rules.evidence.report_score, family)
        combine([dataset_stats(family, scored, truth, seed)])


def _quietly(family: str, seed: int) -> None:
    # Nothing a stage prints or warns may show a number computed on `v2`.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            rehearse_b_one(family, seed)


def rehearse_b(seeds: Sequence[int], workers: int) -> None:
    jobs = [(family, seed) for family in FAMILIES for seed in seeds]
    if workers == 1:
        for job in jobs:
            _quietly(*job)
    else:
        with ProcessPoolExecutor(workers) as pool:
            for future in as_completed([pool.submit(_quietly, *j) for j in jobs]):
                future.result()
    print("completed")


def reference_hashes(staging: Path, seeds: Sequence[int], result: Mapping[str, Any]) -> List[str]:
    """One line per arm A output: sha256 and name."""
    lines = []
    for family in FAMILIES:
        for seed in seeds:
            features, truth = load_staged(staging, "a", family, seed)
            tables = {"features": features, "truth": truth}
            for name in RULES:
                scored = score_table(features, load_rules(f"config/{name}.yaml", static_features=False))
                tables[f"scored_{name}"] = scored
                if len(truth):
                    tables[f"events_{name}"] = pd.DataFrame(publish.event_rows("m7", scored, truth, family))
            lines += [f"{sha256_csv(t)}  {family}/seed{seed}/{kind}.csv" for kind, t in tables.items()]
    for name in RULES:
        metrics = json.dumps(result[name]["values"], sort_keys=True, default=float)
        lines.append(f"{_sha256(metrics.encode('utf-8'))}  metrics/{name}.json")
    return lines


def rehearse_a(out: Path, staging: Path, seeds: Sequence[int], workers: int) -> None:
    ids = identity()
    failed = _stage_all(staging, seeds, ids, workers, None, arms=("a",))
    if failed["a"]:
        raise IncompleteRunError("\n".join(failed["a"].values()))
    result = evaluate(staging, "a", list(FAMILIES), seeds)
    committed = json.loads(Path("docs/m5b/tune.json").read_text(encoding="utf-8"))
    differing = [
        f"{name}: {metric}" for name in RULES for metric, value in committed[name]["values"].items()
        if not np.isclose(value, result[name]["values"].get(metric, np.nan), equal_nan=True, rtol=0, atol=1e-12)
    ]
    out.mkdir(parents=True, exist_ok=True)
    summary = {
        "seeds": list(seeds), "commit": _git("rev-parse", "HEAD"), "identity": ids,
        "marks": result["marks"], "values": {n: result[n]["values"] for n in RULES},
        "differs_from_m5b_tune": differing,
        "interval_statistic_mismatches": result["interval_statistic_mismatches"],
    }
    (out / "rehearsal_a.json").write_text(json.dumps(summary, indent=1, default=float), encoding="utf-8")
    text = "\n".join(reference_hashes(staging, seeds, result)) + "\n"
    (out / "reference_sha256.txt").write_text(text, encoding="utf-8", newline="\n")
    passed = sum(r["passes"] for r in result["marks"])
    print(f"arm A on seeds {seeds[0]}-{seeds[-1]}: {passed} of {len(result['marks'])} marks pass")
    print(f"differs from docs/m5b/tune.json: {differing or 'nothing'}")
    print(f"interval statistic mismatches: {result['interval_statistic_mismatches'] or 'none'}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["rehearse-a", "rehearse-b", "run"])
    parser.add_argument("--out", type=Path, default=Path("docs/m7"))
    parser.add_argument("--staging", type=Path)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--accept-incomplete", action="store_true")
    args = parser.parse_args()
    os.environ["PYTHONHASHSEED"] = "0"  # for the worker processes
    if args.command == "rehearse-b":
        rehearse_b(range(1, 11), args.workers)
        return
    if args.command == "rehearse-a":
        rehearse_a(args.out, args.staging or Path("results/m7/rehearsal"), range(1, 11), args.workers)
        return
    if os.environ.get(ALLOW_ENV) != "1":
        sys.exit(f"error: the held-out run needs {ALLOW_ENV}=1")
    differing = frozen_differences()
    if differing:
        sys.exit(f"error: frozen files differ from the protocol: {differing}")
    dirty = _git("status", "--porcelain", "--", "src", "config", "docs/M7_PROTOCOL.md")
    if dirty:
        sys.exit(f"error: the run needs a clean tree; uncommitted:\n{dirty}")
    out = args.out / "heldout.json"
    run_heldout(out, args.staging or Path("results/m7/staging"), seeds=list(HELD_OUT_SEEDS),
                ids=identity(), workers=args.workers, accept_incomplete=args.accept_incomplete)
    for arm, block in json.loads(out.read_text(encoding="utf-8"))["arms"].items():
        passed = sum(r["passes"] for r in block["marks"])
        print(f"arm {arm.upper()}: {passed} of {len(block['marks'])} marks pass")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
