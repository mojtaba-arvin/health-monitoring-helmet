import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/repository/demo_worker_repository.dart';
import 'package:workerapp/features/privacy/privacy_screen.dart';

Future<void> _scrollToText(WidgetTester tester, String text) async {
  await tester.dragUntilVisible(
    find.text(text),
    find.byType(ListView).first,
    const Offset(0, -400),
  );
  await tester.pumpAndSettle();
}

Widget _privacyApp(DemoWorkerRepository repository) {
  return MaterialApp(
    home: Scaffold(body: PrivacyScreen(repository: repository)),
  );
}

void main() {
  testWidgets('test_worker_consent_is_versioned_scoped_and_revocable', (
    tester,
  ) async {
    final repository = DemoWorkerRepository();
    await tester.pumpWidget(_privacyApp(repository));
    await tester.pumpAndSettle();

    expect(find.text('Consent status: not recorded'), findsOneWidget);
    expect(
      find.text('Consent text version: worker-privacy-v1'),
      findsOneWidget,
    );

    await _scrollToText(tester, 'Record optional diagnostics consent');
    await tester.tap(find.text('Record optional diagnostics consent'));
    await tester.pumpAndSettle();
    await _scrollToText(tester, 'Consent status: active');

    expect(find.text('Consent status: active'), findsOneWidget);
    expect(
      find.text('Recorded scope: assigned_device_optional_diagnostics'),
      findsOneWidget,
    );
    expect(find.text('Recipient: central'), findsOneWidget);

    await _scrollToText(tester, 'Withdraw optional diagnostics consent');
    await tester.tap(find.text('Withdraw optional diagnostics consent'));
    await tester.pumpAndSettle();
    await _scrollToText(tester, 'Consent status: revoked');

    expect(find.text('Consent status: revoked'), findsOneWidget);
    expect(find.text('Record optional diagnostics consent'), findsOneWidget);
  });

  testWidgets('test_alert_only_mode_suppresses_raw_data_transmission', (
    tester,
  ) async {
    final repository = DemoWorkerRepository();
    await tester.pumpWidget(_privacyApp(repository));
    await tester.pumpAndSettle();

    await _scrollToText(tester, 'Alert-only mode is active.');
    expect(find.text('Alert-only mode is active.'), findsOneWidget);
    expect(find.text('Human data is disabled.'), findsOneWidget);
    expect(
      find.text('Optional diagnostics transmission is blocked.'),
      findsOneWidget,
    );

    await _scrollToText(tester, 'Record optional diagnostics consent');
    await tester.tap(find.text('Record optional diagnostics consent'));
    await tester.pumpAndSettle();
    await _scrollToText(
      tester,
      'Optional diagnostics transmission is blocked.',
    );

    expect(
      find.text('Optional diagnostics transmission is blocked.'),
      findsOneWidget,
    );
    expect(
      find.text(
        'A consent receipt records your choice. It does not override alert-only mode or authorize raw human-data transmission.',
      ),
      findsOneWidget,
    );
  });

  testWidgets(
    'test_who_sees_my_data_reflects_live_role_site_and_incident_scope',
    (tester) async {
      await tester.pumpWidget(_privacyApp(DemoWorkerRepository()));
      await tester.pumpAndSettle();

      expect(find.text('Your data scope'), findsOneWidget);
      expect(find.text('Role: worker'), findsOneWidget);
      expect(find.text('Site: One assigned site only'), findsOneWidget);
      expect(find.text('Device: One assigned helmet only'), findsOneWidget);
      expect(
        find.text(
          'Incidents: Assigned-device alerts only; no responder incident queue or incident transitions',
        ),
        findsOneWidget,
      );
      expect(find.text('Who sees your data'), findsOneWidget);
      expect(find.text('Gateway'), findsOneWidget);
      expect(find.text('Central'), findsOneWidget);
      expect(
        find.text('No external recipients are configured.'),
        findsOneWidget,
      );
    },
  );

  testWidgets(
    'test_erasure_request_uses_worker_scoped_request_api_and_never_deletes_directly',
    (tester) async {
      await tester.pumpWidget(_privacyApp(DemoWorkerRepository()));
      await tester.pumpAndSettle();

      await _scrollToText(tester, 'Request data erasure review');
      await tester.tap(find.text('Request data erasure review'));
      await tester.pumpAndSettle();
      await _scrollToText(tester, 'Request status: pending review');

      expect(find.text('Request status: pending review'), findsOneWidget);
      expect(find.textContaining('no data was deleted'), findsOneWidget);
      expect(find.textContaining('no request was sent'), findsOneWidget);
      expect(find.text('Data erasure request'), findsOneWidget);
    },
  );

  testWidgets(
    'test_no_data_transmission_occurs_before_required_consent_and_policy',
    (tester) async {
      final repository = DemoWorkerRepository();
      await tester.pumpWidget(_privacyApp(repository));
      await tester.pumpAndSettle();

      expect(find.textContaining('no network request'), findsOneWidget);
      await _scrollToText(
        tester,
        'Optional diagnostics transmission is blocked.',
      );
      expect(
        find.text('Optional diagnostics transmission is blocked.'),
        findsOneWidget,
      );

      await _scrollToText(tester, 'Record optional diagnostics consent');
      await tester.tap(find.text('Record optional diagnostics consent'));
      await tester.pumpAndSettle();
      await _scrollToText(tester, 'Consent status: active');

      expect(find.text('Consent status: active'), findsOneWidget);
      expect(find.text('Human data is disabled.'), findsOneWidget);
      expect(
        find.text('Optional diagnostics transmission is blocked.'),
        findsOneWidget,
      );
    },
  );
}
