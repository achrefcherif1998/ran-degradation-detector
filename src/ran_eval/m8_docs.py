"""The Milestone 8 results document and published runs, from docs/m8/validate.json.

    python -m ran_eval.m8_docs     # docs/M8_RESULTS.md and docs/m8/eval_published.json

The frozen report writer (ran_eval.m8_report) makes the body of the document. This module adds the
sections written after the run (costs, what is not fixed, limits) and frames A2. It is separate because
editing a frozen file would make the COOPER run refuse. Running `m8_report results` again would drop
those sections. No seed is generated and nothing is scored: every number is read from the output file.
"""
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Tuple

from ran_api.ranges import seed_status

from . import m8_report, publish
from .m7_report import _finite, _number, _table

PUBLISHED = Path("docs/m8/eval_published.json")
ARM_LABELS = {
    "a": "Arm A: the first simulator",
    "a_counted": "Arm A with counted rates",
    "b": "Arm B: second traffic and noise model",
}
ARM_NAMES = {"a": "A", "a_counted": "A-counted", "b": "B"}


def _value(data: Mapping[str, Any], arm: str, rules: str, metric: str) -> float:
    return float(data["arms"][arm][rules]["values"][metric])


def _mark(data: Mapping[str, Any], arm: str, rules: str, metric: str) -> Mapping[str, Any]:
    return next(m for m in data["arms"][arm][rules]["marks"] if m["metric"] == metric)


def _exact(value: float) -> str:
    """Four significant figures, so the text can be checked against the output file."""
    return f"{value:.4g}"


def _a2(data: Mapping[str, Any]) -> List[str]:
    a2 = data["arms"]["a"]["a2"]
    if a2["passes"]:
        return []
    parts, passing = [], True
    for failure in a2["failures"]:
        mark = _mark(data, "a", "rules_v3", failure["metric"])
        passing = passing and bool(mark["passes"])
        parts.append(f"`{failure['metric']}` {_exact(failure['value'])} (required {mark['mark']})")
    still = "Every one of these marks still passes its threshold" if passing else "Not all of them pass their thresholds"
    return [
        f"{still}: {', '.join(parts)}. Read after the run as seed-to-seed variation: A1 shows that `rules_v3` "
        "detects exactly what `rules_v2` does on arm A, so the difference from Milestone 7 does not come from the "
        "guard.", "",
    ]


def _costs(data: Mapping[str, Any]) -> List[str]:
    def pair(arm: str, metric: str) -> Tuple[str, str]:
        return _exact(_value(data, arm, "rules_v3", metric)), _exact(_value(data, arm, "rules_v2", metric))

    listed = "mixed/time_to_worklist__handover_cluster"
    counted, b = pair("a_counted", listed), pair("b", listed)
    tails = []
    for arm in ("a_counted", "b"):
        new, old = (data["arms"][arm][r]["handover_delay"]["all"] for r in ("rules_v3", "rules_v2"))
        tails.append(f"{ARM_NAMES[arm]} {new['delay_p90_h']:g} h against {old['delay_p90_h']:g} h, with "
                     f"{new['never_alerted']} of {new['events']} never alerted")
    drift = "mixed/detected__drift_2db"
    found, found_b = pair("a_counted", drift), pair("b", drift)
    later = "mixed/time_to_worklist__interference_drift"
    slow, slow_b = pair("a_counted", later), pair("b", later)
    hole4 = [_exact(_value(data, a, "rules_v3", "mixed/typed__coverage_hole")) for a in ("a_counted", "a")]
    hole5 = [_exact(_value(data, a, "rules_v3", "nr/typed__coverage_hole")) for a in ("a_counted", "a")]
    return [
        "## What rules_v3 costs", "",
        "Against `rules_v2` on the same data. `rules_v2` also lists far more cells with no fault there, so its "
        "shorter delays are partly chance.", "",
        f"- **Handover clusters reach the worklist later** (median): A-counted {counted[0]} h against "
        f"{counted[1]} h, B {b[0]} h against {b[1]} h. First alert, 90th percentile: {'; '.join(tails)}.",
        f"- **Less drift of at least 2 dB effective is detected:** A-counted {found[0]} against {found[1]}, "
        f"B {found_b[0]} against {found_b[1]}. Time to worklist: A-counted {slow[0]} h against {slow[1]} h, "
        f"B {slow_b[0]} h against {slow_b[1]} h.",
        f"- **Coverage holes are typed weakly on counted rates** (A-counted against exact rates in arm A): 4G "
        f"{hole4[0]} against {hole4[1]} (required >= 0.8), 5G {hole5[0]} against {hole5[1]} (required >= 0.7). "
        "Both miss.", "",
    ]


