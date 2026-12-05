/// Loan and bank tools: templates, loan-file check results and fill reports.
library;

class LoanTemplateField {
  final String key, label;
  final bool required;
  const LoanTemplateField(this.key, this.label, this.required);
  factory LoanTemplateField.fromJson(Map<String, dynamic> j) =>
      LoanTemplateField(j['key'].toString(), j['label'].toString(), j['required'] != false);
  Map<String, dynamic> toJson() => {
        if (!key.startsWith('custom:')) 'key': key,
        'label': label,
        'required': required,
      };
}

class LoanTemplate {
  final String id, name, description;
  final bool builtin;
  final List<LoanTemplateField> fields;
  const LoanTemplate(this.id, this.name, this.description, this.builtin, this.fields);
  factory LoanTemplate.fromJson(Map<String, dynamic> j) => LoanTemplate(
        j['id'].toString(),
        j['name'].toString(),
        (j['description'] ?? '').toString(),
        j['builtin'] == true,
        [for (final f in (j['fields'] as List? ?? const [])) LoanTemplateField.fromJson(f as Map<String, dynamic>)],
      );
}

class KnownField {
  final String key, label;
  const KnownField(this.key, this.label);
}

class LoanTemplates {
  final List<LoanTemplate> templates;
  final List<KnownField> knownFields;
  final Map<String, String> extraPlaceholders;
  const LoanTemplates(this.templates, this.knownFields, this.extraPlaceholders);
  factory LoanTemplates.fromJson(Map<String, dynamic> j) => LoanTemplates(
        [for (final t in (j['templates'] as List? ?? const [])) LoanTemplate.fromJson(t as Map<String, dynamic>)],
        [
          for (final k in (j['known_fields'] as List? ?? const []))
            KnownField((k as Map)['key'].toString(), k['label'].toString())
        ],
        {for (final e in ((j['extra_placeholders'] as Map?) ?? const {}).entries) e.key.toString(): e.value.toString()},
      );
}

class LoanSource {
  final String documentId, filename, fieldId, labelAsRead;
  final int pageIndex;
  final String? value;
  const LoanSource(this.documentId, this.filename, this.fieldId, this.labelAsRead, this.pageIndex, this.value);
  factory LoanSource.fromJson(Map<String, dynamic> j) => LoanSource(j['document_id'].toString(),
      j['filename'].toString(), j['field_id'].toString(), (j['label_as_read'] ?? '').toString(),
      (j['page_index'] as num?)?.toInt() ?? 0, j['value'] as String?);
}

/// status: ok, check, conflict, missing, not_found
class LoanRow {
  final String key, label, status;
  final bool required;
  final String? value, normalizedValue, note;
  final LoanSource? source;
  final List<LoanSource> others;
  const LoanRow(this.key, this.label, this.status, this.required, this.value, this.normalizedValue, this.note,
      this.source, this.others);
  factory LoanRow.fromJson(Map<String, dynamic> j) => LoanRow(
        j['key'].toString(),
        j['label'].toString(),
        j['status'].toString(),
        j['required'] == true,
        j['value'] as String?,
        j['normalized_value'] as String?,
        j['note'] as String?,
        j['source'] == null ? null : LoanSource.fromJson(j['source'] as Map<String, dynamic>),
        [for (final o in (j['others'] as List? ?? const [])) LoanSource.fromJson(o as Map<String, dynamic>)],
      );
}

/// status: match, mismatch, unreadable, no_figure
class AmountCheck {
  final String filename, words, status, note;
  final int pageIndex;
  final String? wordsAmount, figureValue, figureLabel;
  const AmountCheck(this.filename, this.words, this.status, this.note, this.pageIndex, this.wordsAmount,
      this.figureValue, this.figureLabel);
  factory AmountCheck.fromJson(Map<String, dynamic> j) {
    final fig = j['figure'] as Map<String, dynamic>?;
    return AmountCheck(j['filename'].toString(), j['words'].toString(), j['status'].toString(),
        (j['note'] ?? '').toString(), (j['page_index'] as num?)?.toInt() ?? 0, j['words_amount'] as String?,
        fig?['value'] as String?, fig?['label'] as String?);
  }
}

class LoanCheck {
  final String templateName;
  final List<LoanRow> rows;
  final List<AmountCheck> amounts;
  final Map<String, int> counts;
  final bool ready;
  final Map<String, String> suggestions;
  const LoanCheck(this.templateName, this.rows, this.amounts, this.counts, this.ready, this.suggestions);
  factory LoanCheck.fromJson(Map<String, dynamic> j) => LoanCheck(
        ((j['template'] as Map?)?['name'] ?? '').toString(),
        [for (final r in (j['rows'] as List? ?? const [])) LoanRow.fromJson(r as Map<String, dynamic>)],
        [for (final a in (j['amount_checks'] as List? ?? const [])) AmountCheck.fromJson(a as Map<String, dynamic>)],
        {for (final e in ((j['counts'] as Map?) ?? const {}).entries) e.key.toString(): (e.value as num).toInt()},
        j['ready'] == true,
        {for (final e in ((j['suggestions'] as Map?) ?? const {}).entries) e.key.toString(): e.value.toString()},
      );

  int get problems =>
      (counts['check'] ?? 0) + (counts['conflict'] ?? 0) + (counts['missing'] ?? 0) +
      amounts.where((a) => a.status == 'mismatch' || a.status == 'unreadable').length;
}

class FillResult {
  final String kind, mime;
  final List<int> bytes;
  final List<Map<String, dynamic>> filled, noValue;
  final List<String> unknown, warnings;
  const FillResult(this.kind, this.mime, this.bytes, this.filled, this.noValue, this.unknown, this.warnings);
}
