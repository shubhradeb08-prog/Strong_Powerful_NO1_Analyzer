import 'dart:convert';
import 'dart:typed_data';

import 'package:doc_analyzer/models/document_result.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:doc_analyzer/widgets/adjust_panel.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

// 1x1 white PNG
final _png = Uint8List.fromList(base64Decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC'));

void main() {
  test('page model reads the cleaned image, steps and field key', () {
    final p = PageResult.fromJson({
      'index': 0, 'rendered_ref': 'r', 'enhanced_ref': 'e', 'enhancement': ['upscaled', 'noise removed'],
      'regions': [], 'issues': []
    });
    expect(p.hasEnhanced, isTrue);
    expect(p.enhancement, ['upscaled', 'noise removed']);
    final f = ExtractedField.fromJson({'id': 'f', 'label': 'মাতা', 'value_type': 'text', 'key': 'mother'});
    expect(f.key, 'mother');
  });

  test('api builds the cleaned image url and sends adjustments', () async {
    final sent = <http.Request>[];
    final api = ApiClient('http://svc', client: MockClient((r) async {
      sent.add(r);
      if (r.url.path.endsWith('/preview')) return http.Response.bytes(_png, 200);
      return http.Response(jsonEncode({'job_id': 'j1'}), 200);
    }));
    expect(api.pageImageUrl('d', 0, enhanced: true), 'http://svc/documents/d/pages/0/image?variant=enhanced');
    expect(api.pageImageUrl('d', 0), 'http://svc/documents/d/pages/0/image');
    await api.previewPage('d', 1, {'contrast': 20});
    expect(sent.last.url.toString(), 'http://svc/documents/d/pages/1/preview?max_side=1400');
    expect(jsonDecode(sent.last.body), {'contrast': 20});
    await api.reprocess('d', adjustments: {'threshold': 150});
    expect(jsonDecode(sent.last.body)['adjustments'], {'threshold': 150});
  });

  testWidgets('adjust panel previews, applies presets and returns only changed settings', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final bodies = <dynamic>[];
    final api = ApiClient('http://svc', client: MockClient((r) async {
      bodies.add(jsonDecode(r.body));
      return http.Response.bytes(_png, 200);
    }));
    Map<String, dynamic>? result;
    await tester.pumpWidget(MaterialApp(home: Builder(builder: (context) {
      return TextButton(
          onPressed: () async => result = await showAdjustPanel(context, api, 'd', 0), child: const Text('open'));
    })));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    expect(bodies, [{}]);
    final apply = find.byKey(const Key('applyAdjust'));
    expect(tester.widget<FilledButton>(apply).onPressed, isNull); // nothing changed yet

    await tester.tap(find.text('Faded photocopy'));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();
    expect(bodies.last, {'black_level': 60, 'white_level': 200, 'contrast': 20.0, 'sharpen': 30.0, 'grayscale': true});

    await tester.tap(find.text('Pure black and white'));
    await tester.pump(const Duration(milliseconds: 300));
    await tester.pumpAndSettle();
    expect(bodies.last['threshold'], 150);

    await tester.tap(apply);
    await tester.pumpAndSettle();
    expect(result, containsPair('threshold', 150));
    expect(result, containsPair('grayscale', true));
    expect(result!.containsKey('hue'), isFalse);
  });
}
