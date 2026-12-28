"""CLI entry point for reproducible synthetic dataset generation."""

import argparse
import json
from pathlib import Path

from exc_assistant.fixtures.generator import generate_dataset


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic trade/payment exception corpus")
    parser.add_argument("--seed", type=int, default=42, help="Deterministic RNG seed")
    parser.add_argument("--out", type=Path, default=Path("data/generated"), help="Output directory")
    args = parser.parse_args()
    manifest = generate_dataset(seed=args.seed, out_dir=args.out)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
