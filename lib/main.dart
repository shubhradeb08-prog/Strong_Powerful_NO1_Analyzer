import 'package:material_ui/material_ui.dart';

import 'providers/app_state.dart';
import 'screens/home_screen.dart';
import 'services/api_client.dart';

/// Address of the local analysis service. Override at build time with
/// --dart-define=SERVICE_URL=http://host:port
const serviceUrl = String.fromEnvironment('SERVICE_URL', defaultValue: 'http://127.0.0.1:8765');

void main() {
  runApp(AnalyzerApp(state: AppState(ApiClient(serviceUrl))));
}

class AnalyzerApp extends StatelessWidget {
  const AnalyzerApp({super.key, required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    const seed = Color(0xFF0B5C6B);
    return MaterialApp(
      title: 'Document Analyzer',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(colorSchemeSeed: seed, useMaterial3: true),
      darkTheme: ThemeData(colorSchemeSeed: seed, brightness: Brightness.dark, useMaterial3: true),
      home: HomeScreen(state: state),
    );
  }
}
