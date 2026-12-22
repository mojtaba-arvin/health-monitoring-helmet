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

class WorkerAlert {
  const WorkerAlert({
    required this.id,
    required this.title,
    required this.detail,
    required this.sourceLabel,
    this.acknowledged = false,
  });

  final String id;
  final String title;
  final String detail;
  final String sourceLabel;
  final bool acknowledged;

  WorkerAlert copyWith({bool? acknowledged}) {
    return WorkerAlert(
      id: id,
      title: title,
      detail: detail,
      sourceLabel: sourceLabel,
      acknowledged: acknowledged ?? this.acknowledged,
    );
  }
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
  }) {
    return WorkerPrivacyPreferences(
      shareOptionalDiagnostics:
          shareOptionalDiagnostics ?? this.shareOptionalDiagnostics,
      persisted: persisted ?? this.persisted,
    );
  }
}

