import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/api/worker_api_client.dart';
import 'package:workerapp/core/models/worker_models.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';
import 'package:workerapp/features/device_pairing/device_identity_store.dart';
import 'package:workerapp/features/device_pairing/device_pairing_controller.dart';
import 'package:workerapp/features/pairing/pairing_screen.dart';

const _context = WorkerPairingAuthorizationContext(
  workerId: 'worker-a',
  assignedDeviceId: 'device-a',
);

class _FixedAuthorizationProvider
    implements WorkerPairingAuthorizationProvider {
  const _FixedAuthorizationProvider(this.context);

  final WorkerPairingAuthorizationContext? context;

  @override
  Future<WorkerPairingAuthorizationContext?> load() async => context;
}

class _MemoryIdentityStore implements DeviceIdentityStore {
  String? value;

  @override
  Future<String?> readDeviceId() async => value;

  @override
  Future<void> writeDeviceId(String deviceId) async {
    value = deviceId;
  }
}

class _FakePairingTransport implements PairingTransportAdapter {
  _FakePairingTransport(this.result);

  final PairingTransportResult result;
  final List<WorkerPairingAuthorizationContext> contexts = [];
  final List<String> disconnectedDeviceIds = [];

  @override
  Future<PairingTransportResult> connect(
    WorkerPairingAuthorizationContext context,
  ) async {
    contexts.add(context);
    return result;
  }

  @override
  Future<void> disconnect(String deviceId) async {
    disconnectedDeviceIds.add(deviceId);
  }
}

class _FakeTokenProvider implements WorkerAccessTokenProvider {
  @override
  Future<String?> readAccessToken() async => 'test-worker-token';
}

class _FakeWorkerApiTransport implements WorkerApiTransport {
  final List<Uri> uris = [];
  final List<Map<String, String>> sentHeaders = [];

  @override
  Future<WorkerApiResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    String? body,
  }) async {
    uris.add(uri);
    sentHeaders.add(Map<String, String>.unmodifiable(headers));
    if (method != 'GET') {
      return const WorkerApiResponse(statusCode: 405, body: '{}');
    }
    if (uri.path == '/v1/worker/me') {
      return WorkerApiResponse(
        statusCode: 200,
        body: jsonEncode({
          'worker_id': 'worker-a',
          'role': 'worker',
          'assigned_device_count': 1,
        }),
      );
    }
    if (uri.path == '/v1/worker/device') {
      return WorkerApiResponse(
        statusCode: 200,
        body: jsonEncode({
          'device_id': 'device-a',
          'device_label': 'Assigned helmet',
          'state': 'ready',
          'detail': 'Latest operational status received.',
          'source_label': 'Synthetic operational status',
        }),
      );
    }
    return const WorkerApiResponse(statusCode: 404, body: '{}');
  }

  @override
  void close() {}
}

class _QueuedPairingRepository extends DemoWorkerRepository {
  _QueuedPairingRepository(this.results);

  final List<Future<PairingResult>> results;
  int _next = 0;

  @override
  Future<PairingResult> simulatePairing() => results[_next++];
}

