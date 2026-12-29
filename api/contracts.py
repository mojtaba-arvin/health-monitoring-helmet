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
    idempotency_key_min_length: int = 1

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
    RouteContract("gateway", "GET", "/v1/dead-letters", "inspectGatewayDeadLetters", "Inspect quarantined delivery metadata", ("Dead Letters",), "bearer", response_schema="DeadLetterPage", rate_limit_scope="tenant-user"),
    RouteContract("gateway", "POST", "/v1/dead-letters/{event_id}/replay", "replayGatewayDeadLetter", "Replay one quarantined delivery", ("Dead Letters",), "bearer", "DeadLetterReplay", "DeadLetterReplayResult", idempotency_required=True, idempotency_key_min_length=8, rate_limit_scope="tenant-user"),
    RouteContract("gateway", "GET", "/v1/devices/{device_id}/state", "readDeviceState", "Read device operational state", ("Devices",), "bearer", response_schema="DeviceState", rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "GET", "/v1/devices/{device_id}/replay", "replayDeviceEvents", "Replay device events", ("Devices",), "bearer", response_schema="ReplayPage", pagination=True, rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "GET", "/v1/devices/{device_id}/sensor-replay", "replaySensorWindows", "Replay sensor windows", ("Devices",), "bearer", response_schema="SensorReplayPage", pagination=True, rate_limit_scope="tenant-user-device"),
    RouteContract("gateway", "DELETE", "/v1/devices/{device_id}", "deleteDeviceMetadata", "Delete device operational metadata", ("Devices",), "bearer", response_schema="ActionResult", rate_limit_scope="tenant-user-device"),

    # Central incident, fleet, stream, and worker API.
    RouteContract("central", "GET", "/v1/stream", "readEventStream", "Read the authorized event stream", ("Events",), "mtls", response_schema="EventStream", rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/incidents", "listIncidents", "List incidents in the authorized site scope", ("Incidents",), "bearer", response_schema="IncidentPage", pagination=True),
    RouteContract("central", "POST", "/v1/incidents", "createIncident", "Create or retrieve an incident from a source event", ("Incidents",), "mtls", "IncidentCreate", "Incident", rate_limit_scope="tenant-device"),
    RouteContract("central", "GET", "/v1/incidents/{incident_id}/responders", "listIncidentResponders", "List responders assigned to an incident", ("Incidents",), "bearer", response_schema="ResponderPage"),
    RouteContract("central", "GET", "/v1/incidents/{incident_id}/notifications", "listIncidentNotifications", "List incident notification outcomes", ("Incidents",), "bearer", response_schema="NotificationPage"),
    RouteContract("central", "POST", "/v1/incidents/{incident_id}/notifications/{notification_id}/replay", "replayDeadLetterNotification", "Replay a dead-letter incident notification", ("Incidents",), "bearer", "NotificationReplay", "NotificationReplayResult", idempotency_required=True, idempotency_key_min_length=8, rate_limit_scope="tenant-user"),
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
    RouteContract("central", "POST", "/v1/worker/support-requests", "createWorkerSupportRequest", "Create an idempotent worker support request", ("Worker",), "bearer", "SupportRequestCreate", "SupportRequest", idempotency_required=True, idempotency_key_min_length=8),
    RouteContract("central", "GET", "/v1/worker/support-requests/{request_id}", "readWorkerSupportRequest", "Read a worker support request", ("Worker",), "bearer", response_schema="SupportRequest"),
    RouteContract("central", "GET", "/v1/worker/privacy-summary", "readWorkerPrivacySummary", "Read the authenticated worker privacy and data-recipient scope", ("Worker",), "bearer", response_schema="WorkerPrivacySummary"),
    RouteContract("central", "GET", "/v1/worker/privacy-consents", "listWorkerPrivacyConsents", "List the authenticated worker's versioned privacy consent receipts", ("Worker",), "bearer", response_schema="WorkerPrivacyConsentPage"),
    RouteContract("central", "POST", "/v1/worker/privacy-consents", "createWorkerPrivacyConsent", "Record a scoped optional-diagnostics consent receipt", ("Worker",), "bearer", "WorkerPrivacyConsentCreate", "WorkerPrivacyConsent"),
    RouteContract("central", "POST", "/v1/worker/privacy-consents/{consent_id}/revocation", "revokeWorkerPrivacyConsent", "Revoke one consent receipt owned by the authenticated worker", ("Worker",), "bearer", "WorkerPrivacyConsentRevocation", "WorkerPrivacyConsent"),
    RouteContract("central", "POST", "/v1/worker/data-rights/erasure-requests", "createWorkerErasureRequest", "Submit an idempotent operational-data erasure request for privacy-operator review", ("Worker",), "bearer", "WorkerErasureRequestCreate", "WorkerErasureRequest", idempotency_required=True, idempotency_key_min_length=8),
    RouteContract("central", "GET", "/v1/worker/data-rights/erasure-requests/{request_id}", "readWorkerErasureRequest", "Read one operational-data erasure request owned by the authenticated worker", ("Worker",), "bearer", response_schema="WorkerErasureRequest"),
    RouteContract("central", "GET", "/v1/worker/privacy-preferences", "readWorkerPrivacyPreferences", "Read worker privacy preferences", ("Worker",), "bearer", response_schema="PrivacyPreferences"),
    RouteContract("central", "PUT", "/v1/worker/privacy-preferences", "updateWorkerPrivacyPreferences", "Replace worker privacy preferences", ("Worker",), "bearer", "PrivacyPreferencesUpdate", "PrivacyPreferences"),
    RouteContract("central", "POST", "/v1/worker/privacy-preferences", "legacyUpdateWorkerPrivacyPreferences", "Legacy worker privacy preference update", ("Worker",), "bearer", "PrivacyPreferencesUpdate", "PrivacyPreferences", deprecated=True, replacement_method="PUT"),
)


