import 'package:flutter/material.dart';

import '../../core/repository/worker_repository.dart';
import '../../core/security/worker_permissions.dart';

class HelpScreen extends StatefulWidget {
  const HelpScreen({
    required this.repository,
    required this.policy,
    super.key,
  });

  final WorkerRepository repository;
  final WorkerRolePolicy policy;

  @override
  State<HelpScreen> createState() => _HelpScreenState();
}

class _HelpScreenState extends State<HelpScreen> {
  bool _busy = false;
  String? _message;

  Future<void> _requestSupport() async {
    if (!widget.policy.allows(WorkerPermission.requestSupport) || _busy) {
      return;
    }
    setState(() {
      _busy = true;
      _message = null;
    });
    final result = await widget.repository.requestSupport();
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
        Text('Need help?', style: Theme.of(context).textTheme.titleLarge),
        const SizedBox(height: 8),
        const Text(
          'In the live product this action will require a worker-scoped server '
          'contract. The current demo does not contact anyone.',
        ),
        const SizedBox(height: 20),
        FilledButton.icon(
          onPressed: _busy ? null : _requestSupport,
          icon: const Icon(Icons.sos),
          label: Text(_busy ? 'Please wait…' : 'Request help (demo)'),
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
