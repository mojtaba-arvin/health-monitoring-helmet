import 'package:flutter_test/flutter_test.dart';
import 'package:workerapp/core/api/worker_api_client.dart';

class _TokenProvider implements WorkerAccessTokenProvider {
  _TokenProvider(this.token);

  final String? token;

  @override
  Future<String?> readAccessToken() async => token;
}

class _FakeTransport implements WorkerApiTransport {
  _FakeTransport(this.response);

  WorkerApiResponse response;
  String? method;
  Uri? uri;
  Map<String, String>? headers;
  String? body;
  bool closed = false;
  int calls = 0;

  @override
  Future<WorkerApiResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    String? body,
  }) async {
    calls += 1;
    this.method = method;
    this.uri = uri;
    this.headers = headers;
    this.body = body;
    return response;
  }

  @override
  void close() {
    closed = true;
  }
}

void main() {
  group('WorkerApiClient', () {
    test('sends authenticated requests only to versioned routes', () async {
      final transport = _FakeTransport(
        const WorkerApiResponse(statusCode: 200, body: '{"state":"degraded"}'),
      );
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider('test-worker-token'),
        transport: transport,
      );

      final result = await client.getJson('/v1/devices/demo-device');

      expect(result, {'state': 'degraded'});
      expect(transport.method, 'GET');
      expect(transport.uri!.path, '/v1/devices/demo-device');
      expect(transport.headers!['authorization'], 'Bearer test-worker-token');
      expect(transport.headers!['accept'], 'application/json');
      expect(transport.calls, 1);
    });

    test('sends JSON content type for versioned POST requests', () async {
      final transport = _FakeTransport(
        const WorkerApiResponse(statusCode: 201, body: '{"accepted":true}'),
      );
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider('test-worker-token'),
        transport: transport,
      );

      final result = await client.postJson(
        '/v1/worker/support-requests',
        {'source': 'worker-app'},
        idempotencyKey: 'worker-test-support-0001',
      );

      expect(result['accepted'], isTrue);
      expect(transport.method, 'POST');
      expect(transport.headers!['content-type'], 'application/json');
      expect(transport.headers!['Idempotency-Key'], 'worker-test-support-0001');
      expect(transport.headers!['authorization'], 'Bearer test-worker-token');
      expect(transport.body, '{"source":"worker-app"}');
    });

    test('rejects unversioned, query, and traversal paths', () async {
      final transport = _FakeTransport(
        const WorkerApiResponse(statusCode: 200, body: '{}'),
      );
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider('test-worker-token'),
        transport: transport,
      );

      await expectLater(
        client.getJson('/devices/demo-device'),
        throwsArgumentError,
      );
      await expectLater(
        client.getJson('/v1/devices/demo-device?include=all'),
        throwsArgumentError,
      );
      await expectLater(
        client.getJson('/v1/devices/../operator'),
        throwsArgumentError,
      );
      expect(transport.calls, 0);
    });

    test('fails closed when no worker access token is available', () async {
      final transport = _FakeTransport(
        const WorkerApiResponse(statusCode: 200, body: '{}'),
      );
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider(null),
        transport: transport,
      );

      await expectLater(
        client.getJson('/v1/devices/demo-device'),
        throwsA(
          isA<WorkerApiException>().having(
            (error) => error.code,
            'code',
            'authentication_required',
          ),
        ),
      );
      expect(transport.calls, 0);
    });

    test('does not expose response payloads in HTTP errors', () async {
      const secret = 'private-response-payload';
      final transport = _FakeTransport(
        const WorkerApiResponse(statusCode: 403, body: secret),
      );
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider('test-worker-token'),
        transport: transport,
      );

      try {
        await client.getJson('/v1/devices/demo-device');
        fail('Expected a rejected request.');
      } on WorkerApiException catch (error) {
        expect(error.statusCode, 403);
        expect(error.toString(), isNot(contains(secret)));
        expect(error.toString(), isNot(contains('test-worker-token')));
      }
    });

    test('requires HTTPS outside loopback development', () {
      expect(
        () => WorkerApiClient(
          baseUri: Uri.parse('http://api.example.test'),
          tokenProvider: _TokenProvider('test-worker-token'),
          transport: _FakeTransport(
            const WorkerApiResponse(statusCode: 200, body: '{}'),
          ),
        ),
        throwsArgumentError,
      );
    });

    test('closes its injected transport', () {
      final transport = _FakeTransport(
        const WorkerApiResponse(statusCode: 200, body: '{}'),
      );
      final client = WorkerApiClient(
        baseUri: Uri.parse('https://api.example.test'),
        tokenProvider: _TokenProvider('test-worker-token'),
        transport: transport,
      );

      client.close();

      expect(transport.closed, isTrue);
    });
  });
}

