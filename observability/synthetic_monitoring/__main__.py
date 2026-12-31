"""Run a bounded local synthetic simulator-to-Responder probe."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import sys

from .runner import ProbeConfig, ProbeConfigurationError, SyntheticProbe, source_revision


@contextmanager
def _local_scenario():
    # The E2E scenario uses in-process services, temporary SQLite files, loopback
    # browser surfaces, and FakeNotificationAdapter. It has no hardware or provider
    # dependencies and never uses human or production data.
    import sys
    tests_path = str(Path(__file__).resolve().parents[2] / "tests")
    if tests_path not in sys.path:
        sys.path.insert(0, tests_path)
    try:
        from e2e.support.simulated_helmet import (
            RESPONDER_TOKEN,
            SimulatedHelmetScenario,
        )
    except ImportError as exc:
        raise ProbeConfigurationError(
            "the repository's local E2E scenario helper is unavailable"
        ) from exc
    with SimulatedHelmetScenario(start_browser_surfaces=True) as scenario:
        yield scenario, RESPONDER_TOKEN


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval-seconds", type=int, default=60)
    parser.add_argument("--timeout-seconds", type=float, default=5.0)
    parser.add_argument("--max-samples", type=int, default=1)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, help="write the JSON report to this path")
    args = parser.parse_args(argv)
    try:
        config = ProbeConfig(
            interval_seconds=args.interval_seconds,
            timeout_seconds=args.timeout_seconds,
            max_samples=args.max_samples,
            seed=args.seed,
        )
        probe = SyntheticProbe(
            _local_scenario,
            config=config,
            source_sha=source_revision(str(args.root)),
        )
        report = probe.run()
    except (OSError, ProbeConfigurationError, ValueError) as exc:
        print(f"synthetic probe configuration error: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
