import 'package:flutter/material.dart';
import 'package:flutter/semantics.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/app/worker_app.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';

void main() {
  testWidgets('shows separate worker navigation and synthetic status', (
    tester,
  ) async {
    await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
    await tester.pumpAndSettle();

    expect(
      find.text('Demo data · not connected to a physical helmet'),
      findsOneWidget,
    );
    expect(find.text('Your assigned helmet'), findsOneWidget);
    expect(find.text('Setup required'), findsOneWidget);
    expect(find.text('Alerts'), findsOneWidget);
    expect(find.text('SOS'), findsOneWidget);
    expect(find.text('Pairing'), findsOneWidget);
    expect(find.text('Privacy'), findsOneWidget);
    expect(find.text('Missions'), findsNothing);
    expect(find.text('Responder queue'), findsNothing);
  });

  testWidgets(
    'test_sos_demo_clearly_states_that_no_responder_was_notified',
    (tester) async {
      await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
      await tester.pumpAndSettle();

      await tester.tap(find.text('SOS'));
      await tester.pumpAndSettle();
      await tester.longPress(find.byKey(const Key('sos-hold-button')));
      await tester.pumpAndSettle();

      expect(
        find.text(
          'Demo only: no request was sent and no responder was notified.',
        ),
        findsOneWidget,
      );
      expect(find.text('Demo only · not sent'), findsOneWidget);
      expect(find.text('SOS request submitted'), findsNothing);
    },
  );

  testWidgets('pairing is explicitly simulated and does not connect BLE', (
    tester,
  ) async {
    await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Pairing'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Pair assigned helmet'));
    await tester.pumpAndSettle();

    expect(
      find.text('Simulation only: connected to the assigned helmet over BLE.'),
      findsOneWidget,
    );
    expect(find.text('Connected over BLE'), findsOneWidget);
  });

  testWidgets('test_worker_app_receives_simulated_local_alert', (tester) async {
    await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Alerts'));
    await tester.pumpAndSettle();

    expect(find.text('Urgent worker alert'), findsOneWidget);
    expect(find.byIcon(Icons.warning_amber_rounded), findsWidgets);
    expect(find.text("I'm OK · acknowledge alert"), findsOneWidget);
  });

  testWidgets(
    'test_p0_notification_includes_accessible_acknowledgement_action',
    (tester) async {
      final semantics = tester.ensureSemantics();
      await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
      await tester.pumpAndSettle();

      expect(find.text('Urgent worker alert'), findsNothing);
      await tester.tap(find.text('Alerts'));
      await tester.pumpAndSettle();
      expect(find.text('Urgent worker alert'), findsOneWidget);
      final acknowledgementAction = find.text("I'm OK · acknowledge alert");
      expect(acknowledgementAction, findsOneWidget);
      final acknowledgementButton = find.ancestor(
        of: acknowledgementAction,
        matching: find.byType(FilledButton),
      );
      expect(
        tester
            .getSemantics(acknowledgementButton)
            .getSemanticsData()
            .hasAction(SemanticsAction.tap),
        isTrue,
      );
      semantics.dispose();
      await tester.tap(acknowledgementAction);
      await tester.pumpAndSettle();
      expect(find.text('Acknowledge locally'), findsOneWidget);
      await tester.tap(find.text('Acknowledge locally'));
      await tester.pumpAndSettle();

      expect(find.text('Acknowledge locally'), findsNothing);
      expect(find.byIcon(Icons.check_circle_outline), findsNWidgets(2));
    },
  );

  testWidgets('test_phone_network_loss_does_not_clear_helmet_local_alert_state', (
    tester,
  ) async {
    final repository = _OfflineAckRepository();
    await tester.pumpWidget(WorkerApp(repository: repository));
    await tester.pumpAndSettle();

    await tester.tap(find.text('Alerts'));
    await tester.pumpAndSettle();
    await tester.tap(find.text("I'm OK · acknowledge alert"));
    await tester.pumpAndSettle();

    expect(
      find.text(
        'Acknowledgement could not be recorded. The alert remains unacknowledged; follow the site safety procedure.',
      ),
      findsOneWidget,
    );
    final p0Card = find.ancestor(
      of: find.text('P0 · simulated fall alert'),
      matching: find.byType(Card),
    );
    expect(
      find.descendant(of: p0Card, matching: find.text('Acknowledge locally')),
      findsOneWidget,
    );
    final alerts = await repository.loadAlerts();
    expect(
      alerts
          .singleWhere((alert) => alert.id == 'demo-p0-fall-001')
          .acknowledged,
      isFalse,
    );
  });

  testWidgets(
    'privacy navigation explains data recipients and alert-only policy',
    (tester) async {
      await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
      await tester.pumpAndSettle();

      await tester.tap(find.text('Privacy'));
      await tester.pumpAndSettle();

      expect(find.text('Privacy and data sharing'), findsOneWidget);
      expect(find.text('Gateway'), findsOneWidget);
      expect(find.text('Central'), findsOneWidget);
      expect(
        find.text('No external recipients are configured.'),
        findsOneWidget,
      );
      await tester.dragUntilVisible(
        find.text('Alert-only mode is active.'),
        find.byType(ListView).first,
        const Offset(0, -400),
      );
      await tester.pumpAndSettle();
      expect(find.text('Alert-only mode is active.'), findsOneWidget);
      expect(find.text('Record optional diagnostics consent'), findsOneWidget);
      expect(find.byType(SwitchListTile), findsNothing);
    },
  );
}

class _OfflineAckRepository extends DemoWorkerRepository {
  @override
  Future<void> acknowledgeLocalAlert(String alertId) async {
    throw StateError('simulated network loss');
  }
}
