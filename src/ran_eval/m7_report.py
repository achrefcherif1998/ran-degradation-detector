"""Write the Milestone 7 results document and the published runs from docs/m7/heldout.json.

    python -m ran_eval.m7_report

Nothing is computed from data here: every number is read from the committed output of the one
held-out run, and from docs/m5b/validate.json for the column of seeds 101-110. No seed is
generated or scored.
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import detection_m5b as marks_m5b

HELDOUT = Path("docs/m7/heldout.json")
VALIDATE = Path("docs/m5b/validate.json")
RESULTS = Path("docs/M7_RESULTS.md")
PUBLISHED = Path("docs/m7/eval_published.json")
ARMS = ("a", "b")
RULES = ("rules_v2", "rules_v1")
PARTS = ("mixed", "nr", "healthy", "low")
STATUS = "held-out (spent)"
DB_BINS = [(0, 1), (1, 2), (2, 4), (4, 7), (7, 10), (10, math.inf)]
ARM_B_NOTE = (
    "Arm B tests traffic and noise shape, not different physics: both models share the KPI relationships "
    "and the same author."
)
LABELS = {
    "a": "Milestone 7 held-out, arm A (first simulator), rules_v2",
    "b": "Milestone 7 held-out, arm B (v2 traffic and noise shape, not different physics), rules_v2",
}


def _finite(value: Optional[float]) -> Optional[float]:
    return value if value is not None and math.isfinite(value) else None


# --- published runs ---

def published_runs(heldout: Mapping[str, Any]) -> List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    """One dashboard run per arm (rules_v2), with its events. Arms are never pooled."""
    seeds = heldout["seeds"]
    runs = []
    for arm in ARMS:
        block = heldout["arms"][arm]["rules_v2"]
        values, mixed = block["values"], block["details"]["mixed"]
        run_id = f"m7-{arm}-rules_v2"
        marks = [
            {
                "metric": m["metric"], "value": _finite(m["value"]), "mark": m["mark"], "passes": m["passes"],
                "interval": [_finite(x) for x in m["interval"]] if m["interval"] else None, "narrow": m["narrow"],
            }
            for m in heldout["arms"][arm]["marks"]
        ]
        doc = {
            "run_id": run_id, "arm": arm.upper(), "label": LABELS[arm], "rules": "rules_v2", "split": "heldout",
            "seeds": [seeds[0], seeds[-1]], "range": f"{seeds[0]}-{seeds[-1]}", "status": STATUS,
            "commit": heldout["commit"], "marks": marks,
            "values": {k: _finite(v) for k, v in values.items()},
            "intervals": {k: [_finite(x) for x in v] for k, v in mixed["intervals"].items()},
            "drift_all": {
                "events": int(mixed["events"]["interference_drift"]),
                "detected": values["mixed/detected__interference_drift"],
                "typed": values["mixed/typed__interference_drift"],
            },
            "confusion": mixed["confusion"], "calibration": block["reported"]["mixed"]["calibration"],
        }
        events = [
            {**e, "run_id": run_id} for part in ("mixed", "nr") for e in block["reported"][part]["events"]
        ]
        runs.append((doc, events))
    return runs


# --- predictions (protocol section 7) ---

def scorecard(heldout: Mapping[str, Any]) -> List[Dict[str, str]]:
    a, b = (heldout["arms"][arm]["rules_v2"]["values"] for arm in ARMS)
    passed = {arm: sum(m["passes"] for m in heldout["arms"][arm]["marks"]) for arm in ARMS}
    healthy, drift = "healthy/false_per_100_cells_week", "mixed/detected__drift_2db"
    delay, typed = "mixed/delay__interference_drift", "mixed/typed__handover_cluster"
    step = "mixed/delay__step_change"

    def judge(held: bool) -> str:
        return "right" if held else "wrong"

    def row(key: str, what: str, said_a: str, got_a: str, held_a: bool, said_b: str, got_b: str,
            held_b: bool) -> Dict[str, str]:
        return {"id": key, "what": what, "said_a": said_a, "got_a": got_a, "a": judge(held_a),
                "said_b": said_b, "got_b": got_b, "b": judge(held_b)}

    return [
        row("P1", "healthy false episodes (<= 1.30)",
            "pass, 1.10-1.30", f"{a[healthy]:.2f}, miss", 1.10 <= a[healthy] <= 1.30,
            "miss, above A", f"{b[healthy]:.2f}, miss", b[healthy] > 1.30 and b[healthy] > a[healthy]),
        row("P2", "drift detected from 2 dB (>= 0.90)",
            "miss", f"{a[drift]:.3f}, pass", a[drift] < 0.90,
            "miss, below A", f"{b[drift]:.3f}, pass", b[drift] < 0.90 and b[drift] < a[drift]),
        row("P3", "drift median delay (<= 96h)",
            "miss", f"{a[delay]:g}h, pass", a[delay] > 96,
            "miss, longer than A", f"{b[delay]:g}h, pass", b[delay] > 96 and b[delay] > a[delay]),
        row("P4", "handover typed (>= 0.90)",
            "pass", f"{a[typed]:.3f}, pass", a[typed] >= 0.90,
            "miss, below A", f"{b[typed]:.3f}, pass", b[typed] < 0.90 and b[typed] < a[typed]),
        row("P5", "step median delay (<= 24h)",
            "miss", f"{a[step]:g}h, pass", a[step] > 24,
            "miss, not shorter than A", f"{b[step]:g}h, miss", b[step] > 24 and b[step] >= a[step]),
        row("P6", "marks passed, of 41",
            "36 to 40", str(passed["a"]), 36 <= passed["a"] <= 40,
            "fewer than A, at most 33", str(passed["b"]), passed["b"] < passed["a"] and passed["b"] <= 33),
    ]


# --- the document ---

def _number(value: Optional[float]) -> str:
    if value is None or math.isnan(value):
        return "-"
    if math.isinf(value):
        return "never"
    return f"{value:.4g}" if abs(value) >= 10 else f"{value:.3f}"


def _interval(interval: Optional[Sequence[float]]) -> str:
    return f"{_number(interval[0])} to {_number(interval[1])}" if interval else "none"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> List[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    return lines + ["| " + " | ".join(r) + " |" for r in rows] + [""]


def _result(mark: Mapping[str, Any]) -> str:
    return mark["result"] + (", narrow" if mark["narrow"] else "")


def _marks_section(heldout: Mapping[str, Any], validate: Mapping[str, Any]) -> List[str]:
    old = {r["metric"]: r for r in marks_m5b.check_marks(validate["rules_v2"]["values"]).to_dict("records")}
    a, b = (heldout["arms"][arm]["marks"] for arm in ARMS)
    rows = []
    for x, y in zip(a, b, strict=True):
        was = old[x["metric"]]
        rows.append([
            f"`{x['metric']}`", x["mark"], f"{_number(was['value'])} {'pass' if was['passes'] else 'miss'}",
            _number(x["value"]), _interval(x["interval"]), _result(x),
            _number(y["value"]), _interval(y["interval"]), _result(y),
        ])
    lines = ["## Every mark", "",
             "Pooled over the 30 datasets of a family. Intervals are 95% bootstrap over datasets. *Narrow*: the "
             "interval contains the threshold. *Never*: at least half the events never reached that stage. The "
             "placebo and the PCI count have no interval. Seeds 101-110 are the Milestone 5b validation "
             "(10 datasets per family).", ""]
    lines += _table(["Mark", "Required", "101-110", "A value", "A interval", "A",
                     "B value", "B interval", "B"], rows)
    lines += ["## Misses", "",
              "A miss stays a miss: no rerun, retuning or replacement quantity.", ""]
    misses = []
    for arm, marks in (("A", a), ("B", b)):
        for m in marks:
            if m["passes"]:
                continue
            threshold = marks_m5b.MARKS[m["metric"]].threshold
            gap = abs(m["value"] - threshold)
            misses.append([
                arm, f"`{m['metric']}`", _number(m["value"]), m["mark"], _number(gap),
                "yes" if m["narrow"] else "no", "no" if old[m["metric"]]["passes"] else "yes",
            ])
    lines += _table(["Arm", "Mark", "Value", "Required", "Off by", "Interval contains threshold",
                     "Also missed on 101-110"], misses)
    return lines


def _reported_section(heldout: Mapping[str, Any]) -> List[str]:
    arms = heldout["arms"]
    keys = [(arm, rules) for arm in ARMS for rules in RULES]
    head = [f"{arm.upper()} {rules}" for arm, rules in keys]

    def block(arm: str, rules: str) -> Mapping[str, Any]:
        return arms[arm][rules]

    lines = ["## Reported without marks", "", "Per arm, `rules_v2` next to `rules_v1`. No mark refers to any of this.",
             "", "### Drift over all events (m4_mixed)", ""]
    rows = []
    for name, key in (("detected", "mixed/detected__interference_drift"), ("typed", "mixed/typed__interference_drift"),
                      ("median delay, h", "mixed/delay__interference_drift")):
        rows.append([name] + [_number(block(*k)["values"][key]) for k in keys])
    rows.append(["events"] + [str(block(*k)["details"]["mixed"]["events"]["interference_drift"]) for k in keys])
    lines += _table(["", *head], rows)

    lines += ["### Drift by effective dB (m4_mixed)", "", "Each cell is events: detected / typed.", ""]
    rows = []
    for lo, hi in DB_BINS:
        row = [f"{lo}+" if math.isinf(hi) else f"{lo}-{hi}"]
        for k in keys:
            inside = [
                e for e in block(*k)["reported"]["mixed"]["events"]
                if e["scenario_type"] == "interference_drift" and lo <= e["effective_db"] < hi
            ]
            found, typed = (sum(bool(e[x]) for e in inside) for x in ("detected", "typed"))
            row.append(f"{len(inside)}: {found} / {typed}")
        rows.append(row)
    lines += _table(["Effective dB", *head], rows)

    lines += ["### Target-side coverage hole against handover", "",
              "Decoys are handover failures that are not a PCI problem; each cell is typed as handover / decoys. "
              "The last two rows are the confusion between injected coverage holes and handover clusters.", ""]
    rows = []
    for name, kind in (("target-side coverage hole decoys", "target_coverage_hole"), ("X2 fault decoys", "x2_fault")):
        row = [name]
        for k in keys:
            hit, total = block(*k)["details"]["nr"]["counts"]["decoys_by_kind"][kind]
            row.append(f"{hit} / {total}")
        rows.append(row)
    for name, injected, typed_as in (("coverage holes typed as handover", "coverage_hole", "handover_cluster"),
                                     ("handover clusters typed as coverage hole", "handover_cluster", "coverage_hole")):
        rows.append([name] + [_number(block(*k)["details"]["mixed"]["confusion"][injected][typed_as]) for k in keys])
    lines += _table(["", *head], rows)

    lines += ["### Confusion matrices (m4_mixed)", "",
              "Share of each injected type's events whose score for a type reaches 0.5 on the worklist. A row can "
              "add to more than 1.", ""]
    for arm, rules in keys:
        matrix = block(arm, rules)["details"]["mixed"]["confusion"]
        columns = list(next(iter(matrix.values())))
        lines += [f"**Arm {arm.upper()}, {rules}**", ""]
        lines += _table(["Injected", *columns],
                        [[kind, *(_number(matrix[kind][c]) for c in columns)] for kind in matrix])

    lines += ["### Worklist rows that match no type", "", "Share of worklist cell-windows (matching / all).", ""]
    rows = []
    for part in PARTS:
        row = [part]
        for k in keys:
            r = block(*k)["reported"][part]
            total, none = r["worklist_rows"], r["worklist_rows_matching_no_type"]
            row.append(f"{none / total:.1%} of {total}" if total else "no rows")
        rows.append(row)
    lines += _table(["Family", *head], rows)

    lines += ["### False episodes in `watch` and `cause_pending`", "", "Per 100 cells per week.", ""]
    rows = []
    for part in ("healthy", "low", "mixed"):
        for status in ("watch", "cause_pending"):
            key = f"{part}/{status}_false_per_100_cells_week"
            rows.append([f"{part}, {status}"] + [_number(block(*k)["values"][key]) for k in keys])
    lines += _table(["", *head], rows)

    lines += ["### Reliability of the match score, and Brier score", "",
              "Descriptive; nothing is fitted and the score is not a probability. Per bin of the top score: "
              "alerts, share that sit on an event of that type.", ""]
    for part in PARTS:
        calibrations = [block(*k)["reported"][part]["calibration"] for k in keys]
        rows = []
        for i, first in enumerate(calibrations[0]["bins"]):
            row = [f"{first['lo']:.1f}-{first['hi']:.1f}"]
            for c in calibrations:
                b = c["bins"][i]
                row.append(f"{b['n']}: {_number(b['observed'])}")
            rows.append(row)
        rows.append(["Brier"] + [_number(c["brier"]) for c in calibrations])
        lines += [f"**{part}**", ""] + _table(["Top score", *head], rows)

    lines += ["### `rules_v1` next to `rules_v2` on the marked quantities", "",
              "`rules_v1` carries no marks.", ""]
    rows = [[f"`{name}`"] + [_number(block(*k)["values"].get(name)) for k in keys] for name in marks_m5b.MARKS]
    lines += _table(["Quantity", *head], rows)
    return lines


def results_markdown(heldout: Mapping[str, Any], validate: Optional[Mapping[str, Any]] = None) -> str:
    validate = validate or json.loads(VALIDATE.read_text(encoding="utf-8"))
    passed = {arm: sum(m["passes"] for m in heldout["arms"][arm]["marks"]) for arm in ARMS}
    lines = [
        "# Milestone 7 results: held-out evaluation on seeds 1001-1030", "",
        f"**Arm A passes {passed['a']} of 41 marks. Arm B passes {passed['b']} of 41.** The arms are never "
        "pooled. All data is synthetic.", "",
        "- Arm A is the simulator of Milestone 5b on unseen seeds. Arm B is the second traffic and noise model "
        "with wider event ranges.",
        f"- {ARM_B_NOTE}",
        "- **The cause of the arm B failure is not identified.** Under the protocol, a broad failure of arm B "
        "means `rules_v2` is specific to the first simulator.",
        "- `rules_v2` was frozen; marks and predictions were [committed before the run](M7_PROTOCOL.md). Output: "
        f"[`m7/heldout.json`](m7/heldout.json), run commit `{heldout['commit'][:7]}`, committed unmodified.",
        "- One run, resumed once. Two datasets (arm A, `m5b_nr`, seeds 1010 and 1027) failed to build; the one "
        "traceback kept (seed 1027) is a `PermissionError` on the harness's folder rename, outside frozen code. "
        "The resume rebuilt both with the same sha256 as the files the first attempt had written.",
        "- **Seeds 1001-1030 are now spent.**",
        "", "Written by `python -m ran_eval.m7_report` from the two output files.", "",
    ]
    lines += _marks_section(heldout, validate)
    lines += ["## Predictions of section 7", "",
              "Each is judged as written: every part of it must hold to be right.", ""]
    rows = [[r["id"], r["what"], r["said_a"], r["got_a"], f"**{r['a']}**",
             r["said_b"], r["got_b"], f"**{r['b']}**"] for r in scorecard(heldout)]
    lines += _table(["#", "Quantity", "A predicted", "A got", "A", "B predicted", "B got", "B"], rows)
    right = {arm: sum(r[arm] == "right" for r in scorecard(heldout)) for arm in ARMS}
    lines += [f"Right: {right['a']} of 6 for arm A, {right['b']} of 6 for arm B.", ""]
    lines += _reported_section(heldout)
    return "\n".join(lines).rstrip() + "\n"


def main() -> None:
    heldout = json.loads(HELDOUT.read_text(encoding="utf-8"))
    RESULTS.write_text(results_markdown(heldout), encoding="utf-8", newline="\n")
    runs = [{"run": d, "events": e} for d, e in published_runs(heldout)]
    PUBLISHED.write_text(json.dumps(runs, indent=1, sort_keys=True, allow_nan=False), encoding="utf-8",
                         newline="\n")
    print(f"wrote {RESULTS} and {PUBLISHED}")


if __name__ == "__main__":
    main()
