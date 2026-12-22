import 'package:flutter/material.dart';

import 'app/worker_app.dart';
import 'core/repository/demo_worker_repository.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(WorkerApp(repository: DemoWorkerRepository()));
}

