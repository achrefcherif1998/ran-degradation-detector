"""Plotly figures. Each takes plain data from the API."""
import math
from datetime import datetime, timedelta
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import plotly.graph_objects as go
from plotly.subplots import make_subplots

from . import prep

TYPES = ["interference_drift", "congestion", "coverage_hole", "step_change", "handover_cluster"]
COLOURS = {"worklist": "rgba(214,39,40,0.18)", "held back": "rgba(255,165,0,0.22)", "hidden": "rgba(120,120,120,0.18)"}
TRUTH_FILL = "rgba(31,119,180,0.15)"
OUTCOME_COLOURS = {"typed": "#2ca02c", "detected, not typed": "#ff7f0e", "not detected": "#d62728"}


def add_spans(fig: go.Figure, windows: Sequence[Mapping[str, Any]], row: Optional[int] = None) -> None:
    for name, group in prep.split_windows(windows).items():
        for a, b in prep.merge_spans(group):
            fig.add_vrect(x0=a, x1=b, fillcolor=COLOURS[name], line_width=0, layer="below",
                          **({"row": row, "col": 1} if row else {}))


def add_truth(fig: go.Figure, events: Sequence[Mapping[str, Any]], row: Optional[int] = None) -> None:
    for e in events:
        fig.add_vrect(x0=prep.parse(e["start"]), x1=prep.parse(e["end"]), fillcolor=TRUTH_FILL, line_width=1,
                      line_dash="dot", layer="below", annotation_text=f"{e['scenario_type']} ({'synthetic'})",
                      annotation_position="top left", **({"row": row, "col": 1} if row else {}))


def add_series(fig: go.Figure, ts: Sequence[str], values: Sequence[Optional[float]],
               band: Optional[Mapping[str, Sequence[Optional[float]]]], name: str, row: Optional[int] = None) -> None:
    where = {"row": row, "col": 1} if row else {}
    if band:
        fig.add_trace(go.Scatter(x=ts, y=band["hi"], line_width=0, showlegend=False, hoverinfo="skip"), **where)
        fig.add_trace(go.Scatter(x=ts, y=band["lo"], line_width=0, fill="tonexty", fillcolor="rgba(120,120,120,0.22)",
                                 name="baseline ±3σ", hoverinfo="skip"), **where)
        fig.add_trace(go.Scatter(x=ts, y=band["median"], line={"color": "grey", "dash": "dash", "width": 1},
                                 name="baseline median"), **where)
    fig.add_trace(go.Scatter(x=ts, y=values, name=name, line={"width": 1.6}, connectgaps=False), **where)


def kpi_figure(kpi: str, ts: Sequence[str], values: Sequence[Optional[float]],
               band: Optional[Mapping[str, Sequence[Optional[float]]]], windows: Sequence[Mapping[str, Any]],
               truth: Sequence[Mapping[str, Any]] = ()) -> go.Figure:
    fig = go.Figure()
    add_spans(fig, windows)
    add_truth(fig, truth)
    add_series(fig, ts, values, band, kpi)
    fig.update_layout(height=260, margin={"l": 10, "r": 10, "t": 30, "b": 10}, title=kpi, legend={"orientation": "h"})
    return fig


def scores_figure(scores: Mapping[str, float]) -> go.Figure:
    fig = go.Figure(go.Bar(x=[scores.get(t, 0.0) for t in TYPES], y=TYPES, orientation="h",
                           marker_color=["#d62728" if scores.get(t, 0) == max(scores.values()) else "#9aa" for t in TYPES]))
    fig.update_layout(height=260, margin={"l": 10, "r": 10, "t": 30, "b": 10}, title="Match score per fault type",
                      xaxis={"range": [0, 1]}, yaxis={"autorange": "reversed"})
    return fig


def pair_figure(kpi: str, ts: Sequence[str], parts: Sequence[Tuple[str, Sequence[Optional[float]],
                Optional[Mapping[str, Sequence[Optional[float]]]], Sequence[Mapping[str, Any]]]]) -> go.Figure:
    fig = make_subplots(rows=len(parts), cols=1, shared_xaxes=True, vertical_spacing=0.14,
                        subplot_titles=[f"{name}: {kpi}" for name, *_ in parts])
    for i, (name, values, band, windows) in enumerate(parts, 1):
        add_spans(fig, windows, row=i)
        add_series(fig, ts, values, band, name, row=i)
    fig.update_layout(height=200 * len(parts) + 60, margin={"l": 10, "r": 10, "t": 40, "b": 10}, showlegend=False)
    return fig


