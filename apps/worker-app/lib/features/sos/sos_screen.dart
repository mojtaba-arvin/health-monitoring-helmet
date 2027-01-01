import 'package:flutter/material.dart';

import '../../core/models/worker_models.dart';
import '../../core/repository/worker_repository.dart';
import '../../core/security/worker_permissions.dart';
import 'sos_location.dart';

class SosScreen extends StatefulWidget {
  const SosScreen({
    required this.repository,
    required this.policy,
    this.locationProvider = const UnavailableSosLocationProvider(),
    super.key,
  });

  final WorkerRepository repository;
  final WorkerRolePolicy policy;
  final SosLocationProvider locationProvider;

  @override
  State<SosScreen> createState() => _SosScreenState();
}

class _SosScreenState extends State<SosScreen> {
  bool _busy = false;
  bool _positionChecked = false;
  bool _hasResponse = false;
  bool _demoNotSent = false;
  SosLocationSnapshot? _position;
  String? _message;

  bool get _hasPermission =>
      widget.policy.allows(WorkerPermission.requestSupport);

  bool get _canStartRequest =>
      _hasPermission && !_busy && !_hasResponse && !_positionChecked;

  bool get _canRetryRequest =>
      _hasPermission && !_busy && !_hasResponse && _positionChecked;

  Future<void> _confirmAndSubmit() async {
    if (!_canStartRequest) return;

    setState(() {
      _busy = true;
      _positionChecked = true;
      _message = null;
    });

    try {
      try {
        _position = await widget.locationProvider.currentPosition();
      } catch (_) {
        // Position is optional. A provider failure must not block a support
        // request or be converted into a fabricated/default coordinate.
        _position = null;
      }

      final result = await widget.repository.requestSupport();
      if (!mounted) return;
      setState(() {
        _busy = false;
        _hasResponse = true;
        _demoNotSent = result.status == 'demo_not_sent';
        _message = _statusMessage(result);
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _message =
            'Not sent. Check the connection and retry. This request is not '
            'queued or delivered.';
      });
    }
  }

  Future<void> _retrySupport() async {
    if (!_canRetryRequest) return;

    setState(() {
      _busy = true;
      _message = null;
    });

    try {
      // WorkerApiRepository retains the same idempotency key after a
      // retryable transport failure within this app session.
      final result = await widget.repository.requestSupport();
      if (!mounted) return;
      setState(() {
        _busy = false;
        _hasResponse = true;
        _message = _statusMessage(result);
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _busy = false;
        _message =
            'Not sent. Check the connection and retry. This request is not '
            'queued or delivered.';
      });
    }
  }

  String _statusMessage(SupportRequestResult result) {
    switch (result.status) {
      case 'accepted':
        return 'Accepted by the server. Delivery is not confirmed. '
            '${result.message}';
      case 'queued':
        return 'Queued by a delivery adapter. Delivery is not confirmed. '
            '${result.message}';
      case 'delivered':
        return result.delivered
            ? 'Delivery confirmed. ${result.message}'
            : 'Delivery is not confirmed. ${result.message}';
      case 'acknowledged':
        return 'Recipient acknowledgement reported. ${result.message}';
      case 'failed':
        return 'Delivery failed. ${result.message}';
      case 'demo_not_sent':
        return result.message;
      default:
        return 'Status "${result.status}" is unconfirmed. '
            'No delivery is claimed. ${result.message}';
    }
  }

  @override
  Widget build(BuildContext context) {
    final canStartRequest = _canStartRequest;

    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Text('Need help?', style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: 8),
        const Text(
          'Press and hold to submit a worker-scoped support request. This does '
          'not dispatch emergency services or confirm that a responder was '
          'notified. Position details, when available, stay on this device.',
        ),
        const SizedBox(height: 20),
        Semantics(
          button: true,
          label: 'Hold to send SOS request',
          hint: 'Press and hold to submit a worker-scoped support request.',
          onLongPress: canStartRequest ? _confirmAndSubmit : null,
          child: Material(
            color: canStartRequest
                ? Theme.of(context).colorScheme.error
                : Theme.of(context).colorScheme.surfaceContainerHighest,
            borderRadius: BorderRadius.circular(20),
            child: InkWell(
              key: const Key('sos-hold-button'),
              borderRadius: BorderRadius.circular(20),
              onLongPress: canStartRequest ? _confirmAndSubmit : null,
              child: SizedBox(
                height: 104,
                child: Center(
                  child: Row(
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      if (_busy)
                        const SizedBox(
                          width: 22,
                          height: 22,
                          child: CircularProgressIndicator(strokeWidth: 2),
                        )
                      else
                        const Icon(Icons.sos, color: Colors.white, size: 30),
                      const SizedBox(width: 12),
                      Text(
                        _busy
                            ? 'Sending support request…'
                            : _hasResponse
                            ? _demoNotSent
                                  ? 'Demo only · not sent'
                                  : 'SOS request submitted'
                            : _positionChecked
                            ? 'SOS request needs retry'
                            : 'HOLD TO SEND SOS',
                        style: Theme.of(context).textTheme.titleMedium
                            ?.copyWith(
                              color: canStartRequest
                                  ? Colors.white
                                  : Theme.of(context).colorScheme.onSurface,
                              fontWeight: FontWeight.bold,
                            ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
        if (!_hasPermission) ...[
          const SizedBox(height: 12),
          const Text(
            'Support-request permission is not available for this role.',
          ),
        ],
        const SizedBox(height: 20),
        _buildPositionCard(context),
        if (_message != null) ...[
          const SizedBox(height: 16),
          Semantics(
            liveRegion: true,
            child: Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Text(_message!),
              ),
            ),
          ),
        ],
        if (_canRetryRequest) ...[
          const SizedBox(height: 12),
          OutlinedButton.icon(
            key: const Key('sos-retry-button'),
            onPressed: _canRetryRequest ? _retrySupport : null,
            icon: const Icon(Icons.refresh),
            label: const Text('Retry support request'),
          ),
        ],
        const SizedBox(height: 12),
        if (_demoNotSent)
          const Text('Demo mode: no request is sent or delivered.')
        else
          const Text(
            'The current Worker API records a request but has no responder '
            'notification provider. Accepted does not mean delivered.',
          ),
      ],
    );
  }

  Widget _buildPositionCard(BuildContext context) {
    if (!_positionChecked) {
      return const Card(
        child: Padding(
          padding: EdgeInsets.all(16),
          child: Text('Position is checked only after SOS confirmation.'),
        ),
      );
    }

    final position = _position;
    if (position == null) {
      return const Card(
        child: Padding(
          padding: EdgeInsets.all(16),
          child: Text(
            'Position unavailable. The support request can still be sent; '
            'no coordinates are transmitted.',
          ),
        ),
      );
    }

    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Position snapshot · local only',
              style: Theme.of(context).textTheme.titleSmall,
            ),
            const SizedBox(height: 8),
            Text('Source: ${position.source}'),
            Text('Accuracy: ${position.accuracyLabel}'),
            Text('Captured: ${position.capturedAtLabel}'),
            const SizedBox(height: 8),
            const Text('Coordinates are not sent to the Worker API.'),
          ],
        ),
      ),
    );
  }
}
