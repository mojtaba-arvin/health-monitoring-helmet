import '../../features/device_pairing/device_identity_store.dart';
import '../../features/device_pairing/device_pairing_controller.dart';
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
      ],
      _pairingController = WorkerDevicePairingController(
        authorizationProvider: const DemoWorkerPairingAuthorizationProvider(),
        ble: const SimulatedBlePairingAdapter(
          availableDeviceIds: {'demo-helmet-01'},
        ),
        gateway: const UnavailablePairingTransportAdapter(
          message: 'Gateway networking is disabled in demo mode.',
        ),
        identityStore: InMemoryDeviceIdentityStore(),
      );

  final List<WorkerAlert> _alerts;
  final WorkerDevicePairingController _pairingController;
  WorkerPrivacyPreferences _preferences = const WorkerPrivacyPreferences();
  PairingResult? _pairingResult;

  @override
  Future<WorkerDeviceSnapshot> loadDeviceSnapshot() async {
    final paired = _pairingResult?.connected ?? false;
    return WorkerDeviceSnapshot(
      deviceLabel: 'Demo helmet',
      state: paired ? WorkerDeviceState.ready : WorkerDeviceState.setupRequired,
      detail: paired
          ? 'Simulated BLE pairing is active; no physical helmet is connected. No Bluetooth connection was attempted.'
          : 'No physical helmet is connected in this demo. No Bluetooth connection was attempted.',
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
      message: 'Demo only: no request was sent and no responder was notified.',
    );
  }

  @override
  Future<PairingResult> simulatePairing() async {
    final result = await _pairingController.pairAssignedDevice();
    _pairingResult = result;
    return result;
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