def map_figure(cells: Sequence[Mapping[str, Any]], truth: Sequence[str] = (), *, tiles: bool = True) -> go.Figure:
    fig = go.Figure()
    scatter = go.Scattermap if tiles else go.Scatter

    def coords(rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        return {"lat": [c["lat"] for c in rows], "lon": [c["lon"] for c in rows]} if tiles else \
               {"x": [c["lon"] for c in rows], "y": [c["lat"] for c in rows]}

    halo = [c for c in cells if c["cell_name"] in set(truth)]
    if halo:
        fig.add_trace(scatter(**coords(halo), mode="markers", name=prep_label(), marker={"size": 26, "color": "#1f77b4",
                              "opacity": 0.28}, hoverinfo="skip"))
    for tech, size in (("lte", 10), ("nr", 15)):
        rows = [c for c in cells if c["tech"] == tech]
        severity = [c["latest"]["severity"] if c["latest"] and not c["latest"]["hidden"] else 0.0 for c in rows]
        text = [f"{c['cell_name']}<br>severity {s:.2f}<br>{prep.type_label(c['latest']) if c['latest'] else 'no alert'}"
                f" ({(c['latest'] or {}).get('status', '-')})" for c, s in zip(rows, severity, strict=True)]
        fig.add_trace(scatter(**coords(rows), mode="markers", name=tech.upper(), text=text, hoverinfo="text",
                              marker={"size": size, "color": severity, "colorscale": "YlOrRd", "cmin": 0, "cmax": 1,
                                      "showscale": tech == "lte", "colorbar": {"title": "severity"}}))
    if tiles and cells:
        fig.update_layout(map={"style": "open-street-map", "zoom": 8.5,
                               "center": {"lat": sum(c["lat"] for c in cells) / len(cells),
                                          "lon": sum(c["lon"] for c in cells) / len(cells)}})
    else:
        fig.update_layout(xaxis_title="longitude", yaxis_title="latitude", yaxis_scaleanchor="x")
    fig.update_layout(height=620, margin={"l": 0, "r": 0, "t": 0, "b": 0}, legend={"orientation": "h"})
    return fig


def prep_label() -> str:
    return "synthetic ground truth cells"


def confusion_figure(kinds: Sequence[str], columns: Sequence[str], z: Sequence[Sequence[float]]) -> go.Figure:
    fig = go.Figure(go.Heatmap(z=z, x=columns, y=kinds, colorscale="Blues", zmin=0, zmax=1,
                               text=[[f"{v:.2f}" for v in row] for row in z], texttemplate="%{text}"))
    fig.update_layout(height=380, margin={"l": 10, "r": 10, "t": 30, "b": 10}, yaxis={"autorange": "reversed"},
                      title="Share of events whose end-of-event worklist alert scored each type ≥ 0.5")
    return fig


def calibration_figure(points: Sequence[Tuple[float, float, int]]) -> go.Figure:
    biggest = max((p[2] for p in points), default=1)
    fig = go.Figure(go.Scatter(x=[0, 1], y=[0, 1], mode="lines", line={"dash": "dot", "color": "grey"}, name="perfect"))
    fig.add_trace(go.Scatter(x=[p[0] for p in points], y=[p[1] for p in points], mode="lines+markers",
                             marker={"size": [6 + 22 * math.sqrt(p[2] / biggest) for p in points]}, name="worklist alerts",
                             text=[f"n={p[2]}" for p in points]))
    fig.update_layout(height=340, margin={"l": 10, "r": 10, "t": 30, "b": 10}, xaxis={"title": "mean match score", "range": [0, 1]},
                      yaxis={"title": "share on an event of that type", "range": [0, 1]})
    return fig


def drift_rates_figure(bins: Sequence[Mapping[str, Any]]) -> go.Figure:
    fig = go.Figure()
    for key, name, colour in (("detected", "detected (on the worklist)", "#1f77b4"), ("typed", "typed as drift", "#2ca02c")):
        rate = [b[f"{key}_rate"] for b in bins]
        ci = [b[f"{key}_ci"] for b in bins]
        fig.add_trace(go.Bar(
            x=[f"{b['bin']}<br>n={b['events']}" for b in bins], y=rate, name=name, marker_color=colour,
            error_y={"type": "data", "symmetric": False,
                     "array": [c[1] - r if b["events"] else 0 for c, r, b in zip(ci, rate, bins, strict=True)],
                     "arrayminus": [r - c[0] if b["events"] else 0 for c, r, b in zip(ci, rate, bins, strict=True)]},
        ))
    fig.update_layout(barmode="group", height=360, yaxis={"range": [0, 1.05], "title": "share of events"},
                      xaxis={"title": "effective dB (injected severity × 20)"}, margin={"l": 10, "r": 10, "t": 30, "b": 10},
                      title="Detection and typing against effective dB, with 95% intervals")
    return fig


def drift_events_figure(events: Sequence[Mapping[str, Any]]) -> go.Figure:
    fig = go.Figure()
    for outcome, colour in OUTCOME_COLOURS.items():
        rows = [e for e in events if e.get("effective_db") is not None and prep.drift_outcome(e) == outcome]
        fig.add_trace(go.Scatter(
            x=[e["effective_db"] for e in rows], y=[e["delay_h"] if e["delay_h"] is not None else -12 for e in rows],
            mode="markers", name=outcome, marker={"color": colour, "size": 8, "opacity": 0.8},
            text=[f"{e['scenario_id']} (seed {e['seed']})" for e in rows]))
    for x, label in zip(prep.MARK_DB, ("2 dB: detection mark", "4 dB: typing mark"), strict=True):
        fig.add_vline(x=x, line_dash="dot", annotation_text=label, annotation_position="top")
    fig.update_layout(height=380, xaxis={"title": "effective dB (log scale)", "type": "log", "range": [-2.2, 1.6]},
                      yaxis={"title": "hours to first alert (−12: none)"},
                      margin={"l": 10, "r": 10, "t": 50, "b": 10}, title="Every drift event")
    return fig


def ts_range(end: str, days: int = 28) -> Tuple[str, str]:
    t = datetime.fromisoformat(end)
    return (t.replace(microsecond=0) - timedelta(days=days)).isoformat(), end

