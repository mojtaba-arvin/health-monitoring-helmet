import '../models/worker_models.dart';
import 'worker_repository.dart';

class DemoWorkerRepository implements WorkerRepository {
  DemoWorkerRepository()
      : _alerts = [
          const WorkerAlert(
            id: 'demo-connectivity-001',
            title: 'Connection needs attention',
            detail:
                'This synthetic alert demonstrates the local acknowledgement flow.',
            sourceLabel: 'Synthetic demo event',
          ),
        ];

  final List<WorkerAlert> _alerts;
  WorkerPrivacyPreferences _preferences =
      const WorkerPrivacyPreferences();

  @override
  Future<WorkerDeviceSnapshot> loadDeviceSnapshot() async {
    return const WorkerDeviceSnapshot(
      deviceLabel: 'Demo helmet',
      state: WorkerDeviceState.setupRequired,
      detail: 'No physical helmet is connected in this demo.',
      sourceLabel: 'Synthetic fixture · not live device data',
    );
  }

  @override
  Future<List<WorkerAlert>> loadAlerts() async {
    return List<WorkerAlert>.unmodifiable(_alerts);
  }

  @override
  Future<void> acknowledgeLocalAlert(String alertId) async {
    final index = _alerts.indexWhere((alert) => alert.id == alertId);
    if (index < 0) {
      throw ArgumentError.value(alertId, 'alertId', 'Unknown local alert');
    }
    _alerts[index] = _alerts[index].copyWith(acknowledged: true);
  }

  @override
  Future<SupportRequestResult> requestSupport() async {
    return const SupportRequestResult(
      delivered: false,
      status: 'demo_not_sent',
      message:
          'Demo only: no request was sent and no responder was notified.',
    );
  }

  @override
  Future<PairingResult> simulatePairing() async {
    return const PairingResult(
      connected: false,
      simulated: true,
      message: 'Simulation only. No Bluetooth connection was attempted.',
    );
  }

  @override
  Future<WorkerPrivacyPreferences> loadPrivacyPreferences() async {
    return _preferences;
  }

  @override
  Future<WorkerPrivacyPreferences> savePrivacyPreferences(
    WorkerPrivacyPreferences preferences,
  ) async {
    _preferences = preferences;
    return _preferences;
  }
}
