import 'package:flutter/material.dart';

class PairingConnectionStatus extends StatelessWidget {
  const PairingConnectionStatus({required this.label, super.key});

  final String label;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      container: true,
      label: label,
      liveRegion: true,
      child: ExcludeSemantics(
        child: Text(
          label,
          style: Theme.of(context).textTheme.titleMedium,
        ),
      ),
    );
  }
}
