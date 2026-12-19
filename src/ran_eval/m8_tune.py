"""Milestone 8 tuning measurements on seeds 1-10 (docs/M8_PLAN.md). In-sample: not a validation.

    python -m ran_eval.m8_tune build [--workers 8]   # feature tables into results/m8/tune
    python -m ran_eval.m8_tune report                # docs/m8/tune.json

Each configuration is a set of feature tables: `v2` (guard off), `v3` (guard on), and three
diagnostic ones with the guard on for one group of KPIs only. Rows of `rules_v2` and `rules_v3`
are always scored on the same datasets.
"""
import argparse
import json
import logging
import os
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Tuple

import numpy as np
import pandas as pd

from ran_detect.features import Inputs, build_feature_table
from ran_detect.guard import ATTEMPTS_SUFFIX, binomial_deviate
from ran_detect.rules import Ramp, RulesConfig, load_rules, score_table
from ran_sim.scenarios import ScenarioFile, load_scenario_file

from . import detection, m7
from . import detection_m5b as marks_m5b
from .feature_dataset import build_inputs

SEEDS = range(1, 11)
ARMS = ("a", "a_counted", "b")
FAMILIES = ("m4_mixed", "m5b_nr", "m5_healthy", "m5_low")
ABLATED = ("m5_healthy", "m5_low")
GROUPS = {
    "v3_ho": ("ho_intra_sr", "ho_inter_sr"),
    "v3_drop": ("erab_drop_rate", "volte_drop_rate", "scg_drop_rate"),
    "v3_setup": ("rrc_setup_sr", "erab_setup_sr", "volte_cssr", "sgnb_addition_sr"),
}
CACHE = Path("results/m8/tune")
OUT = Path("docs/m8/tune.json")


def spec_for(arm: str, family: str, seed: int) -> ScenarioFile:
    spec = load_scenario_file(f"config/scenarios/m7/{'b' if arm == 'b' else 'a'}/{family}.yaml", seed=seed)
    if arm != "a_counted":
        return spec
    dataset = spec.dataset.model_copy(update={"ingredients": ("counted",)})
    return ScenarioFile(dataset=dataset, scenarios=spec.scenarios)


def configs_for(arm: str, family: str) -> List[str]:
    return ["v2", "v3", *(GROUPS if arm != "a" and family in ABLATED else [])]


def attempts_for(config: str, frame: pd.DataFrame) -> pd.DataFrame:
    """The KPI table with only the attempt columns this configuration guards."""
    if config not in GROUPS:
        return frame
    keep = {f"{kpi}{ATTEMPTS_SUFFIX}" for kpi in GROUPS[config]}
    return frame.drop(columns=[c for c in frame.columns if c.endswith(ATTEMPTS_SUFFIX) and c not in keep])


def _folder(cache: Path | str, arm: str, family: str, seed: int) -> Path:
    return Path(cache) / arm / family / f"seed{seed}"


def build_one(arm: str, family: str, seed: int, cache: Path | str = CACHE) -> None:
    if seed not in SEEDS:
        raise ValueError(f"tuning uses seeds 1-10 only, not {seed}")
    folder = _folder(cache, arm, family, seed)
    wanted = [c for c in configs_for(arm, family) if not (folder / f"{c}.pkl").exists()]
    if not wanted:
        return
    # The partial configurations drop attempt columns on purpose; the fallback warnings say only that.
    logging.getLogger("ran_detect.baseline").setLevel(logging.ERROR)
    folder.mkdir(parents=True, exist_ok=True)
    spec = spec_for(arm, family, seed)
    inputs, truth = build_inputs(spec)
    if len(truth):
        truth.insert(0, "seed", seed)
        for column in ("start", "end"):
            truth[column] = pd.to_datetime(truth[column], utc=True).dt.tz_localize(None)
    truth.to_pickle(folder / "truth.pkl")
    frames = pd.concat(inputs.kpis.values(), ignore_index=True)
    users = frames["rrc_users_avg"].where(frames["rrc_users_avg"] >= 0)
    users.groupby(frames["cell_name"]).mean().to_pickle(folder / "users.pkl")
    start = pd.Timestamp(spec.dataset.start)
    for config in wanted:
        kpis = {t: attempts_for(config, f) for t, f in inputs.kpis.items()}
        given = Inputs(kpis=kpis, cells=inputs.cells, change_log=inputs.change_log, ho_relations=inputs.ho_relations)
        table = build_feature_table(given, start, volume_guard=config != "v2")
        table.insert(0, "seed", seed)
        temporary = folder / f".{config}.{os.getpid()}"
        table.to_pickle(temporary)
        temporary.replace(folder / f"{config}.pkl")


