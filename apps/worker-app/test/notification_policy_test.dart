import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/features/alerts/notification_policy.dart';

void main() {
  const policy = WorkerUrgentNotificationPolicy();

  test('test_p0_alert_uses_configured_high_priority_notification_channel', () {
    final decision = policy.evaluate(
      const WorkerUrgentNotificationContext(
        platform: WorkerNotificationPlatform.android,
        permission: WorkerNotificationPermission.granted,
        fullScreenIntentAuthorized: true,
      ),
    );

    expect(decision.postSystemNotification, isTrue);
    expect(decision.notificationChannelId, 'worker_urgent_p0');
    expect(decision.notificationCategoryIdentifier, isNull);
    expect(decision.highPriority, isTrue);
    expect(decision.fullScreenIntent, isTrue);
    expect(decision.showInAppAlert, isTrue);
    expect(decision.acknowledgementAvailable, isTrue);
  });

  test(
    'test_sound_and_vibration_respect_platform_permissions_and_user_settings',
    () {
      final disabledPreferences = policy.evaluate(
        const WorkerUrgentNotificationContext(
          platform: WorkerNotificationPlatform.android,
          permission: WorkerNotificationPermission.granted,
          preferences: WorkerUrgentNotificationPreferences(
            soundEnabled: false,
            vibrationEnabled: true,
          ),
        ),
      );
      expect(disabledPreferences.playSound, isFalse);
      expect(disabledPreferences.vibrate, isTrue);

      final denied = policy.evaluate(
        const WorkerUrgentNotificationContext(
          platform: WorkerNotificationPlatform.android,
          permission: WorkerNotificationPermission.denied,
        ),
      );
      expect(denied.playSound, isFalse);
      expect(denied.vibrate, isFalse);
      expect(denied.postSystemNotification, isFalse);
    },
  );

  test(
    'test_dnd_or_focus_restrictions_are_reported_honestly_without_bypass_claims',
    () {
      for (final restriction in WorkerFocusRestriction.values) {
        if (restriction == WorkerFocusRestriction.none) continue;
        final decision = policy.evaluate(
          WorkerUrgentNotificationContext(
            platform: WorkerNotificationPlatform.android,
            permission: WorkerNotificationPermission.granted,
            focusRestriction: restriction,
            fullScreenIntentAuthorized: true,
          ),
        );

        expect(decision.postSystemNotification, isTrue);
        expect(decision.fullScreenIntent, isFalse);
        expect(decision.playSound, isFalse);
        expect(decision.vibrate, isFalse);
        expect(decision.explanation, contains('cannot be bypassed'));
        expect(decision.showInAppAlert, isTrue);
      }
    },
  );

  test('test_acknowledgement_is_accessible_idempotent_and_auditable', () {
    final decision = policy.evaluate(
      const WorkerUrgentNotificationContext(
        platform: WorkerNotificationPlatform.ios,
        permission: WorkerNotificationPermission.granted,
      ),
    );

    // The policy preserves the accessible action; repository tests verify
    // idempotent persistence and the existing alert audit record.
    expect(decision.acknowledgementAvailable, isTrue);
    expect(decision.showInAppAlert, isTrue);
    expect(decision.preserveLocalAlert, isTrue);
  });

  test('test_phone_notification_failure_does_not_clear_helmet_local_alert', () {
    for (final permission in [
      WorkerNotificationPermission.denied,
      WorkerNotificationPermission.notDetermined,
    ]) {
      final decision = policy.evaluate(
        WorkerUrgentNotificationContext(
          platform: WorkerNotificationPlatform.ios,
          permission: permission,
        ),
      );

      expect(decision.postSystemNotification, isFalse);
      expect(decision.showInAppAlert, isTrue);
      expect(decision.acknowledgementAvailable, isTrue);
      expect(decision.preserveLocalAlert, isTrue);
    }
  });

  test(
    'iOS uses permitted notifications but never claims Android full screen',
    () {
      final decision = policy.evaluate(
        const WorkerUrgentNotificationContext(
          platform: WorkerNotificationPlatform.ios,
          permission: WorkerNotificationPermission.granted,
          fullScreenIntentAuthorized: true,
        ),
      );

      expect(decision.postSystemNotification, isTrue);
      expect(decision.notificationChannelId, isNull);
      expect(decision.notificationCategoryIdentifier, 'WORKER_URGENT_P0');
      expect(decision.highPriority, isTrue);
      expect(decision.fullScreenIntent, isFalse);
    },
  );

  test('provisional iOS authorization is treated as potentially quiet', () {
    final decision = policy.evaluate(
      const WorkerUrgentNotificationContext(
        platform: WorkerNotificationPlatform.ios,
        permission: WorkerNotificationPermission.provisional,
      ),
    );

    expect(decision.postSystemNotification, isTrue);
    expect(decision.playSound, isFalse);
    expect(decision.vibrate, isFalse);
    expect(decision.explanation, contains('quietly'));
  });

  test('background app uses system notification instead of in-app overlay', () {
    final decision = policy.evaluate(
      const WorkerUrgentNotificationContext(
        platform: WorkerNotificationPlatform.android,
        permission: WorkerNotificationPermission.granted,
        appLifecycle: WorkerAppLifecycleState.background,
      ),
    );

    expect(decision.postSystemNotification, isTrue);
    expect(decision.showInAppAlert, isFalse);
    expect(decision.notificationChannelId, 'worker_urgent_p0');
    expect(decision.acknowledgementAvailable, isTrue);
    expect(decision.explanation, contains('backgrounded'));
  });

  test('terminated app does not claim it can post a runtime notification', () {
    final decision = policy.evaluate(
      const WorkerUrgentNotificationContext(
        platform: WorkerNotificationPlatform.ios,
        permission: WorkerNotificationPermission.granted,
        appLifecycle: WorkerAppLifecycleState.terminated,
      ),
    );

    expect(decision.postSystemNotification, isFalse);
    expect(decision.showInAppAlert, isFalse);
    expect(decision.preserveLocalAlert, isTrue);
    expect(decision.playSound, isFalse);
    expect(decision.vibrate, isFalse);
    expect(decision.explanation, contains('not running'));
  });

  test(
    'offline device preserves local alert without claiming remote delivery',
    () {
      final decision = policy.evaluate(
        const WorkerUrgentNotificationContext(
          platform: WorkerNotificationPlatform.android,
          permission: WorkerNotificationPermission.granted,
          deviceOnline: false,
        ),
      );

      expect(decision.postSystemNotification, isTrue);
      expect(decision.preserveLocalAlert, isTrue);
      expect(decision.remoteDeliveryClaimed, isFalse);
      expect(decision.explanation, contains('Network is unavailable'));
    },
  );
}
