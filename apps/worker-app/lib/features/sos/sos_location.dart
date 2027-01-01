/// Position provenance used only inside the manual SOS screen.
///
/// Coordinates are intentionally not part of WorkerRepository.requestSupport()
/// and must never be logged, persisted, or sent through the current Worker API.
class SosLocationSnapshot {
  SosLocationSnapshot({
    required this.latitude,
    required this.longitude,
    required this.accuracyMeters,
    required this.capturedAtUtc,
    required this.source,
  }) {
    if (!latitude.isFinite || latitude < -90 || latitude > 90) {
      throw ArgumentError.value(latitude, 'latitude');
    }
    if (!longitude.isFinite || longitude < -180 || longitude > 180) {
      throw ArgumentError.value(longitude, 'longitude');
    }
    if (!accuracyMeters.isFinite || accuracyMeters < 0) {
      throw ArgumentError.value(accuracyMeters, 'accuracyMeters');
    }
    if (source.trim().isEmpty) {
      throw ArgumentError.value(source, 'source');
    }
  }

  final double latitude;
  final double longitude;
  final double accuracyMeters;
  final DateTime capturedAtUtc;
  final String source;

  String get accuracyLabel => '±${accuracyMeters.toStringAsFixed(1)} m';

  String get capturedAtLabel => capturedAtUtc.toUtc().toIso8601String();
}

/// Supplies an optional, current position snapshot after the worker confirms SOS.
abstract interface class SosLocationProvider {
  Future<SosLocationSnapshot?> currentPosition();
}

/// Production default until a separately reviewed platform provider is wired in.
class UnavailableSosLocationProvider implements SosLocationProvider {
  const UnavailableSosLocationProvider();

  @override
  Future<SosLocationSnapshot?> currentPosition() async => null;
}
