"""Exploratory switches of the simulator (after Milestone 7): each v2 ingredient alone, and stress knobs.

The hashes below were taken with the code of the run commit 421f9ab, before the switches existed,
on the machine of the held-out run. Simulator output only; nothing here runs a detector.
"""
import hashlib
import json
import zlib
from datetime import date
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
import pytest

from ran_eval import m7_explore
from ran_eval.feature_dataset import build_inputs
from ran_sim import model_v2
from ran_sim.generator import generate_ho_relations, generate_kpi_series
from ran_sim.scenarios import DatasetSpec, load_scenario_file
from ran_sim.topology import generate_topology

SEED = 1
RUN_COMMIT_SHA256: Dict[str, Dict[str, str]] = {
    "a/m4_mixed/1": {
        "cells": "0e2b489c6e7419c0bbb937b5b04e1e660c89b6b851f1abcddfc6f1b4066fce00",
        "ho": "c208f9a333b0f6ea2d73b4bf1874b4515f194d2e63e4be01452a4ef5cf690218",
        "log": "e764e4b9331488d13f63bcc206184ba0cd5051a0b261fe36c501162e6fb642b1",
        "lte": "9ddf506e8bc02e7532cb75e0695f6962471417151a90d87b14c6144257631fbc",
        "nr": "b7cea93fd4bd2f70d4164f486e1051c5e7b2d986720bd83c43757f8ec516b995",
        "truth": "e9f7c1d2ba6c56ffd3b4eb0f31378fc07587f31419005deb3c4801892546067d",
    },
    "b/m4_mixed/1": {
        "cells": "0e2b489c6e7419c0bbb937b5b04e1e660c89b6b851f1abcddfc6f1b4066fce00",
        "ho": "5d47631f9952a90541ddc0e826c502959b6c9ef7c33337ad66142cda777e8128",
        "log": "9d68e6daeabae5582f1054d1bd4539dd8fe2658ebb17faa6d55866bb50ecc4fa",
        "lte": "6b47948c8dc93f114ac863ebada4142dd4063f044dc677f52c104dd7e8780a12",
        "nr": "06232ca4c15bdf90e3a7a0357d2a706f205382d7c3b3b5d0cdd5588a6068359b",
        "truth": "c2b95c128ab906bfb568ed667a6633a0f3adee85590ad2a0e693d773d78cd86a",
    },
    "b/m5_healthy/1": {
        "cells": "0e2b489c6e7419c0bbb937b5b04e1e660c89b6b851f1abcddfc6f1b4066fce00",
        "ho": "5b7696bad437aab489afe97704bab2bf5990e22739fc8b5518c1ffe28da85f80",
        "log": "231cffa860fe610b42ae4aeeb4468674b2190cfcecf0bef95eb0bc6110095761",
        "lte": "0beadd393ca7ccf64cf75e019ec56c16a711d98cde6198585574199cab9b1315",
        "nr": "c8d8a9abd495cfe2c3199667c972d467e4de817f8b16780f0fd66e96c798edd6",
        "truth": "01ba4719c80b6fe911b091a7c05124b64eeece964e09c058ef8f9805daca546b",
    },
}


def frame_hash(frame: pd.DataFrame) -> str:
    return hashlib.sha256(frame.to_csv(index=False, lineterminator="\n").encode()).hexdigest()


@pytest.mark.parametrize("name", ["a/m4_mixed/1", "b/m4_mixed/1", "b/m5_healthy/1"])
def test_default_output_is_byte_identical_to_the_run_commit(name: str) -> None:
    arm, family, seed = name.split("/")
    inputs, truth = build_inputs(load_scenario_file(f"config/scenarios/m7/{arm}/{family}.yaml", seed=int(seed)))
    # The attempt columns came after the run commit (Milestone 8); the hashes cover the columns that existed then.
    kpis = {t: df.drop(columns=[c for c in df.columns if c.endswith("_att")]) for t, df in inputs.kpis.items()}
    frames = {**kpis, "cells": inputs.cells, "log": inputs.change_log, "ho": inputs.ho_relations, "truth": truth}
    assert {k: frame_hash(f) for k, f in frames.items()} == RUN_COMMIT_SHA256[name]


@pytest.fixture(scope="module")
def cell() -> Any:
    _, cells = generate_topology(SEED)
    return next(c for c in cells if c.name.startswith("4G_") and c.duplex_mode == "TDD")


def series(cell: Any, **kwargs: Any) -> pd.DataFrame:
    seed = (SEED + zlib.crc32(cell.name.encode())) % 2**31
    return generate_kpi_series(cell, seed=seed, day_seed=SEED, **kwargs)


