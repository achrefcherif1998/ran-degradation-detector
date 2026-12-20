"""The Milestone 8 validation run (docs/M8_PROTOCOL.md).

    python -m ran_eval.m8 rehearse [--workers 8]            # seeds 1-10, all three arms
    python -m ran_eval.m8 run [--workers N] [--accept-incomplete]   # the one run; needs RAN_ALLOW_M8_SEEDS=1
    python -m ran_eval.m8 freeze-record --commit HASH        # docs/m8/freeze.json

`run` stages every dataset before it computes any metric and writes docs/m8/validate.json once. It
may be stopped and started again: a finished dataset is kept if the frozen ids are the same. If a
dataset fails to build it stops without writing; `--accept-incomplete` records the family as the
run's result instead.
"""
import argparse
import ctypes
import importlib.metadata
import json
import logging
import math
import os
import shutil
import sys
import threading
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from ran_detect.features import build_feature_table
from ran_detect.rules import RulesConfig, load_rules, score_table
from ran_sim.scenarios import ScenarioFile
from ran_sim.seeds import M8_ENV, M8_SEEDS

from . import detection, m7, m8_tune, publish
from .feature_dataset import build_inputs

LOG = logging.getLogger(__name__)
ARMS = ("a", "a_counted", "b")
FAMILIES = m7.FAMILIES
RULES = ("rules_v2", "rules_v3")
TUNING_SEEDS = range(1, 11)
FREEZE = Path("docs/m8/freeze.json")
TUNE = Path("docs/m8/tune.json")
M7_HELDOUT = Path("docs/m7/heldout.json")
# Everything a staged dataset or a computed number depends on (protocol section 6).
FROZEN_PATHS = [
    "src/ran_detect", "src/ran_detect/guard.py", "src/ran_sim",
    "config/rules_v3.yaml", "config/rules_v2.yaml", "config/baseline.yaml", "config/features.yaml",
    "config/topology.yaml", "config/cooper_sha256.txt", "config/scenarios/m7",
    "config/scenarios/m4_mixed.yaml", "config/scenarios/m5b_nr.yaml",
    "config/scenarios/m5_healthy.yaml", "config/scenarios/m5_low.yaml",
    "src/ran_eval/build.py", "src/ran_eval/feature_dataset.py", "src/ran_eval/detection.py",
    "src/ran_eval/detection_m5b.py", "src/ran_eval/separation.py", "src/ran_eval/m5b.py",
    "src/ran_eval/m7.py", "src/ran_eval/m7_report.py", "src/ran_eval/publish.py", "src/ran_eval/m8_tune.py", "src/ran_eval/m8.py",
    "src/ran_eval/m8_report.py", "src/ran_eval/cooper.py", "src/ran_eval/cooper_download.py",
    "docs/M8_PROTOCOL.md",
]
STAGED = ("features_v2.pkl", "features_v3.pkl", "truth.pkl", "users.pkl")
RENAME_TRIES, RENAME_WAIT_S = 5, 2.0
RESERVE_BYTES = 4 * 1024**3
THREAD_VARIABLES = ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS")

# Features with the guard off, with it on, ground truth, and mean users per cell.
Built = Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.Series]
Builder = Callable[[str, str, int], Built]
Job = Tuple[str, str, int]


def jobs(seeds: Sequence[int]) -> List[Job]:
    return [(arm, family, seed) for arm in ARMS for family in FAMILIES for seed in seeds]


def spec_for(arm: str, family: str, seed: int) -> ScenarioFile:
    return m8_tune.spec_for(arm, family, seed)


# --- memory ---

class _Counters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_uint32), ("faults", ctypes.c_uint32)] + [
        (name, ctypes.c_size_t) for name in (
            "peak_working_set", "working_set", "peak_paged", "paged", "peak_nonpaged", "nonpaged",
            "pagefile", "peak_pagefile",
        )
    ]


class _Status(ctypes.Structure):
    _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
        (name, ctypes.c_uint64) for name in (
            "total", "available", "total_page", "available_page", "total_virtual", "available_virtual", "extended",
        )
    ]


