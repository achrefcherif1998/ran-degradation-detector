"""Per-technology, per-area KPI summary of a generated dataset."""
import pandas as pd

from .generator import GLITCH_SENTINEL

_NON_KPI = {"ts", "meta", "site", "area_type", "duplex_mode", "tech"}


def summarize(kpis_lte: pd.DataFrame, kpis_nr: pd.DataFrame) -> pd.DataFrame:
    """Mean, p5 and p95 of every KPI by technology and area type, without glitches or NaNs."""
    rows = []
    for tech, df in (("4G", kpis_lte), ("5G", kpis_nr)):
        for area, group in df.groupby("area_type"):
            for kpi in (c for c in df.columns if c not in _NON_KPI):
                values = group[kpi].dropna()
                values = values[values != GLITCH_SENTINEL]
                rows.append({
                    "tech": tech, "area_type": area, "kpi": kpi,
                    "mean": round(values.mean(), 4),
                    "p5": round(values.quantile(0.05), 4),
                    "p95": round(values.quantile(0.95), 4),
                })
    return pd.DataFrame(rows)