def build(workers: int) -> None:
    jobs = [(arm, family, seed) for arm in ARMS for family in FAMILIES for seed in SEEDS]
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"
    failed = []
    with ProcessPoolExecutor(workers) as pool:
        futures = {pool.submit(build_one, *job): job for job in jobs}
        for done, future in enumerate(as_completed(futures), 1):
            error = future.exception()
            if error is not None:
                failed.append((futures[future], repr(error)))
            print(f"{done}/{len(jobs)} {futures[future]} {'ok' if error is None else error!r}", flush=True)
    if failed:
        raise SystemExit(f"{len(failed)} datasets failed: {failed}")


def load(config: str, arm: str, family: str, cache: Path = CACHE) -> Tuple[pd.DataFrame, pd.DataFrame]:
    folders = [_folder(cache, arm, family, seed) for seed in SEEDS]
    tables = pd.concat([pd.read_pickle(f / f"{config}.pkl") for f in folders], ignore_index=True)
    truths = [t for f in folders if len(t := pd.read_pickle(f / "truth.pkl"))]
    return tables, pd.concat(truths, ignore_index=True) if truths else pd.DataFrame()


def without_fast_path(rules: RulesConfig) -> RulesConfig:
    """The same rules, but no alert skips the watch wait for several KPIs at once."""
    assert rules.watch is not None
    never = [Ramp(feature=r.feature, ramp=(1e9, 2e9)) for r in rules.watch.fast]
    return rules.model_copy(update={"watch": rules.watch.model_copy(update={"fast": never})})


def paired_events(before: pd.DataFrame, after: pd.DataFrame) -> Dict[str, Any]:
    """Per event type, detections and delay changes on the same events, and which were lost or gained."""
    keys = ["seed", "scenario_id", "scenario_type"]
    both = before.merge(after, on=keys, suffixes=("_v2", "_v3"), validate="one_to_one")
    out: Dict[str, Any] = {"by_type": {}}
    for name, rows in both.groupby("scenario_type"):
        alerted = rows[np.isfinite(rows["delay_h_v2"]) & np.isfinite(rows["delay_h_v3"])]
        change = alerted["delay_h_v3"] - alerted["delay_h_v2"]
        out["by_type"][str(name)] = {
            "events": len(rows),
            **{f"{what}_{v}": int(rows[f"{what}_{v}"].sum()) for what in ("detected", "typed") for v in ("v2", "v3")},
            "alerted_in_both": len(alerted),
            "median_delay_change_h": float(change.median()) if len(change) else 0.0,
            "later": int((change > 0).sum()), "earlier": int((change < 0).sum()),
        }
    for label, mask in (("lost", both["detected_v2"] & ~both["detected_v3"]),
                        ("gained", ~both["detected_v2"] & both["detected_v3"])):
        out[label] = [{str(k): v for k, v in r.items()} for r in both.loc[mask, keys].to_dict("records")]
    return out


def failures_needed(attempts: int, p0: float, score: float = 3.0) -> int:
    """The fewest failures out of `attempts` whose binomial deviate reaches `score`."""
    k = np.arange(attempts + 1, dtype=float)
    z = binomial_deviate(k, np.full(k.shape, float(attempts)), np.full(k.shape, p0))
    return int(np.argmax(z >= score))


def false_alarms(table: pd.DataFrame, truth: pd.DataFrame, rules: RulesConfig) -> Dict[str, Any]:
    """The false worklist episodes of one family, and what their first window looked like."""
    scored = score_table(table, rules)
    listed = detection.episodes(scored, truth)
    false = listed[listed["kind"] == "false"]
    classes = detection.window_classes(scored, truth)
    weeks = int((classes == "false").sum()) / detection.WINDOWS_PER_WEEK
    first = false.merge(scored, left_on=["seed", "cell_name", "first"], right_on=["seed", "cell_name", "window_end"])
    top = first[detection.SCORE_COLUMNS].idxmax(axis=1).str.removeprefix("score__") if len(first) else []
    multi = (first[["multi3_5s_h", "multi2_5s_h"]].fillna(0) >= [3, 6]).any(axis=1) if len(first) else []
    return {
        "episodes": len(false), "per_100_cells_week": round(100 * len(false) / weeks, 3) if weeks else None,
        "true_episodes": int((listed["kind"] == "true").sum()),
        "by_top_type": {str(k): int(v) for k, v in pd.Series(top, dtype=object).value_counts().items()},
        "met_the_fast_path": int(np.sum(multi)),
    }


def measure(config: str, arm: str, rules: RulesConfig) -> Dict[str, Any]:
    """Marks, false alarms per family and event outcomes of one configuration on one arm."""
    values: Dict[str, float] = {}
    alarms: Dict[str, Any] = {}
    outcomes: Dict[str, pd.DataFrame] = {}
    for family in FAMILIES:
        table, truth = load(config, arm, family)
        part = m7.FAMILIES[family]
        family_values, _ = m7._family_values(family, table, truth, rules, list(SEEDS))
        values.update({f"{part}/{k}": v for k, v in family_values.items()})
        if family != "m5b_nr":
            alarms[part] = false_alarms(table, truth, rules)
        if len(truth):
            events = truth[truth["scenario_type"].isin(detection.TYPES)]
            if family == "m5b_nr":
                events = events[events["cell_names"].map(lambda names: names[0].startswith("5G_"))]
            outcomes[part] = detection.event_outcomes(score_table(table, rules), events)
    marks = marks_m5b.check_marks(values)
    return {"values": values, "marks": marks, "false_alarms": alarms, "outcomes": outcomes}


