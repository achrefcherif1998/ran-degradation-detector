import pandas as pd
import streamlit as st

from .. import api, components, prep
from ..context import Context


def render(ctx: Context) -> None:
    st.header("Worklist")
    components.limitation_box()
    wl = api.get("/worklist", dataset_id=ctx.dataset, end=ctx.end, min_severity=ctx.min_severity,
                 include="watch,pending" if ctx.show_held else None)
    typed = [i for i in wl["items"] if not i["held_back"]]
    st.subheader(f"{len(typed)} cells on the worklist at {wl['end']}")
    st.info(prep.held_back_text(wl["held_back"]), icon="ℹ️")
    truth = None
    if ctx.overlay:
        gt = api.get("/ground_truth", dataset_id=ctx.dataset)
        truth = prep.truth_cells(gt["events"], ctx.end)
        st.caption(f"Column 'synthetic truth' shows {components.TRUTH_LABEL}: {gt['note']}")
    if not wl["items"]:
        st.write("Nothing to show at this window end.")
        return
    st.dataframe(pd.DataFrame(prep.worklist_rows(wl["items"], truth)), hide_index=True, width="stretch")
    with st.expander("All evidence"):
        for i in wl["items"]:
            st.markdown(f"**{i['cell_name']}** ({prep.type_label(i)}, severity {i['severity']:.2f})")
            for line in prep.evidence_lines(i):
                st.write(f"- {line}")
    components.ranges_caption()