void main() {
  test('test_worker_app_pairs_with_simulated_ble_helmet', () async {
    final store = _MemoryIdentityStore();
    final gateway = _FakePairingTransport(
      const PairingTransportResult(
        status: PairingTransportStatus.unavailable,
        message: 'Gateway should not be called.',
      ),
    );
    final controller = WorkerDevicePairingController(
      authorizationProvider: const _FixedAuthorizationProvider(_context),
      ble: const SimulatedBlePairingAdapter(availableDeviceIds: {'device-a'}),
      gateway: gateway,
      identityStore: store,
    );

    final result = await controller.pairAssignedDevice();

    expect(result.connected, isTrue);
    expect(result.simulated, isTrue);
    expect(result.message, contains('Simulation only'));
    expect(store.value, 'device-a');
    expect(gateway.contexts, isEmpty);
  });

  test('test_pairing_persists_only_nonsecret_device_identity', () async {
    final directory = await Directory.systemTemp.createTemp('worker-pairing-');
    addTearDown(() => directory.delete(recursive: true));
    final identityFile = File('${directory.path}/device.identity');
    final store = FileDeviceIdentityStore(identityFile);
    final controller = WorkerDevicePairingController(
      authorizationProvider: const _FixedAuthorizationProvider(_context),
      ble: const SimulatedBlePairingAdapter(availableDeviceIds: {'device-a'}),
      gateway: _FakePairingTransport(
        const PairingTransportResult(
          status: PairingTransportStatus.unavailable,
          message: 'Not used.',
        ),
      ),
      identityStore: store,
    );

    final result = await controller.pairAssignedDevice();
    final persisted = await identityFile.readAsString();

    expect(result.connected, isTrue);
    expect(persisted, 'device-a');
    expect(persisted, isNot(contains('worker-a')));
    expect(persisted, isNot(contains('tenant')));
    expect(persisted, isNot(contains('token')));
    expect(await store.readDeviceId(), 'device-a');
  });

  test(
    'test_ble_unavailable_uses_gateway_fallback_without_identity_change',
    () async {
      final store = _MemoryIdentityStore();
      final ble = _FakePairingTransport(
        const PairingTransportResult(
          status: PairingTransportStatus.unavailable,
          message: 'BLE unavailable.',
          simulated: true,
        ),
      );
      final gateway = _FakePairingTransport(
        const PairingTransportResult(
          status: PairingTransportStatus.connected,
          deviceId: 'device-a',
          message: 'Assigned helmet reachable through Gateway.',
        ),
      );
      final controller = WorkerDevicePairingController(
        authorizationProvider: const _FixedAuthorizationProvider(_context),
        ble: ble,
        gateway: gateway,
        identityStore: store,
      );

      final result = await controller.pairAssignedDevice();

      expect(result.connected, isTrue);
      expect(result.message, contains('Gateway'));
      expect(ble.contexts.single, same(_context));
      expect(gateway.contexts.single, same(_context));
      expect(gateway.contexts.single.assignedDeviceId, 'device-a');
      expect(store.value, 'device-a');
    },
  );

  test('test_cross_tenant_or_unowned_device_pairing_is_rejected', () async {
    final store = _MemoryIdentityStore();
    final ble = _FakePairingTransport(
      const PairingTransportResult(
        status: PairingTransportStatus.connected,
        deviceId: 'device-b',
        message: 'Unexpected peripheral.',
      ),
    );
    final gateway = _FakePairingTransport(
      const PairingTransportResult(
        status: PairingTransportStatus.connected,
        deviceId: 'device-a',
        message: 'Must not be used after an identity mismatch.',
      ),
    );
    final controller = WorkerDevicePairingController(
      authorizationProvider: const _FixedAuthorizationProvider(_context),
      ble: ble,
      gateway: gateway,
      identityStore: store,
    );

    final result = await controller.pairAssignedDevice();

    expect(result.connected, isFalse);
    expect(result.message, contains('not assigned'));
    expect(ble.disconnectedDeviceIds, ['device-b']);
    expect(gateway.contexts, isEmpty);
    expect(store.value, isNull);
  });

  test(
    'test_worker_api_device_projection_exposes_only_assigned_device_id',
    () async {
      final transport = _FakeWorkerApiTransport();
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://worker.example'),
        tokenProvider: _FakeTokenProvider(),
        transport: transport,
      );
      addTearDown(client.close);
      final provider = WorkerApiPairingAuthorizationProvider(client);

      final context = await provider.load();

      expect(context?.workerId, 'worker-a');
      expect(context?.assignedDeviceId, 'device-a');
      expect(transport.uris.map((uri) => uri.path), [
        '/v1/worker/me',
        '/v1/worker/device',
      ]);
      expect(
        transport.sentHeaders.every(
          (headers) => headers.entries.any(
            (entry) =>
                entry.key.toLowerCase() == 'authorization' &&
                entry.value.startsWith('Bearer '),
          ),
        ),
        isTrue,
      );
    },
  );

  test(
    'test_pairing_uses_same_server_derived_device_and_worker_context_for_fallback',
    () async {
      final transport = _FakeWorkerApiTransport();
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://worker.example'),
        tokenProvider: _FakeTokenProvider(),
        transport: transport,
      );
      addTearDown(client.close);
      final provider = WorkerApiPairingAuthorizationProvider(client);
      final context = await provider.load();
      expect(context, isNotNull);
      final adapter = WorkerApiGatewayPairingAdapter(client);

      final result = await adapter.connect(context!);

      expect(result.status, PairingTransportStatus.connected);
      expect(result.deviceId, 'device-a');
      expect(
        transport.uris.every((uri) => uri.origin == 'https://worker.example'),
        isTrue,
      );
      expect(
        transport.uris.every((uri) => uri.path.startsWith('/v1/worker/')),
        isTrue,
      );
    },
  );

  testWidgets('test_connected_disconnected_and_waiting_states_are_accessible', (
    tester,
  ) async {
    final semantics = tester.ensureSemantics();
    void expectAccessibleStatus(String label) {
      final finder = find.text(label);
      expect(finder, findsOneWidget);
      expect(tester.getSemantics(finder).label, label);
    }

    addTearDown(semantics.dispose);
    final connected = Completer<PairingResult>();
    final disconnected = Completer<PairingResult>();
    final repository = _QueuedPairingRepository([
      connected.future,
      disconnected.future,
    ]);
    await tester.pumpWidget(
      MaterialApp(home: PairingScreen(repository: repository)),
    );

    expectAccessibleStatus('Not connected');
    await tester.tap(find.text('Pair assigned helmet'));
    await tester.pump();
    expectAccessibleStatus('Pairing in progress');

    connected.complete(
      const PairingResult(
        connected: true,
        simulated: true,
        message: 'Simulation only: connected over BLE.',
      ),
    );
    await tester.pumpAndSettle();
    expectAccessibleStatus('Connected over BLE');

    await tester.tap(find.text('Pair assigned helmet'));
    await tester.pump();
    expect(find.bySemanticsLabel('Pairing in progress'), findsOneWidget);
    disconnected.complete(
      const PairingResult(
        connected: false,
        simulated: true,
        message: 'The assigned helmet is unavailable.',
      ),
    );
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Not connected'), findsOneWidget);
  });
}