def routes_for_service(service: str) -> tuple[RouteContract, ...]:
    return tuple(route for route in ROUTES if route.service == service)


# Schemas are deliberately conservative: request shapes are strict where the
# runtime validates them; response objects allow additive fields for evolution.
SCHEMAS: dict[str, dict[str, object]] = {
    "Error": {
        "type": "object",
        "properties": {"error": {"type": "string"}, "message": {"type": "string"}},
        "required": ["error"],
        "additionalProperties": True,
    },
    "ActionResult": {"type": "object", "additionalProperties": True},
    "SessionCreate": {
        "type": "object",
        "properties": {"user_id": {"type": "string"}, "password": {"type": "string", "format": "password"}},
        "required": ["user_id", "password"],
        "additionalProperties": False,
    },
    "SessionRotation": {"type": "object", "maxProperties": 0, "additionalProperties": False},
    "SessionCredentials": {
        "type": "object",
        "properties": {
            "session_id": {"type": "string"},
            "access_token": {"type": "string", "writeOnly": True},
            "csrf_token": {"type": "string", "writeOnly": True},
            "expires_at": {"type": "number"},
        },
        "required": ["session_id", "access_token", "csrf_token", "expires_at"],
        "additionalProperties": True,
    },
    "UserProvision": {
        "type": "object",
        "properties": {
            "user_id": {"type": "string"}, "tenant_id": {"type": "string"},
            "role": {"type": "string"}, "password": {"type": "string", "format": "password"},
            "purposes": {"type": "array", "items": {"type": "string"}},
            "device_ids": {"type": "array", "items": {"type": "string"}},
            "profile_ids": {"type": "array", "items": {"type": "string"}},
            "site_ids": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["user_id", "tenant_id", "role", "password", "purposes"],
        "additionalProperties": False,
    },
    "User": {"type": "object", "properties": {"user_id": {"type": "string"}, "tenant_id": {"type": "string"}, "role": {"type": "string"}}, "additionalProperties": True},
    "EventIngest": {
        "type": "object",
        "properties": {
            "event_id": {"type": "string"}, "device_id": {"type": "string"},
            "boot_id": {"type": "string"}, "sequence": {"type": "integer", "minimum": 0},
            "source_class": {"type": "string"}, "human_data": {"type": "boolean"},
        },
        "required": ["event_id", "device_id"],
        "additionalProperties": True,
    },
    "SensorWindowIngest": {
        "type": "object",
        "properties": {
            "event_id": {"type": "string"}, "device_id": {"type": "string"},
            "boot_id": {"type": "string"}, "sequence": {"type": "integer", "minimum": 0},
            "modality": {"type": "string"}, "channels": {"type": "array", "items": {"type": "object"}},
        },
        "required": ["event_id", "device_id", "boot_id", "sequence", "modality", "channels"],
        "additionalProperties": False,
    },
    "IngestReceipt": {"type": "object", "properties": {"accepted": {"type": "boolean"}, "duplicate": {"type": "boolean"}}, "additionalProperties": True},
    "SensorWindowReceipt": {"type": "object", "properties": {"accepted": {"type": "boolean"}, "duplicate": {"type": "boolean"}}, "additionalProperties": True},
    "DeadLetterItem": {
        "type": "object",
        "properties": {
            "event_id": {"type": "string"}, "device_id": {"type": "string"},
            "sequence": {"type": "integer"}, "state": {"type": "string"},
            "priority": {"type": "string", "enum": ["priority", "routine"]},
            "reason_code": {"type": ["string", "null"]}, "attempts": {"type": "integer"},
            "manual_replays": {"type": "integer"}, "enqueued_at": {"type": "number"},
            "quarantined_at": {"type": "number"}
        },
        "required": ["event_id", "device_id", "sequence", "state", "priority", "reason_code", "attempts", "manual_replays", "enqueued_at", "quarantined_at"],
        "additionalProperties": False
    },
    "DeadLetterPage": {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"$ref": "#/components/schemas/DeadLetterItem"}}, "count": {"type": "integer"}},
        "required": ["items", "count"],
        "additionalProperties": False
    },
    "DeadLetterReplay": {
        "type": "object",
        "properties": {"reason_code": {"type": "string", "pattern": "^[a-z][a-z0-9_.:-]{0,63}$"}},
        "required": ["reason_code"],
        "additionalProperties": False
    },
    "DeadLetterReplayResult": {
        "type": "object",
        "properties": {
            "event_id": {"type": "string"}, "replayed": {"type": "boolean"},
            "idempotent_replay": {"type": "boolean"}, "manual_replays": {"type": ["integer", "null"]}
        },
        "required": ["event_id", "replayed", "idempotent_replay", "manual_replays"],
        "additionalProperties": False
    },
    "DeviceState": {"type": "object", "additionalProperties": True},
    "ReplayPage": {"type": "object", "properties": {"events": {"type": "array", "items": {"type": "object"}}, "next_cursor": {"type": ["string", "null"]}}, "additionalProperties": True},
    "SensorReplayPage": {"type": "object", "properties": {"windows": {"type": "array", "items": {"type": "object"}}, "next_cursor": {"type": ["string", "null"]}}, "additionalProperties": True},
    "EventStream": {"type": "string", "description": "Server-sent event stream; media type text/event-stream."},
    "IncidentCreate": {
        "type": "object",
        "properties": {
            "device_id": {"type": "string"}, "source_event_id": {"type": "string"},
            "category": {"type": "string"}, "severity": {"type": "string"},
            "reason": {"type": "string"}, "source_class": {"type": "string"},
            "human_data": {"type": "boolean"},
        },
        "required": ["device_id", "source_event_id", "category", "severity", "reason"],
        "additionalProperties": True,
    },
    "IncidentTransition": {
        "type": "object",
        "properties": {
            "action": {"type": "string"}, "expected_version": {"type": "integer", "minimum": 1},
            "reason": {"type": "string"}, "assignee_id": {"type": ["string", "null"]},
        },
        "required": ["action", "expected_version", "reason"],
        "additionalProperties": False,
    },
    "Incident": {"type": "object", "properties": {"id": {"type": "string"}, "status": {"type": "string"}, "version": {"type": "integer"}}, "additionalProperties": True},
    "IncidentPage": {"type": "object", "properties": {"incidents": {"type": "array", "items": {"$ref": "#/components/schemas/Incident"}}, "next_cursor": {"type": ["string", "null"]}, "snapshot": {"type": ["string", "null"]}}, "required": ["incidents"], "additionalProperties": True},
    "ResponderPage": {"type": "object", "properties": {"responders": {"type": "array", "items": {"type": "object"}}}, "required": ["responders"], "additionalProperties": True},
    "NotificationPage": {"type": "object", "properties": {"notifications": {"type": "array", "items": {"type": "object"}}}, "required": ["notifications"], "additionalProperties": True},
    "NotificationReplay": {
        "type": "object",
        "properties": {"reason_code": {"type": "string", "pattern": "^[a-z][a-z0-9_.:-]{0,63}$"}},
        "required": ["reason_code"],
        "additionalProperties": False,
    },
    "NotificationReplayResult": {
        "type": "object",
        "properties": {
            "notification_id": {"type": "integer", "minimum": 1},
            "replayed": {"type": "boolean"},
            "idempotent_replay": {"type": "boolean"},
        },
        "required": ["notification_id", "replayed", "idempotent_replay"],
        "additionalProperties": False,
    },
    "SiteSummary": {"type": "object", "additionalProperties": True},
    "DevicePage": {"type": "object", "properties": {"devices": {"type": "array", "items": {"$ref": "#/components/schemas/DeviceState"}}, "next_cursor": {"type": ["string", "null"]}}, "required": ["devices"], "additionalProperties": True},
    "WorkerProfile": {"type": "object", "additionalProperties": True},
    "WorkerAlertPage": {"type": "object", "properties": {"alerts": {"type": "array", "items": {"type": "object"}}, "next_cursor": {"type": ["string", "null"]}}, "required": ["alerts"], "additionalProperties": True},
    "AlertAcknowledgement": {"type": "object", "additionalProperties": True},
    "SupportRequestCreate": {"type": "object", "additionalProperties": True},
    "SupportRequest": {"type": "object", "additionalProperties": True},
    "PrivacyPreferencesUpdate": {
        "type": "object",
        "properties": {"share_optional_diagnostics": {"type": "boolean"}},
        "required": ["share_optional_diagnostics"],
        "additionalProperties": False,
    },
    "PrivacyPreferences": {"type": "object", "properties": {"share_optional_diagnostics": {"type": "boolean"}}, "required": ["share_optional_diagnostics"], "additionalProperties": True},
    "WorkerPrivacySummary": {"type": "object", "properties": {"role": {"type": "string", "const": "worker"}, "site_scope": {"type": "string"}, "device_scope": {"type": "string"}, "incident_scope": {"type": "string"}, "data_recipients": {"type": "array", "items": {"type": "object", "properties": {"service": {"type": "string"}, "scope": {"type": "string"}}, "required": ["service", "scope"], "additionalProperties": False}}, "external_recipients": {"type": "array", "items": {"type": "string"}}, "alert_only_mode": {"type": "boolean"}, "human_data_enabled": {"type": "boolean"}, "optional_diagnostics_consent_status": {"type": "string", "enum": ["not_recorded", "active", "revoked", "expired", "inactive_policy"]}, "optional_diagnostics_transmission_allowed": {"type": "boolean"}, "optional_diagnostics_block_reason": {"type": ["string", "null"]}, "policy_version": {"type": "string"}, "consent_text_version": {"type": "string"}}, "required": ["role", "site_scope", "device_scope", "incident_scope", "data_recipients", "external_recipients", "alert_only_mode", "human_data_enabled", "optional_diagnostics_consent_status", "optional_diagnostics_transmission_allowed", "optional_diagnostics_block_reason", "policy_version", "consent_text_version"], "additionalProperties": False},
    "WorkerPrivacyConsentCreate": {"type": "object", "properties": {"purpose": {"type": "string", "enum": ["optional_diagnostics"]}}, "required": ["purpose"], "additionalProperties": False},
    "WorkerPrivacyConsentRevocation": {"type": "object", "maxProperties": 0, "additionalProperties": False},
    "WorkerPrivacyConsent": {"type": "object", "properties": {"consent_id": {"type": "string"}, "purpose": {"type": "string", "enum": ["optional_diagnostics"]}, "policy_version": {"type": "string"}, "consent_text_version": {"type": "string"}, "scope": {"type": "array", "items": {"type": "string"}}, "recipients": {"type": "array", "items": {"type": "string"}}, "effective_at": {"type": "number"}, "expires_at": {"type": "number"}, "revoked_at": {"type": ["number", "null"]}, "status": {"type": "string", "enum": ["active", "revoked", "expired"]}, "idempotent_replay": {"type": "boolean"}}, "required": ["consent_id", "purpose", "policy_version", "consent_text_version", "scope", "recipients", "effective_at", "expires_at", "revoked_at", "status", "idempotent_replay"], "additionalProperties": False},
    "WorkerPrivacyConsentPage": {"type": "object", "properties": {"policy_version": {"type": "string"}, "consents": {"type": "array", "items": {"$ref": "#/components/schemas/WorkerPrivacyConsent"}}}, "required": ["policy_version", "consents"], "additionalProperties": False},
    "WorkerErasureRequestCreate": {"type": "object", "maxProperties": 0, "additionalProperties": False},
    "WorkerErasureRequest": {"type": "object", "properties": {"request_id": {"type": "string"}, "status": {"type": "string", "enum": ["pending_review"]}, "created_at": {"type": "number"}, "message": {"type": "string"}, "idempotent_replay": {"type": "boolean"}}, "required": ["request_id", "status", "created_at", "message", "idempotent_replay"], "additionalProperties": False}
}
