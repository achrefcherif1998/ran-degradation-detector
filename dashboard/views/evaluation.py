import pandas as pd
import streamlit as st

from .. import api, components, figures, prep
from ..context import Context


def pick_run(ctx: Context, key: str) -> dict:
    runs = api.get("/eval/runs")
    labels = {r["run_id"]: prep.run_label(r) for r in runs}
    ids = list(labels)
    preferred = [i for i in (ctx.run, "m7-a-rules_v2", "m5b-validate-rules_v2") if i in ids]
    index = ids.index(preferred[0]) if preferred else 0
    choice = st.selectbox("Evaluation run", ids, index=index, format_func=lambda i: labels[i], key=key)
    return api.get(f"/eval/runs/{choice}")


def render(ctx: Context) -> None:
    st.header("Evaluation")
    components.limitation_box()
    components.ranges_caption()
    run = pick_run(ctx, "run_eval")
    passed = sum(m["passes"] for m in run["marks"])
    arm = f", arm {run['arm']}" if run.get("arm") else ""
    st.subheader(f"Seeds {run['range']}: {run['status']}{arm}")
    st.caption(f"{run['label']}. {passed} of {len(run['marks'])} marks pass."
               + (" This range is spent for rules_v2: it was run once and is not to be tuned against."
                  if "spent" in run["status"] else " In-sample: the rules were tuned on these seeds."
                  if "in-sample" in run["status"] else ""))
    rows = prep.marks_rows(run)
    for r in rows:
        r["value"] = "never" if r["value"] is None else f"{r['value']:.3f}"
    st.dataframe(pd.DataFrame(rows).style.apply(
        lambda r: ["background-color: #f8d7da" if r["result"] == "MISS" else "" for _ in r], axis=1),
        hide_index=True, width="stretch", height=36 * (len(rows) + 1) + 4)
    left, right = st.columns(2)
    with left:
        kinds, columns, z = prep.confusion_matrix(run)
        st.plotly_chart(figures.confusion_figure(kinds, columns, z), width="stretch")
    with right:
        events = api.get("/eval/events", run_id=run["run_id"])
        delays = prep.delays_by_type([e for e in events if e["scenario"] == "m4_mixed"])
        if delays:
            import plotly.express as px

            fig = px.box(pd.DataFrame(delays), x="delay_h", y="type", points="all")
            fig.update_layout(height=380, title="Hours from onset to the first alert, per detected event",
                              margin={"l": 10, "r": 10, "t": 40, "b": 10})
            st.plotly_chart(fig, width="stretch")
    st.subheader("Calibration")
    points = prep.calibration_points(run["calibration"])
    st.plotly_chart(figures.calibration_figure(points), width="stretch")
    brier = run["calibration"]["brier"]
    st.caption(f"Brier score {brier:.3f} over {run['calibration']['alerts']} worklist alerts. "
               "Descriptive only: no pass mark refers to calibration, and the match score is not a probability.")
