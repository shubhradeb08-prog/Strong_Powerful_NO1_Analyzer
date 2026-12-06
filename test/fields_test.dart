import 'package:doc_analyzer/models/document_result.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('field suggestion and checked flag are read', () {
    final f = ExtractedField.fromJson({
      'id': 'p0-f000', 'label': 'নাম', 'value_type': 'text', 'value': 'করিম হাসন', 'page_index': 0,
      'tier': 'medium', 'warnings': ['x'], 'key': 'name_bn', 'human_verified': false,
      'suggestion': {'value': 'করিম হাসান', 'reason': 'Matches the English name', 'source': 'english_name'},
    });
    expect(f.suggestion, 'করিম হাসান');
    expect(f.suggestionReason, 'Matches the English name');
    expect(f.humanVerified, isFalse);
    final g = ExtractedField.fromJson({'id': 'a', 'label': 'b', 'value_type': 'text', 'tier': 'high', 'human_verified': true});
    expect(g.suggestion, isNull);
    expect(g.humanVerified, isTrue);
  });
}
