"""The second traffic and noise model (docs/M7_PROTOCOL.md section 4).

It changes the shape of traffic and noise, not the physics: the KPI relationships are those of
the first model. Everything here draws from its own generators, so the random stream of `v1`,
including which samples are missing or glitched, is untouched.
"""
import zlib
from dataclasses import dataclass
from typing import FrozenSet, Sequence, Tuple

import numpy as np
from scipy.signal import lfilter

# What `v2` changes. Each can be switched on alone on top of `v1` (exploratory studies only).
INGREDIENTS = ("load_shape", "t_noise", "ar1", "day_factor", "counted")
T_DOF = 4
AR_PHI = 0.6
DAY_SIGMA = 0.06
DAY_CLIP = (0.8, 1.2)
MAX_PHASE_SHIFT_H = 2.0
# Attempts per RRC user and hour for each counted rate.
ATTEMPTS_PER_USER = {
    "rrc_setup_sr": 4, "erab_setup_sr": 4, "erab_drop_rate": 4, "scg_drop_rate": 4,
    "ho_intra_sr": 2, "ho_inter_sr": 2,
    "volte_cssr": 1, "volte_drop_rate": 1, "sgnb_addition_sr": 1,
}


@dataclass(eq=False)  # identity comparison: pandas compares DataFrame.attrs when concatenating
class SmoothRates:
    """Handover success rates before counting, for the per-relation draws."""

    intra: np.ndarray
    inter: np.ndarray


def _bump(hour: np.ndarray, centre: float, width: float) -> np.ndarray:
    distance = np.abs(np.mod(hour - centre, 24.0))
    distance = np.minimum(distance, 24.0 - distance)
    return np.exp(-(distance**2) / (2 * width**2))


def _weekday(hour: np.ndarray) -> np.ndarray:
    return 0.35 + 0.65 * _bump(hour, 11, 2.5) + 0.85 * _bump(hour, 21, 2.5) + 0.35 * _bump(hour, 15, 4)


def _weekend(hour: np.ndarray) -> np.ndarray:
    return 0.45 + 0.75 * _bump(hour, 19, 5)


def day_profiles(v1_shape: np.ndarray, shift: float) -> Tuple[np.ndarray, np.ndarray]:
    """Weekday and weekend load for the 24 hours, each with the daily mean of the `v1` shape."""
    hours = np.arange(24.0)
    target = float(np.mean(v1_shape))
    out = []
    for curve in (_weekday, _weekend):
        out.append(curve(hours - shift) * target / curve(hours).mean())
    return out[0], out[1]


def phase_shift(day_seed: int, cell_name: str) -> float:
    rng = np.random.default_rng([day_seed, zlib.crc32(cell_name.encode()), 23])
    return float(rng.uniform(-MAX_PHASE_SHIFT_H, MAX_PHASE_SHIFT_H))


def daily_shape(v1_shape: np.ndarray, day_seed: int, cell_name: str, hours: int) -> np.ndarray:
    """The cell's load shape for `hours` hours. Hour 0 is a Monday."""
    weekday, weekend = day_profiles(v1_shape, phase_shift(day_seed, cell_name))
    days = -(-hours // 24)
    return np.concatenate([weekend if d % 7 >= 5 else weekday for d in range(days)])[:hours]


def switched_on(model: str, ingredients: Sequence[str] = ()) -> FrozenSet[str]:
    """`v2` is all the ingredients together."""
    return frozenset(INGREDIENTS if model == "v2" else ingredients)


def t_noise(rng: np.random.Generator, size: int) -> np.ndarray:
    """Student-t noise scaled to unit variance."""
    return rng.standard_t(T_DOF, size) / np.sqrt(T_DOF / (T_DOF - 2))


def ar1_t(rng: np.random.Generator, size: int) -> np.ndarray:
    """Stationary AR(1) series with t innovations and unit variance."""
    return _ar1(t_noise(rng, size))


def ar1_gaussian(rng: np.random.Generator, size: int) -> np.ndarray:
    """The same with Gaussian innovations, for `ar1` switched on without `t_noise`."""
    return _ar1(rng.standard_normal(size))


def _ar1(innovations: np.ndarray) -> np.ndarray:
    innovations[1:] *= np.sqrt(1 - AR_PHI**2)
    return np.asarray(lfilter([1.0], [1.0, -AR_PHI], innovations))


def counted_with_attempts(
    rng: np.random.Generator, p: np.ndarray, users: np.ndarray, per_user: float
) -> Tuple[np.ndarray, np.ndarray]:
    """The rate observed over the hour's attempts, each succeeding (or dropping) with `p`, and the attempts."""
    attempts = np.maximum(rng.poisson(per_user * users), 1)
    return rng.binomial(attempts, np.clip(p, 0.0, 1.0)) / attempts, attempts


def counted(rng: np.random.Generator, p: np.ndarray, users: np.ndarray, per_user: float) -> np.ndarray:
    """The observed rate alone."""
    return counted_with_attempts(rng, p, users, per_user)[0]
