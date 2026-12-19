"""The detector job: read one dataset from MongoDB, score every window, write `detections`.

Reads datasets, cells, KPIs, handover relations and the change log. It never reads ground truth,
and it reads only the `dataset` block of the stored scenario configuration.
"""
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from bson import Binary
from pymongo import ReplaceOne

from .baseline import Deviations
from .features import Inputs, build_feature_table, load_feature_config
from .rules import TYPES, RulesConfig, score_table

# KPIs whose baseline the dashboard draws. A band is stored only for these, per cell.
DISPLAY_KPIS = (
    "rsrp_avg", "sinr_dl_avg", "sinr_ul_pusch", "ul_interference_dbm", "cqi_avg", "ul_bler",
    "ue_tx_power_avg_dbm", "prb_util_dl", "rrc_users_avg", "user_dl_tput_mbps", "erab_drop_rate",
    "ho_intra_sr", "sgnb_addition_sr", "scg_drop_rate",
)


def baseline_documents(
    baselines: Mapping[str, Deviations], *, dataset_id: str, start: pd.Timestamp
) -> List[Dict[str, Any]]:
    """One document per cell and display KPI: the hourly rolling median and MAD the detector used.

    Both arrays are float32, little-endian, one value per hour from `start`; NaN where the
    baseline had too little history. The band shown is median +- 3 x 1.4826 x MAD, as scored.
    """
    out = []
    for tech, dev in baselines.items():
        kpis = [k for k in DISPLAY_KPIS if k in dev.median.columns]
        index = dev.median.index
        names = index.get_level_values("cell_name")
        for name in pd.unique(names):
            rows = np.asarray(names == name)
            first = index[rows][0][1]
            for kpi in kpis:
                out.append({
                    "_id": f"{dataset_id}|{name}|{kpi}",
                    "dataset_id": dataset_id, "tech": tech, "cell_name": name, "kpi": kpi,
                    "start": first.to_pydatetime(),
                    "median": Binary(dev.median[kpi].to_numpy()[rows].astype("<f4").tobytes()),
                    "mad": Binary(dev.mad[kpi].to_numpy()[rows].astype("<f4").tobytes()),
                })
    return out


def load_inputs(db: Any, dataset_id: str) -> Tuple[Inputs, pd.Timestamp]:
    record = db.datasets.find_one({"dataset_id": dataset_id}, {"scenario_config.dataset": 1})
    if record is None:
        raise LookupError(f"no dataset '{dataset_id}' in this database; run the generator first")
    start = pd.Timestamp(record["scenario_config"]["dataset"]["start"])

    kpis: Dict[str, pd.DataFrame] = {}
    cells: List[Dict[str, Any]] = []
    for tech in ("lte", "nr"):
        frame = pd.DataFrame(
            db[f"kpis_{tech}"].find({"meta.dataset_id": dataset_id}, {"_id": False})
        )
        if len(frame):
            frame["cell_name"] = frame.pop("meta").str["cell_name"]
            kpis[tech] = frame.sort_values(["cell_name", "ts"]).reset_index(drop=True)
        for doc in db[f"cells_{tech}"].find({"dataset_id": dataset_id}).sort("cell_id", 1):
            cells.append({
                "cell_name": doc["cell_name"], "tech": tech, "site": doc["site_name"],
                "area_type": doc["area_type"], "duplex_mode": doc["duplex_mode"],
                "facing_sea": doc["facing_sea"], "pci": doc["pci"], "neighbors": list(doc["neighbors"]),
            })

    relations = pd.DataFrame([
        {"cell_name": d["meta"]["cell_name"], "neighbor": d["meta"]["neighbor"], "ts": d["ts"],
         "attempts": d["attempts"], "successes": d["successes"]}
        for d in db.ho_relations_lte.find({"meta.dataset_id": dataset_id}, {"_id": False})
    ], columns=["cell_name", "neighbor", "ts", "attempts", "successes"])

    columns = ["ts", "cell_name", "parameter", "old_value", "new_value"]
    log = pd.DataFrame(
        list(db.change_log.find({"dataset_id": dataset_id}, {"_id": False, **dict.fromkeys(columns, True)})),
        columns=columns,
    )
    log["ts"] = pd.to_datetime(log["ts"])
    return Inputs(kpis=kpis, cells=pd.DataFrame(cells), change_log=log, ho_relations=relations), start


def detection_documents(
    scored: pd.DataFrame,
    cells: pd.DataFrame,
    *,
    dataset_id: str,
    scorer: str,
    window_hours: int,
) -> List[Dict[str, Any]]:
    """One `detections` document per alert (docs/SPEC.md section 4)."""
    alerts = scored[scored["alert"]]
    site: Mapping[str, str] = dict(zip(cells["cell_name"], cells["site"], strict=True))
    visible: Dict[Tuple[Any, str], List[Tuple[str, str]]] = {}
    for row in alerts[~alerts["hidden"]].itertuples():
        visible.setdefault((row.window_end, site[row.cell_name]), []).append((row.cell_name, row.tech))

    out = []
    for record in alerts.to_dict("records"):
        name, tech, end = record["cell_name"], record["tech"], record["window_end"]
        same_site = visible.get((end, site[name]), [])
        out.append({
            "_id": f"{dataset_id}|{scorer}|{name}|{end.isoformat()}",
            "dataset_id": dataset_id,
            "tech": tech,
            "cell_name": name,
            "window": {
                "start": (end - pd.Timedelta(hours=window_hours)).to_pydatetime(),
                "end": end.to_pydatetime(),
            },
            "severity": float(record["severity"]),
            "scores": {t: float(record[f"score__{t}"]) for t in TYPES},
            "benign_likelihood": float(record["benign_likelihood"]),
            "status": str(record["status"]),
            "hidden": bool(record["hidden"]),
            "evidence": list(record["evidence"]),
            "also_affects": sorted(other for other, t in same_site if t != tech),
            "scorer": scorer,
        })
    return out


def run(
    db: Any,
    dataset_id: str,
    rules: RulesConfig,
    *,
    ends: Optional[Sequence[pd.Timestamp]] = None,
) -> int:
    """Score the dataset and make `detections` match the result. Returns the number stored."""
    inputs, start = load_inputs(db, dataset_id)
    config = load_feature_config()
    stored: Dict[str, Deviations] = {}
    table = build_feature_table(
        inputs, start, ends=ends, config=config, baseline_out=stored, volume_guard=rules.volume_guard
    )
    scored = score_table(table, rules)
    documents = detection_documents(
        scored, inputs.cells, dataset_id=dataset_id, scorer=rules.scorer, window_hours=config.window_hours
    )
    if documents:
        db.detections.bulk_write(
            [ReplaceOne({"_id": d["_id"]}, d, upsert=True) for d in documents], ordered=False
        )
    db.detections.delete_many({
        "dataset_id": dataset_id, "scorer": rules.scorer,
        "_id": {"$nin": [d["_id"] for d in documents]},
    })
    db.detections.create_index([("dataset_id", 1), ("window.end", 1)])
    # The band is the same for every scorer, so a rerun simply replaces it.
    bands = baseline_documents(stored, dataset_id=dataset_id, start=start)
    db.baselines.delete_many({"dataset_id": dataset_id})
    if bands:
        db.baselines.insert_many(bands, ordered=False)
    db.baselines.create_index([("dataset_id", 1), ("cell_name", 1), ("kpi", 1)])
    return len(documents)
