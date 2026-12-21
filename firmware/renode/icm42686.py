# Renode 1.17.1 Python model for the product ICM-42686 IMU register/FIFO path.
# This is a deterministic simulation fixture, not a physical sensor model.
# Python 2.7-compatible: Renode's monitor scripting runtime is IronPython-based.
# Register/FIFO behavior is pinned to TDK InvenSense DS-000348 Rev 1.4 (2024-11-19).
# WHO_AM_I=0x44; six-axis 16-bit FIFO packet 3 uses header 0x68 and 16 bytes.
# TMST_RES=1 uses 16-us nominal ticks with the datasheet's 32/30 internal-clock scaling.

import json
try:
    from System import Byte
except ImportError:
    Byte = int

REG_DEVICE_CONFIG = 0x11
REG_INT_STATUS = 0x2D
REG_FIFO_COUNTH = 0x2E
REG_FIFO_COUNTL = 0x2F
REG_FIFO_DATA = 0x30
REG_SIGNAL_PATH_RESET = 0x4B
REG_FIFO_CONFIG = 0x16
REG_GYRO_CONFIG0 = 0x4F
REG_ACCEL_CONFIG0 = 0x50
REG_FIFO_CONFIG1 = 0x5F
REG_FIFO_LOST_PKT0 = 0x6C
REG_FIFO_LOST_PKT1 = 0x6D
REG_WHO_AM_I = 0x75
REG_BANK_SEL = 0x76

DATASHEET_REVISION = "DS-000348 Rev 1.4 (2024-11-19)"
MODEL_REVISION = "icm42686-ds000348-r1.4-v1"
WHO_AM_I_VALUE = 0x44
FIFO_PACKET_BYTES = 16
FIFO_WATERMARK_BYTES = 32
FIFO_STREAM_ENABLE = 0x40
FIFO_FLUSH = 0x02
SOFT_RESET = 0x01


def _u16(value):
    value = int(value) & 0xFFFF
    return [(value >> 8) & 0xFF, value & 0xFF]


def _s16(value):
    value = int(value)
    if value < -32768 or value > 32767:
        raise ValueError("ICM-42686 raw axis count is outside signed 16-bit range")
    return _u16(value)


def encode_fifo_packet(sample, timestamp_delta_us):
    acceleration = sample["acceleration_counts"]
    angular_rate = sample["angular_rate_counts"]
    if len(acceleration) != 3 or len(angular_rate) != 3:
        raise ValueError("each IMU sample must contain three acceleration and angular-rate counts")
    packet = [0x68]
    for value in acceleration:
        packet.extend(_s16(value))
    for value in angular_rate:
        packet.extend(_s16(value))
    packet.append(0)
    timestamp_ticks = (int(timestamp_delta_us) * 30 + 256) // 512
    packet.extend(_u16(timestamp_ticks))
    if len(packet) != FIFO_PACKET_BYTES:
        raise ValueError("ICM-42686 FIFO packet must be exactly 16 bytes")
    return packet


