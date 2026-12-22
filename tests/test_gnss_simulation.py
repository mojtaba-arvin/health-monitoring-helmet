import json
import math
import unittest

from sim.position import (
    FixType,
    GnssFaultInjection,
    GnssFixQualitySegment,
    GnssPosition,
    GnssSimulationConfig,
    GnssWaypoint,
    generate_gnss,
    serialize_json,
    serialize_nmea_like,
)
from sim.signals.model import InputStatus


def make_config(**overrides):
    values = {
        "seed": 90210,
        "frame_count": 10,
        "timestamp_step_us": 1_000_000,
        "waypoints": (
            GnssWaypoint(0, GnssPosition(52.5200, 13.4050, 34.0)),
            GnssWaypoint(9, GnssPosition(52.5220, 13.4110, 36.0)),
        ),
        "configuration_id": 17,
    }
    values.update(overrides)
    return GnssSimulationConfig(**values)


def haversine_m(left, right):
    radius = 6_378_137.0
    lat1 = math.radians(left.latitude_deg)
    lat2 = math.radians(right.latitude_deg)
    delta_lat = lat2 - lat1
    delta_lon = math.radians(right.longitude_deg - left.longitude_deg)
    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(value)))


class GnssSimulationTests(unittest.TestCase):
    def test_gnss_path_replays_for_fixed_seed_and_fixture_clock(self):
        config = make_config()
        first = generate_gnss(config)
        replay = generate_gnss(config)
        different_seed = generate_gnss(make_config(seed=config.seed + 1))

        self.assertEqual(first, replay)
        self.assertNotEqual(
            first.frames[4].fix.position,
            different_seed.frames[4].fix.position,
        )
        self.assertEqual(
            [frame.sequence for frame in first.frames],
            list(range(config.frame_count)),
        )
        self.assertEqual(
            [frame.timestamp_us for frame in first.frames],
            [index * config.timestamp_step_us for index in range(config.frame_count)],
        )
        self.assertNotEqual(
            first.frames[0].ground_truth.position,
            first.frames[-1].ground_truth.position,
        )

    def test_gnss_fix_quality_and_satellite_state_are_configurable(self):
        config = make_config(
            quality_segments=(
                GnssFixQualitySegment(0, 4, FixType.TWO_D, 1.8, 5),
                GnssFixQualitySegment(4, 10, FixType.THREE_D, 0.9, 9),
            )
        )
        result = generate_gnss(config)

        self.assertEqual(result.frames[0].fix_type, FixType.TWO_D)
        self.assertEqual(result.frames[0].fix.hdop, 1.8)
        self.assertEqual(result.frames[0].fix.satellites, 5)
        self.assertEqual(result.frames[4].fix_type, FixType.THREE_D)
        self.assertEqual(result.frames[4].fix.hdop, 0.9)
        self.assertEqual(result.frames[4].fix.satellites, 9)

    def test_position_error_is_consistent_with_declared_simulation_model(self):
        config = make_config(
            max_position_error_m=12.0,
            user_equivalent_range_error_m=2.0,
            quality_segments=(
                GnssFixQualitySegment(0, 10, FixType.THREE_D, 1.5, 8),
            ),
        )
        result = generate_gnss(config)

        for frame in result.frames:
            self.assertIsNotNone(frame.fix)
            error = haversine_m(
                frame.ground_truth.position,
                frame.fix.position,
            )
            self.assertLessEqual(error, frame.fix.accuracy_m + 0.02)
            self.assertLessEqual(frame.fix.accuracy_m, config.max_position_error_m)
            self.assertAlmostEqual(frame.fix.accuracy_m, 3.0)

    def test_gnss_output_has_source_accuracy_timestamp_and_sequence(self):
        frame = generate_gnss(make_config()).frames[3]
        json_record = json.loads(serialize_json(frame))
        sentence = serialize_nmea_like(frame)
        payload, checksum_text = sentence[1:].split("*", maxsplit=1)
        checksum = 0
        for character in payload:
            checksum ^= ord(character)

        self.assertEqual(json_record["source"], "SIMULATED")
        self.assertEqual(json_record["evidence_class"], "synthetic")
        self.assertEqual(json_record["accuracy_m"], frame.fix.accuracy_m)
        self.assertEqual(json_record["timestamp_us"], frame.timestamp_us)
        self.assertEqual(json_record["sequence"], frame.sequence)
        self.assertNotIn("ground_truth", json_record)
        self.assertTrue(sentence.startswith("$PHGNSS,"))
        self.assertEqual(int(checksum_text, 16), checksum)
        fields = payload.split(",")
        self.assertEqual(fields[1], str(frame.timestamp_us))
        self.assertEqual(fields[2], str(frame.sequence))
        self.assertEqual(fields[10], f"{frame.fix.accuracy_m:.3f}")
        self.assertEqual(fields[11], "SIMULATED")

    def test_gnss_loss_and_recovery_are_explicit(self):
        config = make_config(
            quality_segments=(
                GnssFixQualitySegment(0, 3, FixType.THREE_D, 1.0, 8),
                GnssFixQualitySegment(3, 6, FixType.NO_FIX, None, 0),
                GnssFixQualitySegment(6, 10, FixType.TWO_D, 1.6, 5),
            ),
            faults=(GnssFaultInjection(1, InputStatus.TRANSPORT_FAULT),),
        )
        result = generate_gnss(config)

        self.assertIsNone(result.frames[1].fix)
        self.assertEqual(result.frames[1].status, InputStatus.TRANSPORT_FAULT)
        for frame in result.frames[3:6]:
            self.assertIsNone(frame.fix)
            self.assertEqual(frame.status, InputStatus.MISSING)
            self.assertIsNone(json.loads(serialize_json(frame))["position"])
        self.assertIsNotNone(result.frames[6].fix)
        self.assertEqual(result.frames[6].status, InputStatus.VALID)
        self.assertEqual(result.frames[6].fix_type, FixType.TWO_D)

    def test_gnss_simulation_never_claims_real_position(self):
        result = generate_gnss(make_config())
        self.assertEqual(result.source, "SIMULATED")
        self.assertEqual(result.evidence_class, "synthetic")
        for frame in result.frames:
            if frame.fix is not None:
                self.assertEqual(frame.fix.source, "SIMULATED")
                self.assertEqual(frame.fix.evidence_class, "synthetic")
            record = json.loads(serialize_json(frame))
            self.assertEqual(record["source"], "SIMULATED")
            self.assertEqual(record["evidence_class"], "synthetic")
            self.assertNotIn("ground_truth", record)

    def test_invalid_quality_and_path_configuration_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "at least 4 satellites"):
            GnssFixQualitySegment(0, 2, FixType.THREE_D, 1.0, 3)
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            make_config(
                waypoints=(
                    GnssWaypoint(0, GnssPosition(52.0, 13.0)),
                    GnssWaypoint(0, GnssPosition(52.1, 13.1)),
                )
            )
        with self.assertRaisesRegex(ValueError, "cover every configured sequence"):
            make_config(
                quality_segments=(
                    GnssFixQualitySegment(0, 9, FixType.THREE_D, 1.0, 8),
                )
            )


if __name__ == "__main__":
    unittest.main()
