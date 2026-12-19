"""FastAPI application. Every endpoint reads; nothing writes.

Ground truth is served only by `/ground_truth`, and evaluation results only under `/eval`.
The detector endpoints never include either.
"""
import os
from datetime import timedelta
from typing import Any, Callable, Dict, List, Literal, Optional

import numpy as np
from fastapi import FastAPI, HTTPException
from pymongo import MongoClient

from ran_detect.rules import DETECTOR_CONFIG_PATH, load_rules
from ran_detect.runner import DISPLAY_KPIS

from .ranges import evaluation_ranges, seed_status

GLITCH = -9999.0
SIGMA = 1.4826
BAND_SIGMAS = 3.0
DRIFT_DB_PER_SEVERITY = 20.0
DEFAULT_SCORER = "rules_v2"
TYPES = ["interference_drift", "congestion", "coverage_hole", "step_change", "handover_cluster"]
DEFAULT_KPIS = "ul_interference_dbm,sinr_ul_pusch,prb_util_dl"
Tech = Literal["lte", "nr"]

NOTE = "Synthetic ground truth: injected by the simulator, never visible to the detector."
LIMITATION = (
    "Interference drift is found and typed only when it is large enough in effective dB. Over all "
    "drift events {detected:.2f} are detected and {typed:.2f} typed; from 2 dB effective "
    "{d2:.3f} are detected, and from 4 dB effective {t4:.3f} are typed."
)
HELD_OUT_LIMITATION = (
    "Over all drift events {detected:.2f} are detected and {typed:.2f} typed; from 2 dB effective "
    "{d2:.3f} are detected, and from 4 dB effective {t4:.3f} are typed."
)


def default_db() -> Any:
    client: MongoClient = MongoClient(
        os.getenv("MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin"),
        serverSelectionTimeoutMS=5000,
    )
    return client[os.getenv("MONGO_DB", "ran")]


def _top(scores: Dict[str, float]) -> tuple[str, float]:
    name = max(TYPES, key=lambda t: scores.get(t, 0.0))
    return name, float(scores.get(name, 0.0))


def _clean(doc: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in doc.items() if k != "_id"}


def _values(series: List[Any]) -> List[Optional[float]]:
    return [None if v is None or v == GLITCH or v != v else float(v) for v in series]