def peak_memory() -> Dict[str, int]:
    """Peak bytes of this process so far: physical (working set) and committed."""
    if sys.platform == "win32":
        kernel, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32]
        counters = _Counters(cb=ctypes.sizeof(_Counters))
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise OSError("GetProcessMemoryInfo failed")
        return {"working_set": int(counters.peak_working_set), "commit": int(counters.peak_pagefile)}
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    return {"working_set": int(peak), "commit": int(peak)}


def memory_status() -> Tuple[int, int]:
    """Physical memory of the machine, total and available."""
    if sys.platform == "win32":
        status = _Status(length=ctypes.sizeof(_Status))
        if not ctypes.WinDLL("kernel32").GlobalMemoryStatusEx(ctypes.byref(status)):
            raise OSError("GlobalMemoryStatusEx failed")
        return int(status.total), int(status.available)
    lines = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
    return tuple(int(lines[k].split()[0]) * 1024 for k in ("MemTotal", "MemAvailable"))  # type: ignore[return-value]


def safe_workers(total: int, used_before: int, peak: int) -> int:
    """8 workers only if 8 peaks fit next to what else is running, with a 4 GB reserve."""
    return 8 if used_before + 8 * peak + RESERVE_BYTES <= total else 6


class MemoryWatch:
    """The lowest available physical memory seen while the block ran."""

    def __init__(self, seconds: float = 5.0) -> None:
        self.total, self.before = memory_status()
        self.lowest = self.before
        self._seconds = seconds
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._sample, daemon=True)

    def _sample(self) -> None:
        while not self._stop.wait(self._seconds):
            self.lowest = min(self.lowest, memory_status()[1])

    def __enter__(self) -> "MemoryWatch":
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join()


# --- staging ---

def build_dataset(arm: str, family: str, seed: int) -> Built:
    spec = spec_for(arm, family, seed)
    inputs, truth = build_inputs(spec)
    if len(truth):
        truth.insert(0, "seed", seed)
        for column in ("start", "end"):
            truth[column] = pd.to_datetime(truth[column], utc=True).dt.tz_localize(None)
    start = pd.Timestamp(spec.dataset.start)
    tables = []
    for guard in (False, True):
        table = build_feature_table(inputs, start, volume_guard=guard)
        table.insert(0, "seed", seed)
        tables.append(table)
    frames = pd.concat(inputs.kpis.values(), ignore_index=True)
    users = frames["rrc_users_avg"].where(frames["rrc_users_avg"] >= 0)
    return tables[0], tables[1], truth, users.groupby(frames["cell_name"]).mean()


def _folder(staging: Path, arm: str, family: str, seed: int) -> Path:
    return Path(staging) / arm / family / f"seed{seed}"


def _rename(source: Path, target: Path) -> None:
    """Rename a finished dataset into place; Windows sometimes refuses the first attempt."""
    for attempt in range(1, RENAME_TRIES):
        try:
            source.rename(target)
            return
        except PermissionError as error:
            LOG.warning("rename of %s refused (attempt %d), retrying: %s", source, attempt, error)
            time.sleep(RENAME_WAIT_S)
    source.rename(target)


