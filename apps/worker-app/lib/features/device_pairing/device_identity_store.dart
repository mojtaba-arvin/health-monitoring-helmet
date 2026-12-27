2026-12-27T08:22:30.9211470Z import 'dart:io';
2026-12-27T08:22:30.9211567Z 
2026-12-27T08:22:30.9211741Z /// Persists only the pseudonymous identifier of the worker's assigned device.
2026-12-27T08:22:30.9212208Z /// Authentication tokens, worker IDs, tenant IDs, and telemetry never belong here.
2026-12-27T08:22:30.9212771Z abstract interface class DeviceIdentityStore {
2026-12-27T08:22:30.9213162Z   Future<String?> readDeviceId();
2026-12-27T08:22:30.9213385Z 
2026-12-27T08:22:30.9213668Z   Future<void> writeDeviceId(String deviceId);
2026-12-27T08:22:30.9214022Z }
2026-12-27T08:22:30.9214150Z 
2026-12-27T08:22:30.9214387Z class FileDeviceIdentityStore implements DeviceIdentityStore {
2026-12-27T08:22:30.9214928Z   FileDeviceIdentityStore(this.file);
2026-12-27T08:22:30.9215251Z 
2026-12-27T08:22:30.9215408Z   final File file;
2026-12-27T08:22:30.9215618Z 
2026-12-27T08:22:30.9215804Z   static final RegExp _deviceIdPattern = RegExp(
2026-12-27T08:22:30.9216225Z     r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$',
2026-12-27T08:22:30.9216441Z   );
2026-12-27T08:22:30.9216521Z 
2026-12-27T08:22:30.9216592Z   @override
2026-12-27T08:22:30.9216764Z   Future<String?> readDeviceId() async {
2026-12-27T08:22:30.9216998Z     if (!await file.exists()) return null;
2026-12-27T08:22:30.9217258Z     final value = (await file.readAsString()).trim();
2026-12-27T08:22:30.9217511Z     if (!_isValidDeviceId(value)) {
2026-12-27T08:22:30.9217791Z       throw const FormatException('Stored device identity is invalid.');
2026-12-27T08:22:30.9218069Z     }
2026-12-27T08:22:30.9218236Z     return value;
2026-12-27T08:22:30.9218394Z   }
2026-12-27T08:22:30.9218478Z 
2026-12-27T08:22:30.9218542Z   @override
2026-12-27T08:22:30.9218739Z   Future<void> writeDeviceId(String deviceId) async {
2026-12-27T08:22:30.9218991Z     if (!_isValidDeviceId(deviceId)) {
2026-12-27T08:22:30.9219239Z       throw ArgumentError.value(deviceId, 'deviceId');
2026-12-27T08:22:30.9219468Z     }
2026-12-27T08:22:30.9219653Z     await file.parent.create(recursive: true);
2026-12-27T08:22:30.9219907Z     final temporary = File('${file.path}.tmp');
2026-12-27T08:22:30.9220185Z     await temporary.writeAsString(deviceId, flush: true);
2026-12-27T08:22:30.9220448Z     await temporary.rename(file.path);
2026-12-27T08:22:30.9220655Z   }
2026-12-27T08:22:30.9220732Z 
2026-12-27T08:22:30.9220822Z   bool _isValidDeviceId(String value) =>
2026-12-27T08:22:30.9221089Z       value == value.trim() && _deviceIdPattern.hasMatch(value);
2026-12-27T08:22:30.9221345Z }
2026-12-27T08:22:30.9221601Z 