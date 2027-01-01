/// Platform-aware presentation policy for urgent Worker App alerts.
///
/// This is a decision contract, not a native notification implementation. The
/// platform adapter must apply the returned settings and report the OS state;
/// it must never try to bypass notification permission, Focus, or Do Not Disturb.
enum WorkerNotificationPlatform { android, ios }

enum WorkerNotificationPermission {
  granted,
  provisional,
  denied,
  notDetermined,
}

enum WorkerFocusRestriction { none, focus, doNotDisturb }

enum WorkerAppLifecycleState { foreground, background, terminated }

class WorkerUrgentNotificationPreferences {
  const WorkerUrgentNotificationPreferences({
    this.soundEnabled = true,
    this.vibrationEnabled = true,
  });

  final bool soundEnabled;
  final bool vibrationEnabled;
}

class WorkerUrgentNotificationContext {
  const WorkerUrgentNotificationContext({
    required this.platform,
    required this.permission,
    this.focusRestriction = WorkerFocusRestriction.none,
    this.appLifecycle = WorkerAppLifecycleState.foreground,
    this.deviceOnline = true,
    this.fullScreenIntentAuthorized = false,
    this.preferences = const WorkerUrgentNotificationPreferences(),
  });

  final WorkerNotificationPlatform platform;
  final WorkerNotificationPermission permission;
  final WorkerFocusRestriction focusRestriction;
  final WorkerAppLifecycleState appLifecycle;
  final bool deviceOnline;
  final bool fullScreenIntentAuthorized;
  final WorkerUrgentNotificationPreferences preferences;
}

class WorkerUrgentNotificationDecision {
  const WorkerUrgentNotificationDecision({
    required this.notificationChannelId,
    required this.notificationCategoryIdentifier,
    required this.postSystemNotification,
    required this.highPriority,
    required this.fullScreenIntent,
    required this.playSound,
    required this.vibrate,
    required this.showInAppAlert,
    required this.acknowledgementAvailable,
    required this.preserveLocalAlert,
    required this.remoteDeliveryClaimed,
    required this.explanation,
  });

  final String? notificationChannelId;
  final String? notificationCategoryIdentifier;
  final bool postSystemNotification;
  final bool highPriority;
  final bool fullScreenIntent;
  final bool playSound;
  final bool vibrate;
  final bool showInAppAlert;
  final bool acknowledgementAvailable;
  final bool preserveLocalAlert;
  final bool remoteDeliveryClaimed;
  final String explanation;
}

class WorkerUrgentNotificationPolicy {
  const WorkerUrgentNotificationPolicy();

  static const androidUrgentChannelId = 'worker_urgent_p0';
  static const iosUrgentCategoryIdentifier = 'WORKER_URGENT_P0';

  WorkerUrgentNotificationDecision evaluate(
    WorkerUrgentNotificationContext context,
  ) {
    final permissionGranted =
        context.permission == WorkerNotificationPermission.granted;
    final permissionProvisional =
        context.permission == WorkerNotificationPermission.provisional;
    final processCanPost =
        context.appLifecycle != WorkerAppLifecycleState.terminated;
    final canPost =
        (permissionGranted || permissionProvisional) && processCanPost;
    final focusActive = context.focusRestriction != WorkerFocusRestriction.none;
    final fullScreen =
        context.platform == WorkerNotificationPlatform.android &&
        permissionGranted &&
        context.fullScreenIntentAuthorized &&
        !focusActive &&
        context.appLifecycle != WorkerAppLifecycleState.terminated;

    var explanation = switch (context.permission) {
      WorkerNotificationPermission.denied =>
        'System notifications are disabled. The alert remains available in the app.',
      WorkerNotificationPermission.notDetermined =>
        'Notification permission has not been requested. The alert remains available in the app.',
      WorkerNotificationPermission.provisional =>
        'Notifications are provisional and may be delivered quietly by the operating system.',
      WorkerNotificationPermission.granted when focusActive =>
        'The operating system Focus or Do Not Disturb setting may silence or defer this alert. It cannot be bypassed.',
      WorkerNotificationPermission.granted
          when context.platform == WorkerNotificationPlatform.android &&
              !context.fullScreenIntentAuthorized =>
        'High-priority notification is allowed; full-screen presentation is not authorized.',
      WorkerNotificationPermission.granted =>
        'Urgent notification presentation follows the operating-system settings.',
    };

    if (context.appLifecycle == WorkerAppLifecycleState.terminated) {
      explanation =
          'The app process is not running. This policy cannot post a new runtime notification; previously scheduled system notifications remain OS-managed.';
    } else if (context.appLifecycle == WorkerAppLifecycleState.background &&
        canPost) {
      explanation =
          '$explanation The app is backgrounded; use the permitted system notification.';
    }
    if (!context.deviceOnline) {
      explanation =
          '$explanation Network is unavailable; local alert state is preserved and no remote delivery is claimed.';
    }

    return WorkerUrgentNotificationDecision(
      notificationChannelId:
          context.platform == WorkerNotificationPlatform.android && canPost
          ? androidUrgentChannelId
          : null,
      notificationCategoryIdentifier:
          context.platform == WorkerNotificationPlatform.ios && canPost
          ? iosUrgentCategoryIdentifier
          : null,
      postSystemNotification: canPost,
      highPriority: canPost,
      fullScreenIntent: fullScreen,
      playSound:
          canPost &&
          permissionGranted &&
          context.preferences.soundEnabled &&
          !focusActive,
      vibrate:
          canPost &&
          permissionGranted &&
          context.preferences.vibrationEnabled &&
          !focusActive,
      showInAppAlert:
          context.appLifecycle == WorkerAppLifecycleState.foreground,
      acknowledgementAvailable: true,
      preserveLocalAlert: true,
      remoteDeliveryClaimed: false,
      explanation: explanation,
    );
  }
}