def create_app(get_db: Callable[[], Any] = default_db) -> FastAPI:
    app = FastAPI(title="RAN degradation detector", version="0.6.0")
    # Read only to put alerts that match no type into words; nothing is scored here.
    rules = load_rules(DETECTOR_CONFIG_PATH)
    report_score = rules.evidence.report_score

    def matched(scores: Dict[str, float]) -> bool:
        return _top(scores)[1] >= report_score

    def run_length(db: Any, d: Dict[str, Any], step_hours: int) -> int:
        """Consecutive window ends up to this one with a visible alert, as the watch rule counts them."""
        end, count = d["window"]["end"], 0
        for earlier in db.detections.find(
            {"dataset_id": d["dataset_id"], "scorer": d["scorer"], "cell_name": d["cell_name"],
             "window.end": {"$lte": end}}, {"window.end": 1, "hidden": 1},
        ).sort("window.end", -1):
            if earlier["hidden"] or earlier["window"]["end"] != end - timedelta(hours=step_hours * count):
                break
            count += 1
        return count

    def reason(db: Any, d: Dict[str, Any]) -> Optional[str]:
        """Why an alert that no fault type matches is where it is; None when a type does match."""
        if matched(d["scores"]):
            return None
        head, watch = "no fault type matches", rules.watch
        if d["hidden"]:
            return f"{head}; hidden as a stadium event or holiday"
        if d["status"] == "cause_pending":
            return f"{head}; younger than about 24 h, cause pending"
        if watch is None:
            return head
        if d["status"] == "watch":
            return f"{head}; weak alert, waits for {watch.windows} consecutive windows"
        run = run_length(db, d, int(watch.step_hours))
        if run >= watch.windows:
            return f"{head}; alert in {run} consecutive {int(watch.step_hours)} h windows"
        # Unmatched, listed and younger than the watch period: only the fast path lets that happen.
        return f"{head}; listed without waiting because several KPIs shifted far together"

    def dataset_db(dataset_id: str) -> Any:
        db = get_db()
        if db.datasets.find_one({"dataset_id": dataset_id}, {"_id": 1}) is None:
            raise HTTPException(404, f"no dataset '{dataset_id}'")
        return db

    def find_cell(db: Any, dataset_id: str, name: str) -> tuple[str, Dict[str, Any]]:
        for tech in ("lte", "nr"):
            doc = db[f"cells_{tech}"].find_one({"dataset_id": dataset_id, "cell_name": name})
            if doc:
                return tech, doc
        raise HTTPException(404, f"no cell '{name}' in dataset '{dataset_id}'")

    def latest_end(db: Any, dataset_id: str, scorer: str) -> Optional[Any]:
        doc = db.detections.find_one(
            {"dataset_id": dataset_id, "scorer": scorer}, {"window.end": 1}, sort=[("window.end", -1)]
        )
        return doc["window"]["end"] if doc else None

    def at_end(end: Optional[str], db: Any, dataset_id: str, scorer: str) -> Optional[Any]:
        from datetime import datetime

        return datetime.fromisoformat(end) if end else latest_end(db, dataset_id, scorer)

    def detection_row(db: Any, d: Dict[str, Any]) -> Dict[str, Any]:
        top, score = _top(d["scores"])
        return {
            "cell_name": d["cell_name"], "tech": d["tech"], "severity": d["severity"], "status": d["status"],
            "hidden": d["hidden"], "top_type": top, "top_score": score, "scores": d["scores"],
            "evidence": d["evidence"], "also_affects": d["also_affects"], "window": d["window"],
            "benign_likelihood": d["benign_likelihood"],
            "matched": matched(d["scores"]), "reason": reason(db, d),
        }

    def kpi_names(kpis: str) -> List[str]:
        names = [k for k in kpis.split(",") if k]
        unknown = [k for k in names if k not in DISPLAY_KPIS]
        if unknown:
            raise HTTPException(422, f"unknown KPI {unknown}; choose from {list(DISPLAY_KPIS)}")
        return names

    def series_of(db: Any, dataset_id: str, tech: str, cell: str, names: List[str],
                  start: Optional[str], end: Optional[str], scorer: str) -> Dict[str, Any]:
        from datetime import datetime

        window: Dict[str, Any] = {}
        if start:
            window["$gte"] = datetime.fromisoformat(start)
        if end:
            window["$lt"] = datetime.fromisoformat(end)
        query: Dict[str, Any] = {"meta.dataset_id": dataset_id, "meta.cell_name": cell}
        if window:
            query["ts"] = window
        rows = list(db[f"kpis_{tech}"].find(query, {"_id": 0}).sort("ts", 1))
        ts = [r["ts"] for r in rows]
        series = {k: _values([r.get(k) for r in rows]) for k in names}
        baseline: Dict[str, Any] = {}
        for doc in db.baselines.find({"dataset_id": dataset_id, "cell_name": cell, "kpi": {"$in": names}}):
            median = np.frombuffer(doc["median"], dtype="<f4").astype(float)
            mad = np.frombuffer(doc["mad"], dtype="<f4").astype(float)
            offsets = np.array([int((t - doc["start"]).total_seconds() // 3600) for t in ts], dtype=int)
            inside = (offsets >= 0) & (offsets < len(median))
            m = np.full(len(ts), np.nan)
            s = np.full(len(ts), np.nan)
            m[inside], s[inside] = median[offsets[inside]], mad[offsets[inside]]
            spread = BAND_SIGMAS * SIGMA * s
            baseline[doc["kpi"]] = {
                "median": _values(list(m)), "lo": _values(list(m - spread)), "hi": _values(list(m + spread)),
            }
        windows = [
            {"start": d["window"]["start"], "end": d["window"]["end"], "status": d["status"],
             "severity": d["severity"], "hidden": d["hidden"]}
            for d in db.detections.find(
                {"dataset_id": dataset_id, "scorer": scorer, "cell_name": cell,
                 **({"window.end": {"$lte": datetime.fromisoformat(end)}} if end else {})}
            ).sort("window.end", 1)
        ]
        return {"ts": ts, "series": series, "baseline": baseline, "alert_windows": windows}

    @app.get("/health")
    def health() -> Dict[str, str]:
        get_db().command("ping")
        return {"status": "ok"}

    @app.get("/meta/kpis")
    def meta_kpis() -> Dict[str, List[str]]:
        return {"kpis": list(DISPLAY_KPIS)}

    @app.get("/datasets")
    def datasets() -> List[Dict[str, Any]]:
        db = get_db()
        out = []
        for d in db.datasets.find({}, {"scenario_config": 0}).sort("dataset_id", 1):
            scorers = db.detections.distinct("scorer", {"dataset_id": d["dataset_id"]})
            out.append({
                "dataset_id": d["dataset_id"], "seed": d.get("seed"), "range_status": seed_status(d.get("seed", 0)),
                "date_range": d.get("date_range"), "counts": d.get("counts"), "scorers": sorted(scorers),
            })
        return out

    @app.get("/cells/{tech}")
    def cells(tech: Tech, dataset_id: str, end: Optional[str] = None, scorer: str = DEFAULT_SCORER) -> List[Dict[str, Any]]:
        db = dataset_db(dataset_id)
        when = at_end(end, db, dataset_id, scorer)
        latest = {
            d["cell_name"]: d for d in db.detections.find(
                {"dataset_id": dataset_id, "scorer": scorer, "tech": tech, "window.end": when}
            )
        } if when else {}
        out = []
        for c in db[f"cells_{tech}"].find({"dataset_id": dataset_id}).sort("cell_name", 1):
            d = latest.get(c["cell_name"])
            row = {
                "cell_name": c["cell_name"], "tech": tech, "site": c["site_name"], "lat": c["lat"], "lon": c["lon"],
                "area_type": c["area_type"], "duplex_mode": c["duplex_mode"], "facing_sea": c["facing_sea"],
                "pci": c["pci"], "anchor_lte_cell": c.get("anchor_lte_cell"),
                "latest": None,
            }
            if d:
                top, score = _top(d["scores"])
                row["latest"] = {"severity": d["severity"], "top_type": top, "top_score": score,
                                 "status": d["status"], "hidden": d["hidden"], "matched": matched(d["scores"])}
            out.append(row)
        return out

    @app.get("/detections")
    def detections(
        dataset_id: str, scorer: str = DEFAULT_SCORER, tech: Optional[Tech] = None, status: Optional[str] = None,
        hidden: Optional[bool] = None, cell_name: Optional[str] = None, start: Optional[str] = None,
        end: Optional[str] = None, min_severity: float = 0.0,
    ) -> List[Dict[str, Any]]:
        from datetime import datetime

        db = dataset_db(dataset_id)
        query: Dict[str, Any] = {"dataset_id": dataset_id, "scorer": scorer, "severity": {"$gte": min_severity}}
        for key, value in (("tech", tech), ("status", status), ("hidden", hidden), ("cell_name", cell_name)):
            if value is not None:
                query[key] = value
        window: Dict[str, Any] = {}
        if start:
            window["$gte"] = datetime.fromisoformat(start)
        if end:
            window["$lte"] = datetime.fromisoformat(end)
        if window:
            query["window.end"] = window
        found = db.detections.find(query).sort([("window.end", 1), ("cell_name", 1)])
        return [detection_row(db, d) for d in found]

    @app.get("/worklist")
    def worklist(
        dataset_id: str, end: Optional[str] = None, scorer: str = DEFAULT_SCORER, tech: Optional[Tech] = None,
        min_severity: float = 0.0, include: str = "",
    ) -> Dict[str, Any]:
        db = dataset_db(dataset_id)
        when = at_end(end, db, dataset_id, scorer)
        docs = list(db.detections.find(
            {"dataset_id": dataset_id, "scorer": scorer, "window.end": when}
        )) if when else []
        held = {"cause_pending": 0, "watch": 0, "hidden": 0}
        wanted = {"watch": "watch", "pending": "cause_pending"}
        extra = {wanted[w] for w in include.split(",") if w in wanted}
        typed: List[Dict[str, Any]] = []
        waiting: List[Dict[str, Any]] = []
        for d in docs:
            if tech and d["tech"] != tech:
                continue
            if d["hidden"]:
                held["hidden"] += 1
            elif d["status"] == "typed":
                typed.append(d)
            else:
                held[d["status"]] += 1
                if d["status"] in extra:
                    waiting.append(d)
        by_severity = lambda d: -d["severity"]  # noqa: E731
        items = []
        for group, label in ((sorted(typed, key=by_severity), False), (sorted(waiting, key=by_severity), True)):
            for d in group:
                if d["severity"] < min_severity:
                    continue
                row = detection_row(db, d)
                row["held_back"] = d["status"] if label else None
                items.append(row)
        for rank, row in enumerate(items, 1):
            row["rank"] = rank
        return {"end": when, "scorer": scorer, "held_back": held, "items": items}

    @app.get("/kpis/{tech}/{cell_name}")
    def kpis(
        tech: Tech, cell_name: str, dataset_id: str, kpis: str = DEFAULT_KPIS, start: Optional[str] = None,
        end: Optional[str] = None, scorer: str = DEFAULT_SCORER,
    ) -> Dict[str, Any]:
        db = dataset_db(dataset_id)
        found, _ = find_cell(db, dataset_id, cell_name)
        if found != tech:
            raise HTTPException(404, f"'{cell_name}' is not a {tech} cell")
        return series_of(db, dataset_id, tech, cell_name, kpi_names(kpis), start, end, scorer)

    @app.get("/correlation/{cell_name}")
    def correlation(
        cell_name: str, dataset_id: str, kpis: str = DEFAULT_KPIS, start: Optional[str] = None,
        end: Optional[str] = None, scorer: str = DEFAULT_SCORER,
    ) -> Dict[str, Any]:
        """`end` is the window end the flags are read at, and where the series stop."""
        db = dataset_db(dataset_id)
        tech, cell = find_cell(db, dataset_id, cell_name)
        names = kpi_names(kpis)
        when = at_end(end, db, dataset_id, scorer)

        def listed(name: str) -> bool:
            d = db.detections.find_one({"dataset_id": dataset_id, "scorer": scorer, "cell_name": name,
                                        "window.end": when})
            return bool(d and d["status"] == "typed" and not d["hidden"])

        # The partner is the other-technology cell on the same site. The anchor comes first; a same-site
        # cell that is on the worklist wins over an anchor that is not (a co-sited duct hits a sibling cell).
        other = "lte" if tech == "nr" else "nr"
        sibling = db[f"cells_{other}"].find({"dataset_id": dataset_id, "site_name": cell["site_name"]}).sort("cell_name", 1)
        anchors = (
            [cell["anchor_lte_cell"]] if tech == "nr" and cell.get("anchor_lte_cell")
            else [d["cell_name"] for d in db.cells_nr.find({"dataset_id": dataset_id, "anchor_lte_cell": cell_name})]
        )
        candidates = anchors + [d["cell_name"] for d in sibling if d["cell_name"] not in anchors]
        chosen = next((n for n in candidates if listed(n)), candidates[0] if candidates else None)
        partner = db[f"cells_{other}"].find_one({"dataset_id": dataset_id, "cell_name": chosen}) if chosen else None
        relation = None if partner is None else "anchor" if chosen in anchors else "same_site"
        cells_out = [(cell_name, tech)] + ([(partner["cell_name"], "nr" if tech == "lte" else "lte")] if partner else [])
        parts = {n: series_of(db, dataset_id, t, n, names, start, end, scorer) for n, t in cells_out}
        first = parts[cell_name]
        return {
            "cell_name": cell_name, "partner": partner["cell_name"] if partner else None, "relation": relation,
            "both_on_worklist": bool(partner and listed(cell_name) and listed(partner["cell_name"])),
            "ts": first["ts"], "series": {n: p["series"] for n, p in parts.items()},
            "baseline": {n: p["baseline"] for n, p in parts.items()},
            "alert_windows": {n: p["alert_windows"] for n, p in parts.items()},
        }

    @app.get("/changes/{cell_name}")
    def changes(cell_name: str, dataset_id: str) -> List[Dict[str, Any]]:
        db = dataset_db(dataset_id)
        find_cell(db, dataset_id, cell_name)
        found = db.change_log.find({"dataset_id": dataset_id, "cell_name": cell_name}).sort("ts", 1)
        return [{k: d[k] for k in ("ts", "parameter", "old_value", "new_value")} for d in found]

    @app.get("/ground_truth")
    def ground_truth(dataset_id: str) -> Dict[str, Any]:
        db = dataset_db(dataset_id)
        events = []
        for g in db.ground_truth.find({"dataset_id": dataset_id}).sort([("start", 1), ("scenario_id", 1)]):
            drift = g["scenario_type"] == "interference_drift"
            events.append({
                "scenario_id": g["scenario_id"], "scenario_type": g["scenario_type"], "label": g["label"],
                "tech": g["tech"], "cell_names": g["cell_names"], "start": g["start"], "end": g["end"],
                "severity": g["severity"], "effective_db": g["severity"] * DRIFT_DB_PER_SEVERITY if drift else None,
            })
        return {"synthetic": True, "note": NOTE, "events": events}

    @app.get("/eval/ranges")
    def eval_ranges() -> List[Dict[str, str]]:
        return evaluation_ranges()

    @app.get("/eval/runs")
    def eval_runs() -> List[Dict[str, Any]]:
        out = []
        for r in get_db().eval_runs.find({}, {"_id": 0, "marks": 1, "run_id": 1, "label": 1, "rules": 1,
                                              "range": 1, "status": 1, "arm": 1}).sort("run_id", 1):
            marks = r.pop("marks", [])
            out.append({**r, "marks_passed": sum(bool(m["passes"]) for m in marks), "marks_total": len(marks)})
        return out

    def run_or_404(run_id: str) -> Dict[str, Any]:
        run = get_db().eval_runs.find_one({"run_id": run_id}, {"_id": 0})
        if run is None:
            raise HTTPException(404, f"no evaluation run '{run_id}'")
        return dict(run)

    @app.get("/eval/runs/{run_id}")
    def eval_run(run_id: str) -> Dict[str, Any]:
        return run_or_404(run_id)

    @app.get("/eval/events")
    def eval_events(run_id: str, scenario_type: Optional[str] = None) -> List[Dict[str, Any]]:
        run_or_404(run_id)
        query: Dict[str, Any] = {"run_id": run_id}
        if scenario_type:
            query["scenario_type"] = scenario_type
        return [_clean(d) for d in get_db().eval_events.find(query).sort([("seed", 1), ("scenario_id", 1)])]

    @app.get("/eval/limitations")
    def eval_limitations() -> Dict[str, Any]:
        def measured(sentence: str, **query: str) -> Optional[Dict[str, Any]]:
            run = get_db().eval_runs.find_one({"rules": DEFAULT_SCORER, **query}, {"_id": 0})
            if run is None:
                return None
            v, d = run["values"], run["drift_all"]
            d2, t4 = v["mixed/detected__drift_2db"], v["mixed/typed__drift_4db"]
            return {
                "range": run["range"], "status": run["status"], "arm": run.get("arm"), "drift_all": d,
                "drift_2db_detected": d2, "drift_4db_typed": t4,
                "text": sentence.format(detected=d["detected"] + 1e-9, typed=d["typed"] + 1e-9, d2=d2, t4=t4),
            }

        out = measured(LIMITATION, status="validation (spent)")
        if out is None:
            raise HTTPException(404, "no spent validation run is published; run ran_eval.publish")
        return {**out, "held_out": measured(HELD_OUT_LIMITATION, status="held-out (spent)", arm="A")}

    return app


app = create_app()
