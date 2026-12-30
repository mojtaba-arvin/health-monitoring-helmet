enum HealthValueValidity { valid, invalid, unavailable, unverified }

class HealthMetric {
  const HealthMetric({
    required this.value,
    required this.unit,
    required this.source,
    required this.quality,
    required this.validity,
    required this.sampledAt,
    this.decimalPlaces = 0,
  });

  final double? value;
  final String unit;
  final String source;
  final String quality;
  final HealthValueValidity validity;
  final DateTime? sampledAt;
  final int decimalPlaces;
}

class HeartRateHistorySample {
  const HeartRateHistorySample({
    required this.timestamp,
    required this.valueBpm,
    required this.quality,
    required this.validity,
    required this.source,
  });

  final DateTime timestamp;
  final double? valueBpm;
  final String quality;
  final HealthValueValidity validity;
  final String source;
}

class HealthStatusSnapshot {
  const HealthStatusSnapshot({
    required this.heartRate,
    required this.spo2,
    required this.temperature,
    required this.battery,
    required this.lastDataAt,
    required this.lastDataSource,
    required this.heartRateHistory,
  });

  final HealthMetric heartRate;
  final HealthMetric spo2;
  final HealthMetric temperature;
  final HealthMetric battery;
  final DateTime? lastDataAt;
  final String lastDataSource;
  final List<HeartRateHistorySample> heartRateHistory;
}
