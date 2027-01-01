import 'dart:async';

import 'package:flutter/material.dart';

import '../../core/models/worker_models.dart';
import '../../core/repository/worker_repository.dart';
import '../../core/security/worker_permissions.dart';
import 'local_alert_escalation.dart';

class AlertsScreen extends StatefulWidget {
  const AlertsScreen({
    required this.repository,
    required this.policy,
    this.monotonicElapsed,
    this.utcNow,
    this.isActive = true,
    this.escalationPolicy = const LocalAlertEscalationPolicy(),
    super.key,
  });

  final WorkerRepository repository;
  final WorkerRolePolicy policy;
  final Duration Function()? monotonicElapsed;
  final DateTime Function()? utcNow;
  final bool isActive;
  final LocalAlertEscalationPolicy escalationPolicy;

  @override
  State<AlertsScreen> createState() => _AlertsScreenState();
}

class _AlertsScreenState extends State<AlertsScreen> {
  late Future<List<WorkerAlert>> _alerts;
  late final Stopwatch _stopwatch;
  late final LocalAlertEscalationTracker _tracker;
  final List<WorkerAlertEscalation> _escalations = [];
  Timer? _timer;
  bool _processing = false;
  bool _p0DialogShown = false;
  String? _escalationFailure;
  String? _acknowledgementFailure;

  @override
  void initState() {
    super.initState();
    _stopwatch = Stopwatch()..start();
    _tracker = LocalAlertEscalationTracker(
      elapsed: widget.monotonicElapsed ?? (() => _stopwatch.elapsed),
      policy: widget.escalationPolicy,
    );
    _alerts = _loadAlerts();
    if (widget.isActive) {
      _alerts.then(_showInitialP0IfNeeded);
    }
    _timer = Timer.periodic(
      const Duration(seconds: 1),
      (_) => _processDueEscalations(),
    );
  }

  @override
  void didUpdateWidget(covariant AlertsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!oldWidget.isActive && widget.isActive) {
      _alerts = _loadAlerts();
      _alerts.then(_showInitialP0IfNeeded);
    }
  }

  Future<List<WorkerAlert>> _loadAlerts() async {
    final alerts = await widget.repository.loadAlerts();
    if (widget.isActive) {
      _tracker.observe(alerts);
    }
    return alerts;
  }

  Future<void> _reload() async {
    setState(() {
      _alerts = _loadAlerts();
    });
  }

  Future<void> _showInitialP0IfNeeded(List<WorkerAlert> alerts) async {
    if (!mounted || !widget.isActive || _p0DialogShown) return;
    WorkerAlert? urgent;
    for (final item in alerts) {
      if (item.priority == WorkerAlertPriority.p0 && !item.acknowledged) {
        urgent = item;
        break;
      }
    }
    if (urgent == null) return;
    final alert = urgent;
    _p0DialogShown = true;
    await WidgetsBinding.instance.endOfFrame;
    if (!mounted) return;
    await showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => Dialog.fullscreen(
        child: Scaffold(
          appBar: AppBar(
            automaticallyImplyLeading: false,
            title: const Text('Urgent worker alert'),
          ),
          body: SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  const Icon(Icons.warning_amber_rounded, size: 64),
                  const SizedBox(height: 20),
                  Text(
                    alert.title,
                    style: Theme.of(context).textTheme.headlineSmall,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 12),
                  Text(alert.detail, textAlign: TextAlign.center),
                  const SizedBox(height: 12),
                  Text(alert.sourceLabel, textAlign: TextAlign.center),
                  const SizedBox(height: 24),
                  const Text(
                    'This is a local app alert. Phone delivery does not guarantee '
                    'emergency dispatch, and this demo does not contact a supervisor.',
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 24),
                  FilledButton(
                    onPressed:
                        widget.policy.allows(
                          WorkerPermission.acknowledgeLocalStatus,
                        )
                        ? () async {
                            await _acknowledge(alert.id);
                            if (dialogContext.mounted) {
                              Navigator.of(dialogContext).pop();
                            }
                          }
                        : null,
                    child: const Text("I'm OK · acknowledge alert"),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _processDueEscalations() async {
    if (_processing || !mounted || !widget.isActive) return;
    _processing = true;
    try {
      final alerts = await widget.repository.loadAlerts();
      _tracker.observe(alerts);
      final due = _tracker.dueAlertIds(alerts);
      for (final alertId in due) {
        try {
          final event = await widget.repository.recordP0Escalation(
            alertId,
            occurredAtUtc: (widget.utcNow ?? DateTime.now)().toUtc(),
            recipient: widget.escalationPolicy.recipient,
          );
          _tracker.markRecorded(alertId);
          if (mounted &&
              !_escalations.any(
                (item) => item.idempotencyKey == event.idempotencyKey,
              )) {
            setState(() {
              _escalations.add(event);
              _escalationFailure = null;
            });
          }
        } on Object {
          // Keep the alert eligible for retry; only a successfully recorded
          // escalation may be marked complete.
          if (mounted) {
            setState(() {
              _escalationFailure =
                  'Escalation could not be recorded. Follow the site safety procedure.';
            });
          }
        }
      }
      if (due.isNotEmpty) await _reload();
    } finally {
      _processing = false;
    }
  }

  Future<void> _acknowledge(String alertId) async {
    if (!widget.policy.allows(WorkerPermission.acknowledgeLocalStatus)) return;
    try {
      await widget.repository.acknowledgeLocalAlert(alertId);
    } on Object {
      if (mounted) {
        setState(() {
          _acknowledgementFailure =
              'Acknowledgement could not be recorded. The alert remains unacknowledged; follow the site safety procedure.';
        });
      }
      return;
    }
    if (!mounted) return;
    setState(() {
      _acknowledgementFailure = null;
    });
    await _reload();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _stopwatch.stop();
    super.dispose();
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
              'Alerts are local app events. Acknowledging here does not notify '
              'a supervisor or responder. Synthetic fixtures are not real incidents.',
            ),
            const SizedBox(height: 12),
            for (final alert in alerts)
              Card(
                child: ListTile(
                  leading: Icon(
                    alert.priority == WorkerAlertPriority.p0
                        ? Icons.warning_amber_rounded
                        : Icons.notification_important_outlined,
                  ),
                  title: Text(alert.title),
                  subtitle: Text('${alert.detail}\n${alert.sourceLabel}'),
                  isThreeLine: true,
                  trailing: alert.acknowledged
                      ? const Icon(Icons.check_circle_outline)
                      : TextButton(
                          onPressed: () => _acknowledge(alert.id),
                          child: const Text('Acknowledge locally'),
                        ),
                ),
              ),
            if (_acknowledgementFailure != null)
              ListTile(
                leading: const Icon(Icons.error_outline),
                title: Text(_acknowledgementFailure!),
              ),
            if (_escalationFailure != null)
              ListTile(
                leading: const Icon(Icons.error_outline),
                title: Text(_escalationFailure!),
              ),
            for (final event in _escalations)
              Card(
                child: ListTile(
                  leading: const Icon(Icons.forward_to_inbox_outlined),
                  title: const Text('Escalation event recorded'),
                  subtitle: Text(
                    event.simulated
                        ? 'Recipient: ${event.recipient} · status: ${event.status}. This demo did not send or deliver a notification.'
                        : 'Recipient: ${event.recipient} · server status: ${event.status}. Delivery is not confirmed by this screen.',
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}
