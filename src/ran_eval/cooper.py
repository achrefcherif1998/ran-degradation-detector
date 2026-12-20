"""Arm C: COOPER, descriptive only (docs/M8_PROTOCOL.md section 9).

    python -m ran_eval.cooper run    # the one run; needs RAN_ALLOW_COOPER_RUN=1 and the freeze record

COOPER has no usable labels, so nothing here says whether the detector is right. Only aggregates are
written to the repository; the list of cells to review stays in results/cooper.
"""
import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

import numpy as np
import pandas as pd

from ran_detect.features import Inputs, build_feature_table, load_feature_config, window_ends
from ran_detect.rules import TYPES, RulesConfig, score_table

from . import cooper_download, detection, m7, m8

RUN_ENV = "RAN_ALLOW_COOPER_RUN"
MONDAY = pd.Timestamp("2025-01-06")
DAYS = 31
OUT = Path("docs/m8/cooper.json")
REVIEW = Path("results/cooper/review.csv")
# Rate -> (successes counter, attempts counter).
COUNTERS = {
    "rrc_setup_sr": ("RRC.ConnEstabSucc", "RRC.ConnEstabAtt"),
    "erab_setup_sr": ("UECNTX.Est.Succ", "UECNTX.Est.Att"),  # UE context setup, as a stand-in
    "ho_intra_sr": ("MM.HoExeIntraFreqSuccOut", "MM.HoExeIntraFreqReqOut"),
    "ho_inter_sr": ("MM.HoExeInterFreqSuccOut", "MM.HoExeInterFreqReqOut"),
}
# KPIs COOPER has no source for: present and empty.
EMPTY = [
    "ss_rsrp_avg", "sinr_dl_avg", "sinr_ul_pusch", "ul_interference_dbm", "prb_util_dl", "prb_util_ul",
    "rrc_users_avg", "ul_mcs_avg", "ul_bler", "ue_tx_power_avg_dbm", "sgnb_addition_sr", "scg_drop_rate",
]
CANNOT_RUN = ["interference_drift", "congestion", "coverage_hole", "handover_cluster"]
BANDS = [(0, 100, "under 100"), (100, 1000, "100 to 999"), (1000, 10000, "1000 to 9999"),
         (10000, np.inf, "10000 or more")]
REVIEW_LIMIT = 30


@dataclass(frozen=True)
class Loaded:
    inputs: Inputs
    start: pd.Timestamp
    standalone: List[str]
    stats: Dict[str, Dict[str, int]]
    unavailable: pd.DataFrame  # cell_name, ts of the hours with any system unavailability


def load(directory: Path, offset: int = 0) -> Loaded:
    """The detector's inputs from the downloaded files; `offset` days after a Monday is day 01."""
    directory = Path(directory)
    raw = pd.concat(
        [pd.read_csv(directory / "dataset" / f"{part}_data.csv") for part in ("train", "test")], ignore_index=True
    )
    topology = pd.read_csv(directory / "metadata" / "topology.csv")
    start = MONDAY + pd.Timedelta(days=offset)
    when = raw["datetime"].str.extract(r"day (\d+) (\d+):00:00").astype(int)
    stats: Dict[str, Dict[str, int]] = {"zero_attempt_hours": {}, "capped_hours": {}}

    out = pd.DataFrame({
        "cell_name": raw["LocalCellName"],
        "ts": start + pd.to_timedelta((when[0] - 1) * 24 + when[1], unit="h"),
    })
    for rate, (successes, attempts) in COUNTERS.items():
        tried = raw[attempts].where(raw[attempts] > 0).astype(float)
        stats["zero_attempt_hours"][rate] = int((raw[attempts] <= 0).sum())
        stats["capped_hours"][rate] = int((raw[successes] > raw[attempts]).where(raw[attempts] > 0, False).sum())
        out[rate] = np.minimum(raw[successes], tried) / tried
        out[f"{rate}_att"] = tried
    bins = raw[[f"CARR.WBCQIDist.Bin{i}" for i in range(16)]].to_numpy(dtype=float)
    reports = bins.sum(axis=1)
    out["cqi_avg"] = np.where(reports > 0, bins @ np.arange(16) / np.maximum(reports, 1), np.nan)
    for tag, direction in (("dl", "Dl"), ("ul", "Ul")):
        volume, seconds = raw[f"ThpVol{direction}"].astype(float), raw[f"ThpTime{direction}"].astype(float)
        out[f"{tag}_volume_gb"] = volume / 8e6  # kbit to GB
        out[f"user_{tag}_tput_mbps"] = 1000 * volume / seconds.where(seconds > 0)  # kbit per microsecond to Mbps
    out["rrc_users_max"] = raw["RRC.ConnMax"].astype(float)

    standalone = topology.loc[topology["OperationMode"].str.startswith("SA"), "LocalCellName"].tolist()
    moves = raw["MM.HoExeIntraFreqReqOut"] + raw["MM.HoExeInterFreqReqOut"]
    out["ho_attempts"] = moves.astype(float).where(raw["LocalCellName"].isin(standalone))
    for name in EMPTY:
        out[name] = np.nan

    cells = pd.DataFrame({
        "cell_name": topology["LocalCellName"], "tech": "nr", "site": topology["SiteLabel"], "area_type": "urban",
        "duplex_mode": topology["DuplexMode"], "facing_sea": 0.0, "pci": topology["PCI"],
        "neighbors": [[] for _ in range(len(topology))],
    })
    empty_time = pd.Series(dtype="datetime64[ns]")
    inputs = Inputs(
        kpis={"nr": out.sort_values(["cell_name", "ts"]).reset_index(drop=True)},
        cells=cells,
        change_log=pd.DataFrame({
            "ts": empty_time, "cell_name": pd.Series(dtype=object), "parameter": pd.Series(dtype=object),
            "old_value": pd.Series(dtype=float), "new_value": pd.Series(dtype=float),
        }),
        ho_relations=pd.DataFrame({
            "cell_name": pd.Series(dtype=object), "neighbor": pd.Series(dtype=object), "ts": empty_time,
            "attempts": pd.Series(dtype=float), "successes": pd.Series(dtype=float),
        }),
    )
    unavailable = out.loc[raw["CellUnavail.System"].to_numpy() > 0, ["cell_name", "ts"]].reset_index(drop=True)
    return Loaded(inputs, start, standalone, stats, unavailable)


