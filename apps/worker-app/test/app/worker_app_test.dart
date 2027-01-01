import 'package:flutter/material.dart';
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

  testWidgets('SOS demo clearly states that no responder was notified', (
    tester,
  ) async {
    await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
    await tester.pumpAndSettle();

    await tester.tap(find.text('SOS'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Request help (demo)'));
    await tester.pumpAndSettle();

    expect(
      find.text(
        'Demo only: no request was sent and no responder was notified.',
      ),
      findsOneWidget,
    );
  });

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

  testWidgets('worker acknowledges an alert locally only', (tester) async {
    await tester.pumpWidget(WorkerApp(repository: DemoWorkerRepository()));
    await tester.pumpAndSettle();

    expect(find.text('Urgent worker alert'), findsNothing);
    await tester.tap(find.text('Alerts'));
    await tester.pumpAndSettle();
    expect(find.text('Urgent worker alert'), findsOneWidget);
    await tester.tap(find.text("I'm OK · acknowledge alert"));
    await tester.pumpAndSettle();
    expect(find.text('Acknowledge locally'), findsOneWidget);
    await tester.tap(find.text('Acknowledge locally'));
    await tester.pumpAndSettle();

    expect(find.text('Acknowledge locally'), findsNothing);
    expect(find.byIcon(Icons.check_circle_outline), findsNWidgets(2));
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
