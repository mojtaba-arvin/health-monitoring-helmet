import 'package:flutter/material.dart';

import '../core/repository/worker_repository.dart';
import '../core/security/worker_permissions.dart';
import '../features/alerts/alerts_screen.dart';
import '../features/help/help_screen.dart';
import '../features/pairing/pairing_screen.dart';
import '../features/privacy/privacy_screen.dart';
import '../features/status/status_screen.dart';

class WorkerApp extends StatelessWidget {
  const WorkerApp({
    required this.repository,
    this.policy = const WorkerRolePolicy(),
    super.key,
  });

  final WorkerRepository repository;
  final WorkerRolePolicy policy;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Helmet Worker',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF176B5B),
          brightness: Brightness.light,
        ),
      ),
      home: WorkerHomeShell(repository: repository, policy: policy),
    );
  }
}

class WorkerHomeShell extends StatefulWidget {
  const WorkerHomeShell({
    required this.repository,
    this.policy = const WorkerRolePolicy(),
    super.key,
  });

  final WorkerRepository repository;
  final WorkerRolePolicy policy;

  @override
  State<WorkerHomeShell> createState() => _WorkerHomeShellState();
}

class _WorkerHomeShellState extends State<WorkerHomeShell> {
  int _selectedIndex = 0;

  static const _destinations = <NavigationDestination>[
    NavigationDestination(
      icon: Icon(Icons.monitor_heart_outlined),
      selectedIcon: Icon(Icons.monitor_heart),
      label: 'Status',
    ),
    NavigationDestination(
      icon: Icon(Icons.notifications_none),
      selectedIcon: Icon(Icons.notifications),
      label: 'Alerts',
    ),
    NavigationDestination(
      icon: Icon(Icons.support_agent_outlined),
      selectedIcon: Icon(Icons.support_agent),
      label: 'Help',
    ),
    NavigationDestination(
      icon: Icon(Icons.bluetooth_searching),
      selectedIcon: Icon(Icons.bluetooth_connected),
      label: 'Pairing',
    ),
    NavigationDestination(
      icon: Icon(Icons.privacy_tip_outlined),
      selectedIcon: Icon(Icons.privacy_tip),
      label: 'Privacy',
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final pages = <Widget>[
      StatusScreen(repository: widget.repository),
      AlertsScreen(
        repository: widget.repository,
        policy: widget.policy,
      ),
      HelpScreen(
        repository: widget.repository,
        policy: widget.policy,
      ),
      PairingScreen(repository: widget.repository),
      PrivacyScreen(repository: widget.repository),
    ];

    return Scaffold(
      appBar: AppBar(
        title: Text('Helmet · ${_destinations[_selectedIndex].label}'),
      ),
      body: IndexedStack(index: _selectedIndex, children: pages),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _selectedIndex,
        destinations: _destinations,
        onDestinationSelected: (index) {
          setState(() => _selectedIndex = index);
        },
      ),
    );
  }
}
