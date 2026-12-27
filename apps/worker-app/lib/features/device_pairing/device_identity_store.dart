import 'dart:io';

/// Persists only the pseudonymous identifier of the worker's assigned device.
/// Authentication tokens, worker IDs, tenant IDs, and telemetry never belong here.
abstract interface class DeviceIdentityStore {
  Future<String?> readDeviceId();

  Future<void> writeDeviceId(String deviceId);
}

class FileDeviceIdentityStore implements DeviceIdentityStore {
  FileDeviceIdentityStore(this.file);

  final File file;

  static final RegExp _deviceIdPattern = RegExp(
    r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$',
  );

  @override
  Future<String?> readDeviceId() async {
    if (!await file.exists()) return null;
    final value = (await file.readAsString()).trim();
    if (!_isValidDeviceId(value)) {
      throw const FormatException('Stored device identity is invalid.');
    }
    return value;
  }

  @override
  Future<void> writeDeviceId(String deviceId) async {
    if (!_isValidDeviceId(deviceId)) {
      throw ArgumentError.value(deviceId, 'deviceId');
    }
    await file.parent.create(recursive: true);
    final temporary = File('${file.path}.tmp');
    await temporary.writeAsString(deviceId, flush: true);
    await temporary.rename(file.path);
  }

  bool _isValidDeviceId(String value) =>
      value == value.trim() && _deviceIdPattern.hasMatch(value);
}

/// Volatile identity store for deterministic demo mode and unit tests only.
class InMemoryDeviceIdentityStore implements DeviceIdentityStore {
  String? _deviceId;

  @override
  Future<String?> readDeviceId() async => _deviceId;

  @override
  Future<void> writeDeviceId(String deviceId) async {
    _deviceId = deviceId;
  }
}