def stage_dataset(
    staging: Path, arm: str, family: str, seed: int, ids: Mapping[str, str], builder: Optional[Builder] = None
) -> str:
    """Build one dataset and write it once. "kept" if it was already there under the same ids."""
    final = _folder(staging, arm, family, seed)
    if final.exists():
        manifest = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
        if manifest["ids"] != dict(ids):
            raise m7.StagingError(f"{final} was staged under different frozen ids; it is not resumed")
        for name, expected in manifest["sha256"].items():
            if m7._sha256((final / name).read_bytes()) != expected:
                raise m7.StagingError(f"{final / name} does not match its recorded sha256")
        return "kept"
    began = time.perf_counter()
    built = (builder or build_dataset)(arm, family, seed)
    temporary = final.with_name(f".{final.name}.{os.getpid()}")
    shutil.rmtree(temporary, ignore_errors=True)  # an unfinished write of this process
    temporary.mkdir(parents=True)
    for name, data in zip(STAGED, built, strict=True):
        data.to_pickle(temporary / name)
    manifest = {
        "ids": dict(ids), "commit": m7._git("rev-parse", "HEAD"),
        "sha256": {name: m7._sha256((temporary / name).read_bytes()) for name in STAGED},
        "peak_bytes": peak_memory(), "seconds": round(time.perf_counter() - began, 1),
    }
    (temporary / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    _rename(temporary, final)
    return "built"


def load_staged(staging: Path, arm: str, family: str, seed: int) -> Built:
    folder = _folder(staging, arm, family, seed)
    v2, v3, truth, users = (pd.read_pickle(folder / name) for name in STAGED)
    return v2, v3, truth, users


def _stage_all(
    staging: Path, seeds: Sequence[int], ids: Mapping[str, str], workers: int, builder: Optional[Builder]
) -> Dict[str, Dict[str, str]]:
    """Stage every dataset. Returns, per arm, the families with a failure and its traceback."""
    wanted = jobs(seeds)
    failed: Dict[str, Dict[str, str]] = {arm: {} for arm in ARMS}

    def note(job: Job, done: int, error: Optional[BaseException]) -> None:
        arm, family, seed = job
        if error is not None:
            failed[arm][family] = "".join(traceback.format_exception(error))
        state = "staged" if error is None else "FAILED"
        stamp = time.strftime("%m-%d %H:%M:%S")
        print(f"{stamp} {done}/{len(wanted)} arm {arm} {family} seed {seed} {state}", file=sys.stderr, flush=True)

    if workers == 1:
        for done, job in enumerate(wanted, 1):
            try:
                stage_dataset(staging, *job, ids, builder)
                note(job, done, None)
            except m7.StagingError:
                raise
            except Exception as error:  # recorded; the other datasets are still staged
                note(job, done, error)
        return failed
    for name in THREAD_VARIABLES:
        os.environ[name] = "1"
    with ProcessPoolExecutor(workers) as pool:
        futures = {pool.submit(stage_dataset, staging, *job, ids, builder): job for job in wanted}
        for done, future in enumerate(as_completed(futures), 1):
            failure = future.exception()
            if isinstance(failure, m7.StagingError):
                raise failure
            note(futures[future], done, failure)
    return failed


def check_same_truth(staging: Path, families: Mapping[str, Sequence[str]], seeds: Sequence[int]) -> None:
    """A-counted must hold the same events as arm A."""
    for family in set(families["a"]) & set(families["a_counted"]):
        for seed in seeds:
            plain, counted = (load_staged(staging, arm, family, seed)[2] for arm in ("a", "a_counted"))
            if not plain.astype(str).equals(counted.astype(str)):
                raise m7.StagingError(f"arm A-counted has another ground truth than arm A: {family} seed {seed}")


# --- A1, A2 and the delay tail ---

def a1_check(pairs: Mapping[Tuple[str, int], Tuple[pd.DataFrame, pd.DataFrame]], expected: int) -> Dict[str, Any]:
    """A1: the two rule sets' scored tables are equal on every arm A dataset."""
    differing = [f"{family} seed {seed}" for (family, seed), (v2, v3) in pairs.items() if not v2.equals(v3)]
    return {"datasets": len(pairs), "expected": expected, "differing": differing,
            "passes": not differing and len(pairs) == expected}


def _with_slack(metric: str, at_least: bool, value: float, data: Any) -> float:
    """The value with one event counted in its favour, for a committed interval that is a point."""
    kind = m7.STATISTICS[metric][0]
    if data is None:
        return value
    if kind == "median":
        return float(np.median(np.sort(np.asarray(data, dtype=float))[:-1]))
    if kind == "mean":
        x = np.asarray(data, dtype=float)
        one = 1.0 if at_least else -1.0
        return float((x.sum() + one) / len(x))
    top, bottom = data
    if kind == "ratio":
        return (top + (1 if at_least else -1)) / bottom
    if kind == "precision":
        return (top + 1) / (top + bottom)
    return 100 * max(top - 1, 0) / (bottom / detection.WINDOWS_PER_WEEK)


def a2_check(
    rows: Sequence[Mapping[str, Any]], committed: Sequence[Mapping[str, Any]], stats: Mapping[str, Any]
) -> Dict[str, Any]:
    """A2: arm A against the committed Milestone 7 arm A marks."""
    now = {r["metric"]: r for r in rows}
    failures = []
    for old in committed:
        metric, got = old["metric"], now[old["metric"]]
        why = None
        if old["passes"] and not got["passes"]:
            why = "passed before, misses now"
        elif old["interval"] is None:
            why = None if got["passes"] else "has no interval and misses"
        else:
            at_least = detection_marks()[metric].at_least
            low, high = (float(x) for x in old["interval"])
            value = float(got["value"])
            if low == high:
                value = _with_slack(metric, at_least, value, stats.get(metric))
            if math.isnan(value) or (value < low if at_least else value > high):
                why = "worse than the committed interval"
        if why:
            failures.append({"metric": metric, "why": why, "value": got["value"], "committed": old["interval"]})
    return {"passes": not failures, "failures": failures}


def detection_marks() -> Mapping[str, Any]:
    from .detection_m5b import MARKS

    return MARKS


def _nearest_rank(values: pd.Series, q: float) -> float:
    ordered = np.sort(values.to_numpy(dtype=float))
    return float(ordered[max(math.ceil(q * len(ordered) - 1e-9) - 1, 0)])


def _quantiles(rows: pd.DataFrame) -> Dict[str, Any]:
    never = int(np.isinf(rows["delay_h"]).sum())
    return {"events": len(rows), "never_alerted": never, "share_never": round(never / len(rows), 4),
            "delay_median_h": _nearest_rank(rows["delay_h"], 0.5), "delay_p90_h": _nearest_rank(rows["delay_h"], 0.9)}


def handover_tail(outcomes: pd.DataFrame, truth: pd.DataFrame, users: Mapping[int, pd.Series]) -> Dict[str, Any]:
    """Delay of the handover clusters: all, and by thirds of the target cells' traffic."""
    events = truth[truth["scenario_type"] == "handover_cluster"]
    traffic = pd.Series({(e["seed"], e["scenario_id"]): users[e["seed"]].reindex(list(e["cell_names"])).mean()
                         for e in events.to_dict("records")})
    own = outcomes[outcomes["scenario_type"] == "handover_cluster"].set_index(["seed", "scenario_id"])
    band = pd.qcut(traffic, 3, labels=["low", "middle", "high"])
    out: Dict[str, Any] = {"all": _quantiles(own)}
    for name in ("low", "middle", "high"):
        out[name] = {"users_median": round(float(traffic[band == name].median()), 1),
                     **_quantiles(own.loc[band[band == name].index])}
    return out


# --- evaluation of staged datasets ---

def _concat(frames: Sequence[pd.DataFrame]) -> pd.DataFrame:
    kept = [f for f in frames if len(f)]
    return pd.concat(kept, ignore_index=True) if kept else pd.DataFrame()


def _rules() -> Dict[str, RulesConfig]:
    return {name: load_rules(f"config/{name}.yaml", static_features=False) for name in RULES}


def evaluate_arm(staging: Path, arm: str, families: Sequence[str], seeds: Sequence[int]) -> Dict[str, Any]:
    """Every number of one arm: marks, intervals, reported quantities and the paired comparisons."""
    rules = _rules()
    out: Dict[str, Any] = {name: {"values": {}, "details": {}, "reported": {}, "false_alarms": {}} for name in RULES}
    intervals: Dict[str, Dict[str, Tuple[float, float]]] = {name: {} for name in RULES}
    parts_stats: Dict[str, Dict[str, Any]] = {name: {} for name in RULES}
    scored: Dict[Tuple[str, str], pd.DataFrame] = {}
    truths: Dict[str, pd.DataFrame] = {}
    users: Dict[int, pd.Series] = {}
    pairs: Dict[Tuple[str, int], Tuple[pd.DataFrame, pd.DataFrame]] = {}
    mismatches: List[str] = []

    for family in families:
        part = FAMILIES[family]
        loaded = [load_staged(staging, arm, family, seed) for seed in seeds]
        truth = truths[part] = _concat([entry[2] for entry in loaded])
        if family == "m4_mixed":
            users = {seed: entry[3] for seed, entry in zip(seeds, loaded, strict=True)}
        for index, name in enumerate(RULES):
            features = pd.concat([entry[index] for entry in loaded], ignore_index=True)
            values, details = m7._family_values(family, features, truth, rules[name], seeds)
            block = out[name]
            block["values"].update({f"{part}/{k}": v for k, v in values.items()})
            block["details"][part] = details
            table = scored[name, part] = score_table(features, rules[name])
            block["reported"][part] = m7._reported(table, truth, rules[name].evidence.report_score, family)
            if family != "m5b_nr":
                block["false_alarms"][part] = m8_tune.false_alarms(features, truth, rules[name])
            stats = [
                m7.dataset_stats(family, table[table["seed"] == seed],
                                 truth[truth["seed"] == seed] if len(truth) else truth, seed)
                for seed in seeds
            ]
            intervals[name].update(m7.bootstrap(stats))
            for metric, value in m7.combine(stats).items():
                if not np.isclose(value, block["values"].get(metric, np.nan), equal_nan=True):
                    mismatches.append(f"{name} {metric}")
            for metric, (kind, *keys) in m7.STATISTICS.items():
                if all(any(k in s for s in stats) for k in keys):
                    joined = [np.concatenate([s[k] for s in stats if k in s]) for k in keys]
                    parts_stats[name][metric] = (
                        joined[0] if kind in ("mean", "median") else (float(joined[0].sum()), float(joined[1].sum()))
                    )
        if arm == "a":
            v2, v3 = scored["rules_v2", part], scored["rules_v3", part]
            for seed in seeds:
                pairs[family, seed] = (v2[v2["seed"] == seed], v3[v3["seed"] == seed])

    present = {FAMILIES[f] for f in families}
    for name in RULES:
        out[name]["intervals"] = intervals[name]
        out[name]["marks"] = m7.mark_table(out[name]["values"], intervals[name], present)
    out["interval_statistic_mismatches"] = mismatches
    out["families"] = sorted(families)
    if "mixed" in present:
        for name in RULES:
            outcomes = detection.event_outcomes(scored[name, "mixed"], m8_tune.events_of("m4_mixed", truths["mixed"]))
            out[name]["handover_delay"] = handover_tail(outcomes, truths["mixed"], users)
    out.update(_paired(scored, truths, present))
    if arm == "a":
        out["a1"] = a1_check(pairs, expected=len(FAMILIES) * len(seeds))
        committed = json.loads(M7_HELDOUT.read_text(encoding="utf-8"))["arms"]["a"]["marks"]
        out["a2"] = a2_check(out["rules_v3"]["marks"], committed, parts_stats["rules_v3"])
    return out


def _paired(
    scored: Mapping[Tuple[str, str], pd.DataFrame], truths: Mapping[str, pd.DataFrame], present: set
) -> Dict[str, Any]:
    """Events the two rule sets treat differently, each against the healthy twin of its cells."""
    paired: Dict[str, Any] = {}
    signal: Dict[str, Any] = {}
    for family, part in (("m4_mixed", "mixed"), ("m5b_nr", "nr")):
        if part not in present:
            continue
        events = m8_tune.events_of(family, truths[part])
        before, after = (detection.event_outcomes(scored[name, part], events) for name in RULES)
        paired[part] = m8_tune.paired_events(before, after)
        if "healthy" not in present:
            LOG.warning("no healthy family: events are not compared with their healthy twins")
            continue
        shares = [m8_tune.event_shares(scored[name, part], scored[name, "healthy"], events) for name in RULES]
        v2, v3 = shares
        columns = ["seed", "scenario_id", "scenario_type", "severity"]
        changed: Dict[str, Any] = {}
        for label, mask, listed in (("lost", (v2["listed"] > 0) & (v3["listed"] == 0), v2),
                                    ("gained", (v2["listed"] == 0) & (v3["listed"] > 0), v3)):
            rows = listed.loc[mask, [*columns, "listed", "listed_healthy"]].round(4)
            changed[label] = [{str(k): v for k, v in r.items()} for r in rows.to_dict("records")]
        means = {f"{column}_{name}": round(float(frame[column].mean()), 4)
                 for name, frame in zip(RULES, shares, strict=True) for column in ("listed", "listed_healthy")}
        signal[part] = {"events": len(events), "all_events": means, **changed}
    return {"paired_events": paired, "event_signal": signal}


def evaluate(staging: Path, families: Mapping[str, Sequence[str]], seeds: Sequence[int]) -> Dict[str, Any]:
    arms = {}
    for arm in ARMS:
        print(f"{time.strftime('%m-%d %H:%M:%S')} evaluating arm {arm}", file=sys.stderr, flush=True)
        arms[arm] = evaluate_arm(staging, arm, families[arm], seeds)
    return {"arms": arms}


# --- frozen files ---

def freeze_differences(record: Optional[Path] = None, paths: Optional[Sequence[str]] = None) -> List[str]:
    """Frozen paths that differ from the freeze record, in HEAD or in the working tree."""
    record = record or FREEZE
    if not record.exists():
        return [f"no freeze record at {record}"]
    ids = json.loads(record.read_text(encoding="utf-8"))["ids"]
    return [
        path for path in (paths or FROZEN_PATHS)
        if ids.get(path) != m7._git("rev-parse", f"HEAD:{path}") or m7._git("status", "--porcelain", "--", path)
    ]


def identity() -> Dict[str, str]:
    return {path: m7._git("rev-parse", f"HEAD:{path}") for path in FROZEN_PATHS}


def packages() -> Dict[str, str]:
    return dict(sorted((d.metadata["Name"], d.version) for d in importlib.metadata.distributions()))


def freeze_record(commit: str, out: Path) -> None:
    ids = {path: m7._git("rev-parse", f"{commit}:{path}") for path in FROZEN_PATHS}
    full = m7._git("rev-parse", f"{commit}^{{commit}}")
    record = {"freeze_commit": full, "ids": ids, "python": sys.version.split()[0], "packages": packages()}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=1), encoding="utf-8", newline="\n")


