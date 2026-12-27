import 'package:flutter/material.dart';

import '../../core/models/worker_models.dart';
import '../../core/repository/worker_repository.dart';
import '../device_pairing/pairing_connection_status.dart';

class PairingScreen extends StatefulWidget {
  const PairingScreen({required this.repository, super.key});

  final WorkerRepository repository;

  @override
  State<PairingScreen> createState() => _PairingScreenState();
}

class _PairingScreenState extends State<PairingScreen> {
  bool _busy = false;
  PairingResult? _result;

  String get _statusLabel {
    if (_busy) return 'Pairing in progress';
    final result = _result;
    if (result == null || !result.connected) return 'Not connected';
    if (result.message.toLowerCase().contains('gateway')) {
      return 'Connected via Gateway';
    }
    return 'Connected over BLE';
  }

  Future<void> _pairAssignedDevice() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _result = null;
    });

    PairingResult result;
    try {
      result = await widget.repository.simulatePairing();
    } catch (_) {
      result = const PairingResult(
        connected: false,
        simulated: false,
        message:
            'Pairing could not be completed. Check the connection and retry.',
      );
    }
    if (!mounted) return;
    setState(() {
      _busy = false;
      _result = result;
    });
  }

  @override
  Widget build(BuildContext context) {
    return SingleChildScrollView(
      padding: const EdgeInsets.all(20),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            'Pair your assigned helmet',
            style: Theme.of(context).textTheme.titleLarge,
          ),
          const SizedBox(height: 8),
          const Text(
            'Only the helmet assigned to the signed-in worker can be paired. '
            'Demo mode is software-only and does not request Bluetooth permission '
            'or connects to a physical device.',
          ),
          const SizedBox(height: 20),
          FilledButton.icon(
            onPressed: _busy ? null : _pairAssignedDevice,
            icon: const Icon(Icons.bluetooth_searching),
            label: Text(_busy ? 'Pairing…' : 'Pair assigned helmet'),
          ),
          if (_busy) ...[
            const SizedBox(height: 16),
            const LinearProgressIndicator(),
          ],
          const SizedBox(height: 16),
          PairingConnectionStatus(label: _statusLabel),
          if (_result != null) ...[
            const SizedBox(height: 12),
            Semantics(
              liveRegion: true,
              child: Card(
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Text(_result!.message),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}
