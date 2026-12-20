"""Write the Milestone 8 documents from the committed outputs (docs/M8_PROTOCOL.md section 10).

    python -m ran_eval.m8_report results            # docs/M8_RESULTS.md from docs/m8/validate.json
    python -m ran_eval.m8_report cooper             # docs/COOPER_RESULTS.md from docs/m8/cooper.json

Nothing is computed from data here: every number is read from the output files.
"""
import argparse
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from .m7_report import _interval, _number, _table

VALIDATE = Path("docs/m8/validate.json")
TUNE = Path("docs/m8/tune.json")
COOPER = Path("docs/m8/cooper.json")
REVIEW_NOTES = Path("docs/m8/cooper_review.md")
RESULTS = Path("docs/M8_RESULTS.md")
COOPER_RESULTS = Path("docs/COOPER_RESULTS.md")
ARMS = ("a", "a_counted", "b")
NAMES = {"a": "A", "a_counted": "A-counted", "b": "B"}
RULES = ("rules_v2", "rules_v3")
HEALTHY, LOW = "healthy/false_per_100_cells_week", "low/precision"
BANDS = ("low", "middle", "high", "all")
CITATION = (
    'Sousa et al., "COOPER: An Open Dataset of Synthetic Mobile Network Performance Indicators for '
    'Reproducible Research", ICT 2026, doi 10.1109/ICT70370.2026.11594714.'
)


def _value(data: Mapping[str, Any], arm: str, rules: str, metric: str) -> float:
    return float(data["arms"][arm][rules]["values"].get(metric, math.nan))


def _passed(data: Mapping[str, Any], arm: str, rules: str) -> int:
    return sum(bool(m["passes"]) for m in data["arms"][arm][rules]["marks"])


def _mark(data: Mapping[str, Any], arm: str, rules: str, metric: str) -> Mapping[str, Any]:
    return next(m for m in data["arms"][arm][rules]["marks"] if m["metric"] == metric)


def _detected(data: Mapping[str, Any], arm: str, part: str) -> float:
    pairs = data["arms"][arm].get("paired_events", {}).get(part)
    return float(sum(t["detected_v3"] for t in pairs["by_type"].values())) if pairs else math.nan


# --- predictions (protocol section 4) ---

