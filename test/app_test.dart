import 'dart:convert';

import 'package:doc_analyzer/main.dart';
import 'package:doc_analyzer/models/document_result.dart';
import 'package:doc_analyzer/providers/app_state.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart' show Size;

final sampleResult = {
  'schema_version': '0.2.0',
  'document_id': 'a' * 32,
  'filename': 'loan.pdf',
  'media_type': 'application/pdf',
  'status': 'completed',
  'page_count': 1,
  'uploaded_to_cloud': false,
  'providers_used': ['easyocr_local'],
  'warnings': [],
  'errors': [],
  'corrections': [],
  'fields': [
    {
      'id': 'p0-f000', 'page_index': 0, 'label': 'Loan Amount', 'value': '১,২৫,০০০',
      'value_type': 'number', 'normalized_value': '125000', 'valid': true, 'tier': 'low', 'warnings': []
    }
  ],
  'pages': [
    {
      'index': 0, 'width_px': 1240, 'height_px': 1754, 'has_text_layer': false, 'is_blank': false,
      'rendered_ref': 'x/rendered/page_0000.png', 'issues': [
        {'code': 'skewed', 'severity': 'info', 'message': 'Page is skewed by about 2 degrees.', 'page_index': 0}
      ],
      'regions': [
        {
          'id': 'p0-o0000', 'page_index': 0, 'type': 'unknown', 'source': 'provider', 'uncertainty': 'none',
          'bbox': {'x0': 0.1, 'y0': 0.1, 'x1': 0.6, 'y1': 0.13}, 'text': 'Loan Amount: 125000',
          'confidence': 0.93, 'tier': 'high', 'reading_order': 0, 'review_rank': 2, 'warnings': [], 'candidates': []
        },
        {
          'id': 'p0-o0001', 'page_index': 0, 'type': 'unknown', 'source': 'provider',
          'uncertainty': 'low_engine_confidence',
          'bbox': {'x0': 0.1, 'y0': 0.2, 'x1': 0.4, 'y1': 0.23}, 'text': 'আমার সনার বাংলা',
          'confidence': 0.49, 'tier': 'low', 'reading_order': 1, 'review_rank': 1,
          'warnings': ['Read by a printed-text engine'], 'candidates': [{'text': 'আমার সোনার বাংলা', 'provider_id': 'gemini_cloud'}]
        }
      ]
    }
  ]
};

void main() {
  test('parses a service result', () {
    final d = DocumentResult.fromJson(jsonDecode(jsonEncode(sampleResult)) as Map<String, dynamic>);
    expect(d.pages.single.regions.length, 2);
    final low = d.pages.single.regions[1];
    expect(low.tier, Tier.low);
    expect(low.needsReview, isTrue);
    expect(low.candidates.single.text, 'আমার সোনার বাংলা');
    expect(d.pages.single.regions[0].needsReview, isFalse);
    expect(d.fields.single.normalizedValue, '125000');
    expect(d.pages.single.ordered.first.id, 'p0-o0000');
  });

  test('parses dashboard stats and document summaries', () {
    final st = LibraryStats.fromJson({
      'documents': 3, 'pages': 8, 'needs_review': 5, 'documents_to_review': 2, 'avg_confidence': 0.8,
      'tiers': {'high': 4, 'low': 1}, 'by_kind': {'pdf': 2, 'image': 1},
      'timeline': [{'date': '2026-12-02', 'documents': 1}, {'date': '2026-12-03', 'documents': 2}],
    });
    expect(st.timeline.last.$2, 2);
    expect(st.tiers['high'], 4);
    final d = DocSummary.fromJson({
      'document_id': 'a' * 32, 'filename': 'ঋণ.JPG', 'status': 'completed', 'media_type': '',
      'needs_review': 2, 'tiers': {'low': 2},
    });
    expect(d.kind, 'image');
    expect(d.needsReview, 2);
  });

  test('api client reports a friendly error when the service is down', () async {
    final api = ApiClient('http://127.0.0.1:1', client: MockClient((_) async => throw http.ClientException('refused')));
    expect(await api.health(), isFalse);
    await expectLater(api.providers(), throwsA(isA<ApiException>()));
  });

  test('api client surfaces service error messages', () async {
    final api = ApiClient('http://svc', client: MockClient((r) async {
      return http.Response(jsonEncode({'detail': {'code': 'consent_required', 'message': 'Cloud upload was not approved.'}}), 400);
    }));
    await expectLater(
        api.reprocess('a' * 32, providerIds: ['gemini_cloud']),
        throwsA(predicate((e) => e is ApiException && e.message == 'Cloud upload was not approved.')));
  });

  testWidgets('home screen shows service status and documents', (tester) async {
    final mock = MockClient((r) async {
      switch (r.url.path) {
        case '/health':
          return http.Response(jsonEncode({'status': 'ok'}), 200);
        case '/providers':
          return http.Response(jsonEncode({'providers': [
            {'provider_id': 'easyocr_local', 'display_name': 'EasyOCR (on this computer, bn+en)', 'destination': 'This computer',
             'data_retention': 'No data leaves the machine.', 'is_cloud': false, 'configured': true, 'message': 'Ready'}
          ]}), 200);
        case '/documents':
          return http.Response(jsonEncode([
            {'document_id': 'a' * 32, 'filename': 'loan.pdf', 'status': 'completed', 'page_count': 1, 'created_at': '2026-12-02T10:00:00Z'}
          ]), 200, headers: {'content-type': 'application/json; charset=utf-8'});
      }
      return http.Response('not found', 404);
    });
    tester.view.physicalSize = const Size(1440, 1400);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(AnalyzerApp(state: AppState(ApiClient('http://svc', client: mock))));
    await tester.pumpAndSettle();
    expect(find.textContaining('documents stay on this computer'), findsOneWidget);
    expect(find.textContaining('EasyOCR'), findsOneWidget);
    expect(find.text('loan.pdf'), findsOneWidget);
    expect(find.text('Open document'), findsOneWidget);
  });

  testWidgets('home screen explains when the service is not running', (tester) async {
    final mock = MockClient((_) async => throw http.ClientException('refused'));
    await tester.pumpWidget(AnalyzerApp(state: AppState(ApiClient('http://127.0.0.1:8765', client: mock))));
    await tester.pumpAndSettle();
    expect(find.textContaining('not running'), findsOneWidget);
  });
}