def features(loaded: Loaded, *, guard: bool) -> pd.DataFrame:
    ends = window_ends(loaded.start, days=DAYS)
    table = build_feature_table(loaded.inputs, loaded.start, ends=ends, volume_guard=guard)
    table.insert(0, "seed", 0)  # the scoring functions group by seed
    return table


def _alerts(scored: pd.DataFrame) -> pd.Series:
    return scored["alert"] & ~scored["hidden"]


def _share(part: int, whole: int) -> Optional[float]:
    return round(part / whole, 4) if whole else None


def _group(scored: pd.DataFrame, rules: RulesConfig) -> Dict[str, Any]:
    listed = scored[detection.on_worklist(scored)]
    alerting = scored[scored["alert"]]
    episodes = detection.episodes(scored, pd.DataFrame())
    weeks = len(scored) / detection.WINDOWS_PER_WEEK
    top = listed[detection.SCORE_COLUMNS].max(axis=1)
    def rate(count: int) -> Optional[float]:
        return round(100 * count / weeks, 3) if weeks else None

    return {
        "cells": int(scored["cell_name"].nunique()), "alert_windows": int(_alerts(scored).sum()),
        "alerts_per_100_cells_week": rate(int(_alerts(scored).sum())),
        "worklist_rows": int(len(listed)), "worklist_rows_per_100_cells_week": rate(len(listed)),
        "episodes_per_100_cells_week": rate(len(episodes)),
        "types": {t: int((listed[f"score__{t}"] >= 0.5).sum()) for t in TYPES},
        "share_unexplained": _share(int((top < rules.evidence.report_score).sum()), len(listed)),
        "share_held_back": _share(int(alerting["status"].isin(["watch", "cause_pending"]).sum()), len(alerting)),
        "share_hidden": _share(int(alerting["hidden"].sum()), len(alerting)),
    }


def _attempts_behind(loaded: Loaded, rows: pd.DataFrame, primary: pd.DataFrame) -> Dict[str, int]:
    """Removed alerts by how many attempts their window held for the flagged rate."""
    hours = load_feature_config().window_hours
    frame = loaded.inputs.kpis["nr"]
    by_cell = {name: part for name, part in frame.groupby("cell_name")}
    kpi_of = primary.set_index(["cell_name", "window_end"])["primary_kpi"]
    out = {label: 0 for *_, label in BANDS}
    out["no counter"] = 0
    for row in rows.itertuples():
        column = f"{kpi_of.loc[(row.cell_name, row.window_end)]}_att"
        if column not in frame.columns:
            out["no counter"] += 1
            continue
        own = by_cell[row.cell_name]
        window = own[(own["ts"] >= row.window_end - pd.Timedelta(hours=hours)) & (own["ts"] < row.window_end)]
        total = float(window[column].sum())
        out[next(label for low, high, label in BANDS if low <= total < high)] += 1
    return out


def _unavailability(loaded: Loaded, scored: Mapping[str, pd.DataFrame]) -> Dict[str, Any]:
    hours = pd.Timedelta(hours=load_feature_config().window_hours)
    times = {name: part["ts"] for name, part in loaded.unavailable.groupby("cell_name")}
    rows = scored["rules_v3"]
    had = np.array([
        r.cell_name in times and bool(((times[r.cell_name] >= r.window_end - hours)
                                       & (times[r.cell_name] < r.window_end)).any())
        for r in rows.itertuples()
    ])
    out: Dict[str, Any] = {"windows_with_unavailability": _share(int(had.sum()), len(had))}
    for name, table in scored.items():
        alerting = _alerts(table).to_numpy()
        out[f"alerts_with_unavailability_{name}"] = _share(int((had & alerting).sum()), int(alerting.sum()))
    return out