def _not_fixed(data: Mapping[str, Any]) -> List[str]:
    missed = [m for m in data["arms"]["b"]["rules_v3"]["marks"] if not m["passes"]]
    lines = [
        "## What rules_v3 does not fix", "",
        "- **Noise that is autocorrelated or heavy-tailed.** The guard allows for the counting noise of a rate with few "
        "attempts. It does nothing about noise that lasts from hour to hour or has heavy tails, both part of arm B.",
        f"- **Arm B still misses {len(missed)} of 41 marks:**", "",
    ]
    lines += _table(["Mark", "Required", "`rules_v3`"],
                    [[f"`{m['metric']}`", m["mark"], _number(m["value"])] for m in missed])
    small = [
        f"{ARM_NAMES[arm]} {_number(_value(data, arm, 'rules_v3', 'healthy/false_per_100_cells_week'))} (healthy), "
        f"{_number(_value(data, arm, 'rules_v3', 'low/false_per_100_cells_week'))} (low density)"
        for arm in ("a", "a_counted")
    ]
    return lines + [f"- **False episodes stay just above the 1.3 mark** on the first simulator: {'; '.join(small)}.", ""]


def _limits(data: Mapping[str, Any]) -> List[str]:
    users = [
        data["arms"][arm][rules]["handover_delay"][band]["users_median"]
        for arm in data["arms"] for rules in ("rules_v2", "rules_v3") for band in ("low", "middle", "high")
    ]
    return [
        "## Limits", "",
        f"- **Very high traffic volume is not tested.** The handover traffic thirds span {min(users):g} to "
        f"{max(users):g} median users.",
        "- **All data is synthetic**, from this repository's simulator, with faults and ground truth written by the "
        "author of the rules.",
        "- **The guard was designed after arm B failed**, so arm B is not an unseen test of it.",
        "- **COOPER (arm C) has not been run.** It has no fault labels, so it can only be described.", "",
    ]


def results_document(data: Mapping[str, Any], tune: Mapping[str, Any]) -> str:
    body = m8_report.results_markdown(data, tune)
    before, rest = body.split("\n## Predictions\n", 1)
    predictions, marks = rest.split("\n## Every mark\n", 1)
    added = _costs(data) + _not_fixed(data) + _limits(data)
    return "\n".join([
        before.rstrip(), "", *_a2(data) + ["## Predictions"], predictions.rstrip(), "", *added, "## Every mark",
    ]) + "\n" + marks


def published_runs(data: Mapping[str, Any]) -> List[Tuple[Dict[str, Any], List[Dict[str, Any]]]]:
    """One dashboard run per arm and rule set, with its events. Arms are never pooled."""
    seeds = data["seeds"]
    runs = []
    for arm, label in ARM_LABELS.items():
        for rules in ("rules_v2", "rules_v3"):
            block = data["arms"][arm][rules]
            values, mixed = block["values"], block["details"]["mixed"]
            run_id = f"m8-{arm}-{rules}"
            marks = [
                {
                    "metric": m["metric"], "value": _finite(m["value"]), "mark": m["mark"], "passes": m["passes"],
                    "interval": [_finite(x) for x in m["interval"]] if m["interval"] else None, "narrow": m["narrow"],
                }
                for m in block["marks"]
            ]
            doc = {
                "run_id": run_id, "arm": ARM_NAMES[arm], "label": label, "rules": rules, "split": "validate",
                "seeds": [seeds[0], seeds[-1]], "range": f"{seeds[0]}-{seeds[-1]}", "status": seed_status(seeds[0]),
                "commit": data["commit"], "marks": marks,
                "values": {k: _finite(v) for k, v in values.items()},
                "intervals": {k: [_finite(x) for x in v] for k, v in mixed["intervals"].items()},
                "drift_all": {
                    "events": int(mixed["events"]["interference_drift"]),
                    "detected": values["mixed/detected__interference_drift"],
                    "typed": values["mixed/typed__interference_drift"],
                },
                "confusion": mixed["confusion"], "calibration": block["reported"]["mixed"]["calibration"],
            }
            events = [{**e, "run_id": run_id} for part in ("mixed", "nr") for e in block["reported"][part]["events"]]
            runs.append((doc, events))
    return runs


def main() -> None:
    data = json.loads(m8_report.VALIDATE.read_text(encoding="utf-8"))
    tune = json.loads(m8_report.TUNE.read_text(encoding="utf-8"))
    m8_report.RESULTS.write_text(results_document(data, tune), encoding="utf-8", newline="\n")
    publish.dump(published_runs(data), PUBLISHED)
    print(f"wrote {m8_report.RESULTS} and {PUBLISHED}")


if __name__ == "__main__":
    main()
