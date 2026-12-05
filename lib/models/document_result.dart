// Dart mirror of ocr_service/domain/models.py (schema 0.2.0).
// Only the fields the app uses are typed; unknown fields are ignored.

enum Tier { high, medium, low, unknown }

Tier tierFrom(String? s) => switch (s) {
      'high' => Tier.high,
      'medium' => Tier.medium,
      'low' => Tier.low,
      _ => Tier.unknown,
    };

String _s(dynamic v) => v?.toString() ?? '';
double? _d(dynamic v) => v == null ? null : (v as num).toDouble();
List<T> _list<T>(dynamic v, T Function(Map<String, dynamic>) f) =>
    (v as List? ?? const []).map((e) => f(e as Map<String, dynamic>)).toList();

class BBox {
  final double x0, y0, x1, y1;
  const BBox(this.x0, this.y0, this.x1, this.y1);
  factory BBox.fromJson(Map<String, dynamic> j) =>
      BBox(_d(j['x0'])!, _d(j['y0'])!, _d(j['x1'])!, _d(j['y1'])!);
  bool contains(double x, double y) => x >= x0 && x <= x1 && y >= y0 && y <= y1;
  double get area => (x1 - x0) * (y1 - y0);
}

class Issue {
  final String code, severity, message;
  final int? pageIndex;
  Issue(this.code, this.severity, this.message, this.pageIndex);
  factory Issue.fromJson(Map<String, dynamic> j) =>
      Issue(_s(j['code']), _s(j['severity']), _s(j['message']), j['page_index'] as int?);
}

class Candidate {
  final String text;
  final String? providerId;
  Candidate(this.text, this.providerId);
  factory Candidate.fromJson(Map<String, dynamic> j) => Candidate(_s(j['text']), j['provider_id'] as String?);
}

class Region {
  final String id;
  final int pageIndex;
  final String type, source, uncertainty;
  final BBox? bbox;
  final String? text, providerId, blockKind;
  final double? confidence;
  final Tier tier;
  final int? readingOrder, reviewRank;
  final bool humanVerified, handwritingVerified;
  final List<String> warnings;
  final List<Candidate> candidates;

  /// A likelier text for this line (the text printed on every NID card, an address spelling), with why.
  /// Used only when the person presses Use.
  final String? suggestion, suggestionReason, suggestionSource;

  Region({
    required this.id,
    required this.pageIndex,
    required this.type,
    required this.source,
    required this.uncertainty,
    required this.bbox,
    required this.text,
    required this.providerId,
    required this.blockKind,
    required this.confidence,
    required this.tier,
    required this.readingOrder,
    required this.reviewRank,
    required this.humanVerified,
    required this.handwritingVerified,
    required this.warnings,
    required this.candidates,
    this.suggestion,
    this.suggestionReason,
    this.suggestionSource,
  });

  factory Region.fromJson(Map<String, dynamic> j) => Region(
        id: _s(j['id']),
        pageIndex: (j['page_index'] as int?) ?? 0,
        type: _s(j['type']),
        source: _s(j['source']),
        uncertainty: _s(j['uncertainty']),
        bbox: j['bbox'] == null ? null : BBox.fromJson(j['bbox'] as Map<String, dynamic>),
        text: j['text'] as String?,
        providerId: j['provider_id'] as String?,
        blockKind: j['block_kind'] as String?,
        confidence: _d(j['confidence']),
        tier: tierFrom(j['tier'] as String?),
        readingOrder: j['reading_order'] as int?,
        reviewRank: j['review_rank'] as int?,
        humanVerified: j['human_verified'] == true,
        handwritingVerified: j['handwriting_verified'] == true,
        warnings: (j['warnings'] as List? ?? const []).map((e) => e.toString()).toList(),
        candidates: _list(j['candidates'], Candidate.fromJson),
        suggestion: (j['suggestion'] as Map?)?['value'] as String?,
        suggestionReason: (j['suggestion'] as Map?)?['reason'] as String?,
        suggestionSource: (j['suggestion'] as Map?)?['source'] as String?,
      );

  bool get hasOpenSuggestion => suggestion != null && !humanVerified && suggestion != text;

  /// What kind of suggestion this is, in the person's words.
  String get suggestionKind => switch (suggestionSource) {
        'nid_printed_text' => 'Printed on every NID card',
        'address_words' => 'Address line',
        'signature_marks' => 'Signature marks removed',
        _ => 'Suggested text',
      };

