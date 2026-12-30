import 'health_status_models.dart';

abstract interface class HealthStatusRepository {
  Future<HealthStatusSnapshot> loadSnapshot({DateTime? now});
}
