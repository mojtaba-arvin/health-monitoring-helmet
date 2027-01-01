import '../models/worker_models.dart';

abstract interface class WorkerRepository {
  Future<WorkerDeviceSnapshot> loadDeviceSnapshot();

  Future<List<WorkerAlert>> loadAlerts();

  Future<void> acknowledgeLocalAlert(String alertId);

  Future<WorkerAlertEscalation> recordP0Escalation(
    String alertId, {
    required DateTime occurredAtUtc,
    required String recipient,
  });

  Future<SupportRequestResult> requestSupport();

  Future<PairingResult> simulatePairing();

  Future<WorkerPrivacyPreferences> loadPrivacyPreferences();

  Future<WorkerPrivacyPreferences> savePrivacyPreferences(
    WorkerPrivacyPreferences preferences,
  );

  Future<WorkerPrivacySummary> loadPrivacySummary();

  Future<List<WorkerPrivacyConsent>> loadPrivacyConsents();

  Future<WorkerPrivacyConsent> grantOptionalDiagnosticsConsent();

  Future<WorkerPrivacyConsent> revokePrivacyConsent(String consentId);

  Future<WorkerDataErasureRequest> requestDataErasure();

  Future<WorkerDataErasureRequest> loadDataErasureRequest(String requestId);
}