  bool get hasText => text != null;
  bool get needsReview =>
      !humanVerified && (tier == Tier.low || tier == Tier.unknown || uncertainty != 'none');
}

class QualityMetrics {
  final int widthPx, heightPx;
  final double blur, brightness, contrast;
  QualityMetrics(this.widthPx, this.heightPx, this.blur, this.brightness, this.contrast);
  factory QualityMetrics.fromJson(Map<String, dynamic> j) => QualityMetrics(
        (j['width_px'] as int?) ?? 0,
        (j['height_px'] as int?) ?? 0,
        _d(j['blur_laplacian_var']) ?? 0,
        _d(j['brightness_mean']) ?? 0,
        _d(j['contrast_std']) ?? 0,
      );
}

class PageResult {
  final int index;
  final int? widthPx, heightPx;
  final bool hasTextLayer;
  final bool? isBlank;
  final bool hasImage;
  final bool hasEnhanced;
  final List<String> enhancement;
  final double? deskewAngle;
  final QualityMetrics? quality;
  final List<Issue> issues;
  final List<Region> regions;
  PageResult({
    required this.index,
    required this.widthPx,
    required this.heightPx,
    required this.hasTextLayer,
    required this.isBlank,
    required this.hasImage,
    this.hasEnhanced = false,
    this.enhancement = const [],
    required this.deskewAngle,
    required this.quality,
    required this.issues,
    required this.regions,
  });
  factory PageResult.fromJson(Map<String, dynamic> j) => PageResult(
        index: (j['index'] as int?) ?? 0,
        widthPx: j['width_px'] as int?,
        heightPx: j['height_px'] as int?,
        hasTextLayer: j['has_text_layer'] == true,
        isBlank: j['is_blank'] as bool?,
        hasImage: j['rendered_ref'] != null,
        hasEnhanced: j['enhanced_ref'] != null,
        enhancement: (j['enhancement'] as List? ?? const []).map((e) => e.toString()).toList(),
        deskewAngle: _d(j['deskew_angle_deg']),
        quality: j['quality'] == null ? null : QualityMetrics.fromJson(j['quality'] as Map<String, dynamic>),
        issues: _list(j['issues'], Issue.fromJson),
        regions: _list(j['regions'], Region.fromJson),
      );

  List<Region> get ordered => [...regions]..sort((a, b) => (a.readingOrder ?? 1 << 30).compareTo(b.readingOrder ?? 1 << 30));
}

class ExtractedField {
  final String id, label, valueType;
  final String? value, normalizedValue;
  final bool? valid;
  final int pageIndex;
  final Tier tier;
  final List<String> warnings;
  final String? key;
  final String? suggestion, suggestionReason;
  final bool humanVerified;

  /// The text box (region) the value was read from.
  final String? valueRegionId;

  /// The value as written out: dates in the format chosen in Settings.
  final String? displayValue;
  ExtractedField(this.id, this.label, this.valueType, this.value, this.normalizedValue, this.valid,
      this.pageIndex, this.tier, this.warnings,
      [this.key, this.suggestion, this.suggestionReason, this.humanVerified = false, this.valueRegionId,
      this.displayValue]);
  factory ExtractedField.fromJson(Map<String, dynamic> j) => ExtractedField(
        _s(j['id']),
        _s(j['label']),
        _s(j['value_type']),
        j['value'] as String?,
        j['normalized_value'] as String?,
        j['valid'] as bool?,
        (j['page_index'] as int?) ?? 0,
        tierFrom(j['tier'] as String?),
        (j['warnings'] as List? ?? const []).map((e) => e.toString()).toList(),
        j['key'] as String?,
        (j['suggestion'] as Map?)?['value'] as String?,
        (j['suggestion'] as Map?)?['reason'] as String?,
        j['human_verified'] == true,
        j['value_region_id'] as String?,
        j['display_value'] as String?,
      );
}

class DocumentResult {
  final String documentId, filename, mediaType, status;
  final int pageCount;
  final bool uploadedToCloud;
  final List<String> providersUsed;
  final List<PageResult> pages;
  final List<Issue> warnings, errors;
  final List<ExtractedField> fields;
  final int corrections;

  /// The uploaded name, once the person accepted a new one.
  final String? renamedFrom;

