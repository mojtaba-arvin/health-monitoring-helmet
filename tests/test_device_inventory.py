from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest

from gateway.device_registry import (
    DeviceRegistry,
    DeviceRegistryConflictError,
    DeviceRegistryNotFoundError,
    DeviceRegistryStateError,
    DeviceRegistryValidationError,
)
from dashboard.server import create_app
from gateway.identity import IdentityManager
from gateway.profile_registry import ProfileRegistry
from gateway.service import GatewayService, Principal
from gateway.store import SQLiteStore

ROOT = Path(__file__).resolve().parents[1]
PROFILE_PATH = ROOT / "examples" / "hardware-profile" / "synthetic-mixed-vendor" / "profile.json"


def compatible_profile_registry(directory):
    registry = ProfileRegistry(Path(directory) / "profiles.sqlite3")
    profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
    profile["provenance"]["created_by"] = "test-operator"
    created = registry.create(profile, actor_id="test-operator", tenant_id="tenant-a")

    schema_candidate = deepcopy(created.profile)
    schema_candidate["status"] = "SCHEMA_VALID"
    schema_valid = registry.update(
        schema_candidate,
        expected_revision=created.revision,
        expected_sha256=created.sha256,
        actor_id="test-operator",
        tenant_id="tenant-a",
    )
    compatible_candidate = deepcopy(schema_valid.profile)
    compatible_candidate["status"] = "CAPABILITY_COMPATIBLE"
    compatible = registry.update(
        compatible_candidate,
        expected_revision=schema_valid.revision,
        expected_sha256=schema_valid.sha256,
        actor_id="test-operator",
        tenant_id="tenant-a",
    )
    return registry, compatible


def enrolled_device(registry, *, tenant="tenant-a", device_id="helmet-001"):
    return registry.enroll_device(
        tenant,
        device_id,
        actor_id="test-operator",
        board={"vendor": "Acme", "model": "Helmet-Board", "revision": "A"},
        components=[
            {
                "component_id": "imu-001",
                "descriptor_id": "imu-demo-1",
                "role": "imu",
                "vendor": "Acme",
                "model": "IMU-X",
                "revision": "A",
                "driver_id": "imu-driver",
                "driver_version": "1.0.0",
                "installed": True,
            }
        ],
        firmware_version="0.1.0",
        driver_versions={"imu-001": "1.0.0"},
        groups=["pilot-a"],
    )


