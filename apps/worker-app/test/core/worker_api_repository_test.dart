import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/api/worker_api_client.dart';
import 'package:workerapp/core/models/worker_models.dart';
import 'package:workerapp/core/repository/worker_api_repository.dart';

class _TokenProvider implements WorkerAccessTokenProvider {
  @override
  Future<String?> readAccessToken() async => 'worker-scoped-test-token';
}

class _FakeTransport implements WorkerApiTransport {
  _FakeTransport(this.responses);

  final List<WorkerApiResponse> responses;
  final List<Uri> requestedUris = [];
  final List<String> methods = [];
  final List<String?> bodies = [];
  final List<Map<String, String>> requestHeaders = [];

  @override
  Future<WorkerApiResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    String? body,
  }) async {
    expect(headers['authorization'], 'Bearer worker-scoped-test-token');
    requestHeaders.add(headers);
    requestedUris.add(uri);
    methods.add(method);
    bodies.add(body);
    if (responses.isEmpty) {
      throw StateError('No fake response configured.');
    }
    return responses.removeAt(0);
  }

  @override
  void close() {}
}

class _FakePairingController implements WorkerPairingController {
  @override
  Future<PairingResult> pairAssignedDevice() async {
    return const PairingResult(
      connected: false,
      simulated: true,
      message: 'Pairing is delegated to the local platform adapter.',
    );
  }
}

void main() {
  test('maps worker-scoped API responses without responder operations', () async {
    final transport = _FakeTransport([
      const WorkerApiResponse(
        statusCode: 200,
        body:
            '{"device_label":"Assigned helmet","state":"degraded","detail":"Sensor stale","source_label":"Server fixture"}',
      ),
      const WorkerApiResponse(
        statusCode: 200,
        body:
            '{"alerts":[{"id":"a1","title":"Check connection","detail":"Heartbeat stale","source_label":"Synthetic","acknowledged":false}]}',
      ),
      const WorkerApiResponse(statusCode: 200, body: '{"accepted":true}'),
      const WorkerApiResponse(
        statusCode: 202,
        body:
            '{"delivered":false,"status":"accepted","message":"Request accepted locally; no responder notification is configured."}',
      ),
      const WorkerApiResponse(
        statusCode: 200,
        body: '{"share_optional_diagnostics":false}',
      ),
      const WorkerApiResponse(
        statusCode: 200,
        body: '{"share_optional_diagnostics":true}',
      ),
    ]);
    final repository = WorkerApiRepository(
      client: WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider(),
        transport: transport,
      ),
      routes: const WorkerApiRoutes(
        deviceSnapshot: '/v1/worker/device',
        alerts: '/v1/worker/alerts',
        acknowledgeAlertTemplate:
            '/v1/worker/alerts/{alert_id}/acknowledgements',
        supportRequests: '/v1/worker/support-requests',
        privacyPreferences: '/v1/worker/privacy-preferences',
      ),
      pairingController: _FakePairingController(),
    );

    final device = await repository.loadDeviceSnapshot();
    expect(device.deviceLabel, 'Assigned helmet');
    expect(device.state, WorkerDeviceState.degraded);

    final alerts = await repository.loadAlerts();
    expect(alerts.single.id, 'a1');
    expect(alerts.single.acknowledged, isFalse);

    await repository.acknowledgeLocalAlert('alert 1');
    expect(transport.requestedUris[2].pathSegments, [
      'v1',
      'worker',
      'alerts',
      'alert 1',
      'acknowledgements',
    ]);

    final support = await repository.requestSupport();
    expect(support.delivered, isFalse);
    expect(support.status, 'accepted');
    expect(support.message, contains('no responder notification'));
    expect(
      transport.requestHeaders[3]['Idempotency-Key'],
      matches(RegExp(r'^[a-f0-9]{32}

    final privacy = await repository.loadPrivacyPreferences();
    expect(privacy.shareOptionalDiagnostics, isFalse);
    expect(privacy.persisted, isTrue);

    final updated = await repository.savePrivacyPreferences(
      const WorkerPrivacyPreferences(shareOptionalDiagnostics: true),
    );
    expect(updated.shareOptionalDiagnostics, isTrue);
    expect(updated.persisted, isTrue);
    expect(transport.methods, ['GET', 'GET', 'POST', 'POST', 'GET', 'PUT']);
  });

  test('delegates pairing to a local controller, not the server', () async {
    final transport = _FakeTransport([]);
    final repository = WorkerApiRepository(
      client: WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider(),
        transport: transport,
      ),
      routes: const WorkerApiRoutes(
        deviceSnapshot: '/v1/worker/device',
        alerts: '/v1/worker/alerts',
        acknowledgeAlertTemplate:
            '/v1/worker/alerts/{alert_id}/acknowledgements',
        supportRequests: '/v1/worker/support-requests',
        privacyPreferences: '/v1/worker/privacy-preferences',
      ),
      pairingController: _FakePairingController(),
    );

    final pairing = await repository.simulatePairing();

    expect(pairing.simulated, isTrue);
    expect(pairing.connected, isFalse);
    expect(transport.requestedUris, isEmpty);
  });
}

)),
    );

    final privacy = await repository.loadPrivacyPreferences();
    expect(privacy.shareOptionalDiagnostics, isFalse);

    final updated = await repository.savePrivacyPreferences(
      const WorkerPrivacyPreferences(shareOptionalDiagnostics: true),
    );
    expect(updated.shareOptionalDiagnostics, isTrue);
    expect(transport.methods, ['GET', 'GET', 'POST', 'POST', 'GET', 'POST']);
  });

  test('delegates pairing to a local controller, not the server', () async {
    final transport = _FakeTransport([]);
    final repository = WorkerApiRepository(
      client: WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider(),
        transport: transport,
      ),
      routes: const WorkerApiRoutes(
        deviceSnapshot: '/v1/worker/device',
        alerts: '/v1/worker/alerts',
        acknowledgeAlertTemplate:
            '/v1/worker/alerts/{alert_id}/acknowledgements',
        supportRequests: '/v1/worker/support-requests',
        privacyPreferences: '/v1/worker/privacy-preferences',
      ),
      pairingController: _FakePairingController(),
    );

    final pairing = await repository.simulatePairing();

    expect(pairing.simulated, isTrue);
    expect(pairing.connected, isFalse);
    expect(transport.requestedUris, isEmpty);
  });
}

