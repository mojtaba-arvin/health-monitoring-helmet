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

WorkerApiRepository _repository(_FakeTransport transport) {
  return WorkerApiRepository(
    client: WorkerApiClient(
      baseUri: Uri.parse('https://api.example.test'),
      tokenProvider: _TokenProvider(),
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
      privacyErasureRequests: '/v1/worker/data-rights/erasure-requests',
      privacyErasureRequestTemplate:
          '/v1/worker/data-rights/erasure-requests/{request_id}',
      p0EscalationTemplate: '/v1/worker/alerts/{alert_id}/escalations',
    ),
    pairingController: _FakePairingController(),
  );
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
      const WorkerApiResponse(statusCode: 200, body: '{"acknowledged":true}'),
      const WorkerApiResponse(
        statusCode: 201,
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
    final repository = _repository(transport);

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
      matches(RegExp(r'^[a-f0-9]{32}$')),
    );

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

  test('reuses the support idempotency key after a retryable failure', () async {
    final transport = _FakeTransport([
      const WorkerApiResponse(statusCode: 503, body: '{"error":"temporary"}'),
      const WorkerApiResponse(
        statusCode: 201,
        body:
            '{"delivered":false,"status":"accepted","message":"Request accepted locally."}',
      ),
    ]);
    final repository = _repository(transport);

    await expectLater(
      repository.requestSupport(),
      throwsA(isA<WorkerApiException>()),
    );
    final result = await repository.requestSupport();

    expect(result.status, 'accepted');
    expect(
      transport.requestHeaders[0]['Idempotency-Key'],
      transport.requestHeaders[1]['Idempotency-Key'],
    );
  });



  test('posts an auditable P0 escalation to the configured recipient', () async {
    final transport = _FakeTransport([
      const WorkerApiResponse(
        statusCode: 201,
        body:
            '{"id":"escalation-1","recipient":"site_safety_manager","status":"accepted"}',
      ),
    ]);
    final repository = _repository(transport);

    final event = await repository.recordP0Escalation(
      'p0-alert-1',
      occurredAtUtc: DateTime.utc(2027, 1, 1, 12),
      recipient: 'site_safety_manager',
    );

    expect(event.id, 'escalation-1');
    expect(event.recipient, 'site_safety_manager');
    expect(event.idempotencyKey, 'p0-escalation:p0-alert-1');
    expect(
      transport.requestHeaders.single['Idempotency-Key'],
      'p0-escalation:p0-alert-1',
    );
    expect(
      transport.bodies.single,
      contains('"event_type":"p0_unacknowledged"'),
    );
    expect(
      transport.bodies.single,
      contains('"recipient":"site_safety_manager"'),
    );
    expect(
      transport.bodies.single,
      contains('"occurred_at_utc":"2027-01-01T12:00:00.000Z"'),
    );
  });

  test(
    'failed offline acknowledgement does not report local success',
    () async {
      final transport = _FakeTransport([
        const WorkerApiResponse(statusCode: 503, body: '{"error":"offline"}'),
      ]);
      final repository = _repository(transport);

      await expectLater(
        repository.acknowledgeLocalAlert('p0-offline-1'),
        throwsA(isA<WorkerApiException>()),
      );
      expect(transport.methods, ['POST']);
      expect(
        transport.requestedUris.single.path,
        '/v1/worker/alerts/p0-offline-1/acknowledgements',
      );
    },
  );

  test('maps a fresh assigned device to the ready state', () async {
    final transport = _FakeTransport([
      const WorkerApiResponse(
        statusCode: 200,
        body:
            '{"device_label":"Assigned helmet","state":"ready","detail":"Latest operational status received.","source_label":"Synthetic operational status"}',
      ),
    ]);
    final device = await _repository(transport).loadDeviceSnapshot();

    expect(device.state, WorkerDeviceState.ready);
  });

  test('delegates pairing to a local controller, not the server', () async {
    final transport = _FakeTransport([]);
    final pairing = await _repository(transport).simulatePairing();

    expect(pairing.simulated, isTrue);
    expect(pairing.connected, isFalse);
    expect(transport.requestedUris, isEmpty);
  });

  test('maps worker privacy scope and versioned revocable consent receipts', () async {
    final transport = _FakeTransport([
      const WorkerApiResponse(
        statusCode: 200,
        body:
            '{"role":"worker","site_scope":"One assigned site only","device_scope":"One assigned helmet only","incident_scope":"Assigned-device alerts only","data_recipients":[{"service":"gateway","scope":"Operational alerts only"},{"service":"central","scope":"Assigned-device status and requests"}],"external_recipients":[],"alert_only_mode":true,"human_data_enabled":false,"optional_diagnostics_consent_status":"not_recorded","optional_diagnostics_transmission_allowed":false,"optional_diagnostics_block_reason":"ALERT_ONLY_MODE","policy_version":"policy-v1","consent_text_version":"worker-privacy-v1"}',
      ),
      const WorkerApiResponse(
        statusCode: 200,
        body: '{"policy_version":"policy-v1","consents":[]}',
      ),
      const WorkerApiResponse(
        statusCode: 201,
        body:
            '{"consent_id":"consent_0123456789abcdef0123456789abcdef","purpose":"optional_diagnostics","policy_version":"policy-v1","consent_text_version":"worker-privacy-v1","scope":["assigned_device_optional_diagnostics"],"recipients":["central"],"effective_at":1800000000,"expires_at":1802592000,"revoked_at":null,"status":"active","idempotent_replay":false}',
      ),
      const WorkerApiResponse(
        statusCode: 200,
        body:
            '{"consent_id":"consent_0123456789abcdef0123456789abcdef","purpose":"optional_diagnostics","policy_version":"policy-v1","consent_text_version":"worker-privacy-v1","scope":["assigned_device_optional_diagnostics"],"recipients":["central"],"effective_at":1800000000,"expires_at":1802592000,"revoked_at":1800000100,"status":"revoked","idempotent_replay":false}',
      ),
    ]);
    final repository = _repository(transport);

    final summary = await repository.loadPrivacySummary();
    expect(summary.role, 'worker');
    expect(summary.siteScope, 'One assigned site only');
    expect(summary.alertOnlyMode, isTrue);
    expect(summary.humanDataEnabled, isFalse);
    expect(summary.optionalDiagnosticsTransmissionAllowed, isFalse);
    expect(summary.dataRecipients.map((item) => item.service), [
      'gateway',
      'central',
    ]);
    expect(summary.externalRecipients, isEmpty);

    expect(await repository.loadPrivacyConsents(), isEmpty);
    final created = await repository.grantOptionalDiagnosticsConsent();
    expect(created.status, 'active');
    expect(created.consentTextVersion, 'worker-privacy-v1');
    expect(created.scope, ['assigned_device_optional_diagnostics']);
    expect(created.recipients, ['central']);
    expect(created.expiresAt, isNotNull);

    final revoked = await repository.revokePrivacyConsent(created.consentId);
    expect(revoked.status, 'revoked');
    expect(revoked.revokedAt, isNotNull);
    expect(transport.methods, ['GET', 'GET', 'POST', 'POST']);
    expect(transport.requestedUris[0].path, '/v1/worker/privacy-summary');
    expect(transport.requestedUris[1].path, '/v1/worker/privacy-consents');
    expect(
      transport.requestedUris[3].path,
      '/v1/worker/privacy-consents/consent_0123456789abcdef0123456789abcdef/revocation',
    );
    expect(transport.bodies[2], '{"purpose":"optional_diagnostics"}');
    expect(transport.bodies[3], '{}');
  });

  test(
    'submits and reads back a worker-scoped erasure request without deletion',
    () async {
      const requestId = 'wdreq_0123456789abcdef0123456789abcdef';
      const message =
          'Request received for privacy-operator review; no data has been deleted.';
      final transport = _FakeTransport([
        const WorkerApiResponse(
          statusCode: 201,
          body:
              '{"request_id":"$requestId","status":"pending_review","created_at":1800000000,"message":"$message","idempotent_replay":false}',
        ),
        const WorkerApiResponse(
          statusCode: 200,
          body:
              '{"request_id":"$requestId","status":"pending_review","created_at":1800000000,"message":"$message","idempotent_replay":false}',
        ),
      ]);
      final repository = _repository(transport);

      final created = await repository.requestDataErasure();
      final readback = await repository.loadDataErasureRequest(
        created.requestId,
      );

      expect(created.requestId, requestId);
      expect(created.status, 'pending_review');
      expect(created.message, contains('no data has been deleted'));
      expect(readback.status, 'pending_review');
      expect(transport.methods, ['POST', 'GET']);
      expect(
        transport.requestedUris[0].path,
        '/v1/worker/data-rights/erasure-requests',
      );
      expect(
        transport.requestedUris[1].path,
        '/v1/worker/data-rights/erasure-requests/$requestId',
      );
      expect(
        transport.requestHeaders[0]['Idempotency-Key'],
        matches(RegExp(r'^[a-f0-9]{32}$')),
      );
      expect(transport.bodies, ['{}', null]);
      expect(
        transport.requestedUris.any((uri) => uri.path.contains('/delete')),
        isFalse,
      );
    },
  );

  test('reuses erasure idempotency key after a retryable failure', () async {
    final transport = _FakeTransport([
      const WorkerApiResponse(statusCode: 503, body: '{"error":"temporary"}'),
      const WorkerApiResponse(
        statusCode: 201,
        body:
            '{"request_id":"wdreq_0123456789abcdef0123456789abcdef","status":"pending_review","created_at":1800000000,"message":"Request received for privacy-operator review; no data has been deleted.","idempotent_replay":false}',
      ),
    ]);
    final repository = _repository(transport);

    await expectLater(
      repository.requestDataErasure(),
      throwsA(isA<WorkerApiException>()),
    );
    final result = await repository.requestDataErasure();

    expect(result.status, 'pending_review');
    expect(
      transport.requestHeaders[0]['Idempotency-Key'],
      transport.requestHeaders[1]['Idempotency-Key'],
    );
  });
}