def scorecard(data: Mapping[str, Any]) -> List[Dict[str, str]]:
    """Each prediction as written: every part must hold. "not obtained" if a value is missing."""
    rows: List[Dict[str, str]] = []

    def row(key: str, said: str, values: Sequence[float], got: str, held: bool) -> None:
        judged = "not obtained" if any(math.isnan(v) for v in values) else ("right" if held else "wrong")
        rows.append({"id": key, "said": said, "got": got, "judged": judged})

    def count(arm: str) -> float:
        incomplete = data["arms"][arm].get("not_completed")
        return math.nan if incomplete else float(_passed(data, arm, "rules_v3"))

    for key, arm, low, high in (("P-A1", "a", 38, 40), ("P-AC1", "a_counted", 35, 39), ("P-B1", "b", 19, 26)):
        n = count(arm)
        row(key, f"arm {NAMES[arm]} passes {low} to {high} of 41", [n], f"{_passed(data, arm, 'rules_v3')} of 41",
            low <= n <= high)

    healthy = _value(data, "a_counted", "rules_v3", HEALTHY)
    row("P-AC2", "A-counted healthy false episodes 1.1 to 1.7, miss", [healthy], _number(healthy),
        1.1 <= healthy <= 1.7 and healthy > 1.30)
    typed = _value(data, "a_counted", "rules_v3", "nr/typed__coverage_hole")
    exact = _value(data, "a", "rules_v3", "nr/typed__coverage_hole")
    row("P-AC3", "A-counted 5G coverage hole typed 0.45 to 0.70, miss, below arm A", [typed, exact],
        f"{_number(typed)} (arm A {_number(exact)})", 0.45 <= typed <= 0.70 and typed < exact)
    detected = [_detected(data, arm, part) for part in ("mixed", "nr") for arm in ("a", "a_counted")]
    row("P-AC4", "events detected, A-counted within 3% of arm A (mixed and NR)", detected,
        f"mixed {detected[1]:.0f} of {detected[0]:.0f}, NR {detected[3]:.0f} of {detected[2]:.0f}",
        all(abs(b - a) <= 0.03 * a for a, b in (detected[:2], detected[2:])))

    for key, metric, bottom, top, what in (
        ("P-B2", HEALTHY, 4.0, 6.0, "B healthy false episodes 4 to 6, miss"),
        ("P-B3", LOW, 0.15, 0.27, "B low-density precision 0.15 to 0.27, miss"),
        ("P-B4", "mixed/precision", 0.63, 0.77, "B mixed precision 0.63 to 0.77, miss"),
    ):
        got = _value(data, "b", "rules_v3", metric)
        row(key, what, [got], _number(got),
            bottom <= got <= top and not _mark(data, "b", "rules_v3", metric)["passes"])

    step = _value(data, "b", "rules_v3", "mixed/typed__step_change")
    hole = _value(data, "b", "rules_v3", "mixed/typed__coverage_hole")
    row("P-B5", "B step typed above 0.3 and coverage hole typed above 0.4, both miss", [step, hole],
        f"{_number(step)}, {_number(hole)}", 0.3 < step < 0.75 and 0.4 < hole < 0.80)
    found = _value(data, "b", "rules_v3", "mixed/detected__handover_cluster")
    named = _value(data, "b", "rules_v3", "mixed/typed__handover_cluster")
    row("P-B6", "B handover detected and typed pass; typed the closer of the two", [found, named],
        f"{_number(found)}, {_number(named)}",
        found >= 0.85 and named >= 0.90 and named - 0.90 < found - 0.85)

    v2, v3 = (_value(data, "b", r, HEALTHY) for r in RULES)
    row("B1", "healthy false episodes at most half of rules_v2", [v2, v3], f"{_number(v3)} against {_number(v2)}",
        v3 <= v2 / 2)
    p2, p3 = (_value(data, "b", r, LOW) for r in RULES)
    row("B2", "low-density precision at least double rules_v2", [p2, p3], f"{_number(p3)} against {_number(p2)}",
        p3 >= 2 * p2)
    lost = [a["metric"] for a, b in zip(data["arms"]["b"]["rules_v2"]["marks"], data["arms"]["b"]["rules_v3"]["marks"],
                                        strict=True) if a["passes"] and not b["passes"]]
    complete = math.nan if data["arms"]["b"].get("not_completed") else 0.0
    row("B3", "every arm B mark rules_v2 passes, rules_v3 passes", [complete],
        "holds" if not lost else "lost: " + ", ".join(f"`{m}`" for m in lost), not lost)
    return rows


# --- the results document ---

def _a_section(data: Mapping[str, Any]) -> List[str]:
    a1, a2 = data["arms"]["a"].get("a1"), data["arms"]["a"].get("a2")
    lines = ["## A1 and A2", ""]
    if a1 is None:
        return lines + ["Arm A did not complete: A1 is not established, so `rules_v3` is not accepted.", ""]
    if a1["passes"]:
        lines += [f"**A1 passes**: the two rule sets give equal scored tables on all {a1['datasets']} arm A "
                  "datasets.", ""]
    else:
        lines += [f"**`rules_v3` is not accepted: A1 fails** ({a1['datasets']} of {a1['expected']} datasets "
                  f"compared; differing: {', '.join(a1['differing']) or 'none'}).", ""]
    if a2 is not None:
        lines += [f"A2 (not blocking) {'passes' if a2['passes'] else 'fails'}.", ""]
        if a2["failures"]:
            lines += _table(["Mark", "Value", "Committed interval", "Why"], [
                [f"`{f['metric']}`", _number(f["value"]), _interval(f["committed"]), f["why"]] for f in a2["failures"]
            ])
    return lines


