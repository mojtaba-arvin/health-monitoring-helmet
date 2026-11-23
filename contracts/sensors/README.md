# Sensor contracts

One YAML contract per selected sensor belongs in this directory. Required fields: part/model and datasheet revision, measured quantity and unit, interface, sample rate, valid range, expected noise, timestamp source, saturation/disconnect semantics, self-test, calibration, and licence/attribution where relevant.

Do not invent a sensor model, sample rate, range, or noise figure. The hardware owner must approve each contract against the exact datasheet before the simulator, HAL adapter, and gateway validator depend on it. Real drivers remain blocked until the selected board and sensor are physically tested.