def review_cells(scored: pd.DataFrame, limit: int = REVIEW_LIMIT) -> pd.DataFrame:
    """Every worklist cell if there are `limit` or fewer, otherwise the most severe."""
    listed = scored[detection.on_worklist(scored)]
    columns = ["severity", *detection.SCORE_COLUMNS]
    worst = listed.groupby("cell_name")[columns].max()
    return worst.sort_values("severity", ascending=False).head(limit).reset_index()


def _score_both(directory: Path, offset: int) -> tuple[Loaded, Dict[str, pd.DataFrame], Dict[str, pd.DataFrame]]:
    loaded = load(directory, offset)
    tables = {name: features(loaded, guard=name == "rules_v3") for name in m8.RULES}
    rules = m8._rules()
    return loaded, tables, {name: score_table(tables[name], rules[name]) for name in m8.RULES}


def analyse(directory: Path, offsets: Sequence[int] = tuple(range(7)), review: Optional[Path] = None) -> Dict[str, Any]:
    """Arm C: the four checks and the aggregates. Offset 0 is the declared calendar."""
    rules = m8._rules()
    per_offset: Dict[str, Any] = {}
    main_run = None
    for offset in offsets:
        loaded, tables, scored = _score_both(directory, offset)
        per_offset[str(offset)] = {
            name: {"alert_windows": int(_alerts(s).sum()), "worklist_rows": int(detection.on_worklist(s).sum())}
            for name, s in scored.items()
        }
        if offset == 0:
            main_run = loaded, tables, scored
    if main_run is None:
        raise ValueError("offset 0, the declared calendar, must be among the offsets")
    loaded, tables, scored = main_run
    v2, v3 = scored["rules_v2"], scored["rules_v3"]
    names = loaded.inputs.cells["cell_name"]
    standalone = v2["cell_name"].isin(loaded.standalone).to_numpy()
    groups = {
        name: {"standalone": _group(table[standalone], rules[name]),
               "non_standalone": _group(table[~standalone], rules[name])}
        for name, table in scored.items()
    }

    cannot = [f"score__{t}" for t in CANNOT_RUN]
    highest = {name: float(table[cannot].max().max()) for name, table in scored.items()}
    other_cells = v2[~standalone].reset_index(drop=True).equals(v3[~standalone].reset_index(drop=True))
    alerts = {name: int(_alerts(table[standalone]).sum()) for name, table in scored.items()}
    seen = {name: int(table["cell_name"].nunique()) for name, table in scored.items()}
    checks = [
        {"id": "C1", "what": "both rule sets complete on all cells",
         "passes": all(n == len(names) for n in seen.values()), "detail": f"{seen} of {len(names)} cells"},
        {"id": "C2", "what": "the four rules that cannot run score 0 everywhere",
         "passes": all(v == 0 for v in highest.values()), "detail": f"highest score {highest}"},
        {"id": "C3", "what": "rules_v3 equals rules_v2 on the cells without counters",
         "passes": bool(other_cells), "detail": f"{int((~standalone).sum())} cell-windows compared"},
        {"id": "C4", "what": "rules_v3 raises no more alerts than rules_v2 on the cells with counters",
         "passes": alerts["rules_v3"] <= alerts["rules_v2"], "detail": f"alert windows {alerts}"},
    ]

    keys = ["cell_name", "window_end"]
    before, after = _alerts(v2).to_numpy(), _alerts(v3).to_numpy()
    removed = v2.loc[before & ~after, keys]
    changes = {
        "added": int((after & ~before).sum()), "removed": int(len(removed)),
        "removed_by_attempts": _attempts_behind(loaded, removed, tables["rules_v2"]),
    }
    if review is not None:
        review.parent.mkdir(parents=True, exist_ok=True)
        pd.concat([review_cells(table).assign(rules=name) for name, table in scored.items()]).to_csv(
            review, index=False
        )
    return {
        "cells": int(len(names)), "standalone": len(loaded.standalone), "window_ends": int(v2["window_end"].nunique()),
        "adapter": {**loaded.stats, "empty_kpis": EMPTY, "first_day": str(MONDAY.date())},
        "checks": checks, "groups": groups, "changes": changes,
        "unavailability": _unavailability(loaded, scored), "offsets": per_offset,
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["run"])
    parser.add_argument("--data", type=Path, default=cooper_download.DEFAULT_TARGET)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    if os.environ.get(RUN_ENV) != "1":
        sys.exit(f"error: the arm C run needs {RUN_ENV}=1")
    differing = m8.freeze_differences()
    if differing:
        sys.exit(f"error: files differ from the freeze record: {differing}")
    if args.out.exists():
        sys.exit(f"error: {args.out} exists; arm C runs once")
    cooper_download.verify(args.data)
    result = analyse(args.data, review=REVIEW)
    m8._write_once(args.out, {
        "revision": cooper_download.REVISION, "commit": m7._git("rev-parse", "HEAD"), "packages": m8.packages(),
        **result,
    })
    for check in result["checks"]:
        print(f"{check['id']} {'pass' if check['passes'] else 'FAIL'}: {check['what']}")
    print(f"wrote {args.out}; cells to review are in {REVIEW} (not committed)")


if __name__ == "__main__":
    main()
