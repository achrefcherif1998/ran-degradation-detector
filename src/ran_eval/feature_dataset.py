"""Build detector inputs for a scenario file in memory, without MongoDB.

Ground truth is returned next to the inputs, never inside them.
"""
import zlib
from typing import Tuple

import pandas as pd

from ran_detect.features import Inputs
from ran_sim.change_log import build_change_log
from ran_sim.generator import generate_ho_relations, generate_kpi_series
from ran_sim.injectors import build_injections
from ran_sim.scenarios import ScenarioFile
from ran_sim.topology import generate_topology


def build_inputs(spec: ScenarioFile) -> Tuple[Inputs, pd.DataFrame]:
    seed = spec.dataset.seed
    _, cells = generate_topology(seed=seed)
    by_name = {c.name: c for c in cells}
    injections = build_injections(spec, cells)

    kpis: dict[str, list[pd.DataFrame]] = {"lte": [], "nr": []}
    relations = []
    rows = []
    for cell in cells:
        tech = "lte" if cell.name.startswith("4G_") else "nr"
        cell_seed = (seed + zlib.crc32(cell.name.encode())) % 2**31
        hooks = injections.hooks.get(cell.name, {})
        df = generate_kpi_series(
            cell, seed=cell_seed, day_seed=seed, start=spec.dataset.start,
            **hooks,  # type: ignore[arg-type]
        )
        kpis[tech].append(df.drop(columns=["meta"]).assign(cell_name=cell.name))
        if tech == "lte":
            rel = generate_ho_relations(
                cell, by_name, df, cell_seed,
                hooks=hooks, pair_failure=injections.ho_pairs.get(cell.name),
            )
            relations.append(rel.assign(cell_name=cell.name))
        rows.append({
            "cell_name": cell.name, "tech": tech, "site": cell.site, "area_type": cell.area_type,
            "duplex_mode": cell.duplex_mode, "facing_sea": cell.facing_sea, "pci": cell.pci,
            "neighbors": list(cell.neighbors),
        })

    log = pd.DataFrame(build_change_log(spec.dataset, cells, injections.change_log))
    log = log[["ts", "cell_name", "parameter", "old_value", "new_value"]].copy()
    if log["ts"].dt.tz is not None:
        log["ts"] = log["ts"].dt.tz_localize(None)

    inputs = Inputs(
        kpis={t: pd.concat(f, ignore_index=True) for t, f in kpis.items() if f},
        cells=pd.DataFrame(rows),
        change_log=log,
        ho_relations=pd.concat(relations, ignore_index=True),
    )
    return inputs, pd.DataFrame(injections.ground_truth)
