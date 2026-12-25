from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from central.watermark import WatermarkError, WatermarkStatus, WatermarkTracker
from gateway.time_sync import (
    ClockSyncError,
    ClockSyncEstimator,
    ClockSyncExchange,
    GatewayClock,
    GatewayClockSnapshot,
    SequenceStatus,
    SequenceTracker,
    estimate_clock_sample,
    format_utc_rfc3339,
    to_presentation_datetime,
)


def make_exchange(
    *,
    device_send_ms: int,
    offset_ns: int,
    boot_id: str = "boot-a",
    device_id: str = "device-1",
    gateway_mono_receive_ns: int = 50_000_000_000,
    gateway_processing_ns: int = 10_000_000,
    network_one_way_ns: int = 5_000_000,
    gateway_uncertainty_ns: int = 1_000,
) -> ClockSyncExchange:
    device_send_ns = device_send_ms * 1_000_000
    gateway_receive_utc_ns = (
        device_send_ns + offset_ns + network_one_way_ns
    )
    return ClockSyncExchange(
        device_id=device_id,
        boot_id=boot_id,
        device_send_monotonic_ms=device_send_ms,
        gateway_receive_utc_ns=gateway_receive_utc_ns,
        gateway_receive_monotonic_ns=gateway_mono_receive_ns,
        gateway_send_utc_ns=gateway_receive_utc_ns + gateway_processing_ns,
        gateway_send_monotonic_ns=gateway_mono_receive_ns + gateway_processing_ns,
        device_receive_monotonic_ms=device_send_ms + 20,
        gateway_uncertainty_ns=gateway_uncertainty_ns,
    )


