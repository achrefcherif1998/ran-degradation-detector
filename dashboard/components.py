"""Pieces shared by several pages."""
from typing import Any, Dict, Optional

import streamlit as st

from . import api

TRUTH_LABEL = "synthetic ground truth"


def limitation() -> Optional[Dict[str, Any]]:
    """The drift limitation and the range it was measured on, both from the API."""
    return api.try_get("/eval/limitations")


def limitation_box() -> None:
    info = limitation()
    if info is None:
        st.caption("No evaluation is published in this database, so the drift limitation cannot be shown.")
        return
    body = f"**Known limitation.** {info['text']} Measured on seeds {info['range']} ({info['status']})."
    held = info.get("held_out")
    if held:
        body += (f"\n\n**Held-out arm {held['arm']}, seeds {held['range']} ({held['status']}).** "
                 f"{held['text']}")
    st.warning(body, icon="⚠️")


def ranges_caption() -> None:
    ranges = api.get("/eval/ranges")
    st.caption("Seed ranges: " + " · ".join(f"{r['range']}: {r['status']}" for r in ranges))
