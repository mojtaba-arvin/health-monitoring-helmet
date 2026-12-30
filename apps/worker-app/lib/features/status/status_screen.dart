import 'package:flutter/material.dart';

import '../../core/models/worker_models.dart';
import '../../core/repository/worker_repository.dart';
import '../health_status/demo_health_status_repository.dart';
import '../health_status/health_status_panel.dart';
import '../health_status/health_status_repository.dart';

class StatusScreen extends StatelessWidget {
  const StatusScreen({
    required this.repository,
    this.healthStatusRepository,
    super.key,
  });

  final WorkerRepository repository;
  final HealthStatusRepository? healthStatusRepository;

  String _stateLabel(WorkerDeviceState state) {
    return switch (state) {
      WorkerDeviceState.ready => 'Ready',
      WorkerDeviceState.setupRequired => 'Setup required',
      WorkerDeviceState.degraded => 'Needs attention',
      WorkerDeviceState.unavailable => 'Unavailable',
    };
  }

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<WorkerDeviceSnapshot>(
      future: repository.loadDeviceSnapshot(),
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError || !snapshot.hasData) {
          return const Center(child: Text('Device status is unavailable.'));
        }
        final device = snapshot.data!;
        return ListView(
          padding: const EdgeInsets.all(20),
          children: [
            const _DemoNotice(),
            const SizedBox(height: 16),
            Text(
              'Your assigned helmet',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(18),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      device.deviceLabel,
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 12),
                    Row(
                      children: [
                        const Icon(Icons.info_outline),
                        const SizedBox(width: 8),
                        Text(_stateLabel(device.state)),
                      ],
                    ),
                    const SizedBox(height: 8),
                    Text(device.detail),
                    const SizedBox(height: 12),
                    Text(
                      device.sourceLabel,
                      style: Theme.of(context).textTheme.bodySmall,
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(height: 16),
            HealthStatusPanel(
              repository: healthStatusRepository ??
                  DemoHealthStatusRepository(),
            ),
            const SizedBox(height: 16),
            const Text(
              'Health values shown here are synthetic demonstration data. They '
              'are not diagnostic and do not certify that a physical helmet is safe.',
            ),
          ],
        );
      },
    );
  }
}

class _DemoNotice extends StatelessWidget {
  const _DemoNotice();

  @override
  Widget build(BuildContext context) {
    return Card(
      color: Theme.of(context).colorScheme.secondaryContainer,
      child: const Padding(
        padding: EdgeInsets.all(14),
        child: Row(
          children: [
            Icon(Icons.science_outlined),
            SizedBox(width: 10),
            Expanded(
              child: Text(
                'Demo data · not connected to a physical helmet',
                style: TextStyle(fontWeight: FontWeight.w600),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
