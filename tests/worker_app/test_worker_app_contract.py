from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "apps" / "worker-app"
WORKFLOW = ROOT / ".github" / "workflows" / "worker-app-ci.yml"


class WorkerAppContractTests(unittest.TestCase):
    def test_flutter_project_and_android_ios_build_contract_exist(self):
        pubspec = (APP / "pubspec.yaml").read_text(encoding="utf-8")
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("name: workerapp", pubspec)
        self.assertIn("flutter: 3.44.0", pubspec)
        self.assertIn("flutter create --platforms=android,ios", workflow)
        self.assertIn("flutter build apk --debug", workflow)
        self.assertIn("actions/upload-artifact@b7c566a772e6b6bfb58ed0dc250532a479d7789f", workflow)
        self.assertIn("flutter build ios --simulator --no-codesign", workflow)
        self.assertIn("runs-on: macos-latest", workflow)
        self.assertIn(
            "subosito/flutter-action@1a449444c387b1966244ae4d4f8c696479add0b2",
            workflow,
        )

    def test_worker_permission_boundary_is_distinct_from_responder(self):
        source = (APP / "lib" / "core" / "security" / "worker_permissions.dart").read_text(
            encoding="utf-8"
        )
        self.assertIn("viewAssignedDeviceStatus", source)
        self.assertIn("acknowledgeLocalStatus", source)
        self.assertIn("requestSupport", source)
        self.assertIn("canAssignIncidents => false", source)
        self.assertIn("canCloseResponderIncidents => false", source)
        self.assertIn("canViewFleet => false", source)
        self.assertIn("canAdministerGateway => false", source)

    def test_api_client_requires_versioned_bearer_auth_and_does_not_log_secrets(self):
        source = (APP / "lib" / "core" / "api" / "worker_api_client.dart").read_text(
            encoding="utf-8"
        )
        self.assertIn("path.startsWith('/v1/')", source)
        self.assertIn("HttpHeaders.authorizationHeader", source)
        self.assertIn("Bearer $token", source)
        api_repository = (APP / "lib" / "core" / "repository" / "worker_api_repository.dart").read_text(
            encoding="utf-8"
        )
        self.assertIn("class WorkerApiRepository", api_repository)
        self.assertIn("required this.routes", api_repository)
        for forbidden in (
            "print(",
            "debugPrint(",
            "SharedPreferences",
            "FlutterSecureStorage",
            "localStorage",
            "sessionStorage",
        ):
            self.assertNotIn(forbidden, source)

    def test_demo_mode_never_claims_real_delivery_or_hardware_connection(self):
        repository = (
            APP / "lib" / "core" / "repository" / "demo_worker_repository.dart"
        ).read_text(encoding="utf-8")
        help_screen = (
            APP / "lib" / "features" / "sos" / "sos_screen.dart"
        ).read_text(encoding="utf-8")
        pairing_screen = (
            APP / "lib" / "features" / "pairing" / "pairing_screen.dart"
        ).read_text(encoding="utf-8")
        self.assertIn("demo_not_sent", repository)
        self.assertIn("no request was sent", repository)
        self.assertIn("No Bluetooth connection was attempted", repository)
        self.assertIn("does not contact anyone", help_screen)
        self.assertIn("does not request", pairing_screen)

    def test_worker_features_have_separate_navigation(self):
        app = (APP / "lib" / "app" / "worker_app.dart").read_text(
            encoding="utf-8"
        )
        for screen in (
            "StatusScreen",
            "AlertsScreen",
            "SosScreen",
            "PairingScreen",
            "PrivacyScreen",
        ):
            self.assertIn(screen, app)
        self.assertNotIn("Responder queue", app)
        self.assertNotIn("Mission assignment", app)

    def test_privacy_defaults_off_and_demo_preference_is_not_persisted(self):
        models = (APP / "lib" / "core" / "models" / "worker_models.dart").read_text(
            encoding="utf-8"
        )
        repository = (
            APP / "lib" / "core" / "repository" / "demo_worker_repository.dart"
        ).read_text(encoding="utf-8")
        screen = (
            APP / "lib" / "features" / "privacy" / "privacy_screen.dart"
        ).read_text(encoding="utf-8")
        self.assertIn("shareOptionalDiagnostics = false", models)
        self.assertIn("const WorkerPrivacyPreferences()", repository)
        self.assertIn("in memory only", screen)
        self.assertIn("no telemetry is sent", screen)

    def test_live_backend_gap_fails_closed_instead_of_reusing_other_roles(self):
        readme = (APP / "README.md").read_text(encoding="utf-8")
        self.assertIn("worker-specific API routes", readme)
        self.assertIn("worker principal", readme)
        self.assertIn("does not reuse operator or responder credentials", readme)
        self.assertIn("Live API integration stays disabled", readme)


if __name__ == "__main__":
    unittest.main()
