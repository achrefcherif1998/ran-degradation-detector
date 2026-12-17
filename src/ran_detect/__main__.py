"""Command line entry point for the detector job."""
import argparse
import os
import sys
import time

from pymongo import MongoClient

from .rules import DETECTOR_CONFIG_PATH, load_rules
from .runner import run


def main() -> None:
    parser = argparse.ArgumentParser(description="RAN degradation detector")
    commands = parser.add_subparsers(dest="command", required=True)
    job = commands.add_parser("run", help="Score a dataset in MongoDB and write detections")
    job.add_argument("--dataset", required=True, help="dataset_id to score")
    job.add_argument(
        "--mongo-uri",
        default=os.getenv(
            "MONGO_URI", "mongodb://root:example@localhost:27017/ran?authSource=admin"
        ),
    )
    job.add_argument("--database", default="ran", help="MongoDB database name")
    job.add_argument("--rules", default=DETECTOR_CONFIG_PATH, help="Rules YAML file")
    args = parser.parse_args()

    client: MongoClient = MongoClient(args.mongo_uri)
    began = time.perf_counter()
    try:
        count = run(client[args.database], args.dataset, load_rules(args.rules))
    except LookupError as error:
        sys.exit(f"error: {error}")
    finally:
        client.close()
    print(f"{args.dataset}: {count} detections written in {time.perf_counter() - began:.0f}s")


if __name__ == "__main__":
    main()
