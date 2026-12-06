import 'dart:convert';

import 'package:doc_analyzer/screens/ai_bridge_page.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

const _sites = [
  {'id': 'claude', 'name': 'Claude', 'url': 'https://claude.ai/new'},
  {'id': 'gemini', 'name': 'Gemini', 'url': 'https://gemini.google.com/app'},
];

Map<String, dynamic> _state(int answers) => {
      'prompt': 'Read ONLY the attached picture. {"name_bn": ...}',
      'id_card': true,
      'sites': _sites,
      'advice': answers == 0 ? 'Pick an AI' : 'All items agree.',
      'answers': [
        for (var i = 0; i < answers; i++) {'id': 'a$i', 'ai': 'gemini', 'ai_name': 'Gemini', 'fields': {'name_bn': 'করিম হাসান'}}
      ],
      'rows': [
        {
          'key': 'name_bn', 'label': 'নাম', 'app_reading': 'করিম হাসন', 'chosen': answers == 0 ? 'করিম হাসন' : 'করিম হাসান',
          'status': answers == 0 ? 'single' : 'agreed', 'why': 'Given by Gemini, ChatGPT (2 of 2 AI answers)',
          'answers': {for (var i = 0; i < answers; i++) 'a$i': 'করিম হাসান'},
          'options': [
            {'value': 'করিম হাসান', 'sources': ['Gemini'], 'score': 2.0},
            {'value': 'করিম হাসন', 'sources': ['app reading'], 'score': 0.5},
          ],
        },
      ],
    };

void main() {
  testWidgets('paste an answer, see the comparison, save only ticked values', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final calls = <String>[];
    Map<String, dynamic>? accepted;
    final api = ApiClient('http://svc', client: MockClient((r) async {
      calls.add('${r.method} ${r.url.path}');
      final h = {'content-type': 'application/json; charset=utf-8'};
      if (r.url.path.endsWith('/answers')) {
        expect(jsonDecode(r.body)['ai'], 'gemini');
        return http.Response(jsonEncode(_state(1)..remove('prompt')..remove('sites')), 200, headers: h);
      }
      if (r.url.path.endsWith('/accept')) {
        accepted = jsonDecode(r.body) as Map<String, dynamic>;
        return http.Response(jsonEncode({'updated': ['name_bn'], ..._state(1)}), 200, headers: h);
      }
      return http.Response(jsonEncode(_state(0)), 200, headers: h);
    }));
    await tester.pumpWidget(MaterialApp(home: AiBridgePage(api: api, documentId: 'd1', filename: 'card.jpg')));
    await tester.pumpAndSettle();
    expect(find.text('Open Gemini'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.byKey(const Key('acceptAi'))).onPressed, isNull); // nothing ticked yet

    await tester.enterText(find.byKey(const Key('answerField')), '{"name_bn": "করিম হাসান"}');
    await tester.tap(find.byKey(const Key('addAnswer')));
    await tester.pumpAndSettle();
    expect(find.text('Readings agree'), findsOneWidget);
    expect(find.text('Gemini · 1 items'), findsOneWidget);
    expect(find.text('Open Gemini'), findsOneWidget); // the sites are kept after an answer

    await tester.tap(find.byKey(const Key('acceptAi')));
    await tester.pumpAndSettle();
    expect(accepted, {'values': {'name_bn': 'করিম হাসান'}});
    expect(find.text('1 value(s) saved'), findsOneWidget);
    expect(find.textContaining('tab "Fields"'), findsOneWidget);
  });
}
