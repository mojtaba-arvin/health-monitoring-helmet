import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/api/worker_api_client.dart';
import 'package:workerapp/core/models/worker_models.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';
import 'package:workerapp/core/repository/worker_api_repository.dart';
import 'package:workerapp/core/repository/worker_repository.dart';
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
  message: 'Request accepted locally; no responder notification is configured.',
);

const _acceptedJson =
    '{"delivered":false,"status":"accepted","message":"Request accepted locally; no responder notification is configured."}';

class _FakeTokenProvider implements WorkerAccessTokenProvider {
  @override
  Future<String?> readAccessToken() async => 'synthetic-worker-token';
}

class _FakeTransport implements WorkerApiTransport {
  _FakeTransport(this.responses);

  final List<WorkerApiResponse> responses;
  final List<String> methods = [];
  final List<Uri> uris = [];
  final List<Map<String, String>> requestHeaders = [];
  final List<String?> bodies = [];

  @override
  Future<WorkerApiResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    String? body,
  }) async {
    methods.add(method);
    uris.add(uri);
    requestHeaders.add(Map<String, String>.from(headers));
    bodies.add(body);
    if (responses.isEmpty) throw StateError('No fake response configured.');
    return responses.removeAt(0);
  }

  @override
  void close() {}
}

class _FakePairingController implements WorkerPairingController {
  @override
  Future<PairingResult> pairAssignedDevice() async => const PairingResult(
    connected: false,
    simulated: true,
    message: 'Synthetic pairing only.',
  );
}

WorkerApiRepository _apiRepository(_FakeTransport transport) {
  return WorkerApiRepository(
    client: WorkerApiClient(
      baseUri: Uri.https('worker.example'),
      tokenProvider: _FakeTokenProvider(),
      transport: transport,
    ),
    routes: const WorkerApiRoutes(
      deviceSnapshot: '/v1/worker/device',
      alerts: '/v1/worker/alerts',
      acknowledgeAlertTemplate: '/v1/worker/alerts/{alert_id}/acknowledgements',
      supportRequests: '/v1/worker/support-requests',
      privacyPreferences: '/v1/worker/privacy-preferences',
      privacySummary: '/v1/worker/privacy-summary',
      privacyConsents: '/v1/worker/privacy-consents',
      privacyConsentRevocationTemplate:
          '/v1/worker/privacy-consents/{consent_id}/revocation',
      privacyErasureRequests: '/v1/worker/data-erasure-requests',
      privacyErasureRequestTemplate:
          '/v1/worker/data-erasure-requests/{request_id}',
    ),
    pairingController: _FakePairingController(),
  );
}