# --- the run ---

def _write_once(out: Path, result: Mapping[str, Any]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, indent=1, default=float), encoding="utf-8", newline="\n")
    temporary.rename(out)


def run_validation(
    out: Path, staging: Path, *, seeds: Sequence[int], ids: Mapping[str, str], workers: int,
    builder: Optional[Builder] = None, evaluate: Callable[..., Dict[str, Any]] = evaluate,
    accept_incomplete: bool = False,
) -> None:
    """Stage all datasets of the three arms, then evaluate and write `out` once."""
    out = Path(out)
    if out.exists():
        raise m7.StagingError(f"{out} exists; the run happens once")
    failed = _stage_all(staging, seeds, ids, workers, builder)
    if any(failed.values()) and not accept_incomplete:
        lines = [f"arm {a} {family}:\n{text}" for a, families in failed.items() for family, text in families.items()]
        raise m7.IncompleteRunError("datasets failed to build; nothing was computed or written\n" + "\n".join(lines))
    families = {arm: [f for f in FAMILIES if f not in failed[arm]] for arm in ARMS}
    check_same_truth(staging, families, seeds)
    result = evaluate(staging, families, seeds)
    for arm in ARMS:
        result["arms"][arm]["not_completed"] = failed[arm]
    _write_once(out, {
        "seeds": list(seeds), "commit": m7._git("rev-parse", "HEAD"), "identity": dict(ids), "workers": workers,
        "packages": packages(), **result,
    })


