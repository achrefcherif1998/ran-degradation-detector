import pandas as pd
import streamlit as st

from .. import api, components, figures, prep
from ..context import Context
from .evaluation import pick_run


def render(ctx: Context) -> None:
    st.header("Interference drift: detection against effective dB")
    components.limitation_box()
    run = pick_run(ctx, "run_drift")
    st.subheader(f"Seeds {run['range']}: {run['status']} ({run['rules']})")
    all_events, v = run["drift_all"], run["values"]
    a, b, c = st.columns(3)
    a.metric(f"All {all_events['events']} drift events: detected", prep.share(all_events['detected']))
    a.metric("All events: typed", prep.share(all_events['typed']))
    b.metric("Events from 2 dB effective: detected (mark ≥ 0.90)", f"{v['mixed/detected__drift_2db']:.3f}")
    c.metric("Events from 4 dB effective: typed (mark ≥ 0.75)", f"{v['mixed/typed__drift_4db']:.3f}")
    st.caption("The marks judge the subsets; the first column is every injected drift event in m4_mixed.")
    events = [e for e in api.get("/eval/events", run_id=run["run_id"], scenario_type="interference_drift")
              if e["scenario"] == "m4_mixed" and e["tech"] == "lte"]
    bins = prep.drift_bins(events)
    st.plotly_chart(figures.drift_rates_figure(bins), width="stretch")
    st.dataframe(pd.DataFrame([{"effective dB": x["bin"], "events": x["events"], "detected": x["detected"],
                                "typed": x["typed"]} for x in bins]), hide_index=True)
    st.plotly_chart(figures.drift_events_figure(events), width="stretch")
    st.caption("Effective dB is the injected severity × 20. Each dot is one event; the 2 dB and 4 dB lines are the "
               "thresholds the pre-registered marks use. Intervals are Wilson 95%.")
