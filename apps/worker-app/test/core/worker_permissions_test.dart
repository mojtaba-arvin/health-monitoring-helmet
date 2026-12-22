import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/security/worker_permissions.dart';

void main() {
  group('WorkerRolePolicy', () {
    const policy = WorkerRolePolicy();

    test('grants only the planned worker permissions', () {
      expect(policy.allows(WorkerPermission.viewAssignedDeviceStatus), isTrue);
      expect(policy.allows(WorkerPermission.acknowledgeLocalStatus), isTrue);
      expect(policy.allows(WorkerPermission.requestSupport), isTrue);
      expect(
        policy.allows(WorkerPermission.manageOwnPrivacyPreferences),
        isTrue,
      );
      expect(policy.canManageOwnPrivacyPreferences, isTrue);
      expect(WorkerPermission.values, hasLength(4));
    });

    test('does not inherit responder or operator capabilities', () {
      expect(policy.canViewFleet, isFalse);
      expect(policy.canAssignIncidents, isFalse);
      expect(policy.canCloseResponderIncidents, isFalse);
      expect(policy.canAdministerGateway, isFalse);
    });
  });
}

