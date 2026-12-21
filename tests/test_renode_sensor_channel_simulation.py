import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from sim.signals import SignalScenarioConfig, simulate_signal_scenarios


MODEL_PATH = Path(__file__).parents[1] / "firmware" / "renode" / "icm42686.py"
SPEC = importlib.util.spec_from_file_location("renode_icm42686_model", MODEL_PATH)
MODEL = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODEL)


def scenario_payload(seed=41, frame_count=4, timestamp_step_us=10_000):
    frames = simulate_signal_scenarios(
        SignalScenarioConfig(
            seed=seed,
            frame_count=frame_count,
            timestamp_step_us=timestamp_step_us,
            configuration_id=7,
        )
    )
    return {
        "scenario_id": "M4-SIM-SIGNAL-MODELS",
        "seed": seed,
        "timestamp_step_us": timestamp_step_us,
        "imu_samples": [
            {
                "acceleration_counts": list(frame.imu.sample.acceleration_counts),
                "angular_rate_counts": list(frame.imu.sample.angular_rate_counts),
            }
            for frame in frames
        ],
    }


class RenodeIcm42686ModelTests(unittest.TestCase):
    def make_model(self, payload=None):
        payload = payload or scenario_payload()
        handle = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", suffix=".json", delete=False)
        try:
            json.dump(payload, handle)
            handle.close()
            model = MODEL.Icm42686RegisterModel()
            model.load_scenario(handle.name)
            return model
        finally:
            Path(handle.name).unlink(missing_ok=True)

    def enable_fifo(self, model):
        model.write_registers(MODEL.REG_FIFO_CONFIG, [MODEL.FIFO_STREAM_ENABLE])

    def test_renode_sensor_model_is_version_pinned_and_deterministic(self):
        payload = scenario_payload(seed=77, frame_count=5)
        first = self.make_model(payload)
        replay = self.make_model(payload)
        self.enable_fifo(first)
        self.enable_fifo(replay)
        self.assertEqual(MODEL.MODEL_REVISION, "icm42686-ds000348-r1.4-v1")
        self.assertEqual(MODEL.DATASHEET_REVISION, "DS-000348 Rev 1.4 (2024-11-19)")
        self.assertEqual(MODEL.WHO_AM_I_VALUE, 0x44)
        self.assertEqual(MODEL.FIFO_PACKET_BYTES, 16)
        self.assertEqual(first.pending_packets[0][0], 0x68)
        self.assertEqual(len(first.pending_packets[0]), 16)
        self.assertEqual(first.read_register(MODEL.REG_WHO_AM_I), [MODEL.WHO_AM_I_VALUE])
        self.assertEqual(first.read_register(MODEL.REG_FIFO_COUNTL), replay.read_register(MODEL.REG_FIFO_COUNTL))
        self.assertEqual(first.read_register(MODEL.REG_FIFO_DATA), replay.read_register(MODEL.REG_FIFO_DATA))
        self.assertEqual(first.status()["scenario_id"], "M4-SIM-SIGNAL-MODELS")
        self.assertEqual(first.status()["seed"], 77)

    def test_fifo_registers_expose_bounded_six_axis_packets(self):
        model = self.make_model()
        self.enable_fifo(model)
        count_low = model.read_register(MODEL.REG_FIFO_COUNTL)[0]
        count_high = model.read_register(MODEL.REG_FIFO_COUNTH)[0]
        self.assertEqual(count_low | (count_high << 8), 4 * MODEL.FIFO_PACKET_BYTES)
        self.assertEqual(model.read_register(MODEL.REG_INT_STATUS), [0x04])
        packet = model.read_register(MODEL.REG_FIFO_DATA)
        self.assertEqual(len(packet), MODEL.FIFO_PACKET_BYTES)
        self.assertEqual(packet[0], 0x68)
        self.assertEqual(packet[14:], [0x02, 0x4A])

    def test_fifo_flush_command_self_clears_and_discards_buffered_packets(self):
        model = self.make_model()
        self.enable_fifo(model)
        model.write_registers(MODEL.REG_SIGNAL_PATH_RESET, [MODEL.FIFO_FLUSH])
        self.assertEqual(model.read_register(MODEL.REG_SIGNAL_PATH_RESET), [0])
        self.assertEqual(model.read_register(MODEL.REG_FIFO_COUNTL), [0])

    def test_odr_change_emits_one_fifo_marker_packet_and_reset_clears_it(self):
        model = self.make_model()
        self.enable_fifo(model)
        model.write_registers(MODEL.REG_GYRO_CONFIG0, [0x40])
        self.assertTrue(model.status()["odr_change_marker_pending"])
        first = model.read_register(MODEL.REG_FIFO_DATA)
        self.assertEqual(first[0] & 0x03, 0x01)
        self.assertFalse(model.status()["odr_change_marker_pending"])
        second = model.read_register(MODEL.REG_FIFO_DATA)
        self.assertEqual(second[0] & 0x03, 0x00)

        model.write_registers(MODEL.REG_ACCEL_CONFIG0, [0x40])
        self.assertTrue(model.status()["odr_change_marker_pending"])
        model.write_registers(MODEL.REG_DEVICE_CONFIG, [MODEL.SOFT_RESET])
        self.assertFalse(model.status()["odr_change_marker_pending"])

    def test_renode_sensor_faults_remain_explicit(self):
        model = self.make_model()
        self.enable_fifo(model)

        model.set_fault("stale")
        self.assertEqual(model.read_register(MODEL.REG_FIFO_COUNTL), [0])
        self.assertEqual(model.status()["fifo_packets"], 0)

        model.set_fault("invalid")
        self.assertEqual(model.read_register(MODEL.REG_FIFO_DATA)[0], 0x00)

        model.set_fault("drop")
        self.assertEqual(model.status()["lost_packets"], 1)
        self.assertEqual(model.status()["fifo_packets"], 3)

        model.set_fault("duplicate")
        self.assertEqual(model.status()["fifo_packets"], 5)
        duplicate = model.fifo_packets[1]
        self.assertEqual(duplicate[14:], [0, 0])

        model.set_fault("reorder")
        self.assertNotEqual(model.fifo_packets[0], model.pending_packets[0])
        self.assertEqual(model.fifo_packets[0], model.pending_packets[1])

        model.set_fault("transport_fault")
        self.assertEqual(model.read_register(MODEL.REG_FIFO_COUNTL), [0])
        self.assertEqual(model.status()["fault"], "transport_fault")

        model.set_fault("disconnect")
        self.assertEqual(model.read_register(MODEL.REG_WHO_AM_I), [0])
        model.set_fault("none")
        self.assertEqual(model.read_register(MODEL.REG_WHO_AM_I), [MODEL.WHO_AM_I_VALUE])
        self.assertEqual(model.status()["fifo_packets"], 4)

    def test_renode_channel_faults_are_observable_and_recoverable(self):
        model = self.make_model()
        self.enable_fifo(model)
        model.set_fault("drop")
        self.assertEqual(model.status()["lost_packets"], 1)
        self.assertEqual(model.status()["fifo_packets"], 3)
        model.set_fault("duplicate")
        self.assertEqual(model.status()["fifo_packets"], 5)
        model.set_fault("reorder")
        self.assertEqual(model.fifo_packets[0], model.pending_packets[1])
        model.set_fault("disconnect")
        self.assertEqual(model.read_register(MODEL.REG_WHO_AM_I), [0])
        model.set_fault("none")
        self.assertEqual(model.read_register(MODEL.REG_WHO_AM_I), [0x44])
        self.assertEqual(model.status()["fifo_packets"], 4)

    def test_firmware_recovers_latched_fifo_and_transient_bus_faults(self):
        main = (MODEL_PATH.parents[1] / "src" / "main.rs").read_text(encoding="utf-8")
        adapter = (MODEL_PATH.parents[1] / "src" / "renode_sensor.rs").read_text(encoding="utf-8")
        self.assertIn("recover_after_fault(&mut imu)", main)
        self.assertIn("pub fn recover_after_fault", adapter)
        self.assertIn("driver.recover()", adapter)
        self.assertIn("recovery_backoff_ticks", main)
        self.assertIn("recovery_backoff_ticks = 5", main)
        self.assertIn("recovery_backoff_ticks = 25", main)
        for fault in ("InvalidFifoPacket", "FifoOverrun", "BusTimeout", "BusCancelled", "BusTransport"):
            self.assertIn(f"DriverFault::{fault}", adapter)

    def test_renode_scenario_exercises_firmware_sensor_interface(self):
        main = (MODEL_PATH.parents[1] / "src" / "main.rs").read_text(encoding="utf-8")
        adapter = (MODEL_PATH.parents[1] / "src" / "renode_sensor.rs").read_text(encoding="utf-8")
        model_source = (MODEL_PATH.parent / "icm42686.py").read_text(encoding="utf-8")
        self.assertIn("from System import Byte", model_source)
        self.assertIn("except ImportError:", model_source)
        self.assertIn("Byte = int", model_source)
        self.assertIn("EnqueueResponseByte(Byte(int(value) & 0xFF))", model_source)
        self.assertIn("make_driver", main)
        self.assertIn("AcquisitionEngine", main)
        self.assertIn("ImuPort", main)
        self.assertIn("Icm42686Driver", adapter)
        self.assertIn("Icm42686I2cTransport", adapter)
        self.assertIn("impl I2cBus for EmbassyI2cBus", adapter)
        self.assertIn("pac::TWI0", adapter)
        self.assertIn("tasks_starttx", adapter)
        self.assertIn("tasks_suspend", adapter)
        self.assertIn("tasks_startrx", adapter)
        self.assertIn("events_rxdready", adapter)
        self.assertIn("RENODE_IMU_BOUNDS", adapter)
        self.assertNotIn("blocking_write_read_timeout", adapter)
        self.assertIn("must not be used as a physical-board driver", adapter)

    def test_renode_local_alert_path_survives_channel_loss(self):
        main = (MODEL_PATH.parents[1] / "src" / "main.rs").read_text(encoding="utf-8")
        resc = (MODEL_PATH.parent / "nrf52840dk.resc.in").read_text(encoding="utf-8")
        boot_test = (MODEL_PATH.parents[2] / "tests" / "test_firmware_boots_in_renode.py").read_text(encoding="utf-8")
        self.assertIn("local_alert_on(AlertLevel::Critical, tick)", main)
        self.assertIn("led.set_level(if alert_active", main)
        self.assertIn("alert_active: AtomicU32", main)
        self.assertIn("LOCAL_ALERT_DURING_DISCONNECT_BEGIN", resc)
        self.assertIn("alert_during_disconnect", boot_test)
        self.assertIn("self.assertEqual(alert_during_disconnect, 1", boot_test)

    def test_packet_encoder_rejects_non_raw_or_out_of_range_values(self):
        with self.assertRaises(ValueError):
            MODEL.encode_fifo_packet(
                {"acceleration_counts": [0, 0, 32768], "angular_rate_counts": [0, 0, 0]},
                10_000,
            )
        with self.assertRaises(ValueError):
            MODEL.encode_fifo_packet(
                {"acceleration_counts": [0, 0], "angular_rate_counts": [0, 0, 0]},
                10_000,
            )

    def test_renode_runtime_is_pinned_and_uses_supported_i2c_slave_hook(self):
        run_script = (MODEL_PATH.parents[0] / "run.sh").read_text(encoding="utf-8")
        resc = (MODEL_PATH.parents[0] / "nrf52840dk.resc.in").read_text(encoding="utf-8")
        self.assertEqual(MODEL.MODEL_REVISION, "icm42686-ds000348-r1.4-v1")
        self.assertIn("renode-1.17.1.linux.tar.gz", run_script)
        self.assertIn("d47db2dbdea8f1c47cd6a2b6cfe08c19939d5429fad9a7939e87280387867bbe", run_script)
        self.assertIn("Mocks.DummyI2CSlave", resc)
        self.assertIn("mc_setup_icm42686", resc)


if __name__ == "__main__":
    unittest.main()