def _marks_section(data: Mapping[str, Any], tune: Mapping[str, Any]) -> List[str]:
    lines = ["## Every mark", "",
             "Pooled over the 30 datasets of a family, with 95% bootstrap intervals. *Narrow*: the interval contains "
             "the threshold. *Never*: at least half the events never reached that stage. The in-sample column is "
             "`rules_v3` on seeds 1-10.", ""]
    for arm in ARMS:
        block = data["arms"][arm]
        inside = tune["configurations"][f"{arm}/rules_v3"]["values"]
        rows = []
        for old, new in zip(block["rules_v2"]["marks"], block["rules_v3"]["marks"], strict=True):
            was = inside.get(old["metric"])
            cells = [f"`{new['metric']}`", new["mark"], _number(None if was is None else float(was))]
            for m in (old, new):
                cells += [_number(m["value"]), _interval(m["interval"]),
                          m["result"] + (", narrow" if m["narrow"] else "")]
            rows.append(cells)
        lines += [f"### Arm {NAMES[arm]}", ""]
        for family, text in block.get("not_completed", {}).items():
            lines += [f"`{family}` did not complete: {text.strip().splitlines()[-1]}", ""]
        lines += _table(["Mark", "Required", "In-sample", "v2", "v2 interval", "v2 result", "v3", "v3 interval",
                         "v3 result"], rows)
    return lines


def _tail_section(data: Mapping[str, Any]) -> List[str]:
    keys = [(arm, rules) for arm in ARMS for rules in RULES if "handover_delay" in data["arms"][arm][rules]]
    lines = ["## The delay tail of handover clusters", "",
             "Delay to first alert in hours, median / 90th percentile (nearest rank; never alerted counts as "
             "infinite), and the share never alerted. Traffic thirds are of the target cells' mean users. **The "
             "thirds span a narrow range of users, so very high volume is not tested.**", ""]
    head = ["Traffic"] + [f"{NAMES[arm]} {rules}" for arm, rules in keys]
    rows = []
    for band in BANDS:
        row = [band]
        for arm, rules in keys:
            t = data["arms"][arm][rules]["handover_delay"][band]
            users = f" ({t['users_median']:g} users)" if "users_median" in t else ""
            row.append(f"{_number(t['delay_median_h'])} / {_number(t['delay_p90_h'])}, "
                       f"{t['share_never']:.1%} never{users}")
        rows.append(row)
    return lines + _table(head, rows)


def _events_section(data: Mapping[str, Any]) -> List[str]:
    lines = ["## Events the guard changes", "",
             "Events one rule set lists and the other does not, per arm and type. `listed` is the share of the "
             "event's windows on the worklist; `healthy twin` the same cells and hours with no event.", ""]
    for arm in ARMS:
        signal = data["arms"][arm].get("event_signal", {})
        rows = [
            [part, kind, e["scenario_type"], str(e["seed"]), e["scenario_id"], _number(e["listed"]),
             _number(e["listed_healthy"])]
            for part, block in signal.items() for kind in ("lost", "gained") for e in block[kind]
        ]
        lines += [f"### Arm {NAMES[arm]}", ""]
        counts = {(p, k): len(b[k]) for p, b in signal.items() for k in ("lost", "gained")}
        lines += [", ".join(f"{p} {k} {n}" for (p, k), n in counts.items()) or "not obtained", ""]
        if rows:
            lines += _table(["Family", "Change", "Type", "Seed", "Event", "listed", "healthy twin"], rows)
    lines += ["## Per event type", ""]
    for arm in ARMS:
        rows = []
        for part, block in data["arms"][arm].get("paired_events", {}).items():
            for kind, t in block["by_type"].items():
                rows.append([part, kind, str(t["events"]), f"{t['detected_v2']} / {t['detected_v3']}",
                             f"{t['typed_v2']} / {t['typed_v3']}", _number(t["median_delay_change_h"])])
        lines += [f"### Arm {NAMES[arm]}", ""]
        lines += _table(["Family", "Type", "Events", "Detected v2 / v3", "Typed v2 / v3", "Median delay change, h"],
                        rows)
    return lines


def _alarms_section(data: Mapping[str, Any]) -> List[str]:
    rows = []
    for arm in ARMS:
        for rules in RULES:
            for part, f in data["arms"][arm][rules].get("false_alarms", {}).items():
                top = sorted(f.get("by_primary_kpi", {}).items(), key=lambda item: -item[1])[:3]
                ways = ", ".join(f"{k} {v}" for k, v in f.get("listed_by", {}).items())
                rows.append([NAMES[arm], rules, part, str(f["episodes"]), _number(f["per_100_cells_week"]),
                             ", ".join(f"{k} {v}" for k, v in top), ways])
    return ["## Which KPI and path raise the false episodes", ""] + _table(
        ["Arm", "Rules", "Family", "Episodes", "Per 100 cells per week", "Flagged KPI", "Listed by"], rows)


