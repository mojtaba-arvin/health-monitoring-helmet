import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/models/worker_models.dart';
import 'package:workerapp/features/alerts/local_alert_escalation.dart';

WorkerAlert _p0({bool acknowledged = false}) => WorkerAlert(
  id: 'synthetic-p0-1',
  title: 'Synthetic P0 alert',
  detail: 'Fixture only',
  sourceLabel: 'Synthetic fixture',
  priority: WorkerAlertPriority.p0,
  acknowledged: acknowledged,
);

void main() {
  test('test_unacknowledged_p0_escalates_at_exact_30_second_monotonic_boundary', () {
    var elapsed = Duration.zero;
    final tracker = LocalAlertEscalationTracker(elapsed: () => elapsed);
    final alert = _p0();
    tracker.observe([alert]);

    expect(tracker.dueAlertIds([alert]), isEmpty);
    elapsed = const Duration(seconds: 29);
    expect(tracker.dueAlertIds([alert]), isEmpty);
    elapsed = const Duration(seconds: 30);
    expect(tracker.dueAlertIds([alert]), ['synthetic-p0-1']);
    tracker.markRecorded('synthetic-p0-1');
    elapsed = const Duration(minutes: 2);
    expect(tracker.dueAlertIds([alert]), isEmpty);
  });

  test('test_acknowledgement_before_deadline_cancels_pending_escalation', () {
    var elapsed = Duration.zero;
    final tracker = LocalAlertEscalationTracker(elapsed: () => elapsed);
    final alert = _p0();
    tracker.observe([alert]);
    elapsed = const Duration(seconds: 29);

    expect(
      tracker.dueAlertIds([alert.copyWith(acknowledged: true)]),
      isEmpty,
    );
    elapsed = const Duration(seconds: 31);
    expect(
      tracker.dueAlertIds([alert.copyWith(acknowledged: true)]),
      isEmpty,
    );
  });

  test('test_normal_alerts_never_enter_p0_escalation_path', () {
    var elapsed = Duration.zero;
    final tracker = LocalAlertEscalationTracker(elapsed: () => elapsed);
    const alert = WorkerAlert(
      id: 'normal-1',
      title: 'Connectivity',
      detail: 'Synthetic',
      sourceLabel: 'Fixture',
    );
    tracker.observe([alert]);
    elapsed = const Duration(minutes: 5);
    expect(tracker.dueAlertIds([alert]), isEmpty);
  });
}
