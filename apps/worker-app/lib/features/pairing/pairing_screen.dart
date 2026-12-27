2026-12-27T08:22:30.9296945Z import 'package:flutter/material.dart';
2026-12-27T08:22:30.9297098Z 
2026-12-27T08:22:30.9297199Z import '../../core/models/worker_models.dart';
2026-12-27T08:22:30.9297468Z import '../../core/repository/worker_repository.dart';
2026-12-27T08:22:30.9297641Z 
2026-12-27T08:22:30.9297745Z class PairingScreen extends StatefulWidget {
2026-12-27T08:22:30.9298036Z   const PairingScreen({required this.repository, super.key});
2026-12-27T08:22:30.9298234Z 
2026-12-27T08:22:30.9298322Z   final WorkerRepository repository;
2026-12-27T08:22:30.9298460Z 
2026-12-27T08:22:30.9298531Z   @override
2026-12-27T08:22:30.9299007Z   State<PairingScreen> createState() => _PairingScreenState();
2026-12-27T08:22:30.9299268Z }
2026-12-27T08:22:30.9299353Z 
2026-12-27T08:22:30.9299480Z class _PairingScreenState extends State<PairingScreen> {
2026-12-27T08:22:30.9299741Z   bool _busy = false;
2026-12-27T08:22:30.9299924Z   PairingResult? _result;
2026-12-27T08:22:30.9300043Z 
2026-12-27T08:22:30.9300118Z   String get _statusLabel {
2026-12-27T08:22:30.9300335Z     if (_busy) return 'Pairing in progress';
2026-12-27T08:22:30.9300556Z     final result = _result;
2026-12-27T08:22:30.9300804Z     if (result == null || !result.connected) return 'Not connected';
2026-12-27T08:22:30.9301118Z     if (result.message.toLowerCase().contains('gateway')) {
2026-12-27T08:22:30.9301386Z       return 'Connected via Gateway';
2026-12-27T08:22:30.9301595Z     }
2026-12-27T08:22:30.9301757Z     return 'Connected over BLE';
2026-12-27T08:22:30.9301947Z   }
2026-12-27T08:22:30.9302037Z 
2026-12-27T08:22:30.9302142Z   Future<void> _pairAssignedDevice() async {
2026-12-27T08:22:30.9302366Z     if (_busy) return;
2026-12-27T08:22:30.9302536Z     setState(() {
2026-12-27T08:22:30.9302776Z       _busy = true;
2026-12-27T08:22:30.9303021Z       _result = null;
2026-12-27T08:22:30.9303289Z     });
2026-12-27T08:22:30.9303389Z 
2026-12-27T08:22:30.9303471Z     PairingResult result;
2026-12-27T08:22:30.9303813Z     try {
2026-12-27T08:22:30.9304016Z       result = await widget.repository.simulatePairing();
2026-12-27T08:22:30.9304269Z     } catch (_) {
2026-12-27T08:22:30.9304445Z       result = const PairingResult(
2026-12-27T08:22:30.9304651Z         connected: false,
2026-12-27T08:22:30.9304827Z         simulated: false,
2026-12-27T08:22:30.9305009Z         message:
2026-12-27T08:22:30.9305251Z             'Pairing could not be completed. Check the connection and retry.',
2026-12-27T08:22:30.9305533Z       );
2026-12-27T08:22:30.9305681Z     }
2026-12-27T08:22:30.9305832Z     if (!mounted) return;
2026-12-27T08:22:30.9306011Z     setState(() {
2026-12-27T08:22:30.9306224Z       _busy = false;
2026-12-27T08:22:30.9306483Z       _result = result;
2026-12-27T08:22:30.9306748Z     });
2026-12-27T08:22:30.9306966Z   }
2026-12-27T08:22:30.9307084Z 
2026-12-27T08:22:30.9307190Z   @override
2026-12-27T08:22:30.9307456Z   Widget build(BuildContext context) {
2026-12-27T08:22:30.9307783Z     return ListView(
2026-12-27T08:22:30.9308075Z       padding: const EdgeInsets.all(20),
2026-12-27T08:22:30.9308443Z       children: [
2026-12-27T08:22:30.9308757Z         Text(
2026-12-27T08:22:30.9309111Z           'Pair your assigned helmet',
2026-12-27T08:22:30.9309541Z           style: Theme.of(context).textTheme.titleLarge,
2026-12-27T08:22:30.9309787Z         ),
2026-12-27T08:22:30.9309955Z         const SizedBox(height: 8),
2026-12-27T08:22:30.9310157Z         const Text(
2026-12-27T08:22:30.9310401Z           'Only the helmet assigned to the signed-in worker can be paired. '
2026-12-27T08:22:30.9310786Z           'Demo mode is software-only and never requests Bluetooth permission '
2026-12-27T08:22:30.9310882Z           'or connects to a physical device.',
2026-12-27T08:22:30.9310952Z         ),
2026-12-27T08:22:30.9311036Z         const SizedBox(height: 20),
2026-12-27T08:22:30.9311114Z         FilledButton.icon(
2026-12-27T08:22:30.9311227Z           onPressed: _busy ? null : _pairAssignedDevice,
2026-12-27T08:22:30.9311326Z           icon: const Icon(Icons.bluetooth_searching),
2026-12-27T08:22:30.9311863Z           label: Text(_busy ? 'Pairing…' : 'Pair assigned helmet'),
2026-12-27T08:22:30.9311934Z         ),
2026-12-27T08:22:30.9312007Z         if (_busy) ...[
2026-12-27T08:22:30.9312091Z           const SizedBox(height: 16),
2026-12-27T08:22:30.9312185Z           const LinearProgressIndicator(),
2026-12-27T08:22:30.9312248Z         ],
2026-12-27T08:22:30.9312327Z         const SizedBox(height: 16),
2026-12-27T08:22:30.9312393Z         Semantics(
2026-12-27T08:22:30.9312479Z           label: _statusLabel,
2026-12-27T08:22:30.9312557Z           liveRegion: true,
2026-12-27T08:22:30.9312881Z           child: Text(
2026-12-27T08:22:30.9312974Z             _statusLabel,
2026-12-27T08:22:30.9313093Z             style: Theme.of(context).textTheme.titleMedium,
2026-12-27T08:22:30.9313159Z           ),
2026-12-27T08:22:30.9313228Z         ),
2026-12-27T08:22:30.9313304Z         if (_result != null) ...[
2026-12-27T08:22:30.9313387Z           const SizedBox(height: 12),
2026-12-27T08:22:30.9313462Z           Semantics(
2026-12-27T08:22:30.9313731Z             liveRegion: true,
2026-12-27T08:22:30.9313849Z             child: Card(
2026-12-27T08:22:30.9313938Z               child: Padding(
2026-12-27T08:22:30.9314033Z                 padding: const EdgeInsets.all(16),
2026-12-27T08:22:30.9314124Z                 child: Text(_result!.message),
2026-12-27T08:22:30.9314192Z               ),
2026-12-27T08:22:30.9314256Z             ),
2026-12-27T08:22:30.9314324Z           ),
2026-12-27T08:22:30.9314384Z         ],
2026-12-27T08:22:30.9314457Z       ],
2026-12-27T08:22:30.9314537Z     );
2026-12-27T08:22:30.9314601Z   }
2026-12-27T08:22:30.9314670Z }
2026-12-27T08:22:30.9314810Z 