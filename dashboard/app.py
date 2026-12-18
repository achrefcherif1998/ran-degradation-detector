"""Streamlit dashboard. Reads through the API only (API_URL); it has no database access."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from dashboard import api, components, prep  # noqa: E402
from dashboard.context import Context  # noqa: E402
from dashboard.views import correlation, drift, evaluation, tech, worklist  # noqa: E402
from dashboard.views import map as map_view

PAGES = ["Worklist", "4G", "5G", "Correlation", "Map", "Evaluation", "Drift vs effective dB"]
SLUGS = {"worklist": 0, "4g": 1, "5g": 2, "correlation": 3, "map": 4, "evaluation": 5, "drift": 6}


def main() -> None:
    st.set_page_config(page_title="RAN degradation detector", layout="wide")
    query = st.query_params
    try:
        datasets = api.get("/datasets")
    except api.ApiError as error:
        st.error(str(error))
        return
    if not datasets:
        st.error("The API has no dataset. Run the generator and the detector first.")
        return
    with st.sidebar:
        st.title("RAN degradation detector")
        page = st.radio("Page", PAGES, index=SLUGS.get(query.get("page", "worklist"), 0))
        ids = [d["dataset_id"] for d in datasets]
        dataset_id = st.selectbox("Dataset", ids, index=ids.index(query["dataset"]) if query.get("dataset") in ids else 0)
        info = next(d for d in datasets if d["dataset_id"] == dataset_id)
        st.caption(f"Seed {info['seed']}: {info['range_status']}")
        ends = prep.window_ends(info["date_range"])
        end = ends[-1]
        if page != "Drift vs effective dB":  # that page shows evaluation runs, not one window
            end = st.select_slider("Window end", ends, value=query["end"] if query.get("end") in ends else ends[-1])
        severity = st.slider("Minimum severity", 0.0, 1.0, float(query.get("severity", 0.0)), 0.05)
        overlay = st.checkbox(f"Show {components.TRUTH_LABEL} overlay", value=query.get("overlay") == "1",
                              help="Injected faults, never seen by the detector. Off by default.")
        held = st.checkbox("List alerts the worklist holds back", value=query.get("held") == "1")
    ctx = Context(dataset_id, end, severity, overlay, held, info, query.get("cell"), query.get("run"))
    try:
        if page == "Worklist":
            worklist.render(ctx)
        elif page in ("4G", "5G"):
            tech.render(ctx, "lte" if page == "4G" else "nr")
        elif page == "Correlation":
            correlation.render(ctx)
        elif page == "Map":
            map_view.render(ctx)
        elif page == "Evaluation":
            evaluation.render(ctx)
        else:
            drift.render(ctx)
    except api.ApiError as error:
        st.error(str(error))


main()
