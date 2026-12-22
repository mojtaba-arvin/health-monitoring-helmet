enum WorkerPermission {
  viewAssignedDeviceStatus,
  acknowledgeLocalStatus,
  requestSupport,
}

class WorkerRolePolicy {
  const WorkerRolePolicy();

  static const Set<WorkerPermission> _allowed = {
    WorkerPermission.viewAssignedDeviceStatus,
    WorkerPermission.acknowledgeLocalStatus,
    WorkerPermission.requestSupport,
  };

  bool allows(WorkerPermission permission) => _allowed.contains(permission);

  bool get canViewFleet => false;

  bool get canAssignIncidents => false;

  bool get canCloseResponderIncidents => false;

  bool get canAdministerGateway => false;
}