class DeviceInventoryTests(unittest.TestCase):
    def test_device_enrollment_and_profile_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            profiles, profile = compatible_profile_registry(directory)
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3", clock=lambda: 1_700_000_000)
            enrolled = enrolled_device(registry)
            self.assertEqual(enrolled["lifecycle_state"], "ENROLLED")
            self.assertEqual(enrolled["validation_state"], "UNVERIFIED")
            self.assertIsNone(enrolled["last_seen_at"])
            self.assertEqual(enrolled["profile_binding_state"], "UNASSIGNED")

            assigned = registry.bind_profile(
                "tenant-a",
                "helmet-001",
                profiles,
                profile_id=profile.profile["profile_id"],
                profile_revision=profile.revision,
                profile_sha256=profile.sha256,
                expected_revision=enrolled["revision"],
                actor_id="test-operator",
            )
            self.assertEqual(assigned["profile_binding_state"], "ASSIGNED")
            self.assertEqual(assigned["profile_ref"]["profile_id"], profile.profile["profile_id"])
            self.assertEqual(assigned["profile_ref"]["revision"], profile.revision)
            self.assertEqual(assigned["profile_ref"]["sha256"], profile.sha256)
            self.assertEqual(assigned["revision"], 2)

    def test_device_scope_isolation(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3")
            enrolled_device(registry, tenant="tenant-a", device_id="device-a")
            enrolled_device(registry, tenant="tenant-b", device_id="device-b")

            self.assertEqual(
                [item["device_instance_id"] for item in registry.list_devices(
                    "tenant-a", device_ids={"device-a"}
                )],
                ["device-a"],
            )
            self.assertEqual(registry.list_devices("tenant-a", device_ids={"device-b"}), [])
            with self.assertRaises(DeviceRegistryNotFoundError):
                registry.get_device("tenant-a", "device-b")

    def test_device_identity_is_tenant_scoped_and_duplicate_enrollment_conflicts(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3")
            enrolled_device(registry, tenant="tenant-a", device_id="same-id")
            enrolled_device(registry, tenant="tenant-b", device_id="same-id")
            with self.assertRaises(DeviceRegistryConflictError):
                enrolled_device(registry, tenant="tenant-a", device_id="same-id")

    def test_decommission_is_a_tombstone_not_a_delete(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3")
            enrolled = enrolled_device(registry)
            decommissioned = registry.decommission_device(
                "tenant-a",
                "helmet-001",
                expected_revision=enrolled["revision"],
                actor_id="test-operator",
            )
            self.assertEqual(decommissioned["lifecycle_state"], "DECOMMISSIONED")
            self.assertIsNotNone(registry.get_device("tenant-a", "helmet-001"))
            self.assertEqual(registry.list_devices("tenant-a", include_decommissioned=False), [])
            with self.assertRaises(DeviceRegistryConflictError):
                enrolled_device(registry)
            with self.assertRaises(DeviceRegistryStateError):
                registry.update_device(
                    "tenant-a",
                    "helmet-001",
                    expected_revision=decommissioned["revision"],
                    actor_id="test-operator",
                    groups=[],
                )

    def test_profile_binding_requires_compatible_profile_and_exact_components(self):
        with tempfile.TemporaryDirectory() as directory:
            profiles = ProfileRegistry(Path(directory) / "profiles.sqlite3")
            profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
            profile["provenance"]["created_by"] = "test-operator"
            draft = profiles.create(profile, actor_id="test-operator", tenant_id="tenant-a")
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3")
            enrolled = enrolled_device(registry)
            with self.assertRaises(DeviceRegistryStateError):
                registry.bind_profile(
                    "tenant-a",
                    "helmet-001",
                    profiles,
                    profile_id=draft.profile["profile_id"],
                    profile_revision=draft.revision,
                    profile_sha256=draft.sha256,
                    expected_revision=enrolled["revision"],
                    actor_id="test-operator",
                )

            compatible_profiles, compatible = compatible_profile_registry(
                Path(directory) / "compatible"
            )
            mismatched = registry.update_device(
                "tenant-a",
                "helmet-001",
                expected_revision=enrolled["revision"],
                actor_id="test-operator",
                components=[
                    {
                        "component_id": "imu-001",
                        "descriptor_id": "different-profile-device",
                        "role": "imu",
                        "vendor": "Acme",
                        "model": "IMU-X",
                        "installed": True,
                    }
                ],
            )
            with self.assertRaises(DeviceRegistryStateError):
                registry.bind_profile(
                    "tenant-a",
                    "helmet-001",
                    compatible_profiles,
                    profile_id=compatible.profile["profile_id"],
                    profile_revision=compatible.revision,
                    profile_sha256=compatible.sha256,
                    expected_revision=mismatched["revision"],
                    actor_id="test-operator",
                )

    def test_hardware_identity_change_clears_profile_assignment(self):
        with tempfile.TemporaryDirectory() as directory:
            profiles, profile = compatible_profile_registry(directory)
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3")
            enrolled = enrolled_device(registry)
            assigned = registry.bind_profile(
                "tenant-a",
                "helmet-001",
                profiles,
                profile_id=profile.profile["profile_id"],
                profile_revision=profile.revision,
                profile_sha256=profile.sha256,
                expected_revision=enrolled["revision"],
                actor_id="test-operator",
            )
            updated = registry.update_device(
                "tenant-a",
                "helmet-001",
                expected_revision=assigned["revision"],
                actor_id="test-operator",
                firmware_version="0.2.0",
            )
            self.assertIsNone(updated["profile_ref"])
            self.assertEqual(updated["profile_binding_state"], "UNASSIGNED")

    def test_location_requires_explicit_privacy_approval(self):
        with tempfile.TemporaryDirectory() as directory:
            default_registry = DeviceRegistry(Path(directory) / "default.sqlite3")
            with self.assertRaises(DeviceRegistryValidationError):
                default_registry.enroll_device(
                    "tenant-a",
                    "helmet-location",
                    actor_id="test-operator",
                    board={"vendor": "Acme", "model": "Helmet-Board"},
                    components=[{"component_id": "imu-001", "role": "imu"}],
                    location="building-4",
                    location_approval_ref="approval-001",
                )

            enabled = DeviceRegistry(
                Path(directory) / "enabled.sqlite3",
                allow_location=True,
            )
            with self.assertRaises(DeviceRegistryValidationError):
                enabled.enroll_device(
                    "tenant-a",
                    "helmet-location",
                    actor_id="test-operator",
                    board={"vendor": "Acme", "model": "Helmet-Board"},
                    components=[{"component_id": "imu-001", "role": "imu"}],
                    location="building-4",
                )
            record = enabled.enroll_device(
                "tenant-a",
                "helmet-location",
                actor_id="test-operator",
                board={"vendor": "Acme", "model": "Helmet-Board"},
                components=[{"component_id": "imu-001", "role": "imu"}],
                location="building-4",
                location_approval_ref="approval-001",
            )
            self.assertEqual(record["location"], "building-4")
            self.assertEqual(record["location_approval_ref"], "approval-001")

    def test_mark_seen_updates_last_seen_without_inventing_discovery(self):
        with tempfile.TemporaryDirectory() as directory:
            registry = DeviceRegistry(Path(directory) / "devices.sqlite3", clock=lambda: 1_700_000_000)
            enrolled = enrolled_device(registry)
            seen = registry.mark_seen(
                "tenant-a",
                "helmet-001",
                expected_revision=enrolled["revision"],
                actor_id="telemetry-ingest",
            )
            self.assertEqual(seen["lifecycle_state"], "ACTIVE")
            self.assertEqual(seen["last_seen_at"], "2023-11-14T22:13:20.000000Z")

    def test_optimistic_revision_and_persistent_audit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "devices.sqlite3"
            registry = DeviceRegistry(path)
            enrolled = enrolled_device(registry)
            with self.assertRaises(DeviceRegistryConflictError):
                registry.update_device(
                    "tenant-a",
                    "helmet-001",
                    expected_revision=99,
                    actor_id="test-operator",
                    groups=["pilot-b"],
                )
            registry.update_device(
                "tenant-a",
                "helmet-001",
                expected_revision=enrolled["revision"],
                actor_id="test-operator",
                groups=["pilot-b"],
            )
            reopened = DeviceRegistry(path)
            self.assertEqual(reopened.get_device("tenant-a", "helmet-001")["groups"], ["pilot-b"])
            self.assertEqual(reopened.list_audit("tenant-a")[0]["action"], "update")



class DeviceInventoryApiAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = Path(self.temp_dir.name)
        self.store = SQLiteStore(
            root / "gateway.sqlite3",
            retention_seconds=3600,
            tombstone_retention_seconds=7200,
            audit_retention_seconds=3600,
        )
        self.identity = IdentityManager(
            self.store, session_ttl_seconds=900, password_iterations=100_000,
        )
        self.operator_token = "device-inventory-read-only-token-0123456789"
        self.service = GatewayService(
            self.store,
            {
                self.operator_token: Principal(
                    "tenant-a",
                    "operator",
                    frozenset({
                        "view_operational_state",
                        "replay_operational_state",
                        "view_device_inventory",
                    }),
                    frozenset({"helmet-001"}),
                ),
            },
            identity_manager=self.identity,
        )
        self.registry = DeviceRegistry(root / "devices.sqlite3")
        self.app = create_app(
            self.service,
            profile_operator_token=self.operator_token,
            device_registry=self.registry,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def request(
        self, path, *, method="GET", token=None, payload=None, origin=None, csrf=None,
    ):
        body = json.dumps(payload).encode("utf-8") if payload is not None else b""
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": "",
            "SERVER_NAME": "localhost",
            "SERVER_PORT": "8765",
            "SERVER_PROTOCOL": "HTTP/1.1",
            "wsgi.version": (1, 0),
            "wsgi.url_scheme": "http",
            "wsgi.input": io.BytesIO(body),
            "wsgi.errors": io.StringIO(),
            "wsgi.multithread": False,
            "wsgi.multiprocess": False,
            "wsgi.run_once": False,
            "CONTENT_LENGTH": str(len(body)),
            "CONTENT_TYPE": "application/json" if body else "",
            "REMOTE_ADDR": "127.0.0.1",
            "HTTP_HOST": "localhost:8765",
        }
        if token:
            environ["HTTP_AUTHORIZATION"] = "Bearer " + token
        if origin:
            environ["HTTP_ORIGIN"] = origin
        if csrf:
            environ["HTTP_X_CSRF_TOKEN"] = csrf
        response = {}

        def start_response(status, headers):
            response["status"] = int(status.split(" ", 1)[0])
            response["headers"] = dict(headers)

        payload_bytes = b"".join(self.app(environ, start_response))
        if not payload_bytes:
            decoded = {}
        else:
            try:
                decoded = json.loads(payload_bytes.decode("utf-8"))
            except json.JSONDecodeError:
                decoded = payload_bytes
        return response["status"], decoded

    def test_device_inventory_page_and_script_are_served_without_credentials(self):
        status, page = self.request("/device-inventory")
        self.assertEqual(status, 200)
        self.assertIn(b"Device inventory", page)

        status, script = self.request("/device_inventory.js")
        self.assertEqual(status, 200)
        self.assertIn(b"textContent", script)
        self.assertNotIn(b"innerHTML", script)

    def test_static_read_only_operator_cannot_enroll_but_scoped_session_can(self):
        status, _body = self.request("/v1/devices", token=self.operator_token)
        self.assertEqual(status, 200)

        enrollment = {
            "device_instance_id": "helmet-001",
            "board": {"vendor": "UNSPECIFIED", "model": "UNSPECIFIED"},
            "components": [{"component_id": "imu-001", "role": "imu"}],
            "driver_versions": {},
            "groups": [],
        }
        status, _body = self.request(
            "/v1/devices", method="POST", token=self.operator_token, payload=enrollment,
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.registry.list_devices("tenant-a"), [])

        self.identity.provision_user(
            user_id="inventory-manager",
            tenant_id="tenant-a",
            role="operator",
            password="inventory manager password",
            purposes={"view_device_inventory", "manage_device_inventory"},
            device_ids={"helmet-001"},
        )
        session = self.identity.issue_session(
            "inventory-manager", "inventory manager password",
        )
        status, body = self.request(
            "/v1/devices",
            method="POST",
            token=session.access_token,
            csrf=session.csrf_token,
            origin="http://localhost:8765",
            payload=enrollment,
        )
        self.assertEqual(status, 201, body)
        self.assertEqual(body["device"]["device_instance_id"], "helmet-001")

        status, _body = self.request(
            "/v1/devices",
            method="POST",
            token=session.access_token,
            csrf=session.csrf_token,
            origin="http://localhost:8765",
            payload=enrollment,
        )
        self.assertEqual(status, 409)

        status, _body = self.request(
            "/v1/devices/helmet-001",
            method="PATCH",
            token=session.access_token,
            csrf=session.csrf_token,
            origin="http://localhost:8765",
            payload={"expected_revision": 99, "groups": ["pilot-b"]},
        )
        self.assertEqual(status, 409)

        status, body = self.request(
            "/v1/devices", token=session.access_token,
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            [device["device_instance_id"] for device in body["devices"]],
            ["helmet-001"],
        )

        self.assertTrue(
            any(
                row["action"] == "device_enroll"
                and row["purpose"] == "manage_device_inventory"
                for row in self.store.list_security_audit("tenant-a")
            )
        )


if __name__ == "__main__":
    unittest.main()
