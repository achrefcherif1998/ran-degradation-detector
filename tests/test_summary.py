import numpy as np
import pandas as pd

from ran_sim.generator import GLITCH_SENTINEL
from ran_sim.summary import summarize


def test_summary_excludes_glitches_and_nans():
    df = pd.DataFrame({
        "ts": pd.date_range("2024-01-01", periods=6, freq="h"),
        "meta": [{}] * 6,
        "site": "s", "duplex_mode": "FDD", "tech": "lte",
        "area_type": ["urban"] * 5 + ["rural"],
        "prb_util_dl": [10.0, 20.0, 30.0, np.nan, GLITCH_SENTINEL, 50.0],
    })
    out = summarize(df, df.assign(tech="nr"))
    assert list(out.columns) == ["tech", "area_type", "kpi", "mean", "p5", "p95"]
    row = out[(out.tech == "4G") & (out.area_type == "urban")].iloc[0]
    assert (row["mean"], row["p5"], row["p95"]) == (20.0, 11.0, 29.0)
    assert set(out.tech) == {"4G", "5G"}
    assert set(out.area_type) == {"urban", "rural"}