# --- the rehearsal ---

def differences_from_tune(
    result: Mapping[str, Any], tune: Mapping[str, Any], arms: Sequence[str] = ARMS, rules: Sequence[str] = RULES
) -> List[str]:
    """Values of the rehearsal that do not reproduce the committed tuning values (4 decimals)."""
    out = []
    for arm in arms:
        for name in rules:
            got = result["arms"][arm][name]["values"]
            for metric, value in tune["configurations"][f"{arm}/{name}"]["values"].items():
                new = float(got.get(metric, np.nan))
                if not np.isclose(float(value), new, rtol=0, atol=5.1e-5, equal_nan=True):
                    out.append(f"{arm}/{name} {metric}: tune {float(value):g}, rehearsal {new:g}")
    return out


def reference_hashes(staging: Path, result: Mapping[str, Any], seeds: Sequence[int]) -> List[str]:
    """One line per output of all three arms: sha256 and name."""
    rules = _rules()
    lines = []
    for arm, family, seed in jobs(seeds):
        v2, v3, truth, _ = load_staged(staging, arm, family, seed)
        tables = {"features_v2": v2, "features_v3": v3, "truth": truth}
        for name, features in zip(RULES, (v2, v3), strict=True):
            table = tables[f"scored_{name}"] = score_table(features, rules[name])
            if len(truth):
                tables[f"events_{name}"] = pd.DataFrame(publish.event_rows("m8", table, truth, family))
        lines += [f"{m7.sha256_csv(t)}  {arm}/{family}/seed{seed}/{kind}.csv" for kind, t in tables.items()]
    for arm in ARMS:
        for name in RULES:
            metrics = json.dumps(result["arms"][arm][name]["values"], sort_keys=True, default=float)
            lines.append(f"{m7._sha256(metrics.encode('utf-8'))}  {arm}/metrics/{name}.json")
    return lines


