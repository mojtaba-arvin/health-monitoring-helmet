2026-12-27T08:22:30.9232916Z import 'package:workerapp/core/api/worker_api_client.dart';
2026-12-27T08:22:30.9233733Z import 'package:workerapp/core/models/worker_models.dart';
2026-12-27T08:22:30.9234224Z import 'package:workerapp/core/repository/worker_api_repository.dart';
2026-12-27T08:22:30.9234448Z 
2026-12-27T08:22:30.9234543Z import 'device_identity_store.dart';
2026-12-27T08:22:30.9234702Z 
2026-12-27T08:22:30.9234865Z enum PairingTransportStatus { connected, unavailable, rejected, failed }
2026-12-27T08:22:30.9235103Z 
2026-12-27T08:22:30.9235198Z class PairingTransportResult {
2026-12-27T08:22:30.9235420Z   const PairingTransportResult({
2026-12-27T08:22:30.9235633Z     required this.status,
2026-12-27T08:22:30.9235823Z     required this.message,
2026-12-27T08:22:30.9236018Z     this.deviceId,
2026-12-27T08:22:30.9236192Z     this.simulated = false,
2026-12-27T08:22:30.9236467Z   });
2026-12-27T08:22:30.9236602Z 
2026-12-27T08:22:30.9236734Z   final PairingTransportStatus status;
2026-12-27T08:22:30.9237087Z   final String message;
2026-12-27T08:22:30.9237370Z   final String? deviceId;
2026-12-27T08:22:30.9237666Z   final bool simulated;
2026-12-27T08:22:30.9237945Z }
2026-12-27T08:22:30.9238075Z 
2026-12-27T08:22:30.9238355Z /// Server-derived, non-secret context for one authenticated worker assignment.
2026-12-27T08:22:30.9239191Z /// The bearer token is deliberately not copied into this value or persisted.
2026-12-27T08:22:30.9239754Z class WorkerPairingAuthorizationContext {
2026-12-27T08:22:30.9240009Z   const WorkerPairingAuthorizationContext({
2026-12-27T08:22:30.9240249Z     required this.workerId,
2026-12-27T08:22:30.9240455Z     required this.assignedDeviceId,
2026-12-27T08:22:30.9240660Z   });
2026-12-27T08:22:30.9240750Z 
2026-12-27T08:22:30.9240823Z   final String workerId;
2026-12-27T08:22:30.9241018Z   final String assignedDeviceId;
2026-12-27T08:22:30.9241153Z 
2026-12-27T08:22:30.9241227Z   bool get isValid =>
2026-12-27T08:22:30.9241522Z       _isSafeIdentifier(workerId) && _isSafeIdentifier(assignedDeviceId);
2026-12-27T08:22:30.9241753Z 
2026-12-27T08:22:30.9241859Z   static bool _isSafeIdentifier(String value) =>
2026-12-27T08:22:30.9242167Z       RegExp(r'^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$').hasMatch(value);
2026-12-27T08:22:30.9242421Z }
2026-12-27T08:22:30.9242508Z 
2026-12-27T08:22:30.9242658Z abstract interface class WorkerPairingAuthorizationProvider {
2026-12-27T08:22:30.9242985Z   Future<WorkerPairingAuthorizationContext?> load();
2026-12-27T08:22:30.9243225Z }
2026-12-27T08:22:30.9243306Z 
2026-12-27T08:22:30.9243416Z abstract interface class PairingTransportAdapter {
2026-12-27T08:22:30.9243867Z   Future<PairingTransportResult> connect(
2026-12-27T08:22:30.9244120Z     WorkerPairingAuthorizationContext context,
2026-12-27T08:22:30.9244343Z   );
2026-12-27T08:22:30.9244431Z 
2026-12-27T08:22:30.9244519Z   Future<void> disconnect(String deviceId);
2026-12-27T08:22:30.9244738Z }
2026-12-27T08:22:30.9244812Z 
2026-12-27T08:22:30.9244965Z /// Loads both the worker principal and the single assigned device from the
2026-12-27T08:22:30.9245366Z /// existing authenticated Worker API. No client-supplied device ID is authority.
2026-12-27T08:22:30.9245721Z class WorkerApiPairingAuthorizationProvider
2026-12-27T08:22:30.9245996Z     implements WorkerPairingAuthorizationProvider {
2026-12-27T08:22:30.9246307Z   const WorkerApiPairingAuthorizationProvider(this.client);
2026-12-27T08:22:30.9246504Z 
2026-12-27T08:22:30.9246590Z   final WorkerApiClient client;
2026-12-27T08:22:30.9246724Z 
2026-12-27T08:22:30.9246790Z   @override
2026-12-27T08:22:30.9247007Z   Future<WorkerPairingAuthorizationContext?> load() async {
2026-12-27T08:22:30.9247314Z     final profile = await client.getJson('/v1/worker/me');
2026-12-27T08:22:30.9247642Z     if (profile['role'] != 'worker' || profile['assigned_device_count'] != 1) {
2026-12-27T08:22:30.9247925Z       return null;
2026-12-27T08:22:30.9248092Z     }
2026-12-27T08:22:30.9248266Z     final workerId = profile['worker_id'];
2026-12-27T08:22:30.9248536Z     final device = await client.getJson('/v1/worker/device');
2026-12-27T08:22:30.9248801Z     final deviceId = device['device_id'];
2026-12-27T08:22:30.9249332Z     if (workerId is! String || deviceId is! String) return null;
2026-12-27T08:22:30.9249636Z     final context = WorkerPairingAuthorizationContext(
2026-12-27T08:22:30.9249893Z       workerId: workerId,
2026-12-27T08:22:30.9250089Z       assignedDeviceId: deviceId,
2026-12-27T08:22:30.9250283Z     );
2026-12-27T08:22:30.9250459Z     return context.isValid ? context : null;
2026-12-27T08:22:30.9250673Z   }
2026-12-27T08:22:30.9250816Z }
2026-12-27T08:22:30.9250895Z 
2026-12-27T08:22:30.9251037Z /// Deterministic BLE fixture. It never requests a platform Bluetooth
2026-12-27T08:22:30.9251391Z /// permission and never claims that a physical helmet was contacted.
2026-12-27T08:22:30.9251750Z class SimulatedBlePairingAdapter implements PairingTransportAdapter {
2026-12-27T08:22:30.9252131Z   const SimulatedBlePairingAdapter({required this.availableDeviceIds});
2026-12-27T08:22:30.9252362Z 
2026-12-27T08:22:30.9252444Z   final Set<String> availableDeviceIds;
2026-12-27T08:22:30.9252587Z 
2026-12-27T08:22:30.9252671Z   @override
2026-12-27T08:22:30.9252845Z   Future<PairingTransportResult> connect(
2026-12-27T08:22:30.9253093Z     WorkerPairingAuthorizationContext context,
2026-12-27T08:22:30.9253321Z   ) async {
2026-12-27T08:22:30.9253733Z     if (!availableDeviceIds.contains(context.assignedDeviceId)) {
2026-12-27T08:22:30.9254077Z       return const PairingTransportResult(
2026-12-27T08:22:30.9254334Z         status: PairingTransportStatus.unavailable,
2026-12-27T08:22:30.9254653Z         message: 'The assigned helmet is not available over simulated BLE.',
2026-12-27T08:22:30.9254950Z         simulated: true,
2026-12-27T08:22:30.9255129Z       );
2026-12-27T08:22:30.9255274Z     }
2026-12-27T08:22:30.9255444Z     return PairingTransportResult(
2026-12-27T08:22:30.9255687Z       status: PairingTransportStatus.connected,
2026-12-27T08:22:30.9255939Z       deviceId: context.assignedDeviceId,
2026-12-27T08:22:30.9256349Z       message: 'Simulation only: connected to the assigned helmet over BLE.',
2026-12-27T08:22:30.9256832Z       simulated: true,
2026-12-27T08:22:30.9257089Z     );
2026-12-27T08:22:30.9257295Z   }
2026-12-27T08:22:30.9257412Z 
2026-12-27T08:22:30.9257512Z   @override
2026-12-27T08:22:30.9257792Z   Future<void> disconnect(String deviceId) async {}
2026-12-27T08:22:30.9258164Z }
2026-12-27T08:22:30.9258282Z 
2026-12-27T08:22:30.9258550Z /// HTTP fallback over the existing worker-scoped API v1 contract. API v1 has
2026-12-27T08:22:30.9259191Z /// no worker-scoped WebSocket route, so this adapter intentionally does not
2026-12-27T08:22:30.9259722Z /// invent one or reuse operator/responder streams.
2026-12-27T08:22:30.9260309Z class WorkerApiGatewayPairingAdapter implements PairingTransportAdapter {
2026-12-27T08:22:30.9260915Z   const WorkerApiGatewayPairingAdapter(this.client);
2026-12-27T08:22:30.9261212Z 
2026-12-27T08:22:30.9261344Z   final WorkerApiClient client;
2026-12-27T08:22:30.9261560Z 
2026-12-27T08:22:30.9261659Z   @override
2026-12-27T08:22:30.9261939Z   Future<PairingTransportResult> connect(
2026-12-27T08:22:30.9262514Z     WorkerPairingAuthorizationContext context,
2026-12-27T08:22:30.9263006Z   ) async {
2026-12-27T08:22:30.9263312Z     final profile = await client.getJson('/v1/worker/me');
2026-12-27T08:22:30.9263960Z     final device = await client.getJson('/v1/worker/device');
2026-12-27T08:22:30.9264393Z     if (profile['role'] != 'worker' ||
2026-12-27T08:22:30.9264749Z         profile['assigned_device_count'] != 1 ||
2026-12-27T08:22:30.9265140Z         profile['worker_id'] != context.workerId ||
2026-12-27T08:22:30.9265567Z         device['device_id'] != context.assignedDeviceId) {
2026-12-27T08:22:30.9265980Z       return const PairingTransportResult(
2026-12-27T08:22:30.9266264Z         status: PairingTransportStatus.rejected,
2026-12-27T08:22:30.9266569Z         message: 'The worker assignment changed. Sign in again and retry.',
2026-12-27T08:22:30.9266848Z       );
2026-12-27T08:22:30.9266997Z     }
2026-12-27T08:22:30.9267160Z     if (device['state'] != 'ready') {
2026-12-27T08:22:30.9267682Z       return const PairingTransportResult(
2026-12-27T08:22:30.9267936Z         status: PairingTransportStatus.unavailable,
2026-12-27T08:22:30.9268175Z         message:
2026-12-27T08:22:30.9268416Z             'The assigned helmet is not currently reachable through Gateway.',
2026-12-27T08:22:30.9268693Z       );
2026-12-27T08:22:30.9268836Z     }
2026-12-27T08:22:30.9269007Z     return PairingTransportResult(
2026-12-27T08:22:30.9269248Z       status: PairingTransportStatus.connected,
2026-12-27T08:22:30.9269499Z       deviceId: context.assignedDeviceId,
2026-12-27T08:22:30.9269706Z       message:
2026-12-27T08:22:30.9270049Z           'Bluetooth is unavailable. The assigned helmet is reachable through the authenticated Gateway fallback.',
2026-12-27T08:22:30.9270427Z     );
2026-12-27T08:22:30.9270578Z   }
2026-12-27T08:22:30.9270666Z 
2026-12-27T08:22:30.9270731Z   @override
2026-12-27T08:22:30.9270925Z   Future<void> disconnect(String deviceId) async {}
2026-12-27T08:22:30.9271165Z }
2026-12-27T08:22:30.9271250Z 
2026-12-27T08:22:30.9271426Z class WorkerDevicePairingController implements WorkerPairingController {
2026-12-27T08:22:30.9271757Z   const WorkerDevicePairingController({
2026-12-27T08:22:30.9272013Z     required this.authorizationProvider,
2026-12-27T08:22:30.9272238Z     required this.ble,
2026-12-27T08:22:30.9272425Z     required this.gateway,
2026-12-27T08:22:30.9272622Z     required this.identityStore,
2026-12-27T08:22:30.9272814Z   });
2026-12-27T08:22:30.9272902Z 
2026-12-27T08:22:30.9273059Z   final WorkerPairingAuthorizationProvider authorizationProvider;
2026-12-27T08:22:30.9273361Z   final PairingTransportAdapter ble;
2026-12-27T08:22:30.9273845Z   final PairingTransportAdapter gateway;
2026-12-27T08:22:30.9274092Z   final DeviceIdentityStore identityStore;
2026-12-27T08:22:30.9274248Z 
2026-12-27T08:22:30.9274318Z   @override
2026-12-27T08:22:30.9274515Z   Future<PairingResult> pairAssignedDevice() async {
2026-12-27T08:22:30.9274753Z     try {
2026-12-27T08:22:30.9274968Z       final context = await authorizationProvider.load();
2026-12-27T08:22:30.9275248Z       if (context == null || !context.isValid) {
2026-12-27T08:22:30.9275482Z         return const PairingResult(
2026-12-27T08:22:30.9275695Z           connected: false,
2026-12-27T08:22:30.9275879Z           simulated: false,
2026-12-27T08:22:30.9276116Z           message: 'Sign in again to pair your assigned helmet.',
2026-12-27T08:22:30.9276365Z         );
2026-12-27T08:22:30.9276517Z       }
2026-12-27T08:22:30.9276602Z 
2026-12-27T08:22:30.9276697Z       final bleResult = await ble.connect(context);
2026-12-27T08:22:30.9277002Z       if (bleResult.status == PairingTransportStatus.connected) {
2026-12-27T08:22:30.9277280Z         return _persistConnectedResult(
2026-12-27T08:22:30.9277490Z           context,
2026-12-27T08:22:30.9277647Z           ble,
2026-12-27T08:22:30.9277808Z           bleResult,
2026-12-27T08:22:30.9278005Z           successMessage: bleResult.message,
2026-12-27T08:22:30.9278280Z         );
2026-12-27T08:22:30.9278443Z       }
2026-12-27T08:22:30.9278675Z       if (bleResult.status != PairingTransportStatus.unavailable) {
2026-12-27T08:22:30.9278974Z         return _notConnected(bleResult);
2026-12-27T08:22:30.9279186Z       }
2026-12-27T08:22:30.9279271Z 
2026-12-27T08:22:30.9279410Z       // Fallback receives the same immutable server-derived context and
2026-12-27T08:22:30.9279743Z       // cannot select a different tenant, worker, or device.
2026-12-27T08:22:30.9280238Z       final gatewayResult = await gateway.connect(context);
2026-12-27T08:22:30.9280764Z       if (gatewayResult.status != PairingTransportStatus.connected) {
2026-12-27T08:22:30.9281149Z         return _notConnected(gatewayResult);
2026-12-27T08:22:30.9281366Z       }
2026-12-27T08:22:30.9281544Z       return _persistConnectedResult(
2026-12-27T08:22:30.9281752Z         context,
2026-12-27T08:22:30.9281917Z         gateway,
2026-12-27T08:22:30.9282082Z         gatewayResult,
2026-12-27T08:22:30.9282430Z         successMessage: gatewayResult.message,
2026-12-27T08:22:30.9282754Z       );
2026-12-27T08:22:30.9282948Z     } catch (_) {
2026-12-27T08:22:30.9283214Z       return const PairingResult(
2026-12-27T08:22:30.9283664Z         connected: false,
2026-12-27T08:22:30.9283962Z         simulated: false,
2026-12-27T08:22:30.9284236Z         message:
2026-12-27T08:22:30.9284614Z             'Pairing could not be completed. Check the connection and retry.',
2026-12-27T08:22:30.9285063Z       );
2026-12-27T08:22:30.9285296Z     }
2026-12-27T08:22:30.9285582Z   }
2026-12-27T08:22:30.9285753Z 
2026-12-27T08:22:30.9285986Z   Future<PairingResult> _persistConnectedResult(
2026-12-27T08:22:30.9286506Z     WorkerPairingAuthorizationContext context,
2026-12-27T08:22:30.9286900Z     PairingTransportAdapter adapter,
2026-12-27T08:22:30.9287143Z     PairingTransportResult result, {
2026-12-27T08:22:30.9287364Z     required String successMessage,
2026-12-27T08:22:30.9287564Z   }) async {
2026-12-27T08:22:30.9287790Z     if (result.deviceId != context.assignedDeviceId) {
2026-12-27T08:22:30.9288144Z       await adapter.disconnect(result.deviceId ?? context.assignedDeviceId);
2026-12-27T08:22:30.9288467Z       return const PairingResult(
2026-12-27T08:22:30.9288699Z         connected: false,
2026-12-27T08:22:30.9288890Z         simulated: false,
2026-12-27T08:22:30.9289071Z         message:
2026-12-27T08:22:30.9289329Z             'This helmet is not assigned to your account. Contact your supervisor.',
2026-12-27T08:22:30.9289628Z       );
2026-12-27T08:22:30.9289774Z     }
2026-12-27T08:22:30.9289931Z     try {
2026-12-27T08:22:30.9290162Z       await identityStore.writeDeviceId(context.assignedDeviceId);
2026-12-27T08:22:30.9290436Z     } catch (_) {
2026-12-27T08:22:30.9290645Z       await adapter.disconnect(context.assignedDeviceId);
2026-12-27T08:22:30.9290911Z       return const PairingResult(
2026-12-27T08:22:30.9291113Z         connected: false,
2026-12-27T08:22:30.9291293Z         simulated: false,
2026-12-27T08:22:30.9291466Z         message:
2026-12-27T08:22:30.9291715Z             'The device identity could not be saved. Disconnect and retry.',
2026-12-27T08:22:30.9291984Z       );
2026-12-27T08:22:30.9292130Z     }
2026-12-27T08:22:30.9292289Z     return PairingResult(
2026-12-27T08:22:30.9292470Z       connected: true,
2026-12-27T08:22:30.9292667Z       simulated: result.simulated,
2026-12-27T08:22:30.9292878Z       message: successMessage,
2026-12-27T08:22:30.9293070Z     );
2026-12-27T08:22:30.9293216Z   }
2026-12-27T08:22:30.9293303Z 
2026-12-27T08:22:30.9293445Z   PairingResult _notConnected(PairingTransportResult result) {
2026-12-27T08:22:30.9294052Z     final rejected = result.status == PairingTransportStatus.rejected;
2026-12-27T08:22:30.9294349Z     return PairingResult(
2026-12-27T08:22:30.9294529Z       connected: false,
2026-12-27T08:22:30.9294728Z       simulated: result.simulated,
2026-12-27T08:22:30.9294932Z       message: rejected
2026-12-27T08:22:30.9295198Z           ? 'This helmet is not assigned to your account. Contact your supervisor.'
2026-12-27T08:22:30.9295499Z           : result.message,
2026-12-27T08:22:30.9295691Z     );
2026-12-27T08:22:30.9295840Z   }
2026-12-27T08:22:30.9295987Z }
2026-12-27T08:22:30.9296244Z 