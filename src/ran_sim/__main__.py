import argparse
import os
import sys

from pymongo import MongoClient

from .generator import DatasetConflictError, generate_dataset
from .scenarios import load_scenario_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Synthetic RAN KPI tools")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("generate", help="Generate a dataset into MongoDB")
    generate.add_argument("--scenario", required=True, help="Scenario YAML file")
    generate.add_argument(
        "--mongo-uri",
        default=os.getenv(
            "MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin"
        ),
    )
    generate.add_argument("--database", default="ran", help="MongoDB database name")
    generate.add_argument(
        "--seed", type=int, default=None, help="Override dataset.seed from the scenario file"
    )
    args = parser.parse_args()

    spec = load_scenario_file(args.scenario)
    if args.seed is not None:
        spec.dataset.seed = args.seed

    client: MongoClient = MongoClient(args.mongo_uri)
    try:
        result = generate_dataset(spec, client, args.database)
    except DatasetConflictError as error:
        sys.exit(f"error: {error}")

    if result["status"] == "exists":
        print(f"Dataset generated previously: {result['dataset_id']} already exists, nothing to do")
    else:
        print(
            f"Dataset generated: {result['dataset_id']} with {result['lte_docs']} LTE docs, "
            f"{result['nr_docs']} NR docs, {result['ground_truth']} ground_truth records, "
            f"{result['change_log']} change_log records"
        )


if __name__ == "__main__":
    main()
