"""Run the current trial harness against a separately installed Kernfinch 2.2 package."""

import argparse
import importlib.util
import json
from pathlib import Path

from kernfinch import __version__


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("catalog", "lock", "out"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    if not __version__.startswith("2.2."):
        parser.error("Run with the Python environment for the original 2.2 build")
    source = Path(__file__).resolve().parents[1] / "src/kernfinch/edition/trial.py"
    spec = importlib.util.spec_from_file_location("kernfinch.edition.trial", source)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)
    print(json.dumps(harness.run(args.catalog, args.lock, args.out), indent=2))


if __name__ == "__main__":
    main()
