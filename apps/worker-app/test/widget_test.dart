import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/app/worker_app.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';

void main() {
  testWidgets('application starts in clearly labelled demo mode', (
    tester,
  ) async {
    await tester.pumpWidget(
      WorkerApp(repository: DemoWorkerRepository()),
    );
    await tester.pumpAndSettle();

    expect(
      find.text('Demo data · not connected to a physical helmet'),
      findsOneWidget,
    );
  });
}
