import 'package:flutter/material.dart';

import 'health_status_models.dart';
import 'health_status_repository.dart';

class HealthStatusPanel extends StatefulWidget {
  const HealthStatusPanel({
    required this.repository,
    this.clock = DateTime.now,
    super.key,
  });

  final HealthStatusRepository repository;
  final DateTime Function() clock;

  @override
  State<HealthStatusPanel> createState() => _HealthStatusPanelState();
}

class _HealthStatusPanelState extends State<HealthStatusPanel> {
  late Future<HealthStatusSnapshot> _snapshot;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant HealthStatusPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.repository != widget.repository) {
      _load();
    }
  }

  void _load() {
    _snapshot = widget.repository.loadSnapshot(now: widget.clock().toUtc());
  }

  String _ageLabel(
    DateTime? sampledAt,
    HealthFreshness freshness,
    DateTime now,
  ) {
    if (freshness == HealthFreshness.invalid) return 'Invalid freshness';
    if (sampledAt == null) return 'Unknown · no timestamp';
    if (sampledAt.isAfter(now)) return 'Invalid timestamp';
    final age = now.difference(sampledAt);
    final ageText = age.inSeconds < 60
        ? '${age.inSeconds}s ago'
        : '${age.inMinutes}m ago';
    return switch (freshness) {
      HealthFreshness.fresh => 'Fresh · $ageText',
      HealthFreshness.stale => 'Stale · $ageText',
      HealthFreshness.unknown => 'Unknown · no configured threshold · $ageText',
      HealthFreshness.invalid => 'Invalid freshness',
    };
  }

  String _metricValue(HealthMetric metric, DateTime now) {
    if (metric.validity != HealthValueValidity.valid || metric.value == null) {
      return switch (metric.validity) {
        HealthValueValidity.invalid => 'Invalid · value hidden',
        HealthValueValidity.unavailable => 'Unavailable',
        HealthValueValidity.unverified => 'UNVERIFIED',
        HealthValueValidity.valid => 'Unavailable',
      };
    }
    if (!metric.value!.isFinite) return 'Invalid · value hidden';
    if (metric.freshness == HealthFreshness.stale) {
      return 'Stale · value hidden';
    }
    if (metric.freshness == HealthFreshness.unknown) {
      return 'Freshness unknown · value hidden';
    }
    if (metric.freshness == HealthFreshness.invalid ||
        metric.sampledAt == null ||
        metric.sampledAt!.isAfter(now)) {
      return 'Invalid freshness · value hidden';
    }
    return '${metric.value!.toStringAsFixed(metric.decimalPlaces)} ${metric.unit}';
  }

  String _historyValue(HeartRateHistorySample sample) {
    if (sample.validity == HealthValueValidity.unavailable ||
        sample.valueBpm == null) {
      return 'No valid sample';
    }
    if (sample.validity != HealthValueValidity.valid ||
        !sample.valueBpm!.isFinite) {
      return 'Invalid sample · value hidden';
    }
    if (sample.freshness == HealthFreshness.stale) {
      return 'Stale sample · value hidden';
    }
    if (sample.freshness == HealthFreshness.unknown) {
      return 'Freshness unknown · value hidden';
    }
    if (sample.freshness == HealthFreshness.invalid) {
      return 'Invalid freshness · value hidden';
    }
    return '${sample.valueBpm!.toStringAsFixed(0)} bpm';
  }

  String _timeLabel(DateTime? value) {
    if (value == null) return 'Unavailable';
    final utc = value.toUtc();
    final hour = utc.hour.toString().padLeft(2, '0');
    final minute = utc.minute.toString().padLeft(2, '0');
    final second = utc.second.toString().padLeft(2, '0');
    return '$hour:$minute:$second UTC';
  }

  @override
  Widget build(BuildContext context) {
    final now = widget.clock().toUtc();
    return FutureBuilder<HealthStatusSnapshot>(
      future: _snapshot,
      builder: (context, result) {
        if (result.connectionState != ConnectionState.done) {
          return const Padding(
            padding: EdgeInsets.all(24),
            child: Center(child: CircularProgressIndicator()),
          );
        }
        if (result.hasError || !result.hasData) {
          return const Card(
            child: Padding(
              padding: EdgeInsets.all(16),
              child: Text(
                'Health status unavailable. No physiological values are displayed.',
              ),
            ),
          );
        }
        final data = result.data!;
        final history =
            data.heartRateHistory
                .where(
                  (sample) =>
                      !sample.timestamp.isAfter(now) &&
                      !sample.timestamp.isBefore(
                        now.subtract(const Duration(minutes: 10)),
                      ),
                )
                .toList()
              ..sort(
                (left, right) => left.timestamp.compareTo(right.timestamp),
              );

        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              'Health status',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            const Text(
              'Synthetic demonstration only · not a medical reading or safety assessment.',
            ),
            const SizedBox(height: 12),
            _metricCard(
              context,
              title: 'Heart rate',
              metric: data.heartRate,
              now: now,
            ),
            _spo2Card(context, data.spo2, now),
            _metricCard(
              context,
              title: 'Temperature',
              metric: data.temperature,
              now: now,
            ),
            _metricCard(
              context,
              title: 'Battery',
              metric: data.battery,
              now: now,
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      '10-minute heart-rate history',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    if (history.isEmpty)
                      const Text('No history available.')
                    else
                      for (final sample in history)
                        Padding(
                          padding: const EdgeInsets.symmetric(vertical: 4),
                          child: Row(
                            children: [
                              Expanded(
                                child: Text(_timeLabel(sample.timestamp)),
                              ),
                              Expanded(child: Text(_historyValue(sample))),
                              Text(sample.quality),
                            ],
                          ),
                        ),
                  ],
                ),
              ),
            ),
            Card(
              child: ListTile(
                title: const Text('Last data received'),
                subtitle: Text(
                  '${_timeLabel(data.lastDataAt)} · ${_ageLabel(data.lastDataAt, data.lastDataFreshness, now)}\n'
                  'Source: ${data.lastDataSource}',
                ),
              ),
            ),
          ],
        );
      },
    );
  }

  Widget _metricCard(
    BuildContext context, {
    required String title,
    required HealthMetric metric,
    required DateTime now,
  }) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(title, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 6),
            Text(
              _metricValue(metric, now),
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const SizedBox(height: 4),
            Text('Quality: ${metric.quality}'),
            Text('Validity: ${metric.validity.name.toUpperCase()}'),
            Text('Source: ${metric.source}'),
            Text(
              'Freshness: ${_ageLabel(metric.sampledAt, metric.freshness, now)}',
            ),
          ],
        ),
      ),
    );
  }

  Widget _spo2Card(BuildContext context, HealthMetric metric, DateTime now) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text('SpO2', style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 6),
            Text(
              'UNVERIFIED',
              style: Theme.of(context).textTheme.headlineSmall,
            ),
            const Text('NON-DIAGNOSTIC · numeric value suppressed'),
            Text('Source: ${metric.source}'),
            Text(
              'Freshness: ${_ageLabel(metric.sampledAt, metric.freshness, now)}',
            ),
          ],
        ),
      ),
    );
  }
}
