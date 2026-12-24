"""Command-line entry point for deterministic simulator scenarios."""
from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from sim.scenarios.model import serialize_run
from sim.scenarios.runner import run_profile


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m sim.scenarios",
        description="Emit a deterministic ten-minute, software-only sensor scenario.",
    )
    parser.add_argument("--profile", required=True, help="versioned profile ID")
    parser.add_argument("--version", type=int, default=1, help="profile version (default: 1)")
    parser.add_argument("--seed", type=int, default=1, help="unsigned 64-bit replay seed")
    args = parser.parse_args(argv)
    try:
        run = run_profile(args.profile, version=args.version, seed=args.seed)
    except (KeyError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(serialize_run(run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
