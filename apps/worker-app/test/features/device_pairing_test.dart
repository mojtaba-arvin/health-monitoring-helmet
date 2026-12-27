2026-12-27T08:22:30.9465160Z import 'dart:async';
2026-12-27T08:22:30.9465258Z import 'dart:convert';
2026-12-27T08:22:30.9465332Z import 'dart:io';
2026-12-27T08:22:30.9465336Z 
2026-12-27T08:22:30.9465440Z import 'package:flutter/material.dart';
2026-12-27T08:22:30.9465555Z import 'package:flutter_test/flutter_test.dart';
2026-12-27T08:22:30.9465693Z import 'package:workerapp/core/api/worker_api_client.dart';
2026-12-27T08:22:30.9465825Z import 'package:workerapp/core/models/worker_models.dart';
2026-12-27T08:22:30.9465990Z import 'package:workerapp/core/repository/demo_worker_repository.dart';
2026-12-27T08:22:30.9466167Z import 'package:workerapp/features/device_pairing/device_identity_store.dart';
2026-12-27T08:22:30.9466359Z import 'package:workerapp/features/device_pairing/device_pairing_controller.dart';
2026-12-27T08:22:30.9466505Z import 'package:workerapp/features/pairing/pairing_screen.dart';
2026-12-27T08:22:30.9466509Z 
2026-12-27T08:22:30.9466626Z const _context = WorkerPairingAuthorizationContext(
2026-12-27T08:22:30.9466712Z   workerId: 'worker-a',
2026-12-27T08:22:30.9467070Z   assignedDeviceId: 'device-a',
2026-12-27T08:22:30.9467220Z );
2026-12-27T08:22:30.9467347Z 
2026-12-27T08:22:30.9467484Z class _FixedAuthorizationProvider
2026-12-27T08:22:30.9467676Z     implements WorkerPairingAuthorizationProvider {
2026-12-27T08:22:30.9467846Z   const _FixedAuthorizationProvider(this.context);
2026-12-27T08:22:30.9467857Z 
2026-12-27T08:22:30.9468030Z   final WorkerPairingAuthorizationContext? context;
2026-12-27T08:22:30.9468036Z 
2026-12-27T08:22:30.9468142Z   @override
2026-12-27T08:22:30.9468395Z   Future<WorkerPairingAuthorizationContext?> load() async => context;
2026-12-27T08:22:30.9468500Z }
2026-12-27T08:22:30.9468504Z 
2026-12-27T08:22:30.9468716Z class _MemoryIdentityStore implements DeviceIdentityStore {
2026-12-27T08:22:30.9468815Z   String? value;
2026-12-27T08:22:30.9468820Z 
2026-12-27T08:22:30.9468918Z   @override
2026-12-27T08:22:30.9469094Z   Future<String?> readDeviceId() async => value;
2026-12-27T08:22:30.9469099Z 
2026-12-27T08:22:30.9469196Z   @override
2026-12-27T08:22:30.9469371Z   Future<void> writeDeviceId(String deviceId) async {
2026-12-27T08:22:30.9469483Z     value = deviceId;
2026-12-27T08:22:30.9469583Z   }
2026-12-27T08:22:30.9469675Z }
2026-12-27T08:22:30.9469679Z 
2026-12-27T08:22:30.9469922Z class _FakePairingTransport implements PairingTransportAdapter {
2026-12-27T08:22:30.9470080Z   _FakePairingTransport(this.result);
2026-12-27T08:22:30.9470097Z 
2026-12-27T08:22:30.9470250Z   final PairingTransportResult result;
2026-12-27T08:22:30.9470577Z   final List<WorkerPairingAuthorizationContext> contexts = [];
2026-12-27T08:22:30.9470796Z   final List<String> disconnectedDeviceIds = [];
2026-12-27T08:22:30.9470801Z 
2026-12-27T08:22:30.9470954Z   @override
2026-12-27T08:22:30.9471121Z   Future<PairingTransportResult> connect(
2026-12-27T08:22:30.9471263Z     WorkerPairingAuthorizationContext context,
2026-12-27T08:22:30.9471373Z   ) async {
2026-12-27T08:22:30.9471491Z     contexts.add(context);
2026-12-27T08:22:30.9471592Z     return result;
2026-12-27T08:22:30.9471703Z   }
2026-12-27T08:22:30.9471708Z 
2026-12-27T08:22:30.9471805Z   @override
2026-12-27T08:22:30.9471959Z   Future<void> disconnect(String deviceId) async {
2026-12-27T08:22:30.9472107Z     disconnectedDeviceIds.add(deviceId);
2026-12-27T08:22:30.9472200Z   }
2026-12-27T08:22:30.9472299Z }
2026-12-27T08:22:30.9472304Z 
2026-12-27T08:22:30.9472536Z class _FakeTokenProvider implements WorkerAccessTokenProvider {
2026-12-27T08:22:30.9472627Z   @override
2026-12-27T08:22:30.9472848Z   Future<String?> readAccessToken() async => 'test-worker-token';
2026-12-27T08:22:30.9472944Z }
2026-12-27T08:22:30.9472949Z 
2026-12-27T08:22:30.9473167Z class _FakeWorkerApiTransport implements WorkerApiTransport {
2026-12-27T08:22:30.9473290Z   final List<Uri> uris = [];
2026-12-27T08:22:30.9473449Z   final List<Map<String, String>> sentHeaders = [];
2026-12-27T08:22:30.9473454Z 
2026-12-27T08:22:30.9473811Z   @override
2026-12-27T08:22:30.9473947Z   Future<WorkerApiResponse> send({
2026-12-27T08:22:30.9474078Z     required String method,
2026-12-27T08:22:30.9474180Z     required Uri uri,
2026-12-27T08:22:30.9474312Z     required Map<String, String> headers,
2026-12-27T08:22:30.9474412Z     String? body,
2026-12-27T08:22:30.9474511Z   }) async {
2026-12-27T08:22:30.9474618Z     uris.add(uri);
2026-12-27T08:22:30.9474824Z     sentHeaders.add(Map<String, String>.unmodifiable(headers));
2026-12-27T08:22:30.9474935Z     if (method != 'GET') {
2026-12-27T08:22:30.9475149Z       return const WorkerApiResponse(statusCode: 405, body: '{}');
2026-12-27T08:22:30.9475242Z     }
2026-12-27T08:22:30.9475375Z     if (uri.path == '/v1/worker/me') {
2026-12-27T08:22:30.9475483Z       return WorkerApiResponse(
2026-12-27T08:22:30.9475567Z         statusCode: 200,
2026-12-27T08:22:30.9475647Z         body: jsonEncode({
2026-12-27T08:22:30.9475727Z           'worker_id': 'worker-a',
2026-12-27T08:22:30.9475807Z           'role': 'worker',
2026-12-27T08:22:30.9475893Z           'assigned_device_count': 1,
2026-12-27T08:22:30.9476191Z         }),
2026-12-27T08:22:30.9476265Z       );
2026-12-27T08:22:30.9476331Z     }
2026-12-27T08:22:30.9476422Z     if (uri.path == '/v1/worker/device') {
2026-12-27T08:22:30.9476514Z       return WorkerApiResponse(
2026-12-27T08:22:30.9476588Z         statusCode: 200,
2026-12-27T08:22:30.9476669Z         body: jsonEncode({
2026-12-27T08:22:30.9476749Z           'device_id': 'device-a',
2026-12-27T08:22:30.9476839Z           'device_label': 'Assigned helmet',
2026-12-27T08:22:30.9476919Z           'state': 'ready',
2026-12-27T08:22:30.9477040Z           'detail': 'Latest operational status received.',
2026-12-27T08:22:30.9477299Z           'source_label': 'Synthetic operational status',
2026-12-27T08:22:30.9477397Z         }),
2026-12-27T08:22:30.9477465Z       );
2026-12-27T08:22:30.9477537Z     }
2026-12-27T08:22:30.9477678Z     return const WorkerApiResponse(statusCode: 404, body: '{}');
2026-12-27T08:22:30.9477743Z   }
2026-12-27T08:22:30.9477747Z 
2026-12-27T08:22:30.9477817Z   @override
2026-12-27T08:22:30.9477906Z   void close() {}
2026-12-27T08:22:30.9477970Z }
2026-12-27T08:22:30.9477973Z 
2026-12-27T08:22:30.9478118Z class _QueuedPairingRepository extends DemoWorkerRepository {
2026-12-27T08:22:30.9478210Z   _QueuedPairingRepository(this.results);
2026-12-27T08:22:30.9478219Z 
2026-12-27T08:22:30.9478311Z   final List<Future<PairingResult>> results;
2026-12-27T08:22:30.9478391Z   int _next = 0;
2026-12-27T08:22:30.9478394Z 
2026-12-27T08:22:30.9478460Z   @override
2026-12-27T08:22:30.9478597Z   Future<PairingResult> simulatePairing() => results[_next++];
2026-12-27T08:22:30.9478665Z }
2026-12-27T08:22:30.9478668Z 
2026-12-27T08:22:30.9478736Z void main() {
2026-12-27T08:22:30.9478887Z   test('test_worker_app_pairs_with_simulated_ble_helmet', () async {
2026-12-27T08:22:30.9478977Z     final store = _MemoryIdentityStore();
2026-12-27T08:22:30.9479067Z     final gateway = _FakePairingTransport(
2026-12-27T08:22:30.9479162Z       const PairingTransportResult(
2026-12-27T08:22:30.9479282Z         status: PairingTransportStatus.unavailable,
2026-12-27T08:22:30.9479383Z         message: 'Gateway should not be called.',
2026-12-27T08:22:30.9479455Z       ),
2026-12-27T08:22:30.9479521Z     );
2026-12-27T08:22:30.9479642Z     final controller = WorkerDevicePairingController(
2026-12-27T08:22:30.9479814Z       authorizationProvider: const _FixedAuthorizationProvider(_context),
2026-12-27T08:22:30.9479996Z       ble: const SimulatedBlePairingAdapter(availableDeviceIds: {'device-a'}),
2026-12-27T08:22:30.9480082Z       gateway: gateway,
2026-12-27T08:22:30.9480166Z       identityStore: store,
2026-12-27T08:22:30.9480231Z     );
2026-12-27T08:22:30.9480234Z 
2026-12-27T08:22:30.9480363Z     final result = await controller.pairAssignedDevice();
2026-12-27T08:22:30.9480367Z 
2026-12-27T08:22:30.9480456Z     expect(result.connected, isTrue);
2026-12-27T08:22:30.9480536Z     expect(result.simulated, isTrue);
2026-12-27T08:22:30.9480659Z     expect(result.message, contains('Simulation only'));
2026-12-27T08:22:30.9480760Z     expect(store.value, 'device-a');
2026-12-27T08:22:30.9480845Z     expect(gateway.contexts, isEmpty);
2026-12-27T08:22:30.9480917Z   });
2026-12-27T08:22:30.9480920Z 
2026-12-27T08:22:30.9481070Z   test('test_pairing_persists_only_nonsecret_device_identity', () async {
2026-12-27T08:22:30.9481254Z     final directory = await Directory.systemTemp.createTemp('worker-pairing-');
2026-12-27T08:22:30.9481369Z     addTearDown(() => directory.delete(recursive: true));
2026-12-27T08:22:30.9481511Z     final identityFile = File('${directory.path}/device.identity');
2026-12-27T08:22:30.9481633Z     final store = FileDeviceIdentityStore(identityFile);
2026-12-27T08:22:30.9481753Z     final controller = WorkerDevicePairingController(
2026-12-27T08:22:30.9481914Z       authorizationProvider: const _FixedAuthorizationProvider(_context),
2026-12-27T08:22:30.9482089Z       ble: const SimulatedBlePairingAdapter(availableDeviceIds: {'device-a'}),
2026-12-27T08:22:30.9482179Z       gateway: _FakePairingTransport(
2026-12-27T08:22:30.9482425Z         const PairingTransportResult(
2026-12-27T08:22:30.9482546Z           status: PairingTransportStatus.unavailable,
2026-12-27T08:22:30.9482628Z           message: 'Not used.',
2026-12-27T08:22:30.9482693Z         ),
2026-12-27T08:22:30.9482792Z       ),
2026-12-27T08:22:30.9482875Z       identityStore: store,
2026-12-27T08:22:30.9482941Z     );
2026-12-27T08:22:30.9482945Z 
2026-12-27T08:22:30.9483065Z     final result = await controller.pairAssignedDevice();
2026-12-27T08:22:30.9483191Z     final persisted = await identityFile.readAsString();
2026-12-27T08:22:30.9483195Z 
2026-12-27T08:22:30.9483279Z     expect(result.connected, isTrue);
2026-12-27T08:22:30.9483362Z     expect(persisted, 'device-a');
2026-12-27T08:22:30.9483471Z     expect(persisted, isNot(contains('worker-a')));
2026-12-27T08:22:30.9483751Z     expect(persisted, isNot(contains('tenant')));
2026-12-27T08:22:30.9483850Z     expect(persisted, isNot(contains('token')));
2026-12-27T08:22:30.9483962Z     expect(await store.readDeviceId(), 'device-a');
2026-12-27T08:22:30.9484032Z   });
2026-12-27T08:22:30.9484035Z 
2026-12-27T08:22:30.9484112Z   test(
2026-12-27T08:22:30.9484268Z     'test_ble_unavailable_uses_gateway_fallback_without_identity_change',
2026-12-27T08:22:30.9484335Z     () async {
2026-12-27T08:22:30.9484434Z       final store = _MemoryIdentityStore();
2026-12-27T08:22:30.9484532Z       final ble = _FakePairingTransport(
2026-12-27T08:22:30.9484617Z         const PairingTransportResult(
2026-12-27T08:22:30.9484730Z           status: PairingTransportStatus.unavailable,
2026-12-27T08:22:30.9484817Z           message: 'BLE unavailable.',
2026-12-27T08:22:30.9484893Z           simulated: true,
2026-12-27T08:22:30.9484961Z         ),
2026-12-27T08:22:30.9485024Z       );
2026-12-27T08:22:30.9485122Z       final gateway = _FakePairingTransport(
2026-12-27T08:22:30.9485209Z         const PairingTransportResult(
2026-12-27T08:22:30.9485307Z           status: PairingTransportStatus.connected,
2026-12-27T08:22:30.9485399Z           deviceId: 'device-a',
2026-12-27T08:22:30.9485528Z           message: 'Assigned helmet reachable through Gateway.',
2026-12-27T08:22:30.9485593Z         ),
2026-12-27T08:22:30.9485664Z       );
2026-12-27T08:22:30.9485779Z       final controller = WorkerDevicePairingController(
2026-12-27T08:22:30.9485951Z         authorizationProvider: const _FixedAuthorizationProvider(_context),
2026-12-27T08:22:30.9486027Z         ble: ble,
2026-12-27T08:22:30.9486101Z         gateway: gateway,
2026-12-27T08:22:30.9486186Z         identityStore: store,
2026-12-27T08:22:30.9486254Z       );
2026-12-27T08:22:30.9486258Z 
2026-12-27T08:22:30.9486380Z       final result = await controller.pairAssignedDevice();
2026-12-27T08:22:30.9486383Z 
2026-12-27T08:22:30.9486473Z       expect(result.connected, isTrue);
2026-12-27T08:22:30.9486579Z       expect(result.message, contains('Gateway'));
2026-12-27T08:22:30.9486678Z       expect(ble.contexts.single, same(_context));
2026-12-27T08:22:30.9486791Z       expect(gateway.contexts.single, same(_context));
2026-12-27T08:22:30.9486951Z       expect(gateway.contexts.single.assignedDeviceId, 'device-a');
2026-12-27T08:22:30.9487037Z       expect(store.value, 'device-a');
2026-12-27T08:22:30.9487109Z     },
2026-12-27T08:22:30.9487173Z   );
2026-12-27T08:22:30.9487176Z 
2026-12-27T08:22:30.9487342Z   test('test_cross_tenant_or_unowned_device_pairing_is_rejected', () async {
2026-12-27T08:22:30.9487434Z     final store = _MemoryIdentityStore();
2026-12-27T08:22:30.9487519Z     final ble = _FakePairingTransport(
2026-12-27T08:22:30.9487610Z       const PairingTransportResult(
2026-12-27T08:22:30.9487715Z         status: PairingTransportStatus.connected,
2026-12-27T08:22:30.9487795Z         deviceId: 'device-b',
2026-12-27T08:22:30.9487889Z         message: 'Unexpected peripheral.',
2026-12-27T08:22:30.9487961Z       ),
2026-12-27T08:22:30.9488026Z     );
2026-12-27T08:22:30.9488118Z     final gateway = _FakePairingTransport(
2026-12-27T08:22:30.9488202Z       const PairingTransportResult(
2026-12-27T08:22:30.9488521Z         status: PairingTransportStatus.connected,
2026-12-27T08:22:30.9488603Z         deviceId: 'device-a',
2026-12-27T08:22:30.9488727Z         message: 'Must not be used after an identity mismatch.',
2026-12-27T08:22:30.9488797Z       ),
2026-12-27T08:22:30.9488866Z     );
2026-12-27T08:22:30.9488979Z     final controller = WorkerDevicePairingController(
2026-12-27T08:22:30.9489145Z       authorizationProvider: const _FixedAuthorizationProvider(_context),
2026-12-27T08:22:30.9489213Z       ble: ble,
2026-12-27T08:22:30.9489296Z       gateway: gateway,
2026-12-27T08:22:30.9489380Z       identityStore: store,
2026-12-27T08:22:30.9489447Z     );
2026-12-27T08:22:30.9489451Z 
2026-12-27T08:22:30.9489577Z     final result = await controller.pairAssignedDevice();
2026-12-27T08:22:30.9489581Z 
2026-12-27T08:22:30.9489672Z     expect(result.connected, isFalse);
2026-12-27T08:22:30.9489776Z     expect(result.message, contains('not assigned'));
2026-12-27T08:22:30.9489895Z     expect(ble.disconnectedDeviceIds, ['device-b']);
2026-12-27T08:22:30.9489988Z     expect(gateway.contexts, isEmpty);
2026-12-27T08:22:30.9490073Z     expect(store.value, isNull);
2026-12-27T08:22:30.9490143Z   });
2026-12-27T08:22:30.9490147Z 
2026-12-27T08:22:30.9490218Z   test(
2026-12-27T08:22:30.9490366Z     'test_worker_api_device_projection_exposes_only_assigned_device_id',
2026-12-27T08:22:30.9490439Z     () async {
2026-12-27T08:22:30.9490542Z       final transport = _FakeWorkerApiTransport();
2026-12-27T08:22:30.9490635Z       final client = WorkerApiClient(
2026-12-27T08:22:30.9490753Z         baseUri: Uri.parse('https://worker.example'),
2026-12-27T08:22:30.9490844Z         tokenProvider: _FakeTokenProvider(),
2026-12-27T08:22:30.9490926Z         transport: transport,
2026-12-27T08:22:30.9491003Z       );
2026-12-27T08:22:30.9491084Z       addTearDown(client.close);
2026-12-27T08:22:30.9491245Z       final provider = WorkerApiPairingAuthorizationProvider(client);
2026-12-27T08:22:30.9491248Z 
2026-12-27T08:22:30.9491350Z       final context = await provider.load();
2026-12-27T08:22:30.9491354Z 
2026-12-27T08:22:30.9491439Z       expect(context?.workerId, 'worker-a');
2026-12-27T08:22:30.9491546Z       expect(context?.assignedDeviceId, 'device-a');
2026-12-27T08:22:30.9491654Z       expect(transport.uris.map((uri) => uri.path), [
2026-12-27T08:22:30.9491727Z         '/v1/worker/me',
2026-12-27T08:22:30.9491808Z         '/v1/worker/device',
2026-12-27T08:22:30.9491877Z       ]);
2026-12-27T08:22:30.9491953Z       expect(
2026-12-27T08:22:30.9492043Z         transport.sentHeaders.every(
2026-12-27T08:22:30.9492280Z           (headers) => headers['authorization'] == '***',
2026-12-27T08:22:30.9492357Z         ),
2026-12-27T08:22:30.9492435Z         isTrue,
2026-12-27T08:22:30.9492525Z       );
2026-12-27T08:22:30.9492601Z     },
2026-12-27T08:22:30.9492672Z   );
2026-12-27T08:22:30.9492675Z 
2026-12-27T08:22:30.9492742Z   test(
2026-12-27T08:22:30.9492936Z     'test_pairing_uses_same_server_derived_device_and_worker_context_for_fallback',
2026-12-27T08:22:30.9493015Z     () async {
2026-12-27T08:22:30.9493123Z       final transport = _FakeWorkerApiTransport();
2026-12-27T08:22:30.9493212Z       final client = WorkerApiClient(
2026-12-27T08:22:30.9493333Z         baseUri: Uri.parse('https://worker.example'),
2026-12-27T08:22:30.9495061Z         tokenProvider: _FakeTokenProvider(),
2026-12-27T08:22:30.9495197Z         transport: transport,
2026-12-27T08:22:30.9495291Z       );
2026-12-27T08:22:30.9495420Z       addTearDown(client.close);
2026-12-27T08:22:30.9495681Z       final provider = WorkerApiPairingAuthorizationProvider(client);
2026-12-27T08:22:30.9495780Z       final context = await provider.load();
2026-12-27T08:22:30.9495868Z       expect(context, isNotNull);
2026-12-27T08:22:30.9496006Z       final adapter = WorkerApiGatewayPairingAdapter(client);
2026-12-27T08:22:30.9496011Z 
2026-12-27T08:22:30.9496116Z       final result = await adapter.connect(context!);
2026-12-27T08:22:30.9496120Z 
2026-12-27T08:22:30.9496475Z       expect(result.status, PairingTransportStatus.connected);
2026-12-27T08:22:30.9496570Z       expect(result.deviceId, 'device-a');
2026-12-27T08:22:30.9496636Z       expect(
2026-12-27T08:22:30.9496815Z         transport.uris.every((uri) => uri.origin == 'https://worker.example'),
2026-12-27T08:22:30.9496883Z         isTrue,
2026-12-27T08:22:30.9496955Z       );
2026-12-27T08:22:30.9497025Z       expect(
2026-12-27T08:22:30.9497177Z         transport.uris.every((uri) => uri.path.startsWith('/v1/worker/')),
2026-12-27T08:22:30.9497250Z         isTrue,
2026-12-27T08:22:30.9497320Z       );
2026-12-27T08:22:30.9497384Z     },
2026-12-27T08:22:30.9497460Z   );
2026-12-27T08:22:30.9497464Z 
2026-12-27T08:22:30.9497654Z   testWidgets('test_connected_disconnected_and_waiting_states_are_accessible', (
2026-12-27T08:22:30.9497726Z     tester,
2026-12-27T08:22:30.9497799Z   ) async {
2026-12-27T08:22:30.9497903Z     final semantics = tester.ensureSemantics();
2026-12-27T08:22:30.9498004Z     addTearDown(semantics.dispose);
2026-12-27T08:22:30.9498116Z     final connected = Completer<PairingResult>();
2026-12-27T08:22:30.9498225Z     final disconnected = Completer<PairingResult>();
2026-12-27T08:22:30.9498332Z     final repository = _QueuedPairingRepository([
2026-12-27T08:22:30.9498414Z       connected.future,
2026-12-27T08:22:30.9498495Z       disconnected.future,
2026-12-27T08:22:30.9498566Z     ]);
2026-12-27T08:22:30.9498648Z     await tester.pumpWidget(
2026-12-27T08:22:30.9498791Z       MaterialApp(home: PairingScreen(repository: repository)),
2026-12-27T08:22:30.9498864Z     );
2026-12-27T08:22:30.9498867Z 
2026-12-27T08:22:30.9499011Z     expect(find.bySemanticsLabel('Not connected'), findsOneWidget);
2026-12-27T08:22:30.9499135Z     await tester.tap(find.text('Pair assigned helmet'));
2026-12-27T08:22:30.9499220Z     await tester.pump();
2026-12-27T08:22:30.9499378Z     expect(find.bySemanticsLabel('Pairing in progress'), findsOneWidget);
2026-12-27T08:22:30.9499382Z 
2026-12-27T08:22:30.9499474Z     connected.complete(
2026-12-27T08:22:30.9499558Z       const PairingResult(
2026-12-27T08:22:30.9499633Z         connected: true,
2026-12-27T08:22:30.9499711Z         simulated: true,
2026-12-27T08:22:30.9499822Z         message: 'Simulation only: connected over BLE.',
2026-12-27T08:22:30.9499890Z       ),
2026-12-27T08:22:30.9499958Z     );
2026-12-27T08:22:30.9500045Z     await tester.pumpAndSettle();
2026-12-27T08:22:30.9500206Z     expect(find.bySemanticsLabel('Connected over BLE'), findsOneWidget);
2026-12-27T08:22:30.9500209Z 
2026-12-27T08:22:30.9500322Z     await tester.tap(find.text('Pair assigned helmet'));
2026-12-27T08:22:30.9500396Z     await tester.pump();
2026-12-27T08:22:30.9500548Z     expect(find.bySemanticsLabel('Pairing in progress'), findsOneWidget);
2026-12-27T08:22:30.9500632Z     disconnected.complete(
2026-12-27T08:22:30.9500706Z       const PairingResult(
2026-12-27T08:22:30.9500788Z         connected: false,
2026-12-27T08:22:30.9500864Z         simulated: true,
2026-12-27T08:22:30.9500980Z         message: 'The assigned helmet is unavailable.',
2026-12-27T08:22:30.9501052Z       ),
2026-12-27T08:22:30.9501117Z     );
2026-12-27T08:22:30.9501208Z     await tester.pumpAndSettle();
2026-12-27T08:22:30.9501348Z     expect(find.bySemanticsLabel('Not connected'), findsOneWidget);
2026-12-27T08:22:30.9501413Z   });
2026-12-27T08:22:30.9501487Z }
2026-12-27T08:22:30.9501623Z 