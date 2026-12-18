"""Data preparation for the dashboard: plain functions, tested without Streamlit."""
import math
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

DRIFT_EDGES = [0.0, 1.0, 2.0, 4.0, 7.0, 10.0, math.inf]
MARK_DB = (2.0, 4.0)
WARMUP_DAYS = 21
WINDOW_STEP_H = 6
WINDOW_HOURS = 72


def share(value: float, places: int = 2) -> str:
    """A share rounded half up, so 0.475 reads 0.48 here as in the README (float formatting gives 0.47)."""
    return f"{value + 1e-9:.{places}f}"


def parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts)


def window_ends(date_range: Mapping[str, str]) -> List[str]:
    """Window ends the detector scores: every 6 h from the end of the warm-up to one hour past the data."""
    start, last = parse(date_range["start"]), parse(date_range["end"]) + timedelta(hours=1)
    out, t = [], start + timedelta(days=WARMUP_DAYS + 1)
    while t <= last:
        out.append(t.isoformat())
        t += timedelta(hours=WINDOW_STEP_H)
    return out


def held_back_text(held: Mapping[str, int]) -> str:
    """The banner that keeps the worklist from being silently shorter than the alerts."""
    pending, watch, hidden = held.get("cause_pending", 0), held.get("watch", 0), held.get("hidden", 0)
    return (
        f"Not on the list at this window end: {pending} alert(s) younger than about 24 h (cause pending), "
        f"{watch} weak alert(s) on watch, {hidden} hidden as stadium event or holiday."
    )


def merge_spans(windows: Iterable[Mapping[str, Any]], *, hours: int = WINDOW_HOURS) -> List[Tuple[datetime, datetime]]:
    """Union of the scored windows (each `hours` long, ending at `end`) as disjoint spans."""
    spans = sorted((parse(w["end"]) - timedelta(hours=hours), parse(w["end"])) for w in windows)
    merged: List[Tuple[datetime, datetime]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def split_windows(windows: Sequence[Mapping[str, Any]]) -> Dict[str, List[Mapping[str, Any]]]:
    """Alert windows by how the worklist treats them: on the list, held back, hidden."""
    groups: Dict[str, List[Mapping[str, Any]]] = {"worklist": [], "held back": [], "hidden": []}
    for w in windows:
        key = "hidden" if w["hidden"] else "worklist" if w["status"] == "typed" else "held back"
        groups[key].append(w)
    return groups


def active_truth(events: Sequence[Mapping[str, Any]], end: str) -> List[Mapping[str, Any]]:
    t = parse(end)
    return [e for e in events if parse(e["start"]) < t <= parse(e["end"]) + timedelta(hours=WINDOW_HOURS)]


def truth_cells(events: Sequence[Mapping[str, Any]], end: str) -> Set[str]:
    return {c for e in active_truth(events, end) for c in e["cell_names"]}


def truth_for_cell(events: Sequence[Mapping[str, Any]], cell: str) -> List[Mapping[str, Any]]:
    return [e for e in events if cell in e["cell_names"]]


def wilson(hits: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    """95% Wilson interval for a proportion; (nan, nan) for an empty bin."""
    if n == 0:
        return math.nan, math.nan
    p = hits / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def bin_label(lo: float, hi: float) -> str:
    return f"{lo:g}+ dB" if math.isinf(hi) else f"{lo:g}-{hi:g} dB"


def drift_bins(events: Sequence[Mapping[str, Any]], edges: Sequence[float] = DRIFT_EDGES) -> List[Dict[str, Any]]:
    """Detection and typing rate by effective dB, with counts and intervals. Events without a dB value are skipped."""
    rows = []
    for lo, hi in zip(edges[:-1], edges[1:], strict=True):
        inside = [e for e in events if e.get("effective_db") is not None and lo <= e["effective_db"] < hi]
        n, found, typed = len(inside), sum(bool(e["detected"]) for e in inside), sum(bool(e["typed"]) for e in inside)
        d_lo, d_hi = wilson(found, n)
        t_lo, t_hi = wilson(typed, n)
        rows.append({
            "bin": bin_label(lo, hi), "lo": lo, "hi": hi, "events": n, "detected": found, "typed": typed,
            "detected_rate": found / n if n else math.nan, "detected_ci": (d_lo, d_hi),
            "typed_rate": typed / n if n else math.nan, "typed_ci": (t_lo, t_hi),
        })
    return rows


def drift_outcome(event: Mapping[str, Any]) -> str:
    return "typed" if event["typed"] else "detected, not typed" if event["detected"] else "not detected"


def marks_rows(run: Mapping[str, Any]) -> List[Dict[str, Any]]:
    intervals = run.get("intervals") or {}
    rows = []
    for m in run["marks"]:
        key = m["metric"].removeprefix("mixed/")
        ci = intervals.get(key) if m["metric"].startswith("mixed/") else None
        ci = m.get("interval", ci)  # held-out runs carry each mark's own interval
        # None is a delay that was never reached.
        rows.append({
            "mark": m["metric"], "required": m["mark"],
            "value": None if m["value"] is None else round(m["value"], 3),
            "95% interval": "-".join("never" if x is None else f"{x:.2f}" for x in ci) if ci else "",
            "narrow": "narrow" if m.get("narrow") else "",
            "result": "pass" if m["passes"] else "MISS",
        })
    return rows


def run_label(run: Mapping[str, Any]) -> str:
    arm = f", arm {run['arm']}" if run.get("arm") else ""
    return f"seeds {run['range']}, {run['status']}{arm}: {run['rules']}"


def confusion_matrix(run: Mapping[str, Any]) -> Tuple[List[str], List[str], List[List[float]]]:
    kinds = list(run["confusion"])
    columns = list(next(iter(run["confusion"].values()))) if kinds else []
    return kinds, columns, [[run["confusion"][k][c] for c in columns] for k in kinds]


def delays_by_type(events: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    return [{"type": e["scenario_type"], "delay_h": e["delay_h"]} for e in events if e.get("delay_h") is not None]


def calibration_points(calibration: Mapping[str, Any]) -> List[Tuple[float, float, int]]:
    return [(b["mean_score"], b["observed"], b["n"]) for b in calibration["bins"] if b["n"]]


def type_label(alert: Mapping[str, Any]) -> str:
    """The top type, or "unexplained" when no type scored high enough to give a reason."""
    return alert["top_type"] if alert.get("matched", True) else "unexplained"


def evidence_lines(alert: Mapping[str, Any]) -> List[str]:
    """The detector's evidence; for an unmatched alert, why it is there."""
    return list(alert["evidence"]) or ([alert["reason"]] if alert.get("reason") else [])


def headline(item: Mapping[str, Any]) -> str:
    """The evidence line of the top type, so the table does not show another type's reasons."""
    lines = evidence_lines(item)
    own = [line for line in lines if line.startswith(f"{item['top_type']}:")]
    return (own or lines or [""])[0]


def worklist_rows(items: Sequence[Mapping[str, Any]], truth: Optional[Set[str]] = None) -> List[Dict[str, Any]]:
    rows = []
    for i in items:
        row = {
            "rank": i["rank"], "tech": i["tech"].upper(), "cell": i["cell_name"], "severity": round(i["severity"], 3),
            "type": type_label(i), "score": round(i["top_score"], 2),
            "evidence": headline(i),
            "also affects": ", ".join(i["also_affects"]),
        }
        if i.get("held_back"):
            row["state"] = i["held_back"]
        if truth is not None:
            row["synthetic truth"] = "yes" if i["cell_name"] in truth else ""
        rows.append(row)
    return rows