  /// Version of the analyzer that read it (null for versions before 0.1.17).
  final String? readBy;

  /// True when the suggestions were brought up to date on opening (the text itself was not read again).
  final bool fieldsRefreshed;

  DocumentResult({
    required this.documentId,
    required this.filename,
    this.renamedFrom,
    this.readBy,
    this.fieldsRefreshed = false,
    required this.mediaType,
    required this.status,
    required this.pageCount,
    required this.uploadedToCloud,
    required this.providersUsed,
    required this.pages,
    required this.warnings,
    required this.errors,
    required this.fields,
    required this.corrections,
  });

  factory DocumentResult.fromJson(Map<String, dynamic> j) => DocumentResult(
        documentId: _s(j['document_id']),
        filename: _s(j['filename']),
        renamedFrom: j['renamed_from'] as String?,
        readBy: (j['metadata'] as Map?)?['analyzer_version']?.toString(),
        fieldsRefreshed: (j['metadata'] as Map?)?['fields_refreshed'] == true,
        mediaType: _s(j['media_type']),
        status: _s(j['status']),
        pageCount: (j['page_count'] as int?) ?? 0,
        uploadedToCloud: j['uploaded_to_cloud'] == true,
        providersUsed: (j['providers_used'] as List? ?? const []).map((e) => e.toString()).toList(),
        pages: _list(j['pages'], PageResult.fromJson),
        warnings: _list(j['warnings'], Issue.fromJson),
        errors: _list(j['errors'], Issue.fromJson),
        fields: _list(j['fields'], ExtractedField.fromJson),
        corrections: (j['corrections'] as List? ?? const []).length,
      );

  bool get isWord => mediaType.endsWith('wordprocessingml.document');
  List<Region> get allRegions => [for (final p in pages) ...p.regions];

  /// Fields with a suggested correction that a person has not decided on yet.
  /// A field's suggestion already in its line's suggestion (the NID issue date) is not shown twice.
  List<ExtractedField> get openSuggestions {
    final lines = {for (final r in openLineSuggestions) r.id: asciiDigits(r.suggestion!)};
    return fields.where((f) => f.suggestion != null && !f.humanVerified && f.suggestion != f.value &&
        !(lines[f.valueRegionId]?.contains(asciiDigits(f.suggestion!)) ?? false)).toList();
  }

  /// Lines with a suggested text (printed card text, address spelling) that a person has not decided on yet.
  List<Region> get openLineSuggestions => allRegions.where((r) => r.hasOpenSuggestion).toList();
}

class Job {
  final String jobId, documentId, status, stage;
  final double progress;
  Job(this.jobId, this.documentId, this.status, this.stage, this.progress);
  factory Job.fromJson(Map<String, dynamic> j) => Job(
        _s(j['job_id']),
        _s(j['document_id']),
        _s(j['status']),
        _s(j['stage']),
        _d(j['progress']) ?? 0,
      );
  bool get finished => const {'completed', 'partial', 'failed', 'cancelled'}.contains(status);
}

class ProviderInfo {
  final String id, name, destination, retention, message;
  final bool isCloud, configured, handwriting;
  ProviderInfo(this.id, this.name, this.destination, this.retention, this.message, this.isCloud,
      this.configured, this.handwriting);
  factory ProviderInfo.fromJson(Map<String, dynamic> j) => ProviderInfo(
        _s(j['provider_id']),
        _s(j['display_name']),
        _s(j['destination']),
        _s(j['data_retention']),
        _s(j['message']),
        j['is_cloud'] == true,
        j['configured'] == true,
        j['supports_handwriting'] == true,
      );
}


/// A file name suggested from the document's type and key topic.
class NameSuggestion {
  final String name, kind, strength;
  final List<String> why;
  const NameSuggestion(this.name, this.kind, this.strength, this.why);
  factory NameSuggestion.fromJson(Map<String, dynamic> j) => NameSuggestion(
      j['name'].toString(), (j['kind'] ?? '').toString(), (j['strength'] ?? '').toString(),
      (j['why'] as List? ?? const []).map((e) => e.toString()).toList());
}

/// Bengali digits as 0-9, to compare dates read in either script.
String asciiDigits(String s) =>
    s.replaceAllMapped(RegExp('[০-৯]'), (m) => String.fromCharCode(m[0]!.codeUnitAt(0) - 0x09E6 + 0x30));