def rehearse(out: Path, staging: Path, workers: int, seeds: Sequence[int] = TUNING_SEEDS) -> Dict[str, Any]:
    """The whole run on the tuning seeds, with memory measured and the tuning numbers checked."""
    if any(seed not in TUNING_SEEDS for seed in seeds):
        raise ValueError("the rehearsal uses seeds 1-10 only")
    result_path = out / "rehearsal.json"
    if result_path.exists():
        raise m7.StagingError(f"{result_path} exists; move it away to rehearse again")
    began = time.perf_counter()
    with MemoryWatch() as watch:
        run_validation(result_path, staging, seeds=seeds, ids=identity(), workers=workers)
    result = json.loads(result_path.read_text(encoding="utf-8"))
    peaks = [json.loads(p.read_text(encoding="utf-8"))["peak_bytes"] for p in staging.glob("*/*/seed*/manifest.json")]
    peak = max(max(p.values()) for p in peaks)
    used_before = watch.total - watch.before
    result["rehearsal"] = {
        "hours": round((time.perf_counter() - began) / 3600, 2), "workers": workers,
        "differs_from_tune": differences_from_tune(result, json.loads(TUNE.read_text(encoding="utf-8"))),
        "memory": {
            "total_bytes": watch.total, "used_before_bytes": used_before, "lowest_available_bytes": watch.lowest,
            "peak_worker_bytes": {kind: max(p[kind] for p in peaks) for kind in ("working_set", "commit")},
            "peak_parent_bytes": peak_memory(), "safe_workers": safe_workers(watch.total, used_before, peak),
        },
    }
    result_path.write_text(json.dumps(result, indent=1, default=float), encoding="utf-8", newline="\n")
    text = "\n".join(reference_hashes(staging, result, seeds)) + "\n"
    (out / "reference_sha256.txt").write_text(text, encoding="utf-8", newline="\n")
    return result