class Icm42686RegisterModel(object):
    def __init__(self):
        self.registers = [0] * 128
        self.registers[REG_WHO_AM_I] = WHO_AM_I_VALUE
        self.pending_packets = []
        self.fifo_packets = []
        self.fifo_count_latch = 0
        self.lost_packets = 0
        self.fault = "none"
        self.fifo_enabled = False
        self.odr_change_marker_pending = False
        self.read_packets = 0
        self.write_transactions = 0
        self.scenario_id = None
        self.seed = None

    def load_scenario(self, path):
        with open(path, "r") as scenario_file:
            scenario = json.load(scenario_file)
        if scenario.get("scenario_id") != "M4-SIM-SIGNAL-MODELS":
            raise ValueError("Renode IMU fixture requires the M4-SIM-SIGNAL-MODELS scenario contract")
        seed = scenario.get("seed")
        step = scenario.get("timestamp_step_us")
        samples = scenario.get("imu_samples")
        if not isinstance(seed, int) or seed < 0:
            raise ValueError("scenario seed must be a non-negative integer")
        if not isinstance(step, int) or step <= 0 or step > 0xFFFF:
            raise ValueError("timestamp_step_us must fit the ICM-42686 FIFO timestamp delta")
        if not isinstance(samples, list) or not samples:
            raise ValueError("scenario must contain at least one IMU sample")
        self.scenario_id = scenario["scenario_id"]
        self.seed = seed
        self.timestamp_step_us = step
        self.pending_packets = [encode_fifo_packet(sample, step) for sample in samples]
        self.fifo_packets = []
        self.lost_packets = 0

    def _reset_registers(self):
        self.registers = [0] * 128
        self.registers[REG_WHO_AM_I] = WHO_AM_I_VALUE
        self.fifo_packets = []
        self.fifo_count_latch = 0
        self.fifo_enabled = False
        self.odr_change_marker_pending = False

    def _rebuild_fifo(self):
        packets = [list(packet) for packet in self.pending_packets]
        self.lost_packets = 0
        if self.fault == "stale" or self.fault == "disconnect" or self.fault == "transport_fault":
            packets = []
        elif self.fault == "drop" and len(packets) > 1:
            packets.pop(1)
            self.lost_packets = 1
        elif self.fault == "duplicate" and packets:
            duplicate = list(packets[0])
            duplicate[14] = 0
            duplicate[15] = 0
            packets.insert(1, duplicate)
        elif self.fault == "reorder" and len(packets) > 1:
            packets[0], packets[1] = packets[1], packets[0]
        elif self.fault == "invalid" and packets:
            packets[0][0] = 0x00
        self.fifo_packets = packets
        self.registers[REG_WHO_AM_I] = 0 if self.fault == "disconnect" else WHO_AM_I_VALUE

    def set_fault(self, fault):
        allowed = ("none", "stale", "invalid", "drop", "duplicate", "reorder", "disconnect", "transport_fault")
        if fault not in allowed:
            raise ValueError("unsupported ICM-42686 simulation fault: " + str(fault))
        self.fault = fault
        self._rebuild_fifo()

    def write_registers(self, register, values):
        self.write_transactions += 1
        for offset, value in enumerate(values):
            address = (register + offset) & 0x7F
            self.registers[address] = int(value) & 0xFF
        if register == REG_DEVICE_CONFIG and values and (int(values[0]) & SOFT_RESET):
            self._reset_registers()
        elif register == REG_SIGNAL_PATH_RESET and values and (int(values[0]) & FIFO_FLUSH):
            self.fifo_packets = []
            self.fifo_count_latch = 0
            self.registers[REG_SIGNAL_PATH_RESET] = int(values[0]) & ~FIFO_FLUSH
        elif register == REG_FIFO_CONFIG and values:
            self.fifo_enabled = bool(int(values[0]) & FIFO_STREAM_ENABLE)
            if self.fifo_enabled:
                self._rebuild_fifo()
        elif register in (REG_GYRO_CONFIG0, REG_ACCEL_CONFIG0) and values and self.fifo_enabled:
            self.odr_change_marker_pending = True

    def read_register(self, register):
        register = int(register) & 0x7F
        if register == REG_WHO_AM_I:
            return [self.registers[REG_WHO_AM_I]]
        if register == REG_FIFO_COUNTL:
            self.fifo_count_latch = len(self.fifo_packets) * FIFO_PACKET_BYTES
            return [self.fifo_count_latch & 0xFF]
        if register == REG_FIFO_COUNTH:
            return [(self.fifo_count_latch >> 8) & 0xFF]
        if register == REG_FIFO_DATA:
            if not self.fifo_enabled or not self.fifo_packets:
                return [0] * FIFO_PACKET_BYTES
            self.read_packets += 1
            packet = self.fifo_packets.pop(0)
            if self.odr_change_marker_pending:
                packet = list(packet)
                packet[0] |= 0x01
                self.odr_change_marker_pending = False
            return packet
        if register == REG_INT_STATUS:
            count = len(self.fifo_packets) * FIFO_PACKET_BYTES
            return [0x04 if count >= FIFO_WATERMARK_BYTES else 0x00]
        if register == REG_FIFO_LOST_PKT0:
            return [self.lost_packets & 0xFF]
        if register == REG_FIFO_LOST_PKT1:
            return [(self.lost_packets >> 8) & 0xFF]
        return [self.registers[register]]

    def handle_write(self, data):
        if not data:
            return None
        if len(data) == 1:
            return self.read_register(data[0])
        self.write_registers(data[0], data[1:])
        return None

    def status(self):
        return {
            "scenario_id": self.scenario_id,
            "seed": self.seed,
            "fault": self.fault,
            "fifo_packets": len(self.fifo_packets),
            "odr_change_marker_pending": self.odr_change_marker_pending,
            "read_packets": self.read_packets,
            "lost_packets": self.lost_packets,
            "who_am_i": self.registers[REG_WHO_AM_I],
        }


class Icm42686RenodeSlave(object):
    def __init__(self, slave, model):
        self.slave = slave
        self.model = model
        self.slave.DataReceived += self._on_data

    def _on_data(self, data):
        values = []
        for value in data:
            try:
                converted = int(value)
            except (TypeError, ValueError):
                converted = ord(value)
            values.append(converted & 0xFF)
        response = self.model.handle_write(values)
        if response is not None:
            for value in response:
                self.slave.EnqueueResponseByte(Byte(int(value) & 0xFF))


ICM42686_RENODE = None


def mc_setup_icm42686(peripheral_path, scenario_path):
    global ICM42686_RENODE
    slave = monitor.Machine[peripheral_path]
    model = Icm42686RegisterModel()
    model.load_scenario(scenario_path)
    ICM42686_RENODE = Icm42686RenodeSlave(slave, model)
    return ICM42686_RENODE


def mc_icm42686_set_fault(fault):
    if ICM42686_RENODE is None:
        raise RuntimeError("ICM-42686 Renode slave has not been configured")
    ICM42686_RENODE.model.set_fault(fault)


def mc_icm42686_status():
    if ICM42686_RENODE is None:
        raise RuntimeError("ICM-42686 Renode slave has not been configured")
    return ICM42686_RENODE.model.status()
