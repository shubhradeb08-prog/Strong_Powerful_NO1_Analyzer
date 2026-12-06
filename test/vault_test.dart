import 'dart:convert';

import 'package:doc_analyzer/models/vault.dart';
import 'package:doc_analyzer/providers/app_state.dart';
import 'package:doc_analyzer/screens/vault_page.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

Map<String, dynamic> _sub(String id, String name, {int count = 0}) => {
      'id': id, 'name': name, 'name_bn': '', 'topics': ['NID number', 'Father'],
      'how': 'Match name and date of birth.', 'when': 'Every loan application.', 'builtin': true, 'count': count,
    };

final _overview = {
  'categories': [
    {'id': 'identity', 'name': 'Identity and KYC', 'name_bn': 'পরিচয় ও কেওয়াইসি', 'builtin': true, 'count': 1,
     'subcategories': [_sub('nid', 'National ID card', count: 1)]},
    {'id': 'other', 'name': 'Other', 'name_bn': '', 'builtin': true, 'count': 0,
     'subcategories': [_sub('general', 'General')]},
  ],
  'entries': 1, 'expired': 0, 'due_soon': 1, 'unfiled_documents': 1,
};

final _entry = {
  'id': 'e' * 32, 'title': 'National ID card - KARIM HASAN', 'category': 'identity', 'subcategory': 'nid',
  'document_id': 'a' * 32, 'topics': ['NID number', 'Father'], 'how_to_use': 'Match name and date of birth.',
  'when_to_use': 'Every loan application.', 'notes': '', 'tags': ['Karim'], 'valid_until': '2026-12-20',
  'document_filename': 'nid.jpg', 'document_missing': false, 'due': 'due_soon', 'match_in': null, 'version': 1,
};

final _unfiled = {
  'documents': [
    {'document_id': 'b' * 32, 'filename': 'sanction.pdf',
     'best': {'category': 'loan', 'category_name': 'Loan papers', 'subcategory': 'sanction_letter',
              'subcategory_name': 'Sanction letter', 'score': 4.2, 'strength': 'strong',
              'matched_words': ['sanction letter'], 'matched_fields': []},
     'others': [],
     'draft': {'title': 'Sanction letter - sanction.pdf', 'category': 'loan', 'subcategory': 'sanction_letter',
               'document_id': 'b' * 32, 'topics': ['Sanctioned amount'], 'how_to_use': 'h', 'when_to_use': 'w',
               'notes': '', 'tags': [], 'valid_until': null}}
  ]
};

void main() {
  test('entry round-trips with a plain date', () {
    final e = VaultEntry.fromJson(_entry);
    expect(e.due, 'due_soon');
    expect(e.toJson()['valid_until'], '2026-12-20');
    expect(e.toJson().containsKey('id'), isFalse);
    final o = VaultOverview.fromJson(_overview);
    expect(o.label('identity', 'nid'), 'Identity and KYC › National ID card');
  });

  testWidgets('vault lists entries, shows guidance and files unfiled documents', (tester) async {
    tester.view.physicalSize = const Size(1440, 1400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final calls = <String>[];
    final posted = <Map<String, dynamic>>[];
    final mock = MockClient((r) async {
      calls.add('${r.method} ${r.url.path}${r.url.query.isEmpty ? '' : '?${r.url.query}'}');
      final h = {'content-type': 'application/json; charset=utf-8'};
      if (r.method == 'POST' && r.url.path == '/vault/entries') {
        posted.add(jsonDecode(r.body) as Map<String, dynamic>);
        return http.Response(jsonEncode({..._entry, 'id': 'f' * 32}), 201, headers: h);
      }
      return switch (r.url.path) {
        '/vault/categories' => http.Response(jsonEncode(_overview), 200, headers: h),
        '/vault/entries' => http.Response(jsonEncode({'entries': [_entry]}), 200, headers: h),
        '/vault/unfiled' => http.Response(jsonEncode(_unfiled), 200, headers: h),
        _ => http.Response('{}', 404),
      };
    });
    String? opened;
    final state = AppState(ApiClient('http://svc', client: mock))
      ..documents = [
        DocSummary(documentId: 'a' * 32, filename: 'nid.jpg', status: 'completed'),
        DocSummary(documentId: 'b' * 32, filename: 'sanction.pdf', status: 'completed'),
      ];
    await tester.pumpWidget(MaterialApp(home: Scaffold(body: VaultPage(state: state, onOpenDoc: (d) => opened = d))));
    await tester.pumpAndSettle();
    expect(find.text('National ID card - KARIM HASAN'), findsOneWidget);
    expect(find.text('Due 20/12/2026'), findsOneWidget);
    expect(find.text('File my documents (1)'), findsOneWidget);

    await tester.tap(find.byTooltip('Open the document'));
    expect(opened, 'a' * 32);

    // choosing a subcategory shows its guidance and filters the list
    await tester.tap(find.text('Identity and KYC'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('National ID card').last);
    await tester.pumpAndSettle();
    expect(calls.last, 'GET /vault/entries?category=identity&subcategory=nid');
    expect(find.text('How to use  '), findsNothing);
    expect(find.textContaining('Match name and date of birth.'), findsWidgets);

    await tester.tap(find.byKey(const Key('vaultFileAll')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Loan papers › Sanction letter'), findsOneWidget);
    await tester.tap(find.byKey(const Key('vaultFileSelected')));
    await tester.pumpAndSettle();
    expect(posted.single['subcategory'], 'sanction_letter');
    expect(posted.single['document_id'], 'b' * 32);
    expect(find.text('Filed 1 document in the vault.'), findsOneWidget);
  });
}
