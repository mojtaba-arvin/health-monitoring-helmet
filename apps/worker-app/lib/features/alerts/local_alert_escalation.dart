import '../../core/models/worker_models.dart';

/// Policy for the phone-side P0 acknowledgement and escalation window.
class LocalAlertEscalationPolicy {
  const LocalAlertEscalationPolicy({
    this.acknowledgementWindow = const Duration(seconds: 30),
    this.recipient = 'site_safety_manager',
  });

  static const defaultAcknowledgementWindow = Duration(seconds: 30);
  static const defaultRecipient = 'site_safety_manager';

  final Duration acknowledgementWindow;
  final String recipient;
}

/// Measures the P0 acknowledgement window using a monotonic elapsed clock.
class LocalAlertEscalationTracker {
  LocalAlertEscalationTracker({
    required Duration Function() elapsed,
    this.policy = const LocalAlertEscalationPolicy(),
  }) : _elapsed = elapsed {
    if (policy.acknowledgementWindow <= Duration.zero ||
        policy.recipient.trim().isEmpty) {
      throw ArgumentError(
        'P0 escalation policy must have a positive delay and recipient.',
      );
    }
  }

  final Duration Function() _elapsed;
  final LocalAlertEscalationPolicy policy;
  Duration get delay => policy.acknowledgementWindow;
  final Map<String, Duration> _presentedAt = {};
  final Set<String> _recorded = {};

  void observe(List<WorkerAlert> alerts) {
    final now = _elapsed();
    for (final alert in alerts) {
      if (alert.priority == WorkerAlertPriority.p0) {
        _presentedAt.putIfAbsent(alert.id, () => now);
      }
    }
  }

  List<String> dueAlertIds(List<WorkerAlert> alerts) {
    final now = _elapsed();
    return [
      for (final alert in alerts)
        if (alert.priority == WorkerAlertPriority.p0 &&
            !alert.acknowledged &&
            !_recorded.contains(alert.id) &&
            _presentedAt.containsKey(alert.id) &&
            now - _presentedAt[alert.id]! >= delay)
          alert.id,
    ];
  }

  void markRecorded(String alertId) {
    _recorded.add(alertId);
  }
}
