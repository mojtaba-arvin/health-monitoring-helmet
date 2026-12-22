enum WorkerPermission {
  viewAssignedDeviceStatus,
  acknowledgeLocalStatus,
  requestSupport,
  manageOwnPrivacyPreferences,
}

class WorkerRolePolicy {
  const WorkerRolePolicy();

  static const Set<WorkerPermission> _allowed = {
    WorkerPermission.viewAssignedDeviceStatus,
    WorkerPermission.acknowledgeLocalStatus,
    WorkerPermission.requestSupport,
    WorkerPermission.manageOwnPrivacyPreferences,
  };

  bool allows(WorkerPermission permission) => _allowed.contains(permission);

  bool get canViewFleet => false;

  bool get canAssignIncidents => false;

  bool get canCloseResponderIncidents => false;

  bool get canAdministerGateway => false;

  bool get canManageOwnPrivacyPreferences =>
      allows(WorkerPermission.manageOwnPrivacyPreferences);
}

