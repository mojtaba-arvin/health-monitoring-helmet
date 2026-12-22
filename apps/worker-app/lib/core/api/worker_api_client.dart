import 'dart:async';
import 'dart:convert';
import 'dart:io';

abstract interface class WorkerAccessTokenProvider {
  Future<String?> readAccessToken();
}

abstract interface class WorkerApiTransport {
  Future<WorkerApiResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    String? body,
  });

  void close();
}

class WorkerApiResponse {
  const WorkerApiResponse({required this.statusCode, required this.body});

  final int statusCode;
  final String body;
}

class WorkerApiException implements Exception {
  const WorkerApiException(this.code, {this.statusCode});

  final String code;
  final int? statusCode;

  @override
  String toString() =>
      'WorkerApiException($code${statusCode == null ? '' : ', $statusCode'})';
}

class IoWorkerApiTransport implements WorkerApiTransport {
  IoWorkerApiTransport({
    HttpClient? client,
    this.timeout = const Duration(seconds: 10),
  }) : _client = client ?? HttpClient();

  final HttpClient _client;
  final Duration timeout;

  @override
  Future<WorkerApiResponse> send({
    required String method,
    required Uri uri,
    required Map<String, String> headers,
    String? body,
  }) async {
    final request = await _client.openUrl(method, uri).timeout(timeout);
    headers.forEach((name, value) {
      request.headers.set(name, value);
    });
    if (body != null) {
      request.write(body);
    }
    final response = await request.close().timeout(timeout);
    final responseBody = await utf8.decoder
        .bind(response)
        .join()
        .timeout(timeout);
    return WorkerApiResponse(
      statusCode: response.statusCode,
      body: responseBody,
    );
  }

  @override
  void close() {
    _client.close(force: true);
  }
}

class WorkerApiClient {
  WorkerApiClient({
    required this.baseUri,
    required this.tokenProvider,
    required this.transport,
  }) {
    final isLoopbackHttp =
        baseUri.scheme == 'http' &&
        const {'localhost', '127.0.0.1', '::1'}.contains(baseUri.host);
    if (baseUri.scheme != 'https' && !isLoopbackHttp) {
      throw ArgumentError.value(
        baseUri,
        'baseUri',
        'HTTPS is required except for loopback development.',
      );
    }
    if (baseUri.host.isEmpty ||
        (baseUri.path.isNotEmpty && baseUri.path != '/') ||
        baseUri.hasQuery ||
        baseUri.hasFragment) {
      throw ArgumentError.value(
        baseUri,
        'baseUri',
        'Base URI must contain only an origin.',
      );
    }
  }

  final Uri baseUri;
  final WorkerAccessTokenProvider tokenProvider;
  final WorkerApiTransport transport;

  Future<Map<String, dynamic>> getJson(String path) {
    return _sendJson(method: 'GET', path: path);
  }

  Future<Map<String, dynamic>> postJson(
    String path,
    Map<String, Object?> payload, {
    String? idempotencyKey,
  }) {
    if (idempotencyKey != null &&
        (idempotencyKey.length < 8 ||
            idempotencyKey.length > 128 ||
            !RegExp(r'^[A-Za-z0-9._:-]+
    final token = await tokenProvider.readAccessToken();
    if (token == null || token.trim().isEmpty) {
      throw const WorkerApiException('authentication_required');
    }

    final uri = _resolveVersionedPath(path);
    final headers = <String, String>{
      HttpHeaders.acceptHeader: 'application/json',
      HttpHeaders.authorizationHeader: 'Bearer $token',
      ...additionalHeaders,
    };
    if (body != null) {
      headers[HttpHeaders.contentTypeHeader] = 'application/json';
    }

    final response = await transport.send(
      method: method,
      uri: uri,
      headers: headers,
      body: body,
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw WorkerApiException(
        'request_rejected',
        statusCode: response.statusCode,
      );
    }

    try {
      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const FormatException('Expected a JSON object.');
      }
      return decoded;
    } on FormatException {
      throw const WorkerApiException('invalid_response');
    }
  }

  Uri _resolveVersionedPath(String path) {
    final parsed = Uri.tryParse(path);
    if (parsed == null ||
        !path.startsWith('/v1/') ||
        parsed.hasQuery ||
        parsed.hasFragment ||
        parsed.pathSegments.contains('..') ||
        path.contains('..') ||
        parsed.hasScheme ||
        parsed.hasAuthority) {
      throw ArgumentError.value(
        path,
        'path',
        'Only absolute-path /v1/ routes without query or fragment are allowed.',
      );
    }
    final resolved = baseUri.resolveUri(parsed);
    if (resolved.origin != baseUri.origin ||
        !resolved.path.startsWith('/v1/')) {
      throw ArgumentError.value(path, 'path', 'Cross-origin route rejected.');
    }
    return resolved;
  }

  void close() {
    transport.close();
  }
}

).hasMatch(idempotencyKey))) {
      throw ArgumentError.value(idempotencyKey, 'idempotencyKey');
    }
    return _sendJson(
      method: 'POST',
      path: path,
      body: jsonEncode(payload),
      additionalHeaders: {
        if (idempotencyKey != null) 'Idempotency-Key': idempotencyKey,
      },
    );
  }

  Future<Map<String, dynamic>> putJson(
    String path,
    Map<String, Object?> payload,
  ) {
    return _sendJson(method: 'PUT', path: path, body: jsonEncode(payload));
  }

  Future<Map<String, dynamic>> _sendJson({
    required String method,
    required String path,
    String? body,
    Map<String, String> additionalHeaders = const {},
  }) async {
    final token = await tokenProvider.readAccessToken();
    if (token == null || token.trim().isEmpty) {
      throw const WorkerApiException('authentication_required');
    }

    final uri = _resolveVersionedPath(path);
    final headers = <String, String>{
      HttpHeaders.acceptHeader: 'application/json',
      HttpHeaders.authorizationHeader: '***',
    };
    if (body != null) {
      headers[HttpHeaders.contentTypeHeader] = 'application/json';
    }

    final response = await transport.send(
      method: method,
      uri: uri,
      headers: headers,
      body: body,
    );
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw WorkerApiException(
        'request_rejected',
        statusCode: response.statusCode,
      );
    }

    try {
      final decoded = jsonDecode(response.body);
      if (decoded is! Map<String, dynamic>) {
        throw const FormatException('Expected a JSON object.');
      }
      return decoded;
    } on FormatException {
      throw const WorkerApiException('invalid_response');
    }
  }

  Uri _resolveVersionedPath(String path) {
    final parsed = Uri.tryParse(path);
    if (parsed == null ||
        !path.startsWith('/v1/') ||
        parsed.hasQuery ||
        parsed.hasFragment ||
        parsed.pathSegments.contains('..') ||
        path.contains('..') ||
        parsed.hasScheme ||
        parsed.hasAuthority) {
      throw ArgumentError.value(
        path,
        'path',
        'Only absolute-path /v1/ routes without query or fragment are allowed.',
      );
    }
    final resolved = baseUri.resolveUri(parsed);
    if (resolved.origin != baseUri.origin ||
        !resolved.path.startsWith('/v1/')) {
      throw ArgumentError.value(path, 'path', 'Cross-origin route rejected.');
    }
    return resolved;
  }

  void close() {
    transport.close();
  }
}

