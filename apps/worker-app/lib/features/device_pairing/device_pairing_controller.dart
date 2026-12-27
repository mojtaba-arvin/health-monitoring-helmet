import 'package:workerapp/core/api/worker_api_client.dart';
import 'package:workerapp/core/models/worker_models.dart';
import 'package:workerapp/core/repository/worker_api_repository.dart';

import 'device_identity_store.dart';

enum PairingTransportStatus { connected, unavailable, rejected, failed }

class PairingTransportResult {
  const PairingTransportResult({
    required this.status,
    required this.message,
    this.deviceId,
    this.simulated = false,
  });

  final PairingTransportStatus status;
  final String message;
  final String? deviceId;
  final bool simulated;
}

/// Server-derived, non-secret context for one authenticated worker assignment.
/// The bearer token is deliberately not copied into this value or persisted.
class WorkerPairingAuthorizationContext {
  const WorkerPairingAuthorizationContext({
    required this.workerId,
    required this.assignedDeviceId,
  });

  final String workerId;
  final String assignedDeviceId;

  bool get isValid =>
      _isSafeIdentifier(workerId) && _isSafeIdentifier(assignedDeviceId);

  static bool _isSafeIdentifier(String value) =>
      RegExp(r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$').hasMatch(value);
}

abstract interface class WorkerPairingAuthorizationProvider {
  Future<WorkerPairingAuthorizationContext?> load();
}

class DemoWorkerPairingAuthorizationProvider
    implements WorkerPairingAuthorizationProvider {
  const DemoWorkerPairingAuthorizationProvider();

  @override
  Future<WorkerPairingAuthorizationContext?> load() async =>
      const WorkerPairingAuthorizationContext(
        workerId: 'demo-worker',
        assignedDeviceId: 'demo-helmet-01',
      );
}

class UnavailablePairingTransportAdapter implements PairingTransportAdapter {
  const UnavailablePairingTransportAdapter({
    this.message = 'This transport is unavailable in demo mode.',
  });

  final String message;

  @override
  Future<PairingTransportResult> connect(
    WorkerPairingAuthorizationContext context,
  ) async {
    return PairingTransportResult(
      status: PairingTransportStatus.unavailable,
      message: message,
    );
  }

  @override
  Future<void> disconnect(String deviceId) async {}
}

abstract interface class PairingTransportAdapter {
  Future<PairingTransportResult> connect(
    WorkerPairingAuthorizationContext context,
  );

  Future<void> disconnect(String deviceId);
}

/// Loads both the worker principal and the single assigned device from the
/// existing authenticated Worker API. No client-supplied device ID is authority.
class WorkerApiPairingAuthorizationProvider
    implements WorkerPairingAuthorizationProvider {
  const WorkerApiPairingAuthorizationProvider(this.client);

  final WorkerApiClient client;

  @override
  Future<WorkerPairingAuthorizationContext?> load() async {
    final profile = await client.getJson('/v1/worker/me');
    if (profile['role'] != 'worker' || profile['assigned_device_count'] != 1) {
      return null;
    }
    final workerId = profile['worker_id'];
    final device = await client.getJson('/v1/worker/device');
    final deviceId = device['device_id'];
    if (workerId is! String || deviceId is! String) return null;
    final context = WorkerPairingAuthorizationContext(
      workerId: workerId,
      assignedDeviceId: deviceId,
    );
    return context.isValid ? context : null;
  }
}

/// Deterministic BLE fixture. It never requests a platform Bluetooth
/// permission and never claims that a physical helmet was contacted.
class SimulatedBlePairingAdapter implements PairingTransportAdapter {
  const SimulatedBlePairingAdapter({required this.availableDeviceIds});

  final Set<String> availableDeviceIds;

  @override
  Future<PairingTransportResult> connect(
    WorkerPairingAuthorizationContext context,
  ) async {
    if (!availableDeviceIds.contains(context.assignedDeviceId)) {
      return const PairingTransportResult(
        status: PairingTransportStatus.unavailable,
        message: 'The assigned helmet is not available over simulated BLE.',
        simulated: true,
      );
    }
    return PairingTransportResult(
      status: PairingTransportStatus.connected,
      deviceId: context.assignedDeviceId,
      message: 'Simulation only: connected to the assigned helmet over BLE.',
      simulated: true,
    );
  }

