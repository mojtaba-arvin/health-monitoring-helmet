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
    required this.privacySummary,
    required this.privacyConsents,
    required this.privacyConsentRevocationTemplate,
    required this.privacyErasureRequests,
    required this.privacyErasureRequestTemplate,
    this.p0EscalationTemplate,
  });

  final String deviceSnapshot;
  final String alerts;
  final String acknowledgeAlertTemplate;
  final String supportRequests;
  final String privacyPreferences;
  final String privacySummary;
  final String privacyConsents;
  final String privacyConsentRevocationTemplate;
  final String privacyErasureRequests;
  final String privacyErasureRequestTemplate;
  final String? p0EscalationTemplate;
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
  String? _pendingErasureIdempotencyKey;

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
            priority: alert['priority'] == 'p0'
                ? WorkerAlertPriority.p0
                : WorkerAlertPriority.normal,
            acknowledgedAtUtc: _optionalEpoch(alert, 'acknowledged_at_utc'),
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
  Future<WorkerAlertEscalation> recordP0Escalation(
    String alertId, {
    required DateTime occurredAtUtc,
    required String recipient,
  }) async {
    final template = routes.p0EscalationTemplate;
    if (alertId.trim().isEmpty ||
        template == null ||
        !template.contains('{alert_id}')) {
      throw const WorkerApiException('p0_escalation_route_not_configured');
    }
    final idempotencyKey = 'p0-escalation:$alertId';
    final path = template.replaceFirst(
      '{alert_id}',
      Uri.encodeComponent(alertId),
    );
    final payload = await client.postJson(path, {
      'event_type': 'p0_unacknowledged',
      'recipient': recipient,
      'occurred_at_utc': occurredAtUtc.toUtc().toIso8601String(),
    }, idempotencyKey: idempotencyKey);
    return WorkerAlertEscalation(
      id: _requiredString(payload, 'id'),
      alertId: alertId,
      recipient: _requiredString(payload, 'recipient'),
      occurredAtUtc: occurredAtUtc.toUtc(),
      idempotencyKey: idempotencyKey,
      status: _requiredString(payload, 'status'),
      simulated: false,
    );
  }

  @override
  Future<SupportRequestResult> requestSupport() async {
    final key = _pendingSupportIdempotencyKey ??= _newIdempotencyKey();
    final payload = await client.postJson(routes.supportRequests, const {
      'source': 'worker-app',
    }, idempotencyKey: key);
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

  @override
  Future<WorkerPrivacySummary> loadPrivacySummary() async {
    final payload = await client.getJson(routes.privacySummary);
    final rawRecipients = payload['data_recipients'];
    if (rawRecipients is! List) {
      throw const WorkerApiException('invalid_data_recipients');
    }
    final recipients = rawRecipients
        .map((raw) {
          if (raw is! Map) {
            throw const WorkerApiException('invalid_data_recipient');
          }
          final recipient = Map<String, dynamic>.from(raw);
          return WorkerDataRecipient(
            service: _requiredString(recipient, 'service'),
            scope: _requiredString(recipient, 'scope'),
          );
        })
        .toList(growable: false);

    return WorkerPrivacySummary(
      role: _requiredString(payload, 'role'),
      siteScope: _requiredString(payload, 'site_scope'),
      deviceScope: _requiredString(payload, 'device_scope'),
      incidentScope: _requiredString(payload, 'incident_scope'),
      dataRecipients: recipients,
      externalRecipients: _requiredStringList(payload, 'external_recipients'),
      alertOnlyMode: _requiredBool(payload, 'alert_only_mode'),
      humanDataEnabled: _requiredBool(payload, 'human_data_enabled'),
      optionalDiagnosticsConsentStatus: _requiredString(
        payload,
        'optional_diagnostics_consent_status',
      ),
      optionalDiagnosticsTransmissionAllowed: _requiredBool(
        payload,
        'optional_diagnostics_transmission_allowed',
      ),
      optionalDiagnosticsBlockReason: _optionalString(
        payload,
        'optional_diagnostics_block_reason',
      ),
      policyVersion: _requiredString(payload, 'policy_version'),
      consentTextVersion: _requiredString(payload, 'consent_text_version'),
      sourceLabel: 'Server-derived worker privacy policy',
      persisted: true,
    );
  }

  @override
  Future<List<WorkerPrivacyConsent>> loadPrivacyConsents() async {
    final payload = await client.getJson(routes.privacyConsents);
    final rawConsents = payload['consents'];
    if (rawConsents is! List) {
      throw const WorkerApiException('invalid_privacy_consents');
    }
    return rawConsents
        .map((raw) {
          if (raw is! Map) {
            throw const WorkerApiException('invalid_privacy_consent');
          }
          return _privacyConsentFromPayload(Map<String, dynamic>.from(raw));
        })
        .toList(growable: false);
  }

  @override
  Future<WorkerPrivacyConsent> grantOptionalDiagnosticsConsent() async {
    final payload = await client.postJson(routes.privacyConsents, const {
      'purpose': 'optional_diagnostics',
    });
    return _privacyConsentFromPayload(payload);
  }

  @override
  Future<WorkerPrivacyConsent> revokePrivacyConsent(String consentId) async {
    if (consentId.trim().isEmpty ||
        !routes.privacyConsentRevocationTemplate.contains('{consent_id}')) {
      throw ArgumentError.value(consentId, 'consentId');
    }
    final path = routes.privacyConsentRevocationTemplate.replaceFirst(
      '{consent_id}',
      Uri.encodeComponent(consentId),
    );
    final payload = await client.postJson(path, const <String, Object?>{});
    return _privacyConsentFromPayload(payload);
  }

  @override
  Future<WorkerDataErasureRequest> requestDataErasure() async {
    final key = _pendingErasureIdempotencyKey ??= _newIdempotencyKey();
    final payload = await client.postJson(
      routes.privacyErasureRequests,
      const <String, Object?>{},
      idempotencyKey: key,
    );
    final result = _erasureRequestFromPayload(payload);
    _pendingErasureIdempotencyKey = null;
    return result;
  }

  @override
  Future<WorkerDataErasureRequest> loadDataErasureRequest(
    String requestId,
  ) async {
    if (requestId.trim().isEmpty ||
        !routes.privacyErasureRequestTemplate.contains('{request_id}')) {
      throw ArgumentError.value(requestId, 'requestId');
    }
    final path = routes.privacyErasureRequestTemplate.replaceFirst(
      '{request_id}',
      Uri.encodeComponent(requestId),
    );
    final payload = await client.getJson(path);
    return _erasureRequestFromPayload(payload);
  }

  WorkerPrivacyConsent _privacyConsentFromPayload(
    Map<String, dynamic> payload,
  ) {
    return WorkerPrivacyConsent(
      consentId: _requiredString(payload, 'consent_id'),
      purpose: _requiredString(payload, 'purpose'),
      policyVersion: _requiredString(payload, 'policy_version'),
      consentTextVersion: _requiredString(payload, 'consent_text_version'),
      scope: _requiredStringList(payload, 'scope'),
      recipients: _requiredStringList(payload, 'recipients'),
      status: _requiredString(payload, 'status'),
      effectiveAt: _optionalEpoch(payload, 'effective_at'),
      expiresAt: _optionalEpoch(payload, 'expires_at'),
      revokedAt: _optionalEpoch(payload, 'revoked_at'),
      idempotentReplay: payload['idempotent_replay'] == true,
    );
  }

  WorkerDataErasureRequest _erasureRequestFromPayload(
    Map<String, dynamic> payload,
  ) {
    return WorkerDataErasureRequest(
      requestId: _requiredString(payload, 'request_id'),
      status: _requiredString(payload, 'status'),
      message: _requiredString(payload, 'message'),
      createdAt: _optionalEpoch(payload, 'created_at'),
      idempotentReplay: payload['idempotent_replay'] == true,
    );
  }

  DateTime? _optionalEpoch(Map<String, dynamic> payload, String key) {
    final value = payload[key];
    if (value == null) return null;
    if (value is num) {
      return DateTime.fromMillisecondsSinceEpoch(
        (value * 1000).round(),
        isUtc: true,
      );
    }
    if (value is String) {
      final parsed = DateTime.tryParse(value);
      if (parsed != null) return parsed.toUtc();
    }
    throw WorkerApiException('invalid_field_$key');
  }

  List<String> _requiredStringList(Map<String, dynamic> payload, String key) {
    final value = payload[key];
    if (value is! List || value.any((item) => item is! String)) {
      throw WorkerApiException('invalid_field_$key');
    }
    return value.cast<String>().toList(growable: false);
  }

  bool _requiredBool(Map<String, dynamic> payload, String key) {
    final value = payload[key];
    if (value is! bool) throw WorkerApiException('invalid_field_$key');
    return value;
  }

  String? _optionalString(Map<String, dynamic> payload, String key) {
    final value = payload[key];
    if (value == null) return null;
    if (value is! String) throw WorkerApiException('invalid_field_$key');
    return value;
  }

  String _newIdempotencyKey() {
    final random = Random.secure();
    return List<int>.generate(
      16,
      (_) => random.nextInt(256),
    ).map((byte) => byte.toRadixString(16).padLeft(2, '0')).join();
  }

  String _requiredString(Map<String, dynamic> payload, String key) {
    final value = payload[key];
    if (value is! String || value.trim().isEmpty) {
      throw WorkerApiException('invalid_field_$key');
    }
    return value;
  }
}
