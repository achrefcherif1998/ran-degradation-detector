"""The volume-aware guard of `rules_v3` (docs/M8_PLAN.md section 2, option G3).

A counted rate is a number of failures out of a number of attempts. Instead of the robust z-score,
whose spread for a near-perfect rate sits on its floor, the failure count is scored against what the
attempts allow. The constants here are fixed from reasoning and are not tuned.
"""
import numpy as np
from scipy.stats import binom, norm

# The KPIs that are rates of counted events. Each needs a `<kpi>_att` column to be guarded.
# Their trailing aggregates (`<kpi>_6h`, `<kpi>_24h`) count too.
COUNTED_RATES = (
    "rrc_setup_sr", "erab_setup_sr", "erab_drop_rate", "volte_cssr", "volte_drop_rate",
    "ho_intra_sr", "ho_inter_sr", "sgnb_addition_sr", "scg_drop_rate",
)
ATTEMPTS_SUFFIX = "_att"
JEFFREYS = 0.5
CAP = 50.0


def is_counted_rate(kpi: str) -> bool:
    return any(kpi == rate or kpi.startswith(f"{rate}_") for rate in COUNTED_RATES)


def baseline_probability(failures: np.ndarray, attempts: np.ndarray) -> np.ndarray:
    """Failure probability from the summed counts of the history, never 0 or 1."""
    return (failures + JEFFREYS) / (attempts + 2 * JEFFREYS)


def binomial_deviate(failures: np.ndarray, attempts: np.ndarray, p0: np.ndarray) -> np.ndarray:
    """Normal quantile of the mid-p binomial upper tail of `failures`: positive is worse.

    NaN where there were no attempts or there is no baseline; capped at +/-50.
    """
    failures, attempts, p0 = np.broadcast_arrays(failures, attempts, p0)
    out = np.full(failures.shape, np.nan)
    valid = (attempts > 0) & np.isfinite(failures) & np.isfinite(p0)
    k, n, p = np.rint(failures[valid]), np.rint(attempts[valid]), p0[valid]
    half = 0.5 * binom.pmf(k, n, p)
    upper = binom.sf(k, n, p) + half
    # Each side is computed directly, so that neither tail is lost to 1 - (something near 1).
    z = np.where(upper <= 0.5, norm.isf(upper), norm.ppf(binom.cdf(k - 1, n, p) + half))
    out[valid] = np.clip(z, -CAP, CAP)
    return out
