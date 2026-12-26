from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "gnss-nmea"
MANIFEST = EXAMPLE / "Cargo.toml"


class GnssNmeaExampleTests(unittest.TestCase):
    def run_cargo(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        self.assertIsNotNone(shutil.which("cargo"), "Rust/Cargo must be installed in CI")
        environment = os.environ.copy()
        environment["CARGO_TARGET_DIR"] = str(ROOT / "target")
        return subprocess.run(
            ["cargo", *arguments],
            cwd=ROOT,
            env=environment,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )

    def test_gnss_example_parses_valid_and_malformed_nmea(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_gnss_example_parses_valid_and_malformed_nmea",
            "DriverFault::ChecksumMismatch",
            "MessageSource::Nmea",
            "NmeaFixQuality::Autonomous",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_no_fix_and_stale_fix_are_explicit(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_no_fix_and_stale_fix_are_explicit",
            "UnknownReason::NoFix",
            "LocationFreshness::Stale",
            "DEFAULT_MAX_FIX_AGE_US",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_uart_stream_is_replayable_from_gnss_simulator(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_uart_stream_is_replayable_from_gnss_simulator",
            "struct SimulatedGnssUart",
            "fn replay(&mut self)",
            "consumed_bytes",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_location_output_includes_source_accuracy_and_timestamp(self):
        source = (EXAMPLE / "src" / "main.rs").read_text(encoding="utf-8")
        for expected in (
            "test_location_output_includes_source_accuracy_and_timestamp",
            "source=gnss",
            "accuracy_m={accuracy}",
            "timestamp_utc_us={timestamp}",
            "hdop={hdop}",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, source)

    def test_example_never_claims_real_gnss_fix(self):
        manifest = MANIFEST.read_text(encoding="utf-8")
        lock = (EXAMPLE / "Cargo.lock").read_text(encoding="utf-8")
        self.assertIn('rust-version = "1.88.0"', manifest)
        self.assertIn('helmet-drivers-gnss-ublox-m10 = { path = "../../crates/helmet-drivers-gnss-ublox-m10" }', manifest)
        self.assertIn('name = "helmet-drivers-gnss-ublox-m10"', lock)

        tested = self.run_cargo(
            "test",
            "--manifest-path",
            str(MANIFEST),
            "--locked",
            "--offline",
            "--quiet",
        )
        self.assertEqual(
            tested.returncode,
            0,
            msg=f"cargo test failed:\n{tested.stdout}\n{tested.stderr}",
        )

        command = (
            "run",
            "--manifest-path",
            str(MANIFEST),
            "--locked",
            "--offline",
            "--quiet",
        )
        first = self.run_cargo(*command)
        second = self.run_cargo(*command)
        self.assertEqual(first.returncode, 0, msg=first.stderr)
        self.assertEqual(second.returncode, 0, msg=second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        for expected in (
            "source=gnss",
            "evidence=SIMULATED",
            "message_source=nmea",
            "fix_quality=autonomous",
            "accuracy_m=unavailable",
            "hdop=0.9",
            "timestamp_utc_us=1704110400000000",
            "freshness=fresh",
            "real_gnss_fix=false",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, first.stdout)

    def test_example_documents_accuracy_and_physical_evidence_limits(self):
        readme = (EXAMPLE / "README.md").read_text(encoding="utf-8").lower()
        for expected in (
            "accuracy_m is therefore unavailable",
            "hdop is reported separately",
            "not converted into metres",
            "evidence=simulated",
            "real_gnss_fix=false",
            "no real gps fix",
            "physical board support",
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, readme)


if __name__ == "__main__":
    unittest.main()