class GatewayClockSyncTests(unittest.TestCase):
    def test_gateway_clock_sync_uses_utc_and_records_offset_uncertainty(self) -> None:
        monotonic_values = iter((100, 300))
        clock = GatewayClock(
            utc_ns_fn=lambda: 1_766_665_200_123_456_789,
            monotonic_ns_fn=lambda: next(monotonic_values),
            clock_resolution_ns=10,
        )

        snapshot = clock.snapshot()

        self.assertEqual(timezone.utc, snapshot.utc_datetime.tzinfo)
        self.assertEqual(200, snapshot.monotonic_ns)
        self.assertEqual(110, snapshot.read_uncertainty_ns)
        self.assertIsNone(snapshot.ntp_synchronized)

        sample = estimate_clock_sample(
            make_exchange(
                device_send_ms=1_000,
                offset_ns=8_995_000_000,
                gateway_uncertainty_ns=snapshot.read_uncertainty_ns,
            ),
            clock_step_tolerance_ns=100_000,
        )
        self.assertGreater(sample.uncertainty_ns, 0)
        self.assertTrue(format_utc_rfc3339(snapshot.utc_ns).endswith("Z"))


    def test_gateway_clock_status_provider_is_explicit_and_fail_closed(self) -> None:
        synchronized_clock = GatewayClock(
            utc_ns_fn=lambda: 1_000,
            monotonic_ns_fn=iter((10, 20)).__next__,
            clock_resolution_ns=1,
            ntp_sync_status_provider=lambda: True,
        )
        self.assertTrue(synchronized_clock.snapshot().ntp_synchronized)

        def unavailable_status() -> bool:
            raise RuntimeError("host status provider unavailable")

        unknown_clock = GatewayClock(
            utc_ns_fn=lambda: 1_000,
            monotonic_ns_fn=iter((10, 20)).__next__,
            clock_resolution_ns=1,
            ntp_sync_status_provider=unavailable_status,
        )
        self.assertIsNone(unknown_clock.snapshot().ntp_synchronized)

    def test_gateway_clock_rejects_monotonic_regression_during_snapshot(self) -> None:
        clock = GatewayClock(
            utc_ns_fn=lambda: 1_000,
            monotonic_ns_fn=iter((20, 10)).__next__,
            clock_resolution_ns=1,
        )
        with self.assertRaisesRegex(ClockSyncError, "monotonic clock moved backwards"):
            clock.snapshot()

    def test_gateway_wall_clock_step_during_sync_exchange_is_rejected(self) -> None:
        exchange = make_exchange(device_send_ms=1_000, offset_ns=8_995_000_000)
        stepped_exchange = ClockSyncExchange(
            device_id=exchange.device_id,
            boot_id=exchange.boot_id,
            device_send_monotonic_ms=exchange.device_send_monotonic_ms,
            gateway_receive_utc_ns=exchange.gateway_receive_utc_ns,
            gateway_receive_monotonic_ns=exchange.gateway_receive_monotonic_ns,
            gateway_send_utc_ns=exchange.gateway_send_utc_ns + 500_000_000,
            gateway_send_monotonic_ns=exchange.gateway_send_monotonic_ns,
            device_receive_monotonic_ms=exchange.device_receive_monotonic_ms,
            gateway_uncertainty_ns=exchange.gateway_uncertainty_ns,
        )

        with self.assertRaisesRegex(
            ClockSyncError, "Gateway UTC clock stepped during the sync exchange"
        ):
            estimate_clock_sample(stepped_exchange, clock_step_tolerance_ns=100_000)

    def test_gateway_wall_clock_step_between_sync_exchanges_is_rejected(self) -> None:
        estimator = ClockSyncEstimator(
            max_samples=4,
            clock_step_tolerance_ns=100_000,
        )
        estimator.observe(
            make_exchange(
                device_send_ms=1_000,
                offset_ns=8_995_000_000,
                gateway_mono_receive_ns=50_000_000_000,
            )
        )
        stepped_exchange = make_exchange(
            device_send_ms=2_000,
            offset_ns=13_995_000_000,
            gateway_mono_receive_ns=51_000_000_000,
        )

        with self.assertRaisesRegex(
            ClockSyncError, "Gateway UTC clock stepped between sync exchanges"
        ):
            estimator.observe(stepped_exchange)

    def test_device_clock_sync_estimates_drift_without_rewriting_original_timestamps(self) -> None:
        estimator = ClockSyncEstimator(
            max_samples=4,
            clock_step_tolerance_ns=100_000,
        )
        base_offset_ns = 8_995_000_000
        for index in range(3):
            estimator.observe(
                make_exchange(
                    device_send_ms=1_000 + index * 1_000,
                    offset_ns=base_offset_ns - index * 100_000,
                    gateway_mono_receive_ns=50_000_000_000 + index * 1_000_000_000,
                )
            )

        estimate = estimator.estimate()
        original_timestamp_ms = 3_020
        correction = estimator.correct_timestamp_ms(
            original_timestamp_ms, boot_id="boot-a"
        )

        self.assertAlmostEqual(-100.0, estimate.drift_ppm, delta=0.1)
        self.assertEqual(original_timestamp_ms, correction.original_device_monotonic_ms)
        self.assertEqual(3_020, original_timestamp_ms)
        self.assertNotEqual(
            original_timestamp_ms * 1_000_000, correction.gateway_utc_ns
        )
        self.assertGreater(correction.uncertainty_ns, 0)
        with self.assertRaises(ClockSyncError):
            estimator.correct_timestamp_ms(original_timestamp_ms, boot_id="boot-old")


    def test_clock_sync_sample_history_is_bounded_and_device_identity_is_fixed(self) -> None:
        estimator = ClockSyncEstimator(
            max_samples=2,
            clock_step_tolerance_ns=100_000,
        )
        for index in range(3):
            estimator.observe(
                make_exchange(
                    device_send_ms=1_000 + index * 1_000,
                    offset_ns=8_995_000_000,
                    gateway_mono_receive_ns=50_000_000_000 + index * 1_000_000_000,
                )
            )
        self.assertEqual(2, len(estimator.samples))
        self.assertEqual(2, estimator.estimate().sample_count)
        with self.assertRaisesRegex(ClockSyncError, "only one device"):
            estimator.observe(
                make_exchange(
                    device_send_ms=4_000,
                    offset_ns=8_995_000_000,
                    device_id="device-2",
                    gateway_mono_receive_ns=53_000_000_000,
                )
            )

    def test_sequence_and_monotonicity_detect_loss_and_reordering(self) -> None:
        tracker = SequenceTracker(max_devices=2)

        first = tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=10, timestamp_ms=1_000
        )
        ordered = tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=11, timestamp_ms=1_010
        )
        gap = tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=14, timestamp_ms=1_040
        )
        duplicate = tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=14, timestamp_ms=1_045
        )
        reordered = tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=13, timestamp_ms=1_030
        )
        timestamp_regression = tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=15, timestamp_ms=1_035
        )
        recovered = tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=15, timestamp_ms=1_050
        )
        reboot = tracker.observe(
            device_id="device-1", boot_id="boot-b", sequence=1, timestamp_ms=5
        )

        self.assertEqual(SequenceStatus.FIRST, first.status)
        self.assertEqual(SequenceStatus.IN_ORDER, ordered.status)
        self.assertEqual(SequenceStatus.GAP, gap.status)
        self.assertEqual(2, gap.missing_count)
        self.assertFalse(duplicate.accepted)
        self.assertEqual(SequenceStatus.DUPLICATE, duplicate.status)
        self.assertFalse(reordered.accepted)
        self.assertEqual(SequenceStatus.REORDERED, reordered.status)
        self.assertEqual(SequenceStatus.TIMESTAMP_REGRESSION, timestamp_regression.status)
        self.assertFalse(timestamp_regression.accepted)
        self.assertEqual(SequenceStatus.IN_ORDER, recovered.status)
        self.assertEqual(SequenceStatus.BOOT_CHANGED, reboot.status)
        self.assertTrue(reboot.accepted)


    def test_sequence_tracker_device_capacity_is_bounded(self) -> None:
        tracker = SequenceTracker(max_devices=1)
        tracker.observe(
            device_id="device-1", boot_id="boot-a", sequence=1, timestamp_ms=10
        )
        with self.assertRaisesRegex(ClockSyncError, "device capacity is full"):
            tracker.observe(
                device_id="device-2", boot_id="boot-a", sequence=1, timestamp_ms=10
            )

    def test_boot_id_change_starts_a_new_clock_epoch(self) -> None:
        estimator = ClockSyncEstimator(
            max_samples=4,
            clock_step_tolerance_ns=100_000,
        )
        first = estimator.observe(
            make_exchange(device_send_ms=10_000, offset_ns=8_995_000_000)
        )
        second = estimator.observe(
            make_exchange(
                device_send_ms=20,
                offset_ns=8_900_000_000,
                boot_id="boot-b",
                gateway_mono_receive_ns=60_000_000_000,
            )
        )

        self.assertEqual("boot-a", first.boot_id)
        self.assertEqual("boot-b", second.boot_id)
        self.assertEqual(1, second.sample_count)
        self.assertEqual(0.0, second.drift_ppm)
        self.assertNotEqual(first.clock_domain_id, second.clock_domain_id)

    def test_unknown_sync_fields_fail_closed(self) -> None:
        exchange = make_exchange(device_send_ms=1_000, offset_ns=8_995_000_000)
        payload = {
            "device_id": exchange.device_id,
            "boot_id": exchange.boot_id,
            "device_send_monotonic_ms": exchange.device_send_monotonic_ms,
            "gateway_receive_utc_ns": exchange.gateway_receive_utc_ns,
            "gateway_receive_monotonic_ns": exchange.gateway_receive_monotonic_ns,
            "gateway_send_utc_ns": exchange.gateway_send_utc_ns,
            "gateway_send_monotonic_ns": exchange.gateway_send_monotonic_ns,
            "device_receive_monotonic_ms": exchange.device_receive_monotonic_ms,
            "gateway_uncertainty_ns": exchange.gateway_uncertainty_ns,
            "unexpected": "must fail closed",
        }
        with self.assertRaises(ClockSyncError):
            ClockSyncExchange.from_mapping(payload)

    def test_local_time_conversion_occurs_only_at_presentation_boundary(self) -> None:
        utc_datetime = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
        utc_ns = int(utc_datetime.timestamp()) * 1_000_000_000
        snapshot = GatewayClockSnapshot(
            utc_ns=utc_ns,
            monotonic_ns=10,
            read_uncertainty_ns=1,
        )
        local = to_presentation_datetime(
            snapshot.utc_ns, timezone(timedelta(hours=2))
        )

        self.assertEqual(timezone.utc, snapshot.utc_datetime.tzinfo)
        self.assertEqual(12, snapshot.utc_datetime.hour)
        self.assertEqual(14, local.hour)
        self.assertEqual(timedelta(hours=2), local.utcoffset())
        self.assertEqual(utc_ns, snapshot.utc_ns)


