import streamlit as st

from .. import api, components, figures, prep
from ..context import Context


def render(ctx: Context) -> None:
    st.header("Map")
    plain = st.checkbox("Plain latitude/longitude plot (no map tiles, works offline)", value=False)
    cells = api.get("/cells/lte", dataset_id=ctx.dataset, end=ctx.end) + api.get("/cells/nr", dataset_id=ctx.dataset, end=ctx.end)
    cells = [c for c in cells if (c["latest"] or {}).get("severity", 0.0) >= ctx.min_severity or c["latest"] is None]
    truth: set[str] = set()
    if ctx.overlay:
        gt = api.get("/ground_truth", dataset_id=ctx.dataset)
        truth = prep.truth_cells(gt["events"], ctx.end)
        st.caption(f"Blue halos mark {components.TRUTH_LABEL} cells active at this window end.")
    st.plotly_chart(figures.map_figure(cells, sorted(truth), tiles=not plain), width="stretch")
    st.caption("Colour is severity at the window end (hidden alerts count as 0); the larger markers are 5G cells. "
               "Tiles are OpenStreetMap and need internet.")
