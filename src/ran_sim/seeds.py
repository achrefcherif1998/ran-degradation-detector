"""Guard for the held-out evaluation seeds (docs/DECISIONS.md).

Applies to dataset seeds, the ones that select a topology and a scenario draw. Per-cell noise
seeds are unrelated numbers and are not checked.
"""
import os

HELD_OUT_SEEDS = range(1001, 1031)
ALLOW_ENV = "RAN_ALLOW_HELDOUT_SEEDS"


class HeldOutSeedError(ValueError):
    pass


def check_dataset_seed(seed: int) -> None:
    if seed in HELD_OUT_SEEDS and os.environ.get(ALLOW_ENV) != "1":
        raise HeldOutSeedError(
            f"dataset seed {seed} is in the held-out range "
            f"{HELD_OUT_SEEDS.start}-{HELD_OUT_SEEDS.stop - 1}, locked until Milestone 7. "
            f"Use a development seed. The final evaluation sets {ALLOW_ENV}=1."
        )