def _summary(result: Mapping[str, Any]) -> None:
    for arm, block in result["arms"].items():
        counts = {name: sum(r["passes"] for r in block[name]["marks"]) for name in RULES}
        print(f"arm {arm}: rules_v2 {counts['rules_v2']}, rules_v3 {counts['rules_v3']} of 41 marks pass")


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["rehearse", "run", "freeze-record"])
    parser.add_argument("--out", type=Path, default=Path("docs/m8"))
    parser.add_argument("--staging", type=Path)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--accept-incomplete", action="store_true")
    parser.add_argument("--commit")
    args = parser.parse_args(argv)
    os.environ["PYTHONHASHSEED"] = "0"  # for the worker processes
    if args.command == "freeze-record":
        freeze_record(args.commit or "HEAD", args.out / "freeze.json")
        return
    if args.command == "rehearse":
        result = rehearse(args.out, args.staging or Path("results/m8/rehearsal"), args.workers)
        _summary(result)
        print(f"A1: {result['arms']['a']['a1']}")
        print(f"differs from docs/m8/tune.json: {result['rehearsal']['differs_from_tune'] or 'nothing'}")
        print(f"memory: {result['rehearsal']['memory']}")
        return
    if os.environ.get(M8_ENV) != "1":
        sys.exit(f"error: the validation run needs {M8_ENV}=1")
    differing = freeze_differences()
    if differing:
        sys.exit(f"error: files differ from the freeze record: {differing}")
    dirty = m7._git("status", "--porcelain", "--", "src", "config")
    if dirty:
        sys.exit(f"error: the run needs a clean tree; uncommitted:\n{dirty}")
    out = args.out / "validate.json"
    run_validation(out, args.staging or Path("results/m8/staging"), seeds=list(M8_SEEDS), ids=identity(),
                   workers=args.workers, accept_incomplete=args.accept_incomplete)
    _summary(json.loads(out.read_text(encoding="utf-8")))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
