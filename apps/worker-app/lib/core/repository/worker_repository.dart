import '../models/worker_models.dart';

abstract interface class WorkerRepository {
  Future<WorkerDeviceSnapshot> loadDeviceSnapshot();

  Future<List<WorkerAlert>> loadAlerts();

  Future<void> acknowledgeLocalAlert(String alertId);

  Future<SupportRequestResult> requestSupport();

  Future<PairingResult> simulatePairing();

  Future<WorkerPrivacyPreferences> loadPrivacyPreferences();

  Future<WorkerPrivacyPreferences> savePrivacyPreferences(
    WorkerPrivacyPreferences preferences,
  );
}

