import 'health_status_models.dart';
import 'health_status_repository.dart';

class DemoHealthStatusRepository implements HealthStatusRepository {
  DemoHealthStatusRepository({DateTime Function()? clock})
    : _clock = clock ?? DateTime.now;

  final DateTime Function() _clock;

  @override
  Future<HealthStatusSnapshot> loadSnapshot({DateTime? now}) async {
    final reference = (now ?? _clock()).toUtc();
    final source = 'Synthetic demo fixture';

    return HealthStatusSnapshot(
      heartRate: HealthMetric(
        value: 72,
        unit: 'bpm',
        source: source,
        quality: 'SIMULATED',
        validity: HealthValueValidity.valid,
        freshness: HealthFreshness.fresh,
        sampledAt: reference.subtract(const Duration(seconds: 30)),
      ),
      // The app intentionally suppresses numeric SpO2 until its complete
      // measurement path has been independently qualified.
      spo2: const HealthMetric(
        value: null,
        unit: '%',
        source: 'No accepted calibration context; numeric SpO2 disabled',
        quality: 'UNVERIFIED',
        validity: HealthValueValidity.unverified,
        freshness: HealthFreshness.unknown,
        sampledAt: null,
      ),
      temperature: HealthMetric(
        value: 34.5,
        unit: '°C',
        source: 'Synthetic skin-temperature fixture',
        quality: 'SIMULATED',
        validity: HealthValueValidity.valid,
        freshness: HealthFreshness.fresh,
        sampledAt: reference.subtract(const Duration(seconds: 45)),
        decimalPlaces: 1,
      ),
      battery: HealthMetric(
        value: 82,
        unit: '%',
        source: 'Synthetic device telemetry',
        quality: 'SIMULATED',
        validity: HealthValueValidity.valid,
        freshness: HealthFreshness.fresh,
        sampledAt: reference.subtract(const Duration(seconds: 60)),
      ),
      lastDataAt: reference.subtract(const Duration(seconds: 30)),
      lastDataFreshness: HealthFreshness.fresh,
      lastDataSource: source,
      heartRateHistory: List<HeartRateHistorySample>.generate(10, (index) {
        final gap = index == 4;
        return HeartRateHistorySample(
          timestamp: reference.subtract(Duration(minutes: index)),
          valueBpm: gap ? null : 70 + (index % 3).toDouble(),
          quality: gap ? 'No sample' : 'SIMULATED',
          validity: gap
              ? HealthValueValidity.unavailable
              : HealthValueValidity.valid,
          freshness: gap
              ? HealthFreshness.unknown
              : index < 2
                  ? HealthFreshness.fresh
                  : HealthFreshness.stale,
          source: 'Synthetic history fixture',
        );
      }),
    );
  }
}
