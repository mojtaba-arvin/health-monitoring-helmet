import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/models/worker_models.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';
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
  test(
    'test_unacknowledged_p0_escalates_at_exact_30_second_monotonic_boundary',
    () {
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
    },
  );

  test('test_acknowledgement_before_deadline_cancels_pending_escalation', () {
    var elapsed = Duration.zero;
    final tracker = LocalAlertEscalationTracker(elapsed: () => elapsed);
    final alert = _p0();
    tracker.observe([alert]);
    elapsed = const Duration(seconds: 29);

    expect(tracker.dueAlertIds([alert.copyWith(acknowledged: true)]), isEmpty);
    elapsed = const Duration(seconds: 31);
    expect(tracker.dueAlertIds([alert.copyWith(acknowledged: true)]), isEmpty);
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

  test(
    'test_demo_p0_escalation_is_idempotent_and_never_claims_delivery',
    () async {
      final repository = DemoWorkerRepository();
      final alerts = await repository.loadAlerts();
      final p0 = alerts.singleWhere(
        (alert) => alert.priority == WorkerAlertPriority.p0,
      );

      final first = await repository.recordP0Escalation(
        p0.id,
        occurredAtUtc: DateTime.utc(2027, 1, 1, 12),
      );
      final replay = await repository.recordP0Escalation(
        p0.id,
        occurredAtUtc: DateTime.utc(2027, 1, 1, 12, 1),
      );

      expect(first.idempotencyKey, 'p0-escalation:${p0.id}');
      expect(replay.id, first.id);
      expect(replay.occurredAtUtc, first.occurredAtUtc);
      expect(first.recipient, 'site_safety_manager');
      expect(first.status, 'demo_not_sent');
      expect(first.simulated, isTrue);
    },
  );

  test('test_acknowledged_p0_cannot_be_escalated', () async {
    final repository = DemoWorkerRepository();
    final alerts = await repository.loadAlerts();
    final p0 = alerts.singleWhere(
      (alert) => alert.priority == WorkerAlertPriority.p0,
    );
    await repository.acknowledgeLocalAlert(p0.id);

    await expectLater(
      repository.recordP0Escalation(
        p0.id,
        occurredAtUtc: DateTime.utc(2027, 1, 1, 12),
      ),
      throwsA(isA<StateError>()),
    );
    final updated = (await repository.loadAlerts()).singleWhere(
      (alert) => alert.id == p0.id,
    );
    expect(updated.acknowledged, isTrue);
    expect(updated.acknowledgedAtUtc, isNotNull);
  });

  test('test_failed_escalation_remains_due_until_successful_recording', () {
    var elapsed = Duration.zero;
    final tracker = LocalAlertEscalationTracker(elapsed: () => elapsed);
    final alert = _p0();
    tracker.observe([alert]);
    elapsed = const Duration(seconds: 30);

    // A failed persistence attempt must not mark the alert as complete.
    expect(tracker.dueAlertIds([alert]), ['synthetic-p0-1']);
    expect(tracker.dueAlertIds([alert]), ['synthetic-p0-1']);

    // The successful retry is the only transition that suppresses retries.
    tracker.markRecorded('synthetic-p0-1');
    expect(tracker.dueAlertIds([alert]), isEmpty);
  });
}
