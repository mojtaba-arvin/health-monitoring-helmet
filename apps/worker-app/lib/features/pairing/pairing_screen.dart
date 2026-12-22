import 'package:flutter/material.dart';

import '../../core/repository/worker_repository.dart';

class PairingScreen extends StatefulWidget {
  const PairingScreen({required this.repository, super.key});

  final WorkerRepository repository;

  @override
  State<PairingScreen> createState() => _PairingScreenState();
}

class _PairingScreenState extends State<PairingScreen> {
  bool _busy = false;
  String? _message;

  Future<void> _simulatePairing() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _message = null;
    });
    final result = await widget.repository.simulatePairing();
    if (!mounted) return;
    setState(() {
      _busy = false;
      _message = result.message;
    });
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.all(20),
      children: [
        Text('Pair your helmet', style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: 8),
        const Text(
          'The pairing flow is a software fixture only. It does not request '
          'Bluetooth permission or connect to a physical device.',
        ),
        const SizedBox(height: 20),
        FilledButton.icon(
          onPressed: _busy ? null : _simulatePairing,
          icon: const Icon(Icons.bluetooth_searching),
          label: Text(_busy ? 'Checking…' : 'Simulate pairing'),
        ),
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
      ],
    );
  }
}

