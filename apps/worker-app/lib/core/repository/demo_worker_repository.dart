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
        const WorkerAlert(
          id: 'demo-p0-fall-001',
          title: 'P0 · simulated fall alert',
          detail:
              'Synthetic P0 fixture for the local acknowledgement and escalation workflow. This is not a detected real fall.',
          sourceLabel: 'SIMULATED · synthetic fixture only',
          priority: WorkerAlertPriority.p0,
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
  final Map<String, WorkerAlertEscalation> _escalations = {};
  final WorkerDevicePairingController _pairingController;
  WorkerPrivacyPreferences _preferences = const WorkerPrivacyPreferences();
  final List<WorkerPrivacyConsent> _privacyConsents = [];
  PairingResult? _pairingResult;
  WorkerDataErasureRequest? _lastErasureRequest;
  int _demoConsentCounter = 0;
  int _demoErasureCounter = 0;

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
  Future<List<WorkerAlert>> loadAlerts() async =>
      List<WorkerAlert>.unmodifiable(_alerts);

  @override
  Future<void> acknowledgeLocalAlert(String alertId) async {
    final index = _alerts.indexWhere((alert) => alert.id == alertId);
    if (index < 0) {
      throw ArgumentError.value(alertId, 'alertId', 'Unknown local alert');
    }
    final alert = _alerts[index];
    if (!alert.acknowledged) {
      _alerts[index] = alert.copyWith(
        acknowledged: true,
        acknowledgedAtUtc: DateTime.now().toUtc(),
      );
    }
  }

  @override
  Future<WorkerAlertEscalation> recordP0Escalation(
    String alertId, {
    required DateTime occurredAtUtc,
    required String recipient,
  }) async {
    final existing = _escalations[alertId];
    if (existing != null) return existing;
    final index = _alerts.indexWhere((item) => item.id == alertId);
    if (index < 0 || _alerts[index].priority != WorkerAlertPriority.p0) {
      throw ArgumentError.value(alertId, 'alertId', 'Unknown P0 alert');
    }
    if (_alerts[index].acknowledged) {
      throw StateError('Acknowledged alerts cannot be escalated.');
    }
    final event = WorkerAlertEscalation(
      id: 'demo-escalation-$alertId',
      alertId: alertId,
      recipient: recipient,
      occurredAtUtc: occurredAtUtc.toUtc(),
      idempotencyKey: 'p0-escalation:$alertId',
      status: 'demo_not_sent',
    );
    _escalations[alertId] = event;
    return event;
  }

  @override
  Future<SupportRequestResult> requestSupport() async =>
      const SupportRequestResult(
        delivered: false,
        status: 'demo_not_sent',
        message:
            'Demo only: no request was sent and no responder was notified.',
      );

  @override
  Future<PairingResult> simulatePairing() async {
    final result = await _pairingController.pairAssignedDevice();
    _pairingResult = result;
    return result;
  }

  @override
  Future<WorkerPrivacyPreferences> loadPrivacyPreferences() async =>
      _preferences;

  @override
  Future<WorkerPrivacyPreferences> savePrivacyPreferences(
    WorkerPrivacyPreferences preferences,
  ) async {
    _preferences = preferences;
    return _preferences;
  }

  @override
  Future<WorkerPrivacySummary> loadPrivacySummary() async {
    final latest = _privacyConsents.isEmpty ? null : _privacyConsents.last;
    return WorkerPrivacySummary(
      role: 'worker',
      siteScope: 'One assigned site only',
      deviceScope: 'One assigned helmet only',
      incidentScope:
          'Assigned-device alerts only; no responder incident queue or incident transitions',
      dataRecipients: const [
        WorkerDataRecipient(
          service: 'gateway',
          scope: 'Minimized operational alerts and metadata only',
        ),
        WorkerDataRecipient(
          service: 'central',
          scope:
              'Assigned-device status, alerts, acknowledgements, and worker requests',
        ),
      ],
      externalRecipients: const [],
      alertOnlyMode: true,
      humanDataEnabled: false,
      optionalDiagnosticsConsentStatus: latest?.status ?? 'not_recorded',
      optionalDiagnosticsTransmissionAllowed: false,
      optionalDiagnosticsBlockReason: 'ALERT_ONLY_MODE',
      policyVersion: 'demo-policy-v1',
      consentTextVersion: 'worker-privacy-v1',
      sourceLabel:
          'Synthetic demo policy; no account or external service contacted.',
      persisted: false,
    );
  }

  @override
  Future<List<WorkerPrivacyConsent>> loadPrivacyConsents() async =>
      List<WorkerPrivacyConsent>.unmodifiable(_privacyConsents);

  @override
  Future<WorkerPrivacyConsent> grantOptionalDiagnosticsConsent() async {
    for (final consent in _privacyConsents.reversed) {
      if (consent.purpose == 'optional_diagnostics' &&
          consent.status == 'active') {
        return consent.copyWith(idempotentReplay: true);
      }
    }
    _demoConsentCounter += 1;
    final id = _demoConsentCounter.toRadixString(16).padLeft(32, '0');
    final consent = WorkerPrivacyConsent(
      consentId: 'consent_$id',
      purpose: 'optional_diagnostics',
      policyVersion: 'demo-policy-v1',
      consentTextVersion: 'worker-privacy-v1',
      scope: const ['assigned_device_optional_diagnostics'],
      recipients: const ['central'],
      status: 'active',
      simulated: true,
    );
    _privacyConsents.add(consent);
    return consent;
  }

  @override
  Future<WorkerPrivacyConsent> revokePrivacyConsent(String consentId) async {
    final index = _privacyConsents.indexWhere(
      (consent) => consent.consentId == consentId,
    );
    if (index < 0) {
      throw ArgumentError.value(consentId, 'consentId', 'Unknown demo consent');
    }
    final revoked = _privacyConsents[index].copyWith(
      status: 'revoked',
      revokedAt: DateTime.now().toUtc(),
    );
    _privacyConsents[index] = revoked;
    return revoked;
  }

  @override
  Future<WorkerDataErasureRequest> requestDataErasure() async {
    _demoErasureCounter += 1;
    final id = _demoErasureCounter.toRadixString(16).padLeft(32, '0');
    final request = WorkerDataErasureRequest(
      requestId: 'wdreq_$id',
      status: 'pending_review',
      message:
          'Demo only: no request was sent and no data was deleted. A live request would await privacy-operator review.',
      simulated: true,
    );
    _lastErasureRequest = request;
    return request;
  }

  @override
  Future<WorkerDataErasureRequest> loadDataErasureRequest(
    String requestId,
  ) async {
    final request = _lastErasureRequest;
    if (request == null || request.requestId != requestId) {
      throw ArgumentError.value(requestId, 'requestId', 'Unknown demo request');
    }
    return request;
  }
}
