import pandas as pd
import streamlit as st

from .. import api, components, figures, prep
from ..context import Context

DEFAULT_KPIS = {
    "lte": ["ul_interference_dbm", "sinr_ul_pusch", "prb_util_dl", "rsrp_avg"],
    "nr": ["ul_bler", "ue_tx_power_avg_dbm", "scg_drop_rate", "sgnb_addition_sr", "sinr_ul_pusch"],
}


def render(ctx: Context, tech: str) -> None:
    st.header("4G cells" if tech == "lte" else "5G cells")
    cells = api.get(f"/cells/{tech}", dataset_id=ctx.dataset, end=ctx.end)
    rows = [{
        "cell": c["cell_name"], "site": c["site"], "area": c["area_type"], "duplex": c["duplex_mode"],
        "anchor": c["anchor_lte_cell"] or "", "severity": (c["latest"] or {}).get("severity"),
        "type": prep.type_label(c["latest"]) if c["latest"] else "", "state": (
            "hidden" if (c["latest"] or {}).get("hidden") else (c["latest"] or {}).get("status", "")),
    } for c in cells]
    frame = pd.DataFrame(rows).sort_values("severity", ascending=False, na_position="last")
    only = st.checkbox("Cells with an alert only", value=True, key=f"only_{tech}")
    shown = frame[frame["severity"].notna()] if only else frame
    st.dataframe(shown, hide_index=True, width="stretch", height=260)
    options = list(shown["cell"]) or list(frame["cell"])
    default = options.index(ctx.cell) if ctx.cell in options else 0
    cell = st.selectbox("Cell", options, index=default, key=f"cell_{tech}")
    drill(ctx, tech, cell)


def drill(ctx: Context, tech: str, cell: str) -> None:
    st.subheader(cell)
    kpis = api.get("/meta/kpis")["kpis"]
    chosen = st.multiselect("KPIs", kpis, default=[k for k in DEFAULT_KPIS[tech] if k in kpis], key=f"kpis_{tech}")
    start, end = figures.ts_range(ctx.end)
    data = api.get(f"/kpis/{tech}/{cell}", dataset_id=ctx.dataset, kpis=",".join(chosen) or None, start=start, end=end)
    truth = []
    if ctx.overlay:
        truth = prep.truth_for_cell(api.get("/ground_truth", dataset_id=ctx.dataset)["events"], cell)
        st.caption(f"Blue dotted spans are {components.TRUTH_LABEL}, injected by the simulator.")
    st.caption("Grey band: the baseline the detector used (median ±3σ). Red: windows on the worklist. "
               "Orange: alerts held back. Grey: hidden as benign.")
    for kpi in chosen:
        st.plotly_chart(figures.kpi_figure(kpi, data["ts"], data["series"][kpi], data["baseline"].get(kpi),
                                           data["alert_windows"], truth), width="stretch")
    left, right = st.columns(2)
    detection = api.get("/detections", dataset_id=ctx.dataset, cell_name=cell, start=ctx.end, end=ctx.end)
    with left:
        if detection:
            st.plotly_chart(figures.scores_figure(detection[0]["scores"]), width="stretch")
        else:
            st.write("No alert for this cell at this window end.")
    with right:
        st.markdown("**Evidence**")
        for line in (prep.evidence_lines(detection[0]) if detection else []):
            st.write(f"- {line}")
        st.markdown("**Parameter changes (change_log)**")
        changes = api.get(f"/changes/{cell}", dataset_id=ctx.dataset)
        st.dataframe(pd.DataFrame(changes), hide_index=True) if changes else st.write("None recorded.")