  @override
  Future<void> disconnect(String deviceId) async {}
}

/// HTTP fallback over the existing worker-scoped API v1 contract. API v1 has
/// no worker-scoped WebSocket route, so this adapter intentionally does not
/// invent one or reuse operator/responder streams.
class WorkerApiGatewayPairingAdapter implements PairingTransportAdapter {
  const WorkerApiGatewayPairingAdapter(this.client);

  final WorkerApiClient client;

  @override
  Future<PairingTransportResult> connect(
    WorkerPairingAuthorizationContext context,
  ) async {
    final profile = await client.getJson('/v1/worker/me');
    final device = await client.getJson('/v1/worker/device');
    if (profile['role'] != 'worker' ||
        profile['assigned_device_count'] != 1 ||
        profile['worker_id'] != context.workerId ||
        device['device_id'] != context.assignedDeviceId) {
      return const PairingTransportResult(
        status: PairingTransportStatus.rejected,
        message: 'The worker assignment changed. Sign in again and retry.',
      );
    }
    if (device['state'] != 'ready') {
      return const PairingTransportResult(
        status: PairingTransportStatus.unavailable,
        message:
            'The assigned helmet is not currently reachable through Gateway.',
      );
    }
    return PairingTransportResult(
      status: PairingTransportStatus.connected,
      deviceId: context.assignedDeviceId,
      message:
          'Bluetooth is unavailable. The assigned helmet is reachable through the authenticated Gateway fallback.',
    );
  }

  @override
  Future<void> disconnect(String deviceId) async {}
}

class WorkerDevicePairingController implements WorkerPairingController {
  const WorkerDevicePairingController({
    required this.authorizationProvider,
    required this.ble,
    required this.gateway,
    required this.identityStore,
  });

  final WorkerPairingAuthorizationProvider authorizationProvider;
  final PairingTransportAdapter ble;
  final PairingTransportAdapter gateway;
  final DeviceIdentityStore identityStore;

  @override
  Future<PairingResult> pairAssignedDevice() async {
    try {
      final context = await authorizationProvider.load();
      if (context == null || !context.isValid) {
        return const PairingResult(
          connected: false,
          simulated: false,
          message: 'Sign in again to pair your assigned helmet.',
        );
      }

      final bleResult = await ble.connect(context);
      if (bleResult.status == PairingTransportStatus.connected) {
        return _persistConnectedResult(
          context,
          ble,
          bleResult,
          successMessage: bleResult.message,
        );
      }
      if (bleResult.status != PairingTransportStatus.unavailable) {
        return _notConnected(bleResult);
      }

      // Fallback receives the same immutable server-derived context and
      // cannot select a different tenant, worker, or device.
      final gatewayResult = await gateway.connect(context);
      if (gatewayResult.status != PairingTransportStatus.connected) {
        return _notConnected(gatewayResult);
      }
      return _persistConnectedResult(
        context,
        gateway,
        gatewayResult,
        successMessage: gatewayResult.message,
      );
    } catch (_) {
      return const PairingResult(
        connected: false,
        simulated: false,
        message:
            'Pairing could not be completed. Check the connection and retry.',
      );
    }
  }

  Future<PairingResult> _persistConnectedResult(
    WorkerPairingAuthorizationContext context,
    PairingTransportAdapter adapter,
    PairingTransportResult result, {
    required String successMessage,
  }) async {
    if (result.deviceId != context.assignedDeviceId) {
      await adapter.disconnect(result.deviceId ?? context.assignedDeviceId);
      return const PairingResult(
        connected: false,
        simulated: false,
        message:
            'This helmet is not assigned to your account. Contact your supervisor.',
      );
    }
    try {
      await identityStore.writeDeviceId(context.assignedDeviceId);
    } catch (_) {
      await adapter.disconnect(context.assignedDeviceId);
      return const PairingResult(
        connected: false,
        simulated: false,
        message:
            'The device identity could not be saved. Disconnect and retry.',
      );
    }
    return PairingResult(
      connected: true,
      simulated: result.simulated,
      message: successMessage,
    );
  }

  PairingResult _notConnected(PairingTransportResult result) {
    final rejected = result.status == PairingTransportStatus.rejected;
    return PairingResult(
      connected: false,
      simulated: result.simulated,
      message: rejected
          ? 'This helmet is not assigned to your account. Contact your supervisor.'
          : result.message,
    );
  }
}