class WatermarkTests(unittest.TestCase):

    def test_watermark_stream_capacity_is_bounded_and_configuration_is_strict(self) -> None:
        tracker = WatermarkTracker(allowed_lateness_ns=0, max_streams=1)
        tracker.observe(stream_id="device-1/boot-a", event_time_utc_ns=100)
        with self.assertRaisesRegex(WatermarkError, "stream capacity is full"):
            tracker.observe(stream_id="device-2/boot-a", event_time_utc_ns=100)
        with self.assertRaises(WatermarkError):
            WatermarkTracker(allowed_lateness_ns=True, max_streams=1)
        with self.assertRaises(WatermarkError):
            WatermarkTracker(allowed_lateness_ns=1, max_streams=True)

    def test_watermark_snapshot_is_a_defensive_copy(self) -> None:
        tracker = WatermarkTracker(allowed_lateness_ns=5, max_streams=2)
        tracker.observe(stream_id="device-1/boot-a", event_time_utc_ns=100)
        snapshot = tracker.snapshot()
        snapshot["device-1/boot-a"] = 999
        self.assertEqual(100, tracker.max_event_time("device-1/boot-a"))
        self.assertEqual(95, tracker.current_watermark("device-1/boot-a"))

    def test_watermark_handles_bounded_late_events_without_silent_drop(self) -> None:
        tracker = WatermarkTracker(allowed_lateness_ns=10, max_streams=2)

        on_time = tracker.observe(stream_id="device-1/boot-a", event_time_utc_ns=100)
        bounded_late = tracker.observe(
            stream_id="device-1/boot-a", event_time_utc_ns=95
        )
        too_late = tracker.observe(
            stream_id="device-1/boot-a", event_time_utc_ns=80
        )
        self.assertEqual(90, tracker.current_watermark("device-1/boot-a"))
        advanced = tracker.observe(
            stream_id="device-1/boot-a", event_time_utc_ns=120
        )

        self.assertEqual(WatermarkStatus.ON_TIME, on_time.status)
        self.assertEqual(90, on_time.watermark_utc_ns)
        self.assertTrue(bounded_late.accepted)
        self.assertEqual(WatermarkStatus.LATE_ACCEPTED, bounded_late.status)
        self.assertEqual(5, bounded_late.late_by_ns)
        self.assertFalse(too_late.accepted)
        self.assertEqual(WatermarkStatus.TOO_LATE, too_late.status)
        self.assertIn("older than the current watermark", too_late.reason)
        self.assertEqual(10, too_late.late_by_ns)
        self.assertEqual(WatermarkStatus.ON_TIME, advanced.status)
        self.assertEqual(110, tracker.current_watermark("device-1/boot-a"))


if __name__ == "__main__":
    unittest.main()