def _summary(result: Mapping[str, Any]) -> Dict[str, Any]:
    marks = result["marks"]
    return {
        "marks_passed": int(marks["passes"].sum()), "marks": len(marks),
        "missed": {r.metric: round(float(r.value), 3) for r in marks[~marks["passes"].astype(bool)].itertuples()},
        "values": {k: (round(float(v), 4) if np.isfinite(v) else str(v)) for k, v in result["values"].items()},
        "false_alarms": result["false_alarms"],
    }


def _volume_bands(before: pd.DataFrame, after: pd.DataFrame, arm: str) -> Dict[str, Any]:
    """Delay changes of events, by the warm traffic of the target cell (thirds of the events)."""
    keys = ["seed", "scenario_id"]
    both = before.merge(after, on=keys, suffixes=("_v2", "_v3"))
    truth = load("v2", arm, "m4_mixed")[1]
    users = {s: pd.read_pickle(_folder(CACHE, arm, "m4_mixed", s) / "users.pkl") for s in SEEDS}
    cells = truth.drop_duplicates(["seed", "scenario_id"]).set_index(keys)["cell_names"]
    both["users"] = [float(users[r.seed].reindex(list(cells.loc[(r.seed, r.scenario_id)])).mean())
                     for r in both.itertuples()]
    both = both[both["users"].notna()]
    both["volume"] = pd.qcut(both["users"], 3, labels=["low", "middle", "high"])
    out: Dict[str, Any] = {}
    for name, rows in both.groupby("volume", observed=True):
        alerted = rows[np.isfinite(rows["delay_h_v2"]) & np.isfinite(rows["delay_h_v3"])]
        change = alerted["delay_h_v3"] - alerted["delay_h_v2"]
        out[str(name)] = {
            "events": len(rows), "users_median": round(float(rows["users"].median()), 1),
            "detected_v2": int(rows["detected_v2"].sum()), "detected_v3": int(rows["detected_v3"].sum()),
            "median_delay_change_h": float(change.median()) if len(change) else 0.0,
            "later": int((change > 0).sum()), "earlier": int((change < 0).sum()),
        }
    return out


def report(out: Path = OUT) -> Dict[str, Any]:
    v2 = load_rules("config/rules_v2.yaml", static_features=False)
    v3 = load_rules("config/rules_v3.yaml", static_features=False)
    result: Dict[str, Any] = {
        "seeds": list(SEEDS), "in_sample": True,
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "configurations": {}, "paired_events": {}, "events_by_volume": {},
    }
    identical = []
    for family in FAMILIES:
        for seed in SEEDS:
            folder = _folder(CACHE, "a", family, seed)
            identical.append(pd.read_pickle(folder / "v2.pkl").equals(pd.read_pickle(folder / "v3.pkl")))
    result["arm_a_identical_tables"] = f"{sum(identical)} of {len(identical)}"

    for arm in ARMS:
        measured = {"rules_v2": measure("v2", arm, v2), "rules_v3": measure("v3", arm, v3)}
        for name, one in measured.items():
            result["configurations"][f"{arm}/{name}"] = _summary(one)
        if arm == "a":
            continue
        for name, rules, config in (("rules_v2, no fast path", v2, "v2"), ("rules_v3, no fast path", v3, "v3")):
            result["configurations"][f"{arm}/{name}"] = {
                "false_alarms": {
                    m7.FAMILIES[f]: false_alarms(*load(config, arm, f), without_fast_path(rules)) for f in ABLATED
                }
            }
        for config in GROUPS:
            result["configurations"][f"{arm}/{config}"] = {
                "false_alarms": {m7.FAMILIES[f]: false_alarms(*load(config, arm, f), v3) for f in ABLATED}
            }
        result["paired_events"][arm] = {
            part: paired_events(measured["rules_v2"]["outcomes"][part], measured["rules_v3"]["outcomes"][part])
            for part in ("mixed", "nr")
        }
        result["events_by_volume"][arm] = _volume_bands(
            measured["rules_v2"]["outcomes"]["mixed"], measured["rules_v3"]["outcomes"]["mixed"], arm
        )
    result["failures_needed_to_reach_3"] = {
        f"p0={p0}": {f"n={n}": failures_needed(n, p0) for n in (1, 10, 100, 1000, 5000)}
        for p0 in (0.0005, 0.003, 0.01, 0.03)
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, default=float), encoding="utf-8", newline="\n")
    return result


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build", "report"])
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args(argv)
    if args.command == "build":
        build(args.workers)
    else:
        report()


if __name__ == "__main__":
    main()
