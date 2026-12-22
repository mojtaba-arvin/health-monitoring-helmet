import 'package:flutter/material.dart';

import '../../core/models/worker_models.dart';
import '../../core/repository/worker_repository.dart';

class PrivacyScreen extends StatefulWidget {
  const PrivacyScreen({required this.repository, super.key});

  final WorkerRepository repository;

  @override
  State<PrivacyScreen> createState() => _PrivacyScreenState();
}

class _PrivacyScreenState extends State<PrivacyScreen> {
  late Future<WorkerPrivacyPreferences> _preferences;

  @override
  void initState() {
    super.initState();
    _preferences = widget.repository.loadPrivacyPreferences();
  }

  Future<void> _setSharing(bool value) async {
    final saved = await widget.repository.savePrivacyPreferences(
      WorkerPrivacyPreferences(shareOptionalDiagnostics: value),
    );
    if (!mounted) return;
    setState(() {
      _preferences = Future.value(saved);
    });
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<WorkerPrivacyPreferences>(
      future: _preferences,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        final preferences = snapshot.data ?? const WorkerPrivacyPreferences();
        return ListView(
          padding: const EdgeInsets.all(20),
          children: [
            Text('Privacy', style: Theme.of(context).textTheme.titleLarge),
            const SizedBox(height: 8),
            Text(
              preferences.persisted
                  ? 'This preference is saved to your worker account. Saving it does not send telemetry by itself.'
                  : 'Optional diagnostics sharing is off by default. In demo mode this preference exists in memory only; no telemetry is sent or stored.',
            ),
            const SizedBox(height: 12),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Share optional diagnostics'),
              subtitle: Text(
                preferences.persisted
                    ? 'Saved to this worker account'
                    : 'Demo preference · not persisted',
              ),
              value: preferences.shareOptionalDiagnostics,
              onChanged: _setSharing,
            ),
          ],
        );
      },
    );
  }
}

