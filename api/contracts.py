"""Single source of truth for public REST operations and OpenAPI metadata."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RouteContract:
    service: str
    method: str
    path: str
    operation_id: str
    summary: str
    tags: tuple[str, ...]
    auth: str = "bearer"
    request_schema: str | None = None
    response_schema: str = "ActionResult"
    pagination: bool = False
    idempotency_required: bool = False
    rate_limit_scope: str = "tenant-user-device"
    deprecated: bool = False
    replacement_method: str | None = None

    @property
    def canonical_path(self) -> str:
        return self.path.replace("/v1", "/api/v1", 1)


# Health/readiness endpoints and metrics are operational probes, not public REST API.
ROUTES: tuple[RouteContract, ...] = (
    # Gateway identity and ingestion API.
    RouteContract("gateway", "POST", "/v1/sessions", "createSession", "Create a user session", ("Identity",), "none", "SessionCreate", "SessionCredentials", rate_limit_scope="ip"),
    RouteContract("gateway", "POST", "/v1/sessions/rotate", "rotateSession", "Rotate the current session", ("Identity",), "bearer", "SessionRotation", "SessionCredentials", idempotency_required=True, rate_limit_scope="tenant-user"),
    RouteContract("gateway", "DELETE", "/v1/sessions/current", "revokeSession", "Revoke the current session", ("Identity",), "bearer", response_schema="ActionResult", rate_limit_scope="tenant-user"),
    RouteContract("gateway", "POST", "/v1/users", "provisionUser", "Provision a scoped user identity", ("Identity",), "bearer", "UserProvision", "User", idempotency_required=True, rate_limit_scope="tenant-user"),
    RouteContract("gateway", "DELETE", "/v1/users/{user_id}", "disableUser", "Disable a scoped user identity", ("Identity",), "bearer", response_schema="ActionResult", rate_limit_scope="tenant-user"),
    RouteContract("gateway", "POST", "/v1/events", "ingestGatewayEvent", "Ingest a device event", ("Telemetry",), "bearer", "EventIngest", "IngestReceipt", rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "POST", "/v1/sensor-windows", "ingestSensorWindow", "Ingest a sensor window", ("Telemetry",), "bearer", "SensorWindowIngest", "SensorWindowReceipt", rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "GET", "/v1/devices/{device_id}/state", "readDeviceState", "Read device operational state", ("Devices",), "bearer", response_schema="DeviceState", rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "GET", "/v1/devices/{device_id}/replay", "replayDeviceEvents", "Replay device events", ("Devices",), "bearer", response_schema="ReplayPage", pagination=True, rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "GET", "/v1/devices/{device_id}/sensor-replay", "replaySensorWindows", "Replay sensor windows", ("Devices",), "bearer", response_schema="SensorReplayPage", pagination=True, rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "DELETE", "/v1/devices/{device_id}", "deleteDeviceMetadata", "Delete device operational metadata", ("Devices",), "bearer", response_schema="ActionResult", rate_limit_scope="tenant-user-device"),

    # Central incident, fleet, stream, and worker API.
    RouteContract("central", "GET", "/v1/stream", "readEventStream", "Read the authorized event stream", ("Events",), "mtls", response_schema="EventStream", rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/incidents", "listIncidents", "List incidents in the authorized site scope", ("Incidents",), "bearer", response_schema="IncidentPage", pagination=True),
    RouteContract("central", "POST", "/v1/incidents", "createIncident", "Create or retrieve an incident from a source event", ("Incidents",), "mtls", "IncidentCreate", "Incident", rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/incidents/{incident_id}/responders", "listIncidentResponders", "List responders assigned to an incident", ("Incidents",), "bearer", response_schema="ResponderPage", pagination=True),
    RouteContract("central", "GET", "/v1/incidents/{incident_id}/notifications", "listIncidentNotifications", "List incident notification outcomes", ("Incidents",), "bearer", response_schema="NotificationPage", pagination=True),
    RouteContract("central", "POST", "/v1/incidents/{incident_id}/transitions", "transitionIncident", "Apply an incident state transition", ("Incidents",), "bearer", "IncidentTransition", "Incident", idempotency_required=True),
    RouteContract("central", "POST", "/v1/events", "ingestCentralEvent", "Ingest a validated device event", ("Events",), "mtls", "EventIngest", "IngestReceipt", rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/site", "readSiteSummary", "Read the authorized site summary", ("Fleet",), "mtls", response_schema="SiteSummary", rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/fleet", "listFleetDevices", "List devices in the authorized fleet", ("Fleet",), "mtls", response_schema="DevicePage", pagination=True, rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/devices/{device_id}", "readCentralDevice", "Read one authorized device", ("Fleet",), "mtls", response_schema="DeviceState", rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/replay", "replayCentralEvents", "Replay authorized events", ("Events",), "mtls", response_schema="ReplayPage", pagination=True, rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/worker/me", "readWorkerProfile", "Read the authenticated worker profile", ("Worker",), "bearer", response_schema="WorkerProfile"),
    RouteContract("central", "GET", "/v1/worker/device", "readWorkerDevice", "Read the worker's assigned device", ("Worker",), "bearer", response_schema="DeviceState"),
    RouteContract("central", "GET", "/v1/worker/alerts", "listWorkerAlerts", "List alerts for the authenticated worker", ("Worker",), "bearer", response_schema="WorkerAlertPage", pagination=True),
    RouteContract("central", "POST", "/v1/worker/alerts/{alert_id}/acknowledgements", "acknowledgeWorkerAlert", "Acknowledge a worker alert", ("Worker",), "bearer", "AlertAcknowledgement", "ActionResult"),
    RouteContract("central", "POST", "/v1/worker/support-requests", "createWorkerSupportRequest", "Create an idempotent worker support request", ("Worker",), "bearer", "SupportRequestCreate", "SupportRequest", idempotency_required=True),
    RouteContract("central", "GET", "/v1/worker/support-requests/{request_id}", "readWorkerSupportRequest", "Read a worker support request", ("Worker",), "bearer", response_schema="SupportRequest"),
    RouteContract("central", "GET", "/v1/worker/privacy-preferences", "readWorkerPrivacyPreferences", "Read worker privacy preferences", ("Worker",), "bearer", response_schema="PrivacyPreferences"),
    RouteContract("central", "PUT", "/v1/worker/privacy-preferences", "updateWorkerPrivacyPreferences", "Replace worker privacy preferences", ("Worker",), "bearer", "PrivacyPreferencesUpdate", "PrivacyPreferences"),
    RouteContract("central", "POST", "/v1/worker/privacy-preferences", "legacyUpdateWorkerPrivacyPreferences", "Legacy worker privacy preference update", ("Worker",), "bearer", "PrivacyPreferencesUpdate", "PrivacyPreferences", deprecated=True, replacement_method="PUT"),
)


def routes_for_service(service: str) -> tuple[RouteContract, ...]:
    return tuple(route for route in ROUTES if route.service == service)
