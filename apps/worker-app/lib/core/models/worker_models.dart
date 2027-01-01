enum WorkerDeviceState { ready, setupRequired, degraded, unavailable }

class WorkerDeviceSnapshot {
  const WorkerDeviceSnapshot({
    required this.deviceLabel,
    required this.state,
    required this.detail,
    required this.sourceLabel,
  });

  final String deviceLabel;
  final WorkerDeviceState state;
  final String detail;
  final String sourceLabel;
}

enum WorkerAlertPriority { normal, p0 }

class WorkerAlert {
  const WorkerAlert({
    required this.id,
    required this.title,
    required this.detail,
    required this.sourceLabel,
    this.acknowledged = false,
    this.priority = WorkerAlertPriority.normal,
    this.acknowledgedAtUtc,
  });

  final String id;
  final String title;
  final String detail;
  final String sourceLabel;
  final bool acknowledged;
  final WorkerAlertPriority priority;
  final DateTime? acknowledgedAtUtc;

  WorkerAlert copyWith({bool? acknowledged, DateTime? acknowledgedAtUtc}) =>
      WorkerAlert(
        id: id,
        title: title,
        detail: detail,
        sourceLabel: sourceLabel,
        acknowledged: acknowledged ?? this.acknowledged,
        priority: priority,
        acknowledgedAtUtc: acknowledgedAtUtc ?? this.acknowledgedAtUtc,
      );
}

class WorkerAlertEscalation {
  const WorkerAlertEscalation({
    required this.id,
    required this.alertId,
    required this.recipient,
    required this.occurredAtUtc,
    required this.idempotencyKey,
    required this.status,
    this.simulated = true,
  });

  final String id;
  final String alertId;
  final String recipient;
  final DateTime occurredAtUtc;
  final String idempotencyKey;
  final String status;
  final bool simulated;
}

class SupportRequestResult {
  const SupportRequestResult({
    required this.delivered,
    required this.status,
    required this.message,
  });

  final bool delivered;
  final String status;
  final String message;
}

class PairingResult {
  const PairingResult({
    required this.connected,
    required this.simulated,
    required this.message,
  });

  final bool connected;
  final bool simulated;
  final String message;
}

class WorkerPrivacyPreferences {
  const WorkerPrivacyPreferences({
    this.shareOptionalDiagnostics = false,
    this.persisted = false,
  });

  final bool shareOptionalDiagnostics;
  final bool persisted;

  WorkerPrivacyPreferences copyWith({
    bool? shareOptionalDiagnostics,
    bool? persisted,
  }) => WorkerPrivacyPreferences(
    shareOptionalDiagnostics:
        shareOptionalDiagnostics ?? this.shareOptionalDiagnostics,
    persisted: persisted ?? this.persisted,
  );
}

class WorkerDataRecipient {
  const WorkerDataRecipient({required this.service, required this.scope});

  final String service;
  final String scope;
}

class WorkerPrivacySummary {
  const WorkerPrivacySummary({
    required this.role,
    required this.siteScope,
    required this.deviceScope,
    required this.incidentScope,
    required this.dataRecipients,
    required this.externalRecipients,
    required this.alertOnlyMode,
    required this.humanDataEnabled,
    required this.optionalDiagnosticsConsentStatus,
    required this.optionalDiagnosticsTransmissionAllowed,
    required this.optionalDiagnosticsBlockReason,
    required this.policyVersion,
    required this.consentTextVersion,
    required this.sourceLabel,
    required this.persisted,
  });

  final String role;
  final String siteScope;
  final String deviceScope;
  final String incidentScope;
  final List<WorkerDataRecipient> dataRecipients;
  final List<String> externalRecipients;
  final bool alertOnlyMode;
  final bool humanDataEnabled;
  final String optionalDiagnosticsConsentStatus;
  final bool optionalDiagnosticsTransmissionAllowed;
  final String? optionalDiagnosticsBlockReason;
  final String policyVersion;
  final String consentTextVersion;
  final String sourceLabel;
  final bool persisted;
}

class WorkerPrivacyConsent {
  const WorkerPrivacyConsent({
    required this.consentId,
    required this.purpose,
    required this.policyVersion,
    required this.consentTextVersion,
    required this.scope,
    required this.recipients,
    required this.status,
    this.effectiveAt,
    this.expiresAt,
    this.revokedAt,
    this.idempotentReplay = false,
    this.simulated = false,
  });

  final String consentId;
  final String purpose;
  final String policyVersion;
  final String consentTextVersion;
  final List<String> scope;
  final List<String> recipients;
  final String status;
  final DateTime? effectiveAt;
  final DateTime? expiresAt;
  final DateTime? revokedAt;
  final bool idempotentReplay;
  final bool simulated;

  WorkerPrivacyConsent copyWith({
    String? status,
    DateTime? revokedAt,
    bool? idempotentReplay,
  }) => WorkerPrivacyConsent(
    consentId: consentId,
    purpose: purpose,
    policyVersion: policyVersion,
    consentTextVersion: consentTextVersion,
    scope: scope,
    recipients: recipients,
    status: status ?? this.status,
    effectiveAt: effectiveAt,
    expiresAt: expiresAt,
    revokedAt: revokedAt ?? this.revokedAt,
    idempotentReplay: idempotentReplay ?? this.idempotentReplay,
    simulated: simulated,
  );
}

class WorkerDataErasureRequest {
  const WorkerDataErasureRequest({
    required this.requestId,
    required this.status,
    required this.message,
    this.createdAt,
    this.idempotentReplay = false,
    this.simulated = false,
  });

  final String requestId;
  final String status;
  final String message;
  final DateTime? createdAt;
  final bool idempotentReplay;
  final bool simulated;
}
