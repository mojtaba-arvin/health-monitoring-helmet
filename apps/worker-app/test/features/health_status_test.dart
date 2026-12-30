import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/app/worker_app.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';
import 'package:workerapp/features/health_status/health_status_models.dart';
import 'package:workerapp/features/health_status/health_status_panel.dart';
import 'package:workerapp/features/health_status/health_status_repository.dart';

class _FakeHealthStatusRepository implements HealthStatusRepository {
  const _FakeHealthStatusRepository(this.snapshot);

  final HealthStatusSnapshot snapshot;

  @override
  Future<HealthStatusSnapshot> loadSnapshot({DateTime? now}) async => snapshot;
}

final _now = DateTime.utc(2026, 12, 30, 12);

HealthMetric _metric({
  double? value,
  String unit = 'bpm',
  String source = 'Synthetic fixture',
  String quality = 'Good',
  HealthValueValidity validity = HealthValueValidity.valid,
  HealthFreshness freshness = HealthFreshness.fresh,
  DateTime? sampledAt,
  int decimalPlaces = 0,
}) {
  return HealthMetric(
    value: value,
    unit: unit,
    source: source,
    quality: quality,
    validity: validity,
    freshness: freshness,
    sampledAt: sampledAt ?? _now.subtract(const Duration(seconds: 30)),
    decimalPlaces: decimalPlaces,
  );
}

HealthStatusSnapshot _snapshot({
  HealthMetric? heartRate,
  HealthMetric? spo2,
  HealthMetric? temperature,
  HealthMetric? battery,
  DateTime? lastDataAt,
  HealthFreshness lastDataFreshness = HealthFreshness.fresh,
  List<HeartRateHistorySample>? history,
  String lastDataSource = 'Synthetic fixture',
}) {
  return HealthStatusSnapshot(
    heartRate:
        heartRate ??
        _metric(value: 72, unit: 'bpm', source: 'Injected heart-rate fixture'),
    spo2:
        spo2 ??
        _metric(
          value: null,
          unit: '%',
          source: 'No accepted calibration context; numeric SpO2 disabled',
          quality: 'UNVERIFIED',
          validity: HealthValueValidity.unverified,
          sampledAt: null,
        ),
    temperature:
        temperature ??
        _metric(
          value: 34.5,
          unit: '°C',
          source: 'Skin-temperature fixture',
          quality: 'Simulated',
          decimalPlaces: 1,
          sampledAt: _now.subtract(const Duration(seconds: 45)),
        ),
    battery:
        battery ??
        _metric(
          value: 82,
          unit: '%',
          source: 'Battery telemetry fixture',
          quality: 'Reported',
          sampledAt: _now.subtract(const Duration(seconds: 60)),
        ),
    lastDataAt: lastDataAt ?? _now.subtract(const Duration(seconds: 30)),
    lastDataFreshness: lastDataFreshness,
    lastDataSource: lastDataSource,
    heartRateHistory:
        history ??
        [
          HeartRateHistorySample(
            timestamp: _now.subtract(const Duration(seconds: 30)),
            valueBpm: 71,
            quality: 'SIMULATED',
            validity: HealthValueValidity.valid,
            freshness: HealthFreshness.fresh,
            source: 'Synthetic history',
          ),
        ],
  );
}

Widget _panel(HealthStatusSnapshot snapshot) {
  return MaterialApp(
    home: Scaffold(
      body: SingleChildScrollView(
        child: HealthStatusPanel(
          repository: _FakeHealthStatusRepository(snapshot),
          clock: () => _now,
        ),
      ),
    ),
  );
}

