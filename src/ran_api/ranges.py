"""What each seed range may be used for. The dashboard labels every evaluation with this."""
from typing import List, Tuple

# (first seed, last seed, label). Order matters: the first match wins.
RANGES: List[Tuple[int, int, str]] = [
    (1, 10, "tuning (in-sample)"),
    (11, 20, "validation (spent for rules_v1)"),
    (101, 110, "validation (spent)"),
    (1001, 1030, "held-out (spent)"),
    (2001, 2030, "validation (spent, M8)"),
]
# The ranges the evaluation views state (docs/DECISIONS.md).
EVALUATION_RANGES = [(1, 10), (101, 110), (1001, 1030), (2001, 2030)]


def seed_status(seed: int) -> str:
    for first, last, label in RANGES:
        if first <= seed <= last:
            return label
    return "development"


def evaluation_ranges() -> List[dict]:
    return [{"range": f"{a}-{b}", "status": seed_status(a)} for a, b in EVALUATION_RANGES]
