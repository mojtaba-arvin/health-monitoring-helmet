import 'package:flutter/material.dart';

import '../../core/models/worker_models.dart';
import '../../core/repository/worker_repository.dart';
import '../../core/security/worker_permissions.dart';

class AlertsScreen extends StatefulWidget {
  const AlertsScreen({
    required this.repository,
    required this.policy,
    super.key,
  });

  final WorkerRepository repository;
  final WorkerRolePolicy policy;

  @override
  State<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends State<AlertsScreen> {
  late Future<List<WorkerAlert>> _alerts;

  @override
  void initState() {
    super.initState();
    _alerts = widget.repository.loadAlerts();
  }

  Future<void> _reload() async {
    setState(() {
      _alerts = widget.repository.loadAlerts();
    });
  }

  Future<void> _acknowledge(String alertId) async {
    if (!widget.policy.allows(WorkerPermission.acknowledgeLocalStatus)) {
      return;
    }
    await widget.repository.acknowledgeLocalAlert(alertId);
    await _reload();
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<List<WorkerAlert>>(
      future: _alerts,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError) {
          return const Center(child: Text('Alerts are unavailable.'));
        }
        final alerts = snapshot.data ?? const <WorkerAlert>[];
        if (alerts.isEmpty) {
          return const Center(child: Text('No alerts.'));
        }
        return ListView(
          padding: const EdgeInsets.all(16),
          children: [
            const Text(
              'Alerts are local demo events. Acknowledging here does not notify '
              'a supervisor or responder.',
            ),
            const SizedBox(height: 12),
            for (final alert in alerts)
              Card(
                child: ListTile(
                  leading: const Icon(Icons.notification_important_outlined),
                  title: Text(alert.title),
                  subtitle: Text(
                    '${alert.detail}\n${alert.sourceLabel}',
                  ),
                  isThreeLine: true,
                  trailing: alert.acknowledged
                      ? const Icon(Icons.check_circle_outline)
                      : TextButton(
                          onPressed: () => _acknowledge(alert.id),
                          child: const Text('Acknowledge locally'),
                        ),
                ),
              ),
          ],
        );
      },
    );
  }
}
