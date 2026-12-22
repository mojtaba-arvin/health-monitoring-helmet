import 'dart:math';

import '../api/worker_api_client.dart';
import '../models/worker_models.dart';
import 'worker_repository.dart';

class WorkerApiRoutes {
  const WorkerApiRoutes({
    required this.deviceSnapshot,
    required this.alerts,
    required this.acknowledgeAlertTemplate,
    required this.supportRequests,
    required this.privacyPreferences,
  });

  final String deviceSnapshot;
  final String alerts;
  final String acknowledgeAlertTemplate;
  final String supportRequests;
  final String privacyPreferences;
}

abstract interface class WorkerPairingController {
  Future<PairingResult> pairAssignedDevice();
}

class WorkerApiRepository implements WorkerRepository {
  WorkerApiRepository({
    required this.client,
    required this.routes,
    required this.pairingController,
  });

  final WorkerApiClient client;
  final WorkerApiRoutes routes;
  final WorkerPairingController pairingController;
  String? _pendingSupportIdempotencyKey;

  @override
  Future<WorkerDeviceSnapshot> loadDeviceSnapshot() async {
    final payload = await client.getJson(routes.deviceSnapshot);
    final state = switch (payload['state']) {
      'ready' => WorkerDeviceState.ready,
      'setup_required' => WorkerDeviceState.setupRequired,
      'degraded' => WorkerDeviceState.degraded,
      'unavailable' => WorkerDeviceState.unavailable,
      _ => throw const WorkerApiException('invalid_device_state'),
    };
    return WorkerDeviceSnapshot(
      deviceLabel: _requiredString(payload, 'device_label'),
      state: state,
      detail: _requiredString(payload, 'detail'),
      sourceLabel: _requiredString(payload, 'source_label'),
    );
  }

  @override
  Future<List<WorkerAlert>> loadAlerts() async {
    final payload = await client.getJson(routes.alerts);
    final rawAlerts = payload['alerts'];
    if (rawAlerts is! List) {
      throw const WorkerApiException('invalid_alerts_response');
    }
    return rawAlerts
        .map((raw) {
          if (raw is! Map) {
            throw const WorkerApiException('invalid_alert_record');
          }
          final alert = Map<String, dynamic>.from(raw);
          return WorkerAlert(
            id: _requiredString(alert, 'id'),
            title: _requiredString(alert, 'title'),
            detail: _requiredString(alert, 'detail'),
            sourceLabel: _requiredString(alert, 'source_label'),
            acknowledged: alert['acknowledged'] == true,
          );
        })
        .toList(growable: false);
  }

  @override
  Future<void> acknowledgeLocalAlert(String alertId) async {
    if (alertId.trim().isEmpty ||
        !routes.acknowledgeAlertTemplate.contains('{alert_id}')) {
      throw ArgumentError.value(alertId, 'alertId');
    }
    final path = routes.acknowledgeAlertTemplate.replaceFirst(
      '{alert_id}',
      Uri.encodeComponent(alertId),
    );
    await client.postJson(path, const <String, Object?>{});
  }

  @override
  Future<SupportRequestResult> requestSupport() async {
    final key = _pendingSupportIdempotencyKey ??= _newIdempotencyKey();
    final payload = await client.postJson(
      routes.supportRequests,
      const {'source': 'worker-app'},
      idempotencyKey: key,
    );
    final result = SupportRequestResult(
      delivered: payload['delivered'] == true,
      status: _requiredString(payload, 'status'),
      message: _requiredString(payload, 'message'),
    );
    _pendingSupportIdempotencyKey = null;
    return result;
  }

  @override
  Future<PairingResult> simulatePairing() {
    return pairingController.pairAssignedDevice();
  }

  @override
  Future<WorkerPrivacyPreferences> loadPrivacyPreferences() async {
    final payload = await client.getJson(routes.privacyPreferences);
    return WorkerPrivacyPreferences(
      shareOptionalDiagnostics: payload['share_optional_diagnostics'] == true,
      persisted: true,
    );
  }

  @override
  Future<WorkerPrivacyPreferences> savePrivacyPreferences(
    WorkerPrivacyPreferences preferences,
  ) async {
    final payload = await client.putJson(routes.privacyPreferences, {
      'share_optional_diagnostics': preferences.shareOptionalDiagnostics,
    });
    return WorkerPrivacyPreferences(
      shareOptionalDiagnostics: payload['share_optional_diagnostics'] == true,
      persisted: true,
    );
  }

  String _newIdempotencyKey() {
    final random = Random.secure();
    return List<int>.generate(16, (_) => random.nextInt(256))
        .map((byte) => byte.toRadixString(16).padLeft(2, '0'))
        .join();
  }

  String _requiredString(Map<String, dynamic> payload, String key) {
    final value = payload[key];
    if (value is! String || value.trim().isEmpty) {
      throw WorkerApiException('invalid_field_$key');
    }
    return value;
  }
}