void main() {
  testWidgets('test_health_view_displays_hr_quality_and_validity', (
    tester,
  ) async {
    await tester.pumpWidget(_panel(_snapshot()));
    await tester.pumpAndSettle();

    expect(find.text('Health status'), findsOneWidget);
    expect(find.text('72 bpm'), findsOneWidget);
    expect(find.text('Quality: Good'), findsOneWidget);
    final heartRateCard = find
        .ancestor(of: find.text('72 bpm'), matching: find.byType(Card))
        .first;
    expect(
      find.descendant(
        of: heartRateCard,
        matching: find.text('Validity: VALID'),
      ),
      findsOneWidget,
    );
    expect(find.text('Source: Injected heart-rate fixture'), findsOneWidget);
  });

  testWidgets('test_spo2_is_unverified_and_non_diagnostic_in_every_state', (
    tester,
  ) async {
    final states = [
      HealthValueValidity.valid,
      HealthValueValidity.invalid,
      HealthValueValidity.unavailable,
      HealthValueValidity.unverified,
    ];
    for (final state in states) {
      await tester.pumpWidget(
        _panel(
          _snapshot(
            spo2: _metric(
              value: 98,
              unit: '%',
              source: 'Unqualified SpO2 fixture',
              validity: state,
              quality: state.name,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('UNVERIFIED'), findsOneWidget);
      expect(
        find.text('NON-DIAGNOSTIC · numeric value suppressed'),
        findsOneWidget,
      );
      expect(find.text('98 %'), findsNothing);
    }
  });

  testWidgets('test_temperature_and_battery_include_source_and_freshness', (
    tester,
  ) async {
    await tester.pumpWidget(_panel(_snapshot()));
    await tester.pumpAndSettle();

    expect(find.text('34.5 °C'), findsOneWidget);
    expect(find.text('Source: Skin-temperature fixture'), findsOneWidget);
    expect(find.text('Freshness: Fresh · 45s ago'), findsOneWidget);
    expect(find.text('82 %'), findsOneWidget);
    expect(find.text('Source: Battery telemetry fixture'), findsOneWidget);
    expect(find.text('Freshness: Fresh · 1m ago'), findsOneWidget);
    expect(find.textContaining('Last data received'), findsOneWidget);
    expect(find.textContaining('Synthetic fixture'), findsWidgets);
  });

  testWidgets('test_ten_minute_history_marks_gaps_and_stale_samples', (
    tester,
  ) async {
    await tester.pumpWidget(
      _panel(
        _snapshot(
          heartRate: _metric(value: 71, unit: 'bpm'),
          history: [
            HeartRateHistorySample(
              timestamp: _now.subtract(const Duration(seconds: 30)),
              valueBpm: 72,
              quality: 'Good',
              validity: HealthValueValidity.valid,
              freshness: HealthFreshness.fresh,
              source: 'Synthetic history',
            ),
            HeartRateHistorySample(
              timestamp: _now.subtract(const Duration(minutes: 4)),
              valueBpm: null,
              quality: 'No sample',
              validity: HealthValueValidity.unavailable,
              freshness: HealthFreshness.unknown,
              source: 'Synthetic history',
            ),
            HeartRateHistorySample(
              timestamp: _now.subtract(const Duration(minutes: 5)),
              valueBpm: 75,
              quality: 'Good',
              validity: HealthValueValidity.valid,
              freshness: HealthFreshness.stale,
              source: 'Synthetic history',
            ),
            HeartRateHistorySample(
              timestamp: _now.subtract(const Duration(minutes: 6)),
              valueBpm: 73,
              quality: 'Unknown freshness',
              validity: HealthValueValidity.valid,
              freshness: HealthFreshness.unknown,
              source: 'Synthetic history',
            ),
          ],
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('10-minute heart-rate history'), findsOneWidget);
    expect(find.text('72 bpm'), findsOneWidget);
    expect(find.text('No valid sample'), findsOneWidget);
    expect(find.text('Stale sample · value hidden'), findsOneWidget);
    expect(find.text('Freshness unknown · value hidden'), findsOneWidget);
    expect(find.text('75 bpm'), findsNothing);
    expect(find.text('73 bpm'), findsNothing);
  });

  testWidgets(
    'test_unknown_freshness_hides_numeric_value_without_inventing_thresholds',
    (tester) async {
      await tester.pumpWidget(
        _panel(
          _snapshot(
            heartRate: _metric(
              value: 75,
              unit: 'bpm',
              freshness: HealthFreshness.unknown,
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Freshness unknown · value hidden'), findsOneWidget);
      expect(
        find.text('Freshness: Unknown · no configured threshold · 30s ago'),
        findsOneWidget,
      );
      expect(find.text('75 bpm'), findsNothing);
    },
  );

  testWidgets(
    'test_invalid_or_unavailable_values_never_appear_as_healthy_numbers',
    (tester) async {
      await tester.pumpWidget(
        _panel(
          _snapshot(
            heartRate: _metric(
              value: 110,
              unit: 'bpm',
              validity: HealthValueValidity.invalid,
              quality: 'Invalid signal',
            ),
            temperature: _metric(
              value: 39,
              unit: '°C',
              validity: HealthValueValidity.unavailable,
              source: 'Unavailable temperature source',
              decimalPlaces: 1,
            ),
            battery: _metric(
              value: 100,
              unit: '%',
              sampledAt: _now.subtract(const Duration(minutes: 5)),
              freshness: HealthFreshness.stale,
              source: 'Stale battery source',
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();

      expect(find.text('Invalid · value hidden'), findsOneWidget);
      expect(find.text('Unavailable'), findsOneWidget);
      expect(find.text('Stale · value hidden'), findsOneWidget);
      expect(find.text('110 bpm'), findsNothing);
      expect(find.text('39.0 °C'), findsNothing);
      expect(find.text('100 %'), findsNothing);
    },
  );

  testWidgets('test_non_finite_estimator_values_are_hidden', (tester) async {
    await tester.pumpWidget(
      _panel(
        _snapshot(
          heartRate: _metric(
            value: double.nan,
            unit: 'bpm',
            quality: 'Invalid numeric output',
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Invalid · value hidden'), findsOneWidget);
    expect(find.text('NaN bpm'), findsNothing);
  });

  testWidgets('WorkerApp injects the health repository into the Status tab', (
    tester,
  ) async {
    await tester.pumpWidget(
      WorkerApp(
        repository: DemoWorkerRepository(),
        healthStatusRepository: _FakeHealthStatusRepository(_snapshot()),
      ),
    );
    await tester.pumpAndSettle();

    expect(find.text('Health status'), findsOneWidget);
    expect(find.text('72 bpm'), findsOneWidget);
    expect(find.text('UNVERIFIED'), findsOneWidget);
  });
}