Widget _screen({
  required WorkerRepository repository,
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
  testWidgets('test_sos_requires_hold_confirmation_before_request', (
    tester,
  ) async {
    final repository = _ScriptedRepository([_accepted]);
    await tester.pumpWidget(_screen(repository: repository));

    await tester.tap(find.byKey(const Key('sos-hold-button')));
    await tester.pumpAndSettle();
    expect(repository.requestCount, 0);

    await tester.longPress(find.byKey(const Key('sos-hold-button')));
    await tester.pumpAndSettle();
    expect(repository.requestCount, 1);
  });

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
      expect(find.text('Captured: 2027-01-01T12:00:00.000Z'), findsOneWidget);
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

      expect(find.textContaining('Position unavailable'), findsOneWidget);
      expect(repository.requestCount, 1);
    },
  );

  testWidgets('test_sos_is_idempotent_under_retries_and_double_submit', (
    tester,
  ) async {
    final transport = _FakeTransport([
      const WorkerApiResponse(statusCode: 503, body: '{"error":"temporary"}'),
      const WorkerApiResponse(statusCode: 201, body: _acceptedJson),
    ]);
    final repository = _apiRepository(transport);
    final location = _FakeLocationProvider(null);
    await tester.pumpWidget(
      _screen(repository: repository, locationProvider: location),
    );

    await tester.longPress(find.byKey(const Key('sos-hold-button')));
    await tester.pumpAndSettle();

    expect(transport.methods, ['POST']);
    expect(find.textContaining('Not sent'), findsOneWidget);
    expect(find.textContaining('not queued or delivered'), findsOneWidget);
    expect(find.byKey(const Key('sos-retry-button')), findsOneWidget);
    expect(find.text('SOS request needs retry'), findsOneWidget);

    await tester.longPress(find.byKey(const Key('sos-hold-button')));
    await tester.pumpAndSettle();
    expect(transport.methods, ['POST']);

    await tester.tap(find.byKey(const Key('sos-retry-button')));
    await tester.pumpAndSettle();

    expect(transport.methods, ['POST', 'POST']);
    expect(
      transport.requestHeaders[0]['Idempotency-Key'],
      transport.requestHeaders[1]['Idempotency-Key'],
    );
    expect(location.calls, 1);
    expect(find.textContaining('Accepted by the server'), findsOneWidget);
    expect(find.textContaining('Delivery is not confirmed'), findsOneWidget);
    expect(find.byKey(const Key('sos-retry-button')), findsNothing);

    await tester.longPress(find.byKey(const Key('sos-hold-button')));
    await tester.pumpAndSettle();
    expect(transport.methods, ['POST', 'POST']);
  });

  testWidgets('test_offline_sos_is_reported_not_sent_and_remains_retryable', (
    tester,
  ) async {
    final transport = _FakeTransport([
      const WorkerApiResponse(statusCode: 503, body: '{"error":"offline"}'),
    ]);
    await tester.pumpWidget(_screen(repository: _apiRepository(transport)));

    await tester.longPress(find.byKey(const Key('sos-hold-button')));
    await tester.pumpAndSettle();

    expect(find.textContaining('Not sent'), findsOneWidget);
    expect(find.textContaining('not queued or delivered'), findsOneWidget);
    expect(find.byKey(const Key('sos-retry-button')), findsOneWidget);
  });

  testWidgets(
    'test_sos_uses_worker_scoped_support_request_route_not_incident_dispatch',
    (tester) async {
      final transport = _FakeTransport([
        const WorkerApiResponse(statusCode: 201, body: _acceptedJson),
      ]);
      final repository = _apiRepository(transport);
      await tester.pumpWidget(_screen(repository: repository));

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      expect(transport.methods, ['POST']);
      expect(transport.uris.single.path, '/v1/worker/support-requests');
      expect(transport.uris.single.path, isNot(contains('/incidents')));
      expect(transport.bodies.single, '{"source":"worker-app"}');
      expect(transport.requestHeaders.single['Idempotency-Key'], isNotEmpty);
    },
  );

  testWidgets('test_sos_never_transmits_position_coordinates_to_worker_api', (
    tester,
  ) async {
    final transport = _FakeTransport([
      const WorkerApiResponse(statusCode: 201, body: _acceptedJson),
    ]);
    final repository = _apiRepository(transport);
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

    expect(location.calls, 1);
    expect(transport.bodies.single, '{"source":"worker-app"}');
    expect(transport.bodies.single, isNot(contains('52.52')));
    expect(transport.bodies.single, isNot(contains('13.405')));
    expect(find.textContaining('Coordinates are not sent'), findsOneWidget);
  });

  testWidgets(
    'test_sos_reports_accepted_not_delivered_without_notification_provider',
    (tester) async {
      final repository = _ScriptedRepository([_accepted]);
      await tester.pumpWidget(_screen(repository: repository));

      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      expect(find.textContaining('Accepted by the server'), findsOneWidget);
      expect(find.textContaining('Delivery is not confirmed'), findsOneWidget);
      expect(
        find.textContaining('no responder notification is configured'),
        findsOneWidget,
      );
    },
  );
}
