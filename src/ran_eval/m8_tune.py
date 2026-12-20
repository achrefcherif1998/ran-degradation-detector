"""Milestone 8 tuning measurements on seeds 1-10 (docs/M8_PLAN.md). In-sample: not a validation.

    python -m ran_eval.m8_tune build [--workers 8]   # feature tables into results/m8/tune
    python -m ran_eval.m8_tune report [--workers 8]  # docs/m8/tune.json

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
EVENT_FAMILIES = ("m4_mixed", "m5b_nr")
# Threshold changes tried against the events the guard loses. None is in config/rules_v3.yaml.
VARIANTS: Dict[str, Dict[str, float]] = {
    "alert 0.10": {"alert": 0.10},
    "alert 0.08": {"alert": 0.08},
    "watch 3": {"windows": 3},
    "watch 2": {"windows": 2},
    "alert 0.10, watch 2": {"alert": 0.10, "windows": 2},
}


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


def variant(rules: RulesConfig, alert: float | None = None, windows: float | None = None) -> RulesConfig:
    """The rules with another alert threshold or watch wait, and nothing else changed."""
    update: Dict[str, Any] = {}
    if alert is not None:
        update["alert"] = rules.alert.model_copy(update={"threshold": alert})
    if windows is not None:
        assert rules.watch is not None
        update["watch"] = rules.watch.model_copy(update={"windows": int(windows)})
    return rules.model_copy(update=update)


def event_shares(scored: pd.DataFrame, healthy: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """Per event, the share of its cells' windows on the worklist, with the event and without it.

    `healthy` is the same cells and hours of the healthy dataset of that seed, so
    `listed_healthy` is what the same rules show there by chance.
    """
    out = []
    for e in events.to_dict("records"):
        shares: Dict[str, float] = {}
        for suffix, frame in (("", scored), ("_healthy", healthy)):
            own = frame[(frame["seed"] == e["seed"]) & frame["cell_name"].isin(list(e["cell_names"]))]
            active = own[(own["window_end"] > e["start"]) & (own["window_end"] <= e["end"])]
            shares[f"listed{suffix}"] = float(detection.on_worklist(active).mean())
            shares[f"alerting{suffix}"] = float((active["alert"] & ~active["hidden"]).mean())
        out.append({"seed": e["seed"], "scenario_id": e["scenario_id"], "scenario_type": e["scenario_type"],
                    "severity": e["severity"], **shares})
    return pd.DataFrame(out)


def events_of(family: str, truth: pd.DataFrame) -> pd.DataFrame:
    """The events the marks count: fault types only, and in the NR family the 5G targets."""
    events = truth[truth["scenario_type"].isin(detection.TYPES)]
    if family == "m5b_nr":
        events = events[events["cell_names"].map(lambda names: names[0].startswith("5G_"))]
    return events


def alarm_paths(rows: pd.DataFrame, rules: RulesConfig) -> Dict[str, Any]:
    """How the first windows of false episodes were raised.

    `rows` holds features and scores of one window per episode. An alert is the largest magnitude
    ramp times the largest persistence ramp; it reaches the worklist because a type explains it,
    because the several-KPIs fast path skips the wait, or because it lasted the watch windows.
    """
    watch = rules.watch
    assert watch is not None
    if not len(rows):
        return {"by_primary_kpi": {}, "by_magnitude": {}, "listed_by": {}}
    strength = np.stack([m.strength(rows) for m in rules.magnitude])
    largest = (strength >= strength.max(axis=0)) & (strength > 0)
    names = ["+".join([m.feature] if isinstance(m.feature, str) else m.feature) for m in rules.magnitude]
    explained = rows[list(detection.SCORE_COLUMNS)].max(axis=1).to_numpy() >= watch.explained
    fast = np.max([r.strength(rows) for r in watch.fast], axis=0) >= 1
    listed = np.where(
        rows["status"].to_numpy() != "typed", "cause pending",
        np.where(explained, "explained", np.where(fast, "fast", "waited")),
    )
    counts = pd.Series(listed).value_counts()
    return {
        "by_primary_kpi": {str(k): int(v) for k, v in rows["primary_kpi"].value_counts().items()},
        "by_magnitude": {n: int(c) for n, c in zip(names, largest.sum(axis=1), strict=True) if c},
        "listed_by": {str(k): int(v) for k, v in counts.items()},
    }


def false_alarms(table: pd.DataFrame, truth: pd.DataFrame, rules: RulesConfig) -> Dict[str, Any]:
    """The false worklist episodes of one family, and what their first window looked like."""
    scored = score_table(table, rules)
    listed = detection.episodes(scored, truth)
    false = listed[listed["kind"] == "false"]
    classes = detection.window_classes(scored, truth)
    weeks = int((classes == "false").sum()) / detection.WINDOWS_PER_WEEK
    keys = ["seed", "cell_name", "window_end"]
    windows = table.merge(scored.drop(columns="tech"), on=keys, validate="one_to_one")
    first = false.rename(columns={"first": "window_end"})[keys].merge(windows, on=keys, validate="one_to_one")
    top = first[list(detection.SCORE_COLUMNS)].idxmax(axis=1).str.removeprefix("score__") if len(first) else []
    return {
        "episodes": len(false), "per_100_cells_week": round(100 * len(false) / weeks, 3) if weeks else None,
        "true_episodes": int((listed["kind"] == "true").sum()),
        "by_top_type": {str(k): int(v) for k, v in pd.Series(top, dtype=object).value_counts().items()},
        **alarm_paths(first, rules),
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
            outcomes[part] = detection.event_outcomes(score_table(table, rules), events_of(family, truth))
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


def signal(arm: str, v2: RulesConfig, v3: RulesConfig) -> Dict[str, Any]:
    """Worklist shares of events against their healthy twins, and the events the guard loses."""
    out: Dict[str, Any] = {}
    for family in EVENT_FAMILIES:
        events = events_of(family, load("v2", arm, family)[1])
        shares = {}
        for config, rules in (("v2", v2), ("v3", v3)):
            own = score_table(load(config, arm, family)[0], rules)
            healthy = score_table(load(config, arm, "m5_healthy")[0], rules)
            shares[config] = event_shares(own, healthy, events)
        before, after = shares["v2"], shares["v3"]
        lost = (before["listed"] > 0) & (after["listed"] == 0)
        rows = before[lost].assign(alerting_v3=after.loc[lost, "alerting"])
        columns = ["seed", "scenario_id", "scenario_type", "severity", "listed", "listed_healthy", "alerting_v3"]
        out[m7.FAMILIES[family]] = {
            "events": len(events),
            "all_events": {f"{name}_{config}": round(float(frame[name].mean()), 4)
                           for config, frame in shares.items() for name in ("listed", "listed_healthy")},
            "lost": [{str(k): v for k, v in r.items()} for r in rows[columns].round(4).to_dict("records")],
        }
    return out


def handover_delays(outcomes: pd.DataFrame, arm: str) -> Dict[str, Any]:
    """Delay of the handover clusters (the counted-rate failure bursts), by thirds of target traffic."""
    truth = load("v2", arm, "m4_mixed")[1]
    users = {s: pd.read_pickle(_folder(CACHE, arm, "m4_mixed", s) / "users.pkl") for s in SEEDS}
    events = truth[truth["scenario_type"] == "handover_cluster"]
    traffic = pd.Series({(e["seed"], e["scenario_id"]): users[e["seed"]].reindex(list(e["cell_names"])).mean()
                         for e in events.to_dict("records")})
    band = pd.qcut(traffic, 3, labels=["low", "middle", "high"])
    own = outcomes[outcomes["scenario_type"] == "handover_cluster"].set_index(["seed", "scenario_id"])

    def quantiles(rows: pd.DataFrame) -> Dict[str, Any]:
        return {f"{column}_{name}": float(rows[column].quantile(q, interpolation="nearest"))
                for column in ("delay_h", "time_to_typed_h") for name, q in (("median", 0.5), ("p90", 0.9))}

    return {"all": {"events": len(own), "never_alerted": int(np.isinf(own["delay_h"]).sum()), **quantiles(own)},
            **{name: {"users_median": round(float(traffic[band == name].median()), 1),
                      **quantiles(own.loc[band[band == name].index])} for name in ("low", "middle", "high")}}


def measure_variant(name: str, arm: str) -> Tuple[str, str, Dict[str, Any]]:
    """One threshold variant of rules_v3 on one arm, against rules_v2 and rules_v3 on the same data."""
    v2 = load_rules("config/rules_v2.yaml", static_features=False)
    v3 = load_rules("config/rules_v3.yaml", static_features=False)
    change = VARIANTS[name]
    rules = variant(v3, alert=change.get("alert"), windows=change.get("windows"))
    one = measure("v3", arm, rules)
    if arm == "a":
        changed = 0
        for family in FAMILIES:
            table = load("v2", arm, family)[0]
            before, after = score_table(table, v2), score_table(load("v3", arm, family)[0], rules)
            changed += int(((before["status"] != after["status"]) | (before["alert"] != after["alert"])).sum())
        extra: Dict[str, Any] = {"rows_that_differ_from_rules_v2": changed}
    else:
        references = {"v2": measure("v2", arm, v2), "v3": measure("v3", arm, v3)}
        extra = {}
        for label, reference in references.items():
            for part in ("mixed", "nr"):
                pairs = paired_events(reference["outcomes"][part], one["outcomes"][part])
                extra[f"lost_vs_rules_{label}_{part}"] = len(pairs["lost"])
                extra[f"gained_vs_rules_{label}_{part}"] = len(pairs["gained"])
        extra["handover_delay"] = handover_delays(one["outcomes"]["mixed"], arm)
    values = one["values"]
    kept = ("healthy/false_per_100_cells_week", "low/precision", "mixed/precision", "mixed/false_per_100_cells_week")
    detected = {part: int(frame["detected"].sum()) for part, frame in one["outcomes"].items()}
    return name, arm, {**_summary(one), "values": {k: round(float(values[k]), 4) for k in kept},
                       "events_detected": detected, **extra}


def report(out: Path = OUT, workers: int = 8) -> Dict[str, Any]:
    v2 = load_rules("config/rules_v2.yaml", static_features=False)
    v3 = load_rules("config/rules_v3.yaml", static_features=False)
    result: Dict[str, Any] = {
        "seeds": list(SEEDS), "in_sample": True,
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "configurations": {}, "paired_events": {}, "events_by_volume": {},
        "event_signal": {}, "handover_delay": {}, "threshold_variants": {},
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
            result["handover_delay"][f"{arm}/{name}"] = handover_delays(one["outcomes"]["mixed"], arm)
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
        result["event_signal"][arm] = signal(arm, v2, v3)
        result["paired_events"][arm] = {
            part: paired_events(measured["rules_v2"]["outcomes"][part], measured["rules_v3"]["outcomes"][part])
            for part in ("mixed", "nr")
        }
        result["events_by_volume"][arm] = _volume_bands(
            measured["rules_v2"]["outcomes"]["mixed"], measured["rules_v3"]["outcomes"]["mixed"], arm
        )
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[name] = "1"
    with ProcessPoolExecutor(workers) as pool:
        for name, arm, one in pool.map(measure_variant, *zip(*[(n, a) for n in VARIANTS for a in ARMS], strict=True)):
            result["threshold_variants"].setdefault(name, {"change": VARIANTS[name]})[arm] = one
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
        report(workers=args.workers)


if __name__ == "__main__":
    main()
