import 'health_status_models.dart';

/// Production adapters map quality-gated helmet-core outputs and explicit
/// upstream freshness state. The Worker UI never estimates physiology or
/// invents a freshness threshold.
abstract interface class HealthStatusRepository {
  Future<HealthStatusSnapshot> loadSnapshot({DateTime? now});
}
