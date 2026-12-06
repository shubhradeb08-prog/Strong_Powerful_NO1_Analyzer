import 'dart:convert';

import 'package:doc_analyzer/providers/app_state.dart';
import 'package:doc_analyzer/screens/settings_screen.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Gemini key can be pasted and saved from Settings', (tester) async {
    var keySet = false;
    String? sentKey;
    final client = MockClient((req) async {
      final p = req.url.path;
      if (p == '/health') return http.Response(jsonEncode({'status': 'ok', 'providers_configured': 1}), 200);
      if (p == '/providers') {
        return http.Response(
            jsonEncode({
              'providers': [
                {
                  'provider_id': 'gemini_cloud', 'display_name': 'Google Gemini - cloud', 'destination': 'Google',
                  'data_retention': 'Free tier', 'is_cloud': true, 'supports_handwriting': true,
                  'configured': keySet, 'message': keySet ? 'API key present' : 'Not set'
                }
              ]
            }),
            200);
      }
      if (p == '/documents') return http.Response('[]', 200);
      if (p == '/settings/cloud') {
        return http.Response(
            jsonEncode({'gemini_key_set': keySet, 'settings_editable': true, 'settings_file': 'settings.env'}), 200);
      }
      if (p == '/settings/gemini-key' && req.method == 'PUT') {
        sentKey = (jsonDecode(req.body) as Map)['api_key'] as String;
        keySet = true;
        return http.Response(jsonEncode({'ok': true, 'verified': true, 'message': 'Reachable.'}), 200);
      }
      return http.Response('{}', 404);
    });
    final state = AppState(ApiClient('http://svc', client: client));
    await state.refresh();
    tester.view.physicalSize = const Size(1400, 2400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(MaterialApp(home: SettingsScreen(state: state)));
    await tester.pumpAndSettle();

    expect(find.textContaining('How to get a free key'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, 'AIzaTEST_key_0123456789abcdef');
    await tester.tap(find.text('Save'));
    await tester.pumpAndSettle();

    expect(sentKey, 'AIzaTEST_key_0123456789abcdef');
    expect(find.textContaining('Google accepted the key'), findsOneWidget);
    expect(find.text('Remove'), findsOneWidget);
    expect(state.cloudReady, isNotEmpty);
  });
}
