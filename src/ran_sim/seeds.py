"""Guard for the held-out evaluation seeds (docs/DECISIONS.md).

Applies to dataset seeds, the ones that select a topology and a scenario draw. Per-cell noise
seeds are unrelated numbers and are not checked.
"""
import os

HELD_OUT_SEEDS = range(1001, 1031)
ALLOW_ENV = "RAN_ALLOW_HELDOUT_SEEDS"
RESERVED_SEEDS = range(101, 111)
RESERVED_ENV = "RAN_ALLOW_RESERVED_SEEDS"
M8_SEEDS = range(2001, 2031)
M8_ENV = "RAN_ALLOW_M8_SEEDS"


class HeldOutSeedError(ValueError):
    pass


def check_dataset_seed(seed: int) -> None:
    if seed in HELD_OUT_SEEDS and os.environ.get(ALLOW_ENV) != "1":
        raise HeldOutSeedError(
            f"dataset seed {seed} is in the held-out range "
            f"{HELD_OUT_SEEDS.start}-{HELD_OUT_SEEDS.stop - 1}, locked until Milestone 7. "
            f"Use a development seed. The final evaluation sets {ALLOW_ENV}=1."
        )
    if seed in RESERVED_SEEDS and os.environ.get(RESERVED_ENV) != "1":
        raise HeldOutSeedError(
            f"dataset seed {seed} is reserved as a second validation range "
            f"({RESERVED_SEEDS.start}-{RESERVED_SEEDS.stop - 1}), to be used only if the rules change "
            f"after the run on seeds 11-20 (docs/M5_PROTOCOL.md). Set {RESERVED_ENV}=1 for that run."
        )
    if seed in M8_SEEDS and os.environ.get(M8_ENV) != "1":
        raise HeldOutSeedError(
            f"dataset seed {seed} is in the Milestone 8 validation range "
            f"({M8_SEEDS.start}-{M8_SEEDS.stop - 1}), locked until the one validation run "
            f"(docs/M8_PLAN.md). Use a development seed. That run sets {M8_ENV}=1."
        )
