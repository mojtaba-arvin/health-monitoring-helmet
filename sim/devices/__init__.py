"""Virtual device topology and fault scenarios."""

from .model import (
    VirtualBus,
    VirtualDevice,
    VirtualDeviceEvent,
    VirtualHardware,
    VirtualHardwareFrame,
    VirtualObservation,
    build_virtual_hardware,
    simulate_virtual_hardware,
)

__all__ = [
    "VirtualBus",
    "VirtualDevice",
    "VirtualDeviceEvent",
    "VirtualHardware",
    "VirtualHardwareFrame",
    "VirtualObservation",
    "build_virtual_hardware",
    "simulate_virtual_hardware",
]
