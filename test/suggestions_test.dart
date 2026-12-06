import 'dart:convert';
import 'dart:typed_data';

import 'package:doc_analyzer/providers/app_state.dart';
import 'package:doc_analyzer/screens/document_screen.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:doc_analyzer/services/updates.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

final _png = Uint8List.fromList(base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC'));

Map<String, dynamic> _result({String? readBy, bool verified = false}) => {
      'document_id': 'd1', 'filename': 'card.jpg', 'media_type': 'image/jpeg', 'status': 'completed', 'page_count': 1,
      'metadata': {'analyzer_version': ?readBy},
      'pages': [
        {
          'index': 0, 'rendered_ref': 'r', 'width_px': 800, 'height_px': 500, 'issues': [],
          'regions': [
            {'id': 'r1', 'page_index': 0, 'type': 'text', 'text': 'নাম: করিম হাসন', 'tier': 'low', 'needs_review': true,
              'review_rank': 1, 'uncertainty': 'low_confidence', 'human_verified': verified,
              'bbox': {'x0': 0.1, 'y0': 0.3, 'x1': 0.6, 'y1': 0.4}},
            {'id': 'r2', 'page_index': 0, 'type': 'text', 'text': 'গণপ্রজাতন্ত্রী রাংলাদেশ', 'tier': 'low', 'needs_review': true,
              'review_rank': 2, 'uncertainty': 'low_confidence', 'bbox': {'x0': 0.1, 'y0': 0.1, 'x1': 0.6, 'y1': 0.2},
              'human_verified': verified,
              'suggestion': verified ? null : {'value': 'গণপ্রজাতন্ত্রী বাংলাদেশ সরকার', 'reason': 'Printed on every card',
                'source': 'nid_printed_text'}},
          ],
        }
      ],
      'fields': [
        {'id': 'p0-f1', 'page_index': 0, 'label': 'নাম', 'key': 'name_bn', 'value': 'করিম হাসন', 'value_type': 'text',
          'tier': 'low', 'value_region_id': 'r1', 'human_verified': verified,
          'suggestion': verified ? null : {'value': 'করিম হাসান', 'reason': 'Matches the English name'}},
      ],
    };

void main() {
  test('version comparison', () {
    expect(isNewerVersion('0.1.17', '0.1.16'), isTrue);
    expect(isNewerVersion('0.1.9', '0.1.16'), isFalse);
    expect(isNewerVersion('0.2.0', '0.1.99'), isTrue);
    expect(isNewerVersion('0.1.16', '0.1.16'), isFalse);
    expect(isNewerVersion('0.1.16', 'dev'), isTrue);
    expect(isNewerVersion('nonsense', '0.1.1'), isFalse);
  });

  testWidgets('To check shows suggested corrections first; old reads offer Read again', (tester) async {
    tester.view.physicalSize = const Size(1500, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    var verified = false;
    final posted = <String>[];
    final api = ApiClient('http://svc', client: MockClient((r) async {
      if (r.url.path == '/health') return http.Response(jsonEncode({'status': 'ok', 'version': '0.1.17'}), 200);
      if (r.url.path.endsWith('/result')) {
        return http.Response(jsonEncode(_result(verified: verified)), 200,
            headers: {'content-type': 'application/json; charset=utf-8'});
      }
      if (r.url.path.endsWith('/corrections')) {
        posted.add(r.url.path);
        return http.Response(jsonEncode({'ok': true}), 200);
      }
      if (r.url.path.endsWith('/value')) {
        posted.add(r.url.path);
        verified = true;
        return http.Response(jsonEncode({'ok': true}), 200);
      }
      if (r.url.path.endsWith('/image')) return http.Response.bytes(_png, 200);
      if (r.url.path.endsWith('/suggest-name')) {
        return http.Response(jsonEncode({'name': 'card.jpg', 'kind': 'other', 'why': [], 'parts': {}}), 200);
      }
      return http.Response('{}', 404);
    }));
    await api.health();
    await tester.pumpWidget(MaterialApp(home: DocumentScreen(api: api, documentId: 'd1', state: AppState(api))));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('oldReadBanner')), findsOneWidget); // read before versions were recorded
    expect(find.byKey(const Key('suggestionsCard')), findsOneWidget); // "To check" is open first
    expect(find.text('করিম হাসান'), findsWidgets);
    expect(find.byKey(const Key('listUse-p0-f1')), findsOneWidget);
    expect(find.text('Printed on every NID card'), findsOneWidget); // the line suggestion in the card
    expect(find.byKey(const Key('lineUse-r2')), findsOneWidget); // and in the list

    await tester.tap(find.byKey(const Key('useAllSuggestions')));
    await tester.pumpAndSettle();
    expect(posted, ['/documents/d1/corrections', '/documents/d1/fields/p0-f1/value']);
    expect(find.byKey(const Key('suggestionsCard')), findsNothing);
  });
}
