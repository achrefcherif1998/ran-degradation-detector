import streamlit as st

from .. import api, components, figures, prep
from ..context import Context

KPIS = ["ul_interference_dbm", "sinr_ul_pusch", "prb_util_dl"]


def render(ctx: Context) -> None:
    st.header("Correlation: same site, other technology")
    st.caption("A 4G cell next to the 5G cell anchored on it (or on the same site), on one time axis.")
    wl = api.get("/worklist", dataset_id=ctx.dataset, end=ctx.end)
    linked = [i for i in wl["items"] if i["also_affects"]]
    options = sorted({i["cell_name"] for i in linked} | {c for i in linked for c in i["also_affects"]})
    options = options or sorted({i["cell_name"] for i in wl["items"]})
    if ctx.cell and ctx.cell not in options:
        options.insert(0, ctx.cell)
    if not options:
        st.write("No cell is on the worklist at this window end.")
        return
    cell = st.selectbox("Cell", options, index=options.index(ctx.cell) if ctx.cell in options else 0)
    start, end = figures.ts_range(ctx.end)
    data = api.get(f"/correlation/{cell}", dataset_id=ctx.dataset, kpis=",".join(KPIS), start=start, end=end)
    partner = data["partner"]
    if partner is None:
        st.info("This cell has no other-technology cell on its site.")
        return
    how = "anchor" if data["relation"] == "anchor" else "same site"
    if data["both_on_worklist"]:
        st.error(f"Both {cell} and {partner} are on the worklist at {ctx.end} ({how}).", icon="🔗")
    else:
        st.success(f"{cell} and {partner} are not both on the worklist at {ctx.end} ({how}).", icon="➖")
    truth = {}
    if ctx.overlay:
        events = api.get("/ground_truth", dataset_id=ctx.dataset)["events"]
        truth = {n: prep.truth_for_cell(events, n) for n in (cell, partner)}
        st.caption(f"Event spans are {components.TRUTH_LABEL}: "
                   + "; ".join(f"{n}: {', '.join(e['scenario_type'] for e in v) or 'none'}" for n, v in truth.items()))
    for kpi in KPIS:
        parts = [(n, data["series"][n][kpi], data["baseline"][n].get(kpi), data["alert_windows"][n]) for n in (cell, partner)]
        fig = figures.pair_figure(kpi, data["ts"], parts)
        for row, n in enumerate((cell, partner), 1):
            figures.add_truth(fig, truth.get(n, []), row=row)
        st.plotly_chart(fig, width="stretch")
    detections = {n: api.get("/detections", dataset_id=ctx.dataset, cell_name=n, start=ctx.end, end=ctx.end)
                  for n in (cell, partner)}
    for n, found in detections.items():
        st.markdown(f"**{n}**")
        for line in (prep.evidence_lines(found[0]) if found else ["no alert at this window end"]):
            st.write(f"- {line}")