def _other_section(data: Mapping[str, Any]) -> List[str]:
    """The rest of section 5: confusion matrices, unmatched rows and held back false episodes."""
    keys = [(arm, rules) for arm in ARMS for rules in RULES]
    head = [f"{NAMES[arm]} {rules}" for arm, rules in keys]
    lines = ["## Confusion matrices", "",
             "Mixed family: share of each injected type's events whose score for a type reaches 0.5 on the "
             "worklist. A row can add to more than 1.", ""]
    for arm, rules in keys:
        matrix = data["arms"][arm][rules].get("details", {}).get("mixed", {}).get("confusion")
        if not matrix:
            lines += [f"Arm {NAMES[arm]}, {rules}: not obtained.", ""]
            continue
        columns = list(next(iter(matrix.values())))
        lines += [f"**Arm {NAMES[arm]}, {rules}**", ""]
        lines += _table(["Injected", *columns],
                        [[kind, *(_number(matrix[kind][c]) for c in columns)] for kind in matrix])

    lines += ["## Worklist rows that match no type", "", "Share of worklist cell-windows.", ""]
    rows = []
    for part in ("mixed", "nr", "healthy", "low"):
        row = [part]
        for arm, rules in keys:
            r = data["arms"][arm][rules].get("reported", {}).get(part)
            if r is None:
                row.append("-")
                continue
            total, none = r["worklist_rows"], r["worklist_rows_matching_no_type"]
            row.append(f"{none / total:.1%} of {total}" if total else "no rows")
        rows.append(row)
    lines += _table(["Family", *head], rows)

    lines += ["## False episodes in `watch` and `cause_pending`", "", "Per 100 cells per week.", ""]
    rows = [
        [f"{part}, {status}"] + [
            _number(data["arms"][arm][rules]["values"].get(f"{part}/{status}_false_per_100_cells_week"))
            for arm, rules in keys]
        for part in ("healthy", "low", "mixed") for status in ("watch", "cause_pending")
    ]
    return lines + _table(["", *head], rows)


def results_markdown(data: Mapping[str, Any], tune: Mapping[str, Any]) -> str:
    seeds = data["seeds"]
    counts = "; ".join(
        f"arm {NAMES[arm]}: `rules_v3` {_passed(data, arm, 'rules_v3')} of 41, `rules_v2` "
        f"{_passed(data, arm, 'rules_v2')} of 41" for arm in ARMS
    )
    lines = [
        f"# Milestone 8 results: validation on seeds {seeds[0]}-{seeds[-1]}", "",
        f"**{counts}.** The arms are never pooled. All data is synthetic.", "",
        "- `rules_v3` is `rules_v2` plus a guard for low-volume rate KPIs. It was designed after `rules_v2` failed "
        "on arm B, so arm B's failure is not an unseen test of it.",
        "- Marks and predictions were [committed before the run](M8_PROTOCOL.md). Output: "
        f"[`m8/validate.json`](m8/validate.json), commit `{data['commit'][:7]}`, {data['workers']} workers.",
        f"- **Seeds {seeds[0]}-{seeds[-1]} are now spent.**",
        "- A miss stays a miss: no retuning, rerun, changed definition or subset replaces a marked quantity.", "",
    ]
    lines += _a_section(data)
    lines += ["## Predictions", "", "Each is judged as written: every part must hold to be right.", ""]
    lines += _table(["#", "Predicted", "Got", "Judged"],
                    [[r["id"], r["said"], r["got"], f"**{r['judged']}**"] for r in scorecard(data)])
    lines += [
        "The plan's earlier predictions, for comparison only: A-counted healthy false episodes 1 to 2.5 and at "
        "least 33 marks; B 17 to 24 marks, healthy false 4 to 8, low-density precision 0.15 to 0.35, mixed "
        "precision 0.5 to 0.75.", "",
    ]
    lines += _marks_section(data, tune)
    lines += _tail_section(data)
    lines += _events_section(data)
    lines += _alarms_section(data)
    lines += _other_section(data)
    return "\n".join(lines).rstrip() + "\n"


# --- the COOPER document ---

