import 'package:flutter/material.dart';

import '../../core/models/worker_models.dart';
import '../../core/repository/worker_repository.dart';

class PrivacyScreen extends StatefulWidget {
  const PrivacyScreen({required this.repository, super.key});

  final WorkerRepository repository;

  @override
  State<PrivacyScreen> createState() => _PrivacyScreenState();
}

class _PrivacyData {
  const _PrivacyData({required this.summary, required this.consents});

  final WorkerPrivacySummary summary;
  final List<WorkerPrivacyConsent> consents;
}

class _PrivacyScreenState extends State<PrivacyScreen> {
  late Future<_PrivacyData> _loading;
  bool _busy = false;
  String? _actionError;
  WorkerDataErasureRequest? _lastErasureRequest;

  @override
  void initState() {
    super.initState();
    _loading = _load();
  }

  Future<_PrivacyData> _load() async {
    final summary = await widget.repository.loadPrivacySummary();
    final consents = await widget.repository.loadPrivacyConsents();
    return _PrivacyData(summary: summary, consents: consents);
  }

  Future<void> _refresh() async {
    final next = _load();
    setState(() {
      _loading = next;
      _actionError = null;
    });
    await next;
  }

  Future<void> _runAction(Future<void> Function() action) async {
    setState(() {
      _busy = true;
      _actionError = null;
    });
    try {
      await action();
      await _refresh();
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _actionError =
            'The privacy request could not be completed. Please retry.';
      });
    } finally {
      if (mounted) {
        setState(() {
          _busy = false;
        });
      }
    }
  }

  Future<void> _grantConsent() {
    return _runAction(() async {
      await widget.repository.grantOptionalDiagnosticsConsent();
    });
  }

  Future<void> _revokeConsent(String consentId) {
    return _runAction(() async {
      await widget.repository.revokePrivacyConsent(consentId);
    });
  }

  Future<void> _requestErasure() {
    return _runAction(() async {
      final created = await widget.repository.requestDataErasure();
      final readback = await widget.repository.loadDataErasureRequest(
        created.requestId,
      );
      if (!mounted) return;
      setState(() {
        _lastErasureRequest = readback;
      });
    });
  }

  WorkerPrivacyConsent? _activeConsent(List<WorkerPrivacyConsent> consents) {
    for (final consent in consents.reversed) {
      if (consent.purpose == 'optional_diagnostics' &&
          consent.status == 'active') {
        return consent;
      }
    }
    return null;
  }

  String _serviceLabel(String service) {
    return switch (service) {
      'gateway' => 'Gateway',
      'central' => 'Central',
      _ => service,
    };
  }

  String _humanize(String value) => value.replaceAll('_', ' ');

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<_PrivacyData>(
      future: _loading,
      builder: (context, snapshot) {
        if (snapshot.connectionState != ConnectionState.done) {
          return const Center(child: CircularProgressIndicator());
        }
        if (snapshot.hasError || snapshot.data == null) {
          return Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text('Privacy information could not be loaded.'),
                  const SizedBox(height: 12),
                  OutlinedButton(
                    onPressed: _busy ? null : _refresh,
                    child: const Text('Retry'),
                  ),
                ],
              ),
            ),
          );
        }

        final data = snapshot.data!;
        final summary = data.summary;
        final activeConsent = _activeConsent(data.consents);
        final transmissionAllowed =
            summary.optionalDiagnosticsTransmissionAllowed;

        return ListView(
          padding: const EdgeInsets.all(20),
          children: [
            Text(
              'Privacy and data sharing',
              style: Theme.of(context).textTheme.titleLarge,
            ),
            const SizedBox(height: 8),
            Text(
              summary.persisted
                  ? summary.sourceLabel
                  : 'Demo only: no network request, account change, or data transmission is made.',
            ),
            const SizedBox(height: 16),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Your data scope',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    _ScopeLine(label: 'Role', value: summary.role),
                    _ScopeLine(label: 'Site', value: summary.siteScope),
                    _ScopeLine(label: 'Device', value: summary.deviceScope),
                    _ScopeLine(
                      label: 'Incidents',
                      value: summary.incidentScope,
                    ),
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Who sees your data',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    for (final recipient in summary.dataRecipients)
                      ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(_serviceLabel(recipient.service)),
                        subtitle: Text(recipient.scope),
                      ),
                    if (summary.externalRecipients.isEmpty)
                      const Text('No external recipients are configured.')
                    else
                      for (final recipient in summary.externalRecipients)
                        ListTile(
                          contentPadding: EdgeInsets.zero,
                          title: Text(recipient),
                        ),
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Alert-only policy',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    if (summary.alertOnlyMode)
                      const Text('Alert-only mode is active.')
                    else
                      const Text('Alert-only mode is not active.'),
                    Text(
                      summary.humanDataEnabled
                          ? 'Human data is enabled by the current server policy.'
                          : 'Human data is disabled.',
                    ),
                    Text(
                      transmissionAllowed
                          ? 'Optional diagnostics transmission is allowed by the current server policy.'
                          : 'Optional diagnostics transmission is blocked.',
                    ),
                    if (!transmissionAllowed &&
                        summary.optionalDiagnosticsBlockReason != null)
                      Text(
                        'Block reason: ${summary.optionalDiagnosticsBlockReason}',
                      ),
                    const SizedBox(height: 8),
                    Text(
                      'Consent status: ${_humanize(summary.optionalDiagnosticsConsentStatus)}',
                    ),
                    Text('Policy version: ${summary.policyVersion}'),
                    Text('Consent text version: ${summary.consentTextVersion}'),
                    const SizedBox(height: 8),
                    const Text(
                      'A consent receipt records your choice. It does not override alert-only mode or authorize raw human-data transmission.',
                    ),
                    if (!summary.persisted)
                      const Text(
                        'Demo preferences are in memory only; no telemetry is sent.',
                      ),
                    const SizedBox(height: 12),
                    if (activeConsent == null)
                      FilledButton(
                        onPressed: _busy ? null : _grantConsent,
                        child: const Text(
                          'Record optional diagnostics consent',
                        ),
                      )
                    else ...[
                      Text('Recorded scope: ${activeConsent.scope.join(', ')}'),
                      Text('Recipient: ${activeConsent.recipients.join(', ')}'),
                      OutlinedButton(
                        onPressed: _busy
                            ? null
                            : () => _revokeConsent(activeConsent.consentId),
                        child: const Text(
                          'Withdraw optional diagnostics consent',
                        ),
                      ),
                    ],
                  ],
                ),
              ),
            ),
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      'Data erasure request',
                      style: Theme.of(context).textTheme.titleMedium,
                    ),
                    const SizedBox(height: 8),
                    const Text(
                      'You can request review of operational data for your assigned device. A privacy operator must review the request; this app cannot delete data.',
                    ),
                    const SizedBox(height: 12),
                    FilledButton.tonal(
                      onPressed: _busy ? null : _requestErasure,
                      child: const Text('Request data erasure review'),
                    ),
                    if (_lastErasureRequest != null) ...[
                      const SizedBox(height: 12),
                      Text(
                        'Request status: ${_humanize(_lastErasureRequest!.status)}',
                      ),
                      Text(_lastErasureRequest!.message),
                    ],
                  ],
                ),
              ),
            ),
            if (_actionError != null) ...[
              const SizedBox(height: 8),
              Text(
                _actionError!,
                style: TextStyle(color: Theme.of(context).colorScheme.error),
              ),
            ],
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton(
                onPressed: _busy ? null : _refresh,
                child: const Text('Refresh privacy summary'),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _ScopeLine extends StatelessWidget {
  const _ScopeLine({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Text('$label: $value'),
    );
  }
}
