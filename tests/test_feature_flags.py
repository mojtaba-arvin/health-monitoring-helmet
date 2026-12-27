from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path

from feature_flags import (
    FeatureFlagActor,
    FeatureFlagAuthorizationError,
    FeatureFlagConflictError,
    FeatureFlagRule,
    FeatureFlagScope,
    FeatureFlagService,
    FeatureFlagValidationError,
    verify_firmware_snapshot,
)
from feature_flags.core import FeatureFlagRegistry, canonical_json

ROOT = Path(__file__).parents[1]
ALL_PURPOSES = frozenset({
    "create_flag", "set_rule", "evaluate_flag", "list_flags",
    "read_history", "replay_history", "export_firmware_snapshot",
})


class FeatureFlagTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="helmet-feature-flags-")
        self.registry = FeatureFlagRegistry(Path(self.temporary.name) / "flags.sqlite3", clock=lambda: 1_800_000_000.0)
        self.actor = FeatureFlagActor(
            actor_id="operator-01", actor_role="operator", tenant_id="tenant-a",
            purposes=ALL_PURPOSES, site_ids=frozenset({"site-a"}),
            device_ids=frozenset({"device-a"}), profile_ids=frozenset({"profile-a"}),
        )
        self.service = FeatureFlagService(
            self.registry,
            authorizer=lambda actor, operation, scope: (
                actor.tenant_id == scope.tenant_id and operation in actor.purposes
            ),
        )

    def tearDown(self) -> None:
        self.registry.close()
        self.temporary.cleanup()

    def create(self, flag_id="ui.new_dashboard", flag_class="OPTIONAL_UI"):
        return self.service.create_flag(
            self.actor, flag_id, flag_class, "Optional dashboard capability",
            reason="initial local rollout",
        )

    def test_feature_flag_schema_is_versioned_and_scoped(self):
        schema = json.loads((ROOT / "schemas" / "feature-flag.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["properties"]["schema_version"]["const"], 1)
        self.assertFalse(schema["additionalProperties"])
        self.assertIn("tenant_id", schema["$defs"]["scope"]["required"])
        self.assertFalse(schema["$defs"]["scope"]["additionalProperties"])
        self.assertEqual(set(schema["properties"]["flag_class"]["enum"]), {
            "OPTIONAL_UI", "NON_SAFETY_OPERATIONAL", "FIRMWARE_CAPABILITY",
        })
        self.assertTrue(schema["allOf"][0]["not"]["pattern"])


    def test_flags_default_to_safe_disabled_state_when_unknown(self):
        self.create()
        context = FeatureFlagScope("tenant-a", "site-a", "device-a", "profile-a")
        unknown = self.service.evaluate(self.actor, "ui.not_registered", context)
        known = self.service.evaluate(self.actor, "ui.new_dashboard", context)
        self.assertFalse(unknown.enabled)
        self.assertEqual(unknown.reason, "UNKNOWN_FLAG")
        self.assertFalse(known.enabled)
        self.assertEqual(known.reason, "NO_MATCHING_RULE")

    def test_rollout_is_scoped_by_tenant_site_device_and_profile(self):
        self.create("firmware.extra_sampling", "FIRMWARE_CAPABILITY")
        self.service.set_rule(self.actor, "firmware.extra_sampling", FeatureFlagScope("tenant-a"), True, reason="tenant pilot")
        self.service.set_rule(self.actor, "firmware.extra_sampling", FeatureFlagScope("tenant-a", "site-a"), False, reason="site hold")
        self.service.set_rule(self.actor, "firmware.extra_sampling", FeatureFlagScope("tenant-a", "site-a", "device-a"), True, reason="device pilot")
        exact = FeatureFlagScope("tenant-a", "site-a", "device-a", "profile-a")
        self.service.set_rule(self.actor, "firmware.extra_sampling", exact, False, reason="profile hold")
        self.assertTrue(self.service.evaluate(self.actor, "firmware.extra_sampling", FeatureFlagScope("tenant-a")).enabled)
        self.assertFalse(self.service.evaluate(self.actor, "firmware.extra_sampling", FeatureFlagScope("tenant-a", "site-a")).enabled)
        self.assertTrue(self.service.evaluate(self.actor, "firmware.extra_sampling", FeatureFlagScope("tenant-a", "site-a", "device-a")).enabled)
        self.assertFalse(self.service.evaluate(self.actor, "firmware.extra_sampling", exact).enabled)
        cross_tenant = self.service.evaluate(self.actor, "firmware.extra_sampling", FeatureFlagScope("tenant-b"))
        self.assertFalse(cross_tenant.enabled)
        self.assertEqual(cross_tenant.reason, "TENANT_MISMATCH")

    def test_missing_or_invalid_tenant_context_fails_closed(self):
        self.create()
        for context, reason in [
            (None, "MISSING_CONTEXT"),
            ({"site_id": "site-a"}, "INVALID_CONTEXT"),
            ({"tenant_id": "*", "site_id": "site-a"}, "INVALID_CONTEXT"),
            ("not-a-scope", "INVALID_CONTEXT"),
        ]:
            decision = self.service.evaluate(self.actor, "ui.new_dashboard", context)
            self.assertFalse(decision.enabled)
            self.assertEqual(decision.reason, reason)

    def test_sqlite_concurrent_revision_writes_conflict_without_lost_update(self):
        self.create()
        scope = FeatureFlagScope("tenant-a")
        second_registry = FeatureFlagRegistry(
            Path(self.temporary.name) / "flags.sqlite3",
            clock=lambda: 1_800_000_000.0,
        )
        barrier = threading.Barrier(2)

        def write_rule(registry, enabled):
            barrier.wait(timeout=5)
            return registry.replace_rules(
                "ui.new_dashboard",
                (FeatureFlagRule(scope, enabled),),
                actor=self.actor,
                reason=f"concurrent update enabled={enabled}",
                expected_revision=1,
            )

        successes = []
        conflicts = 0
        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [
                    executor.submit(write_rule, self.registry, True),
                    executor.submit(write_rule, second_registry, False),
                ]
                for future in futures:
                    try:
                        successes.append(future.result(timeout=10))
                    except FeatureFlagConflictError:
                        conflicts += 1
            self.assertEqual(len(successes), 1)
            self.assertEqual(conflicts, 1)
            current = self.registry.get_flag("ui.new_dashboard")
            self.assertEqual(current.revision, 2)
            self.assertEqual(len(self.registry.history("ui.new_dashboard")), 2)
            self.assertTrue(self.registry.verify_audit_chain())
        finally:
            second_registry.close()

    def test_flag_changes_are_audited_and_replayable(self):
        self.create()
        self.service.set_rule(self.actor, "ui.new_dashboard", FeatureFlagScope("tenant-a"), True, reason="enable tenant pilot")
        self.service.set_rule(self.actor, "ui.new_dashboard", FeatureFlagScope("tenant-a", "site-a"), False, reason="hold site")
        history = self.service.history(self.actor, "ui.new_dashboard")
        self.assertEqual([item["action"] for item in history], ["CREATE", "SET_RULES", "SET_RULES"])
        self.assertEqual(history[1]["reason"], "enable tenant pilot")
        self.assertEqual(self.service.replay(self.actor, "ui.new_dashboard", 2).revision, 2)
        self.assertEqual(self.service.replay(self.actor, "ui.new_dashboard", 2).rules[0].enabled, True)
        self.assertIsNone(self.registry.replay("ui.new_dashboard", 99))
        self.assertTrue(self.registry.verify_audit_chain())

    def test_public_package_exposes_only_authorized_service_facade(self):
        import feature_flags

        self.assertFalse(hasattr(feature_flags, "FeatureFlagRegistry"))
        self.assertNotIn("FeatureFlagRegistry", feature_flags.__all__)
        with self.assertRaises(ValueError):
            FeatureFlagService.open(
                Path(self.temporary.name) / "invalid.sqlite3",
                authorizer=None,
            )
        with FeatureFlagService.open(
            Path(self.temporary.name) / "public.sqlite3",
            authorizer=lambda actor, operation, scope: (
                actor.tenant_id == scope.tenant_id and operation in actor.purposes
            ),
        ) as service:
            decision = service.evaluate(
                self.actor, "ui.unknown", FeatureFlagScope("tenant-a")
            )
            self.assertFalse(decision.enabled)
            self.assertEqual(decision.reason, "UNKNOWN_FLAG")

    def test_no_external_feature_flag_account_is_required_for_local_use(self):
        self.create()
        client = __import__("feature_flags").FeatureFlagClient(
            self.service, self.actor, FeatureFlagScope("tenant-a")
        )
        self.assertFalse(client.is_enabled("ui.new_dashboard"))
        self.assertEqual(self.registry.integrity_check(), "ok")
        package_source = (ROOT / "feature_flags" / "core.py").read_text(encoding="utf-8").lower()
        self.assertNotIn("unleash", package_source)
        self.assertNotIn("flagsmith", package_source)

    def test_firmware_snapshot_is_device_and_profile_scoped_and_digest_bound(self):
        self.create("firmware.extra_sampling", "FIRMWARE_CAPABILITY")
        target = FeatureFlagScope("tenant-a", "site-a", "device-a", "profile-a")
        self.service.set_rule(self.actor, "firmware.extra_sampling", target, True, reason="approved device pilot")
        self.create("ui.new_dashboard", "OPTIONAL_UI")
        snapshot = self.service.firmware_snapshot(self.actor, target)
        self.assertEqual(snapshot["target"], target.to_dict())
        self.assertEqual([item["flag_id"] for item in snapshot["flags"]], ["firmware.extra_sampling"])
        self.assertTrue(snapshot["flags"][0]["enabled"])
        self.assertEqual(snapshot["signature_status"], "UNSIGNED")
        self.assertEqual(snapshot["delivery_status"], "NOT_ATTEMPTED")
        self.assertEqual(snapshot["registry_revision"], 3)
        self.assertTrue(verify_firmware_snapshot(snapshot))
        inconsistent = dict(snapshot)
        inconsistent["flags"] = [{**snapshot["flags"][0], "reason": "NO_MATCHING_RULE"}]
        inconsistent_payload = {key: value for key, value in inconsistent.items() if key != "sha256"}
        inconsistent["sha256"] = hashlib.sha256(canonical_json(inconsistent_payload).encode("utf-8")).hexdigest()
        self.assertFalse(verify_firmware_snapshot(inconsistent))
        altered = dict(snapshot)
        altered["flags"] = [{**snapshot["flags"][0], "enabled": False}]
        self.assertFalse(verify_firmware_snapshot(altered))
        missing_device_scope = dict(snapshot)
        missing_device_scope["target"] = {**snapshot["target"], "device_id": None}
        payload = {key: value for key, value in missing_device_scope.items() if key != "sha256"}
        missing_device_scope["sha256"] = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
        self.assertFalse(verify_firmware_snapshot(missing_device_scope))

    def test_safety_critical_flags_cannot_be_created_or_toggled(self):
        with self.assertRaises(FeatureFlagValidationError):
            self.create("ui.fall_detection", "OPTIONAL_UI")
        with self.assertRaises(FeatureFlagValidationError):
            self.create("firmware.watchdog", "FIRMWARE_CAPABILITY")
        with self.assertRaises(FeatureFlagValidationError):
            self.create("safety.fall_detection", "NON_SAFETY_OPERATIONAL")
        with self.assertRaises(FeatureFlagValidationError):
            self.create("ui.fall-detection", "OPTIONAL_UI")
        with self.assertRaises(FeatureFlagValidationError):
            self.create("firmware.secure-boot", "FIRMWARE_CAPABILITY")

    def test_flag_history_replays_exact_revision_and_is_append_only(self):
        self.create()
        self.service.set_rule(self.actor, "ui.new_dashboard", FeatureFlagScope("tenant-a"), True, reason="enable")
        with self.assertRaises(sqlite3.IntegrityError):
            self.registry._db.execute(
                "UPDATE feature_flag_changes SET reason='rewritten' WHERE flag_id='ui.new_dashboard' AND revision=1"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.registry._db.execute(
                "DELETE FROM feature_flag_changes WHERE flag_id='ui.new_dashboard' AND revision=1"
            )
        self.assertEqual(self.service.replay(self.actor, "ui.new_dashboard", 1).rules, ())
        self.assertEqual(self.service.replay(self.actor, "ui.new_dashboard", 2).rules[0].enabled, True)
        self.assertTrue(self.registry.verify_audit_chain())

    def test_authorization_callback_is_mandatory_and_fails_closed(self):
        with self.assertRaises(ValueError):
            FeatureFlagService(self.registry, authorizer=None)
        denied = FeatureFlagService(self.registry, authorizer=lambda _actor, _op, _scope: False)
        with self.assertRaises(FeatureFlagAuthorizationError):
            denied.create_flag(self.actor, "ui.denied", "OPTIONAL_UI", "Denied", reason="must not create")

    def test_authorization_precedes_flag_lookup_for_mutation_and_history(self):
        denied = FeatureFlagService(self.registry, authorizer=lambda _actor, _op, _scope: False)
        scope = FeatureFlagScope("tenant-a", "site-a", "device-a", "profile-a")
        with self.assertRaises(FeatureFlagAuthorizationError):
            denied.set_rule(self.actor, "ui.missing", scope, True, reason="must not reveal existence")
        with self.assertRaises(FeatureFlagAuthorizationError):
            denied.history(self.actor, "ui.missing")
        with self.assertRaises(FeatureFlagAuthorizationError):
            denied.replay(self.actor, "ui.missing", 1)

    def test_authorization_is_required_for_missing_and_invalid_evaluation_contexts(self):
        denied = FeatureFlagService(self.registry, authorizer=lambda _actor, _op, _scope: False)
        for context in (None, {"site_id": "site-a"}, "invalid"):
            with self.subTest(context=context):
                with self.assertRaises(FeatureFlagAuthorizationError):
                    denied.evaluate(self.actor, "ui.unknown", context)


if __name__ == "__main__":
    unittest.main()