def cooper_markdown(data: Mapping[str, Any], licence_answer: Optional[str] = None, review: Optional[str] = None) -> str:
    licence = licence_answer or "The authors have not answered the licence question at the time of this report."
    lines = [
        "# COOPER results (arm C): descriptive only", "",
        "COOPER has no usable labels: none of the 41 marks applies and nothing here says whether the detector is "
        "right.", "",
        "## 1. Source and licence", "",
        f"[`CelfAI/COOPER`](https://huggingface.co/datasets/CelfAI/COOPER), revision `{data['revision']}`. "
        "It is tagged `apache-2.0`, its README says research and educational use and leaves the licence section "
        f"unfinished, and there is no licence file. It is treated as research only. {licence} No COOPER data is "
        "committed.", "", CITATION, "",
        "## 2. What the adapter did", "",
        f"{data['cells']} cells, {data['standalone']} with counters; {data['window_ends']} window ends; day 01 is "
        f"{data['adapter']['first_day']}, a Monday.", "",
        "- KPIs with no source, left empty: " + ", ".join(f"`{k}`" for k in data["adapter"]["empty_kpis"]) + ".",
    ]
    lines.append("- Mapping: [`COOPER_FEASIBILITY.md`](COOPER_FEASIBILITY.md), section 4.")
    for label, key in (("Hours with no attempts", "zero_attempt_hours"), ("Hours capped", "capped_hours")):
        lines.append(f"- {label}: " + ", ".join(f"`{k}` {v}" for k, v in data["adapter"][key].items()) + ".")
    lines += ["", "## 3. Checks written before the run", ""]
    lines += _table(["Check", "Expectation", "Result", "Detail"], [
        [c["id"], c["what"], "pass" if c["passes"] else "**fail**", c["detail"]] for c in data["checks"]])
    lines += ["## 4. and 5. Alerts, worklist and types", "",
              "These are not false alerts: nobody knows the truth.", ""]
    keys = [(rules, group) for rules in RULES for group in ("standalone", "non_standalone")]
    measures = ["cells", "alert_windows", "alerts_per_100_cells_week", "worklist_rows",
                "worklist_rows_per_100_cells_week", "episodes_per_100_cells_week", "share_unexplained",
                "share_held_back", "share_hidden"]
    rows = [[m] + [_number(data["groups"][r][g][m]) for r, g in keys] for m in measures]
    types = sorted({t for r, g in keys for t in data["groups"][r][g]["types"]})
    rows += [[f"{t} rows"] + [str(data["groups"][r][g]["types"].get(t, 0)) for r, g in keys] for t in types]
    lines += _table(["", *[f"{r} {g.replace('_', '-')}" for r, g in keys]], rows)
    changes = data["changes"]
    lines += ["## 6. What `rules_v3` adds and removes", "",
              f"Alert cell-windows added: {changes['added']}; removed: {changes['removed']}. Removed, by the attempts "
              "behind them in their window: "
              + ", ".join(f"{k}: {v}" for k, v in changes["removed_by_attempts"].items()) + ".", "",
              "## 7. System unavailability", "",
              ", ".join(f"{k.replace('_', ' ')}: {_number(v)}" for k, v in data["unavailability"].items()) + ".", "",
              "## 8. Review of the worklist cells", "",
              (review or "The reviewer's reading is not yet written.").strip(), "",
              "## 9. The seven calendar offsets", ""]
    rows = []
    for offset, block in data["offsets"].items():
        rows.append([offset] + [
            str(block.get(r, {}).get(m, "-")) for r in RULES for m in ("alert_windows", "worklist_rows")])
    lines += _table(["Days after Monday", "v2 alerts", "v2 worklist", "v3 alerts", "v3 worklist"], rows)
    return "\n".join(lines).rstrip() + "\n"


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document", choices=["results", "cooper"])
    parser.add_argument("--input", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--licence-answer", help="what the COOPER authors answered, if they have")
    args = parser.parse_args(argv)
    source = args.input or (VALIDATE if args.document == "results" else COOPER)
    data = json.loads(source.read_text(encoding="utf-8"))
    if args.document == "results":
        text, out = results_markdown(data, json.loads(TUNE.read_text(encoding="utf-8"))), args.out or RESULTS
    else:
        review = REVIEW_NOTES.read_text(encoding="utf-8") if REVIEW_NOTES.exists() else None
        text, out = cooper_markdown(data, args.licence_answer, review), args.out or COOPER_RESULTS
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