def values(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.drop(columns=["ts", "meta"])


def same(a: pd.DataFrame, b: pd.DataFrame, column: str) -> bool:
    return bool(np.array_equal(a[column].to_numpy(), b[column].to_numpy(), equal_nan=True))


def test_the_ingredients_of_v2() -> None:
    assert model_v2.INGREDIENTS == ("load_shape", "t_noise", "ar1", "day_factor", "counted")


def test_all_ingredients_together_are_v2(cell: Any) -> None:
    all_on = series(cell, ingredients=model_v2.INGREDIENTS)
    pd.testing.assert_frame_equal(values(all_on), values(series(cell, model="v2")), check_exact=True)


def test_counted_alone_leaves_radio_and_load_as_v1(cell: Any) -> None:
    v1, one = series(cell), series(cell, ingredients=("counted",))
    for column in ("rsrp_avg", "sinr_dl_avg", "prb_util_dl", "ul_interference_dbm"):
        assert same(v1, one, column), column
    assert not same(v1, one, "rrc_setup_sr")


def test_t_noise_alone_changes_radio_but_counts_nothing(cell: Any) -> None:
    v1, one = series(cell), series(cell, ingredients=("t_noise",))
    assert not same(v1, one, "rsrp_avg") and not same(v1, one, "ul_interference_dbm")
    success = one["rrc_setup_sr"].dropna()
    assert (success[success > 0] >= 0.9).all()  # v1's narrow limit: still a smooth value


def test_ar1_alone_correlates_the_noise_floor_and_leaves_rsrp(cell: Any) -> None:
    v1, one = series(cell), series(cell, ingredients=("ar1",))
    assert same(v1, one, "rsrp_avg")

    def lag1(frame: pd.DataFrame) -> float:
        floor = frame["ul_interference_dbm"].where(lambda x: x > -9000).dropna().to_numpy()
        return float(np.corrcoef(floor[1:], floor[:-1])[0, 1])

    assert lag1(one) > 0.4 > abs(lag1(v1))


@pytest.mark.parametrize("name", ["load_shape", "day_factor"])
def test_load_ingredients_alone_change_load(cell: Any, name: str) -> None:
    v1, one = series(cell), series(cell, ingredients=(name,))
    assert not same(v1, one, "prb_util_dl")
    assert np.array_equal(v1["rsrp_avg"].isna(), one["rsrp_avg"].isna())  # the same hours are missing


def test_relations_use_the_counted_path_only_when_counting(cell: Any) -> None:
    _, cells = generate_topology(SEED)
    by_name = {c.name: c for c in cells}
    frame = series(cell, ingredients=("counted",))
    relations = generate_ho_relations(cell, by_name, frame, 7, hooks={"ingredients": ("counted",)})  # type: ignore[dict-item]
    assert len(relations)
    plain = series(cell, ingredients=("ar1",))
    assert len(generate_ho_relations(cell, by_name, plain, 7, hooks={"ingredients": ("ar1",)}))  # type: ignore[dict-item]


def test_noise_scale_widens_the_noise_and_one_is_v1(cell: Any) -> None:
    v1 = series(cell)
    pd.testing.assert_frame_equal(values(series(cell, noise_scale=1.0)), values(v1), check_exact=True)
    twice = series(cell, noise_scale=2.0)

    def spread(frame: pd.DataFrame) -> float:
        return float(frame["rsrp_avg"].where(lambda x: x > -9000).diff().std())

    assert spread(twice) > 1.5 * spread(v1)


def test_missing_rate_sets_the_share_of_missing_hours(cell: Any) -> None:
    _, cells = generate_topology(SEED)
    share = np.mean([series(c, missing_rate=0.05)["rsrp_avg"].isna().mean() for c in cells[:8]])
    assert 0.04 < share < 0.06


def test_new_dataset_fields_stay_out_of_a_default_dump() -> None:
    plain = DatasetSpec(id="t", seed=1, start=date(2024, 6, 3)).model_dump()
    assert not {"ingredients", "noise_scale", "missing_rate"} & set(plain)
    with pytest.raises(ValueError):
        DatasetSpec(id="t", seed=1, start=date(2024, 6, 3), ingredients=("nope",))  # type: ignore[arg-type]


# --- the study's transforms ---

def test_overlapped_events_share_cells_and_still_resolve() -> None:
    spec = load_scenario_file("config/scenarios/m7/a/m4_mixed.yaml", seed=SEED)
    moved = {s.id: s for s in m7_explore.overlap_events(spec).scenarios}
    assert moved["congestion_01"].target == moved["interference_drift_01"].target
    assert moved["coverage_hole_01"].target == moved["handover_cluster_01"].target
    assert len(moved) == len(spec.scenarios)


def test_the_inland_ducts_put_interference_on_non_coastal_cells() -> None:
    inputs, truth = build_inputs(m7_explore.inland_spec(SEED))
    areas = inputs.cells.set_index("cell_name")["area_type"]
    assert len(truth) == 8 and all(areas[n] != "coastal" for names in truth["cell_names"] for n in names)
    assert (truth["severity"] >= 0.5).all()  # injected at full strength, not scaled away by the coast distance


def test_withheld_days_are_gone_from_the_inputs() -> None:
    spec = load_scenario_file("config/scenarios/m7/a/m5_healthy.yaml", seed=SEED)
    inputs, _ = build_inputs(spec)
    start = pd.Timestamp(spec.dataset.start)
    later = m7_explore.withhold_first_days(inputs, start, 7)
    assert later.kpis["lte"]["ts"].min() == start + pd.Timedelta(days=7)
    assert later.ho_relations["ts"].min() == start + pd.Timedelta(days=7)


def test_the_study_builds_no_held_out_seed_and_reuses_the_baseline() -> None:
    todo = m7_explore.jobs()
    assert {seed for _, _, seed in todo} == set(range(1, 11))
    assert not [j for j in todo if j[0] in ("v1", "no_part_of_day")]


def test_drift_over_all_events_is_reported() -> None:
    truth = pd.DataFrame({"scenario_type": ["interference_drift", "step_change", "interference_drift"]})
    outcomes = truth.assign(detected=[True, True, False], typed=[False, True, False])
    assert m7_explore.drift_counts(outcomes) == (1, 0, 2)


def test_the_committed_study_has_drift_rates_for_every_stress_variant() -> None:
    numbers = json.loads(Path("docs/m7/exploratory.json").read_text(encoding="utf-8"))
    for block in numbers["stress"].values():
        assert 0 <= block["values"]["mixed/typed__interference_drift"] <= 1
        assert block["values"]["mixed/detected__interference_drift"] >= block["values"]["mixed/typed__interference_drift"]
