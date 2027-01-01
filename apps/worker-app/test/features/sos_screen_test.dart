import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/models/worker_models.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';
import 'package:workerapp/core/security/worker_permissions.dart';
import 'package:workerapp/features/sos/sos_location.dart';
import 'package:workerapp/features/sos/sos_screen.dart';

class _ScriptedRepository extends DemoWorkerRepository {
  _ScriptedRepository(this.outcomes);

  final List<Object> outcomes;
  int requestCount = 0;

  @override
  Future<SupportRequestResult> requestSupport() async {
    requestCount += 1;
    final outcome = outcomes.removeAt(0);
    if (outcome is SupportRequestResult) return outcome;
    throw outcome;
  }
}

class _FakeLocationProvider implements SosLocationProvider {
  _FakeLocationProvider(this.snapshot);

  final SosLocationSnapshot? snapshot;
  int calls = 0;

  @override
  Future<SosLocationSnapshot?> currentPosition() async {
    calls += 1;
    return snapshot;
  }
}

const _accepted = SupportRequestResult(
  delivered: false,
  status: 'accepted',
  message:
      'Request accepted locally; no responder notification is configured.',
);

Widget _screen({
  required _ScriptedRepository repository,
  SosLocationProvider? locationProvider,
}) {
  return MaterialApp(
    home: Scaffold(
      body: SosScreen(
        repository: repository,
        policy: const WorkerRolePolicy(),
        locationProvider:
            locationProvider ?? const UnavailableSosLocationProvider(),
      ),
    ),
  );
}

void main() {
  testWidgets(
    'test_sos_requires_hold_confirmation_before_request',
    (tester) async {
      final repository = _ScriptedRepository([_accepted]);
      await tester.pumpWidget(_screen(repository: repository));

      await tester.tap(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();
      expect(repository.requestCount, 0);

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();
      expect(repository.requestCount, 1);
    },
  );

  testWidgets(
    'test_sos_displays_position_source_accuracy_and_capture_time_when_available',
    (tester) async {
      final repository = _ScriptedRepository([_accepted]);
      final location = _FakeLocationProvider(
        SosLocationSnapshot(
          latitude: 52.52,
          longitude: 13.405,
          accuracyMeters: 12.5,
          capturedAtUtc: DateTime.utc(2027, 1, 1, 12),
          source: 'GNSS synthetic fixture',
        ),
      );
      await tester.pumpWidget(
        _screen(repository: repository, locationProvider: location),
      );

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      expect(location.calls, 1);
      expect(find.text('Source: GNSS synthetic fixture'), findsOneWidget);
      expect(find.text('Accuracy: ±12.5 m'), findsOneWidget);
      expect(
        find.text('Captured: 2027-01-01T12:00:00.000Z'),
        findsOneWidget,
      );
      expect(find.textContaining('52.52'), findsNothing);
      expect(find.textContaining('13.405'), findsNothing);
    },
  );

  testWidgets(
    'test_sos_explicitly_reports_position_unavailable_when_no_provider_exists',
    (tester) async {
      final repository = _ScriptedRepository([_accepted]);
      await tester.pumpWidget(_screen(repository: repository));

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      expect(
        find.textContaining('Position unavailable'),
        findsOneWidget,
      );
      expect(repository.requestCount, 1);
    },
  );

  testWidgets(
    'test_offline_sos_is_reported_not_sent_and_remains_retryable',
    (tester) async {
      final repository = _ScriptedRepository([
        StateError('offline'),
        _accepted,
      ]);
      final location = _FakeLocationProvider(null);
      await tester.pumpWidget(
        _screen(repository: repository, locationProvider: location),
      );

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      expect(repository.requestCount, 1);
      expect(find.textContaining('Not sent'), findsOneWidget);
      expect(find.textContaining('not queued or delivered'), findsOneWidget);
      expect(find.byKey(const Key('sos-retry-button')), findsOneWidget);

      await tester.tap(find.byKey(const Key('sos-retry-button')));
      await tester.pumpAndSettle();

      expect(repository.requestCount, 2);
      expect(location.calls, 1);
      expect(find.textContaining('Accepted by the server'), findsOneWidget);
      expect(find.textContaining('Delivery is not confirmed'), findsOneWidget);
      expect(find.byKey(const Key('sos-retry-button')), findsNothing);

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();
      expect(repository.requestCount, 2);
    },
  );

  testWidgets(
    'test_sos_never_transmits_position_coordinates_to_worker_api',
    (tester) async {
      final repository = _ScriptedRepository([_accepted]);
      final location = _FakeLocationProvider(
        SosLocationSnapshot(
          latitude: 52.52,
          longitude: 13.405,
          accuracyMeters: 8,
          capturedAtUtc: DateTime.utc(2027, 1, 1, 12),
          source: 'GNSS synthetic fixture',
        ),
      );
      await tester.pumpWidget(
        _screen(repository: repository, locationProvider: location),
      );

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      // WorkerRepository.requestSupport has no location parameter. The snapshot
      // is only rendered locally and cannot enter the support-request payload.
      expect(repository.requestCount, 1);
      expect(find.textContaining('Coordinates are not sent'), findsOneWidget);
      expect(find.textContaining('52.52'), findsNothing);
      expect(find.textContaining('13.405'), findsNothing);
    },
  );

  testWidgets(
    'test_sos_reports_accepted_not_delivered_without_notification_provider',
    (tester) async {
      final repository = _ScriptedRepository([_accepted]);
      await tester.pumpWidget(_screen(repository: repository));

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      expect(find.textContaining('Accepted by the server'), findsOneWidget);
      expect(find.textContaining('Delivery is not confirmed'), findsOneWidget);
      expect(find.textContaining('no responder notification'), findsOneWidget);
    },
  );
}
