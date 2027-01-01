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
    'test_unacknowledged_p0_escalates_to_safety_manager_after_default_30_seconds',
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

  test(
    'test_acknowledgement_before_deadline_cancels_escalation_idempotently',
    () {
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
    },
  );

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
        recipient: LocalAlertEscalationPolicy.defaultRecipient,
      );
      final replay = await repository.recordP0Escalation(
        p0.id,
        occurredAtUtc: DateTime.utc(2027, 1, 1, 12, 1),
        recipient: LocalAlertEscalationPolicy.defaultRecipient,
      );

      expect(first.idempotencyKey, 'p0-escalation:${p0.id}');
      expect(replay.id, first.id);
      expect(replay.occurredAtUtc, first.occurredAtUtc);
      expect(first.recipient, 'site_safety_manager');
      expect(first.status, 'demo_not_sent');
      expect(first.simulated, isTrue);
    },
  );

  test(
    'test_reordered_acknowledgement_before_escalation_does_not_emit_event',
    () async {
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
          recipient: LocalAlertEscalationPolicy.defaultRecipient,
        ),
        throwsA(isA<StateError>()),
      );
      final updated = (await repository.loadAlerts()).singleWhere(
        (alert) => alert.id == p0.id,
      );
      expect(updated.acknowledged, isTrue);
      expect(updated.acknowledgedAtUtc, isNotNull);
    },
  );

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

  test(
    'test_escalation_delay_and_destination_are_policy_configured_and_auditable',
    () {
      var elapsed = Duration.zero;
      const policy = LocalAlertEscalationPolicy(
        acknowledgementWindow: Duration(seconds: 45),
        recipient: 'site_safety_manager',
      );
      final tracker = LocalAlertEscalationTracker(
        elapsed: () => elapsed,
        policy: policy,
      );
      final alert = _p0();
      tracker.observe([alert]);

      elapsed = const Duration(seconds: 44);
      expect(tracker.dueAlertIds([alert]), isEmpty);
      elapsed = const Duration(seconds: 45);
      expect(tracker.dueAlertIds([alert]), ['synthetic-p0-1']);
      expect(policy.recipient, 'site_safety_manager');
    },
  );

  test('test_invalid_policy_cannot_disable_p0_escalation', () {
    expect(
      () => LocalAlertEscalationTracker(
        elapsed: () => Duration.zero,
        policy: const LocalAlertEscalationPolicy(
          acknowledgementWindow: Duration.zero,
        ),
      ),
      throwsArgumentError,
    );
    expect(
      () => LocalAlertEscalationTracker(
        elapsed: () => Duration.zero,
        policy: const LocalAlertEscalationPolicy(recipient: '   '),
      ),
      throwsArgumentError,
    );
  });

  test('test_worker_response_is_timestamped_and_idempotent', () async {
    final repository = DemoWorkerRepository();
    final p0 = (await repository.loadAlerts()).singleWhere(
      (alert) => alert.priority == WorkerAlertPriority.p0,
    );

    await repository.acknowledgeLocalAlert(p0.id);
    final first = (await repository.loadAlerts()).singleWhere(
      (alert) => alert.id == p0.id,
    );
    await repository.acknowledgeLocalAlert(p0.id);
    final replay = (await repository.loadAlerts()).singleWhere(
      (alert) => alert.id == p0.id,
    );

    expect(first.acknowledged, isTrue);
    expect(first.acknowledgedAtUtc, isNotNull);
    expect(replay.acknowledgedAtUtc, first.acknowledgedAtUtc);
  });

  test(
    'test_late_acknowledgement_does_not_retract_recorded_escalation',
    () async {
      final repository = DemoWorkerRepository();
      final p0 = (await repository.loadAlerts()).singleWhere(
        (alert) => alert.priority == WorkerAlertPriority.p0,
      );
      final event = await repository.recordP0Escalation(
        p0.id,
        occurredAtUtc: DateTime.utc(2027, 1, 1, 12),
        recipient: LocalAlertEscalationPolicy.defaultRecipient,
      );

      await repository.acknowledgeLocalAlert(p0.id);
      final replay = await repository.recordP0Escalation(
        p0.id,
        occurredAtUtc: DateTime.utc(2027, 1, 1, 12, 1),
        recipient: LocalAlertEscalationPolicy.defaultRecipient,
      );

      expect(replay.id, event.id);
      expect(replay.occurredAtUtc, event.occurredAtUtc);
      expect(replay.recipient, 'site_safety_manager');
      expect(
        (await repository.loadAlerts())
            .singleWhere((alert) => alert.id == p0.id)
            .acknowledged,
        isTrue,
      );
    },
  );
}
