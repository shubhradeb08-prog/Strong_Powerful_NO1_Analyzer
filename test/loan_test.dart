import 'dart:convert';

import 'package:doc_analyzer/models/loan.dart';
import 'package:doc_analyzer/providers/app_state.dart';
import 'package:doc_analyzer/screens/loan_page.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

final _templates = {
  'templates': [
    {
      'id': 'loan_file', 'name': 'Complete loan file (NID + application)', 'builtin': true, 'description': '',
      'fields': [
        {'key': 'name', 'label': 'Name', 'required': true},
        {'key': 'father', 'label': 'পিতা', 'required': true},
        {'key': 'nid', 'label': 'ID NO', 'required': true},
      ]
    }
  ],
  'known_fields': [
    {'key': 'name', 'label': 'Name', 'aliases': []},
    {'key': 'nid', 'label': 'ID NO', 'aliases': []},
  ],
  'extra_placeholders': {'today': "Today's date"},
};

final _check = {
  'template': {'id': 'loan_file', 'name': 'Complete loan file (NID + application)'},
  'rows': [
    {'key': 'name', 'label': 'Name', 'required': true, 'status': 'conflict', 'value': 'KARIM HASAN',
     'note': 'Different values in different places: "KARIM HASAN" in nid.jpg; "Rahim Uddin" in app.pdf',
     'source': {'document_id': 'a' * 32, 'filename': 'nid.jpg', 'field_id': 'f', 'page_index': 0, 'value': 'KARIM HASAN'},
     'others': []},
    {'key': 'father', 'label': 'পিতা', 'required': true, 'status': 'missing', 'value': null,
     'note': 'Required for this file but not found.', 'source': null, 'others': []},
    {'key': 'nid', 'label': 'ID NO', 'required': true, 'status': 'ok', 'value': '1234567890', 'note': null,
     'source': {'document_id': 'a' * 32, 'filename': 'nid.jpg', 'field_id': 'g', 'page_index': 0, 'value': '1234567890'},
     'others': []},
  ],
  'amount_checks': [
    {'filename': 'app.pdf', 'page_index': 0, 'words': 'One Lakh Twenty Thousand Taka Only', 'words_amount': '120000',
     'status': 'mismatch', 'note': 'Words say 120,000 but figures say 125,000', 'figure':
         {'label': 'Loan Amount', 'value': '1,25,000', 'amount': '125000'}}
  ],
  'counts': {'ok': 1, 'check': 0, 'conflict': 1, 'missing': 1, 'not_found': 0},
  'ready': false,
  'suggestions': {'amount_in_words_en': 'One Lakh Twenty Five Thousand Taka Only'},
};

void main() {
  test('loan check parses and counts problems', () {
    final c = LoanCheck.fromJson(jsonDecode(jsonEncode(_check)) as Map<String, dynamic>);
    expect(c.rows.length, 3);
    expect(c.rows.first.source!.filename, 'nid.jpg');
    expect(c.amounts.single.figureValue, '1,25,000');
    expect(c.problems, 3); // conflict + missing + words mismatch
    expect(const LoanTemplateField('custom:Land Area', 'Land Area', true).toJson(), {'label': 'Land Area', 'required': true});
  });

  testWidgets('loan page checks the chosen documents and shows problems', (tester) async {
    tester.view.physicalSize = const Size(1440, 1400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final calls = <String>[];
    final mock = MockClient((r) async {
      calls.add('${r.method} ${r.url.path}');
      final h = {'content-type': 'application/json; charset=utf-8'};
      return switch (r.url.path) {
        '/loan/templates' => http.Response(jsonEncode(_templates), 200, headers: h),
        '/loan/check' => http.Response(jsonEncode(_check), 200, headers: h),
        '/loan/words' => http.Response(jsonEncode({'amount': '125000', 'words_en': 'One Lakh Twenty Five Thousand Taka Only',
            'words_bn': 'এক লক্ষ পঁচিশ হাজার টাকা মাত্র'}), 200, headers: h),
        _ => http.Response('{}', 404),
      };
    });
    final state = AppState(ApiClient('http://svc', client: mock))
      ..documents = [
        DocSummary(documentId: 'a' * 32, filename: 'nid.jpg', status: 'completed', fields: 6, pageCount: 1),
        DocSummary(documentId: 'b' * 32, filename: 'app.pdf', status: 'completed', fields: 8, pageCount: 1),
        DocSummary(documentId: 'c' * 32, filename: 'broken.pdf', status: 'failed'),
      ];
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: LoanPage(state: state, onOpenDoc: (_) {}))));
    await tester.pumpAndSettle();
    expect(find.text('broken.pdf'), findsNothing); // only finished documents can be checked
    expect(tester.widget<FilledButton>(find.byKey(const Key('fillFormat'))).onPressed, isNull);

    await tester.tap(find.text('nid.jpg'));
    await tester.tap(find.text('app.pdf'));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(calls.where((c) => c == 'POST /loan/check').length, 1); // one check after both ticks
    expect(find.text('3 to fix or check'), findsOneWidget);
    expect(find.text('Different'), findsNothing); // status words are tooltips
    expect(find.textContaining('Rahim Uddin'), findsOneWidget);
    expect(find.text('Required for this file but not found.'), findsOneWidget);
    expect(find.textContaining('Words say 120,000'), findsOneWidget);
    expect(tester.widget<FilledButton>(find.byKey(const Key('fillFormat'))).onPressed, isNotNull);

    await tester.enterText(find.byKey(const Key('amountWordsInput')), '125000');
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    expect(find.text('এক লক্ষ পঁচিশ হাজার টাকা মাত্র'), findsOneWidget);
  });

  testWidgets('fill report lists what was filled and what was not', (tester) async {
    final r = FillResult('docx', 'x', const [1], [
      {'spot': '{{nid}}', 'value': '1234567890', 'where': 'paragraph 3'}
    ], [
      {'placeholder': 'guarantor', 'where': 'paragraph 4'}
    ], const ['reference code'], const ['Pictures are not kept']);
    bool? saved;
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (c) => TextButton(
        onPressed: () async => saved = await showDialog<bool>(context: c, builder: (_) => FillReportDialog(result: r)),
        child: const Text('go')))));
    await tester.tap(find.text('go'));
    await tester.pumpAndSettle();
    expect(find.text('Filled 1 place'), findsOneWidget);
    expect(find.text('{{nid}} → 1234567890'), findsOneWidget);
    expect(find.text('guarantor: no value found'), findsOneWidget);
    expect(find.textContaining('{{reference code}}'), findsOneWidget);
    expect(find.text('Pictures are not kept'), findsOneWidget);
    await tester.tap(find.byKey(const Key('saveFilled')));
    await tester.pumpAndSettle();
    expect(saved, isTrue);
  });
}
