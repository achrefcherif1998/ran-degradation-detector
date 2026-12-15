import argparse
from datetime import datetime

import yaml
from pymongo import MongoClient

from .generator import generate_dataset
from .models import CellConfig, GeneratorConfig, ScenarioConfig, TopologyConfig


def main():
    parser = argparse.ArgumentParser(description="Generate synthetic RAN KPI dataset")
    parser.add_argument("--scenario", required=True, help="Scenario YAML file")
    parser.add_argument("--mongo-uri", default="mongodb://root:example@localhost:27017/ran")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()

    with open(args.scenario) as f:
        scenario_cfg = ScenarioConfig(**yaml.safe_load(f))

    with open("config/topology.yaml") as f:
        topo_raw = yaml.safe_load(f)

    topo_cfg = TopologyConfig(
        total_lte=topo_raw.get("total_lte", 200),
        total_nr=topo_raw.get("total_nr", 80),
        sites={},  # will be populated by generate_topology
        area_params=topo_raw.get("area_params", {}),
        scenarios=topo_raw.get("scenarios", []),
    )

    gen_cfg = GeneratorConfig(
        topology=topo_cfg,
        scenarios=[scenario_cfg],
        seed=args.seed,
        dataset_id=f"dataset_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
    )

    client = MongoClient(args.mongo_uri)
    result = generate_dataset(gen_cfg, client)
    print(f"Generated {result['dataset_id']} with {result['lte_docs']} LTE docs, {result['nr_docs']} NR docs")


if __name__ == "__main__":
    main()
