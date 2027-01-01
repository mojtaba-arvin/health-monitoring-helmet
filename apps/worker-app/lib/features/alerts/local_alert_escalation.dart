import '../../core/models/worker_models.dart';

/// Measures the P0 acknowledgement window using a monotonic elapsed clock.
/// The default is 30 seconds from first presentation in this app process.
class LocalAlertEscalationTracker {
  LocalAlertEscalationTracker({
    required Duration Function() elapsed,
    this.delay = const Duration(seconds: 30),
  }) : _elapsed = elapsed;

  static const defaultDelay = Duration(seconds: 30);

  final Duration Function() _elapsed;
  final Duration delay;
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
