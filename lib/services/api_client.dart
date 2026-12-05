import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/ai_bridge.dart';
import '../models/document_result.dart';
import '../models/loan.dart';
import '../models/vault.dart';

class ApiException implements Exception {
  final int? status;
  final String message;
  ApiException(this.message, {this.status});
  @override
  String toString() => message;
}

/// Thin client for the local analysis service (ocr_service). All document
/// processing happens there; this app never talks to a cloud provider.
class ApiClient {
  ApiClient(this.baseUrl, {http.Client? client}) : _http = client ?? http.Client();

  String baseUrl;
  final http.Client _http;
  static const _timeout = Duration(seconds: 30);

  Uri _u(String path, [Map<String, String>? q]) =>
      Uri.parse(baseUrl.endsWith('/') ? '${baseUrl.substring(0, baseUrl.length - 1)}$path' : '$baseUrl$path')
          .replace(queryParameters: q);

  /// The page image; [enhanced] gives the cleaned-up copy the text was read from.
  String pageImageUrl(String docId, int page, {bool enhanced = false}) =>
      _u('/documents/$docId/pages/$page/image', enhanced ? {'variant': 'enhanced'} : null).toString();

  /// The page with Adjust-panel settings applied, as PNG bytes. Nothing is saved by the service.
  Future<Uint8List> previewPage(String docId, int page, Map<String, dynamic> adjustments, {int maxSide = 1400}) async {
    final http.Response r;
    try {
      r = await _http
          .post(_u('/documents/$docId/pages/$page/preview', {'max_side': '$maxSide'}),
              headers: {'Content-Type': 'application/json'}, body: jsonEncode(adjustments))
          .timeout(const Duration(seconds: 60));
    } on TimeoutException {
      throw ApiException('The preview took too long.');
    } on Exception {
      throw ApiException('Cannot reach the analysis service at $baseUrl. Is it running?');
    }
    if (r.statusCode >= 400) throw ApiException('Preview failed (code ${r.statusCode}).', status: r.statusCode);
    return r.bodyBytes;
  }

  Future<dynamic> _json(Future<http.Response> f) async {
    final http.Response r;
    try {
      r = await f.timeout(_timeout);
    } on TimeoutException {
      throw ApiException('The analysis service did not answer in time.');
    } on Exception {
      throw ApiException('Cannot reach the analysis service at $baseUrl. Is it running?');
    }
    final body = utf8.decode(r.bodyBytes);
    if (r.statusCode >= 400) {
      String msg = r.statusCode >= 500
          ? 'The analysis service hit a problem (code ${r.statusCode}). Try again; if it repeats, '
              'send a problem report from Settings.'
          : 'The request was not accepted (code ${r.statusCode}).';
      try {
        final d = jsonDecode(body)['detail'];
        msg = d is Map ? (d['message'] ?? msg).toString() : d.toString();
      } catch (_) {}
      throw ApiException(msg, status: r.statusCode);
    }
    return jsonDecode(body);
  }

  /// Version reported by the analysis service at the last health check ("dev" when run from source).
  String? serviceVersion;

  Future<bool> health() async {
    try {
      final j = await _json(_http.get(_u('/health')));
      serviceVersion = j['version']?.toString();
      return j['status'] == 'ok';
    } on ApiException {
      return false;
    }
  }

  Future<List<ProviderInfo>> providers() async {
    final j = await _json(_http.get(_u('/providers')));
    return (j['providers'] as List).map((e) => ProviderInfo.fromJson(e as Map<String, dynamic>)).toList();
  }

  /// Returns (documentId, jobId).
  Future<(String, String)> upload(String filename, Uint8List bytes,
      {List<String>? providerIds, bool allowCloud = false}) async {
    final req = http.MultipartRequest('POST', _u('/documents'))
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
    final opts = <String, dynamic>{'allow_cloud_upload': allowCloud};
    if (providerIds != null) opts['provider_ids'] = providerIds;
    req.fields['options'] = jsonEncode(opts);
    final j = await _json(_http.send(req).then(http.Response.fromStream));
    return (j['document_id'] as String, j['job_id'] as String);
  }

  Future<List<Map<String, dynamic>>> listDocuments() async =>
      ((await _json(_http.get(_u('/documents')))) as List).cast<Map<String, dynamic>>();

  /// Dashboard numbers: totals, review workload, quality and 14-day activity.
  Future<Map<String, dynamic>> stats() async => (await _json(_http.get(_u('/stats')))) as Map<String, dynamic>;

  /// Documents whose file name or recognised text contains all words of [query].
  Future<List<SearchHit>> search(String query) async {
    final j = await _json(_http.get(_u('/search', {'q': query})));
    return ((j['results'] as List?) ?? const []).map((e) => SearchHit.fromJson(e as Map<String, dynamic>)).toList();
  }

  Future<Job> job(String jobId) async =>
      Job.fromJson(await _json(_http.get(_u('/jobs/$jobId'))) as Map<String, dynamic>);

  Future<void> cancel(String jobId) => _json(_http.post(_u('/jobs/$jobId/cancel')));

  Stream<Job> watchJob(String jobId, {Duration every = const Duration(milliseconds: 600)}) async* {
    while (true) {
      final j = await job(jobId);
      yield j;
      if (j.finished) return;
      await Future<void>.delayed(every);
    }
  }

  Future<DocumentResult> result(String docId) async =>
      DocumentResult.fromJson(await _json(_http.get(_u('/documents/$docId/result'))) as Map<String, dynamic>);

  Future<void> correct(String docId, String regionId, String? newText, {String? note}) => _json(_http.post(
        _u('/documents/$docId/corrections'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({'region_id': regionId, 'new_text': newText, 'note': note}),
      ));

  /// Accept the field's suggested spelling ([value] null) or set it to [value].
  Future<void> setFieldValue(String docId, String fieldId, {String? value}) => _json(_http.post(
      _u('/documents/$docId/fields/$fieldId/value'),
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'value': value})));

  Future<String> reprocess(String docId,
      {List<String>? providerIds, bool allowCloud = false, Map<String, dynamic>? adjustments}) async {
    final opts = <String, dynamic>{'allow_cloud_upload': allowCloud};
    if (providerIds != null) opts['provider_ids'] = providerIds;
    if (adjustments != null) opts['adjustments'] = adjustments;
    final j = await _json(_http.post(_u('/documents/$docId/reprocess'),
        headers: {'Content-Type': 'application/json'}, body: jsonEncode(opts)));
    return j['job_id'] as String;
  }

  Future<NameSuggestion> suggestName(String docId) async =>
      NameSuggestion.fromJson((await _json(_http.get(_u('/documents/$docId/suggest-name')))) as Map<String, dynamic>);

  /// Renames the document in the app; returns the name as stored (made safe for Windows).
  Future<String> renameDocument(String docId, String name) async =>
      ((await _json(_http.post(_u('/documents/$docId/name'), headers: _jsonHeaders, body: jsonEncode({'name': name}))))
          as Map<String, dynamic>)['filename'] as String;

  /// The uploaded file, unchanged.
  Future<Uint8List> originalFile(String docId) => _bytes(_http.get(_u('/documents/$docId/original')), 'Download');

  Future<Uint8List> export(String docId, String fmt, {String? bengaliFont}) async {
    final r = await _http
        .get(_u('/documents/$docId/export/$fmt', bengaliFont == null ? null : {'bengali_font': bengaliFont}))
        .timeout(const Duration(minutes: 2));
    if (r.statusCode >= 400) {
      String msg = 'Export failed (${r.statusCode})';
      try {
        msg = jsonDecode(utf8.decode(r.bodyBytes))['detail'].toString();
      } catch (_) {}
      throw ApiException(msg, status: r.statusCode);
    }
    return r.bodyBytes;
  }

  // ---- AI bridge (no keys: the person takes the picture and prompt to an AI site) ----
  Future<AiBridge> aiBridge(String docId, String ai) async => AiBridge.fromJson(
      (await _json(_http.get(_u('/documents/$docId/ai-bridge', {'ai': ai})))) as Map<String, dynamic>);

  Future<AiBridge> addAiAnswer(String docId, String ai, String text, AiBridge prev) async => AiBridge.fromJson(
      (await _json(_http.post(_u('/documents/$docId/ai-bridge/answers'),
          headers: {'Content-Type': 'application/json'}, body: jsonEncode({'ai': ai, 'text': text})))) as Map<String, dynamic>,
      prev: prev);

  Future<AiBridge> removeAiAnswer(String docId, String answerId, AiBridge prev) async => AiBridge.fromJson(
      (await _json(_http.delete(_u('/documents/$docId/ai-bridge/answers/$answerId')))) as Map<String, dynamic>,
      prev: prev);

  Future<(List<String>, AiBridge)> acceptAiValues(String docId, Map<String, String> values, AiBridge prev) async {
    final j = (await _json(_http.post(_u('/documents/$docId/ai-bridge/accept'),
        headers: {'Content-Type': 'application/json'}, body: jsonEncode({'values': values})))) as Map<String, dynamic>;
    return ([for (final k in (j['updated'] as List? ?? const [])) k.toString()], AiBridge.fromJson(j, prev: prev));
  }

  Future<Uint8List> pageImage(String docId, int page) =>
      _bytes(_http.get(Uri.parse(pageImageUrl(docId, page))), 'Picture');

  // ---- loan and bank tools ----
  Future<Uint8List> _bytes(Future<http.Response> f, String what) async {
    final http.Response r;
    try {
      r = await f.timeout(const Duration(minutes: 3));
    } on TimeoutException {
      throw ApiException('$what took too long.');
    } on Exception {
      throw ApiException('Cannot reach the analysis service at $baseUrl. Is it running?');
    }
    if (r.statusCode >= 400) {
      String msg = '$what failed (code ${r.statusCode}).';
      try {
        final d = jsonDecode(utf8.decode(r.bodyBytes))['detail'];
        msg = d is Map ? (d['message'] ?? msg).toString() : d.toString();
      } catch (_) {}
      throw ApiException(msg, status: r.statusCode);
    }
    return r.bodyBytes;
  }

  Map<String, String> get _jsonHeaders => {'Content-Type': 'application/json'};

  Future<LoanTemplates> loanTemplates() async =>
      LoanTemplates.fromJson(await _json(_http.get(_u('/loan/templates'))) as Map<String, dynamic>);

  Future<LoanTemplate> createLoanTemplate(String name, List<LoanTemplateField> fields) async =>
      LoanTemplate.fromJson(await _json(_http.post(_u('/loan/templates'),
          headers: _jsonHeaders,
          body: jsonEncode({'name': name, 'fields': [for (final f in fields) f.toJson()]}))) as Map<String, dynamic>);

  Future<void> deleteLoanTemplate(String id) => _json(_http.delete(_u('/loan/templates/$id')));

  Future<LoanCheck> loanCheck(List<String> docIds, String templateId) async =>
      LoanCheck.fromJson(await _json(_http.post(_u('/loan/check'),
          headers: _jsonHeaders,
          body: jsonEncode({'document_ids': docIds, 'template_id': templateId}))) as Map<String, dynamic>);

  /// Unicode Bengali <-> SutonnyMJ (Bijoy) codes; [to] is 'bijoy' or 'unicode'.
  Future<String> convertBangla(String text, String to) async =>
      ((await _json(_http.post(_u('/text/convert'),
          headers: _jsonHeaders, body: jsonEncode({'text': text, 'to': to})))) as Map<String, dynamic>)['text'] as String;

  /// Amount in figures -> words in English and Bengali.
  Future<Map<String, dynamic>> amountWords(String amount) async =>
      (await _json(_http.get(_u('/loan/words', {'amount': amount})))) as Map<String, dynamic>;

  Future<Uint8List> loanBatchExcel(List<String> docIds, String templateId) => _bytes(
      _http.post(_u('/loan/batch.xlsx'),
          headers: _jsonHeaders, body: jsonEncode({'document_ids': docIds, 'template_id': templateId})),
      'Excel export');

  Future<Uint8List> sampleFormat(String kind) => _bytes(_http.get(_u('/loan/sample-format/$kind')), 'Download');

  /// Fills the bank's own Word/Excel format with values from [docIds]. The format is not stored by the service.
  Future<FillResult> fillFormat(String filename, List<int> bytes, List<String> docIds, String templateId) async {
    final req = http.MultipartRequest('POST', _u('/loan/fill'))
      ..fields['document_ids'] = docIds.join(',')
      ..fields['template_id'] = templateId
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: filename));
    final r = await _bytes(_http.send(req).then(http.Response.fromStream), 'Filling the format');
    final j = jsonDecode(utf8.decode(r)) as Map<String, dynamic>;
    final rep = j['report'] as Map<String, dynamic>;
    List<Map<String, dynamic>> maps(Object? v) => [for (final x in (v as List? ?? const [])) (x as Map).cast<String, dynamic>()];
    return FillResult(
      j['kind'].toString(),
      j['mime'].toString(),
      base64Decode(j['file_base64'] as String),
      maps(rep['filled']),
      maps(rep['no_value']),
      [for (final x in (rep['unknown_placeholders'] as List? ?? const [])) x.toString()],
      [for (final x in (rep['warnings'] as List? ?? const [])) x.toString()],
    );
  }

  // ---- documents vault ----
  Future<VaultOverview> vaultOverview() async =>
      VaultOverview.fromJson(await _json(_http.get(_u('/vault/categories'))) as Map<String, dynamic>);

  Future<List<VaultEntry>> vaultEntries(
      {String? category, String? subcategory, String? query, bool dueSoon = false}) async {
    final q = <String, String>{
      'category': ?category,
      'subcategory': ?subcategory,
      if (query != null && query.trim().isNotEmpty) 'q': query.trim(),
      if (dueSoon) 'due': 'soon',
    };
    final j = await _json(_http.get(_u('/vault/entries', q.isEmpty ? null : q)));
    return [for (final e in (j['entries'] as List)) VaultEntry.fromJson(e as Map<String, dynamic>)];
  }

  Future<VaultEntry> saveVaultEntry(VaultEntry e) async => VaultEntry.fromJson(await _json(e.id == null
      ? _http.post(_u('/vault/entries'), headers: _jsonHeaders, body: jsonEncode(e.toJson()))
      : _http.put(_u('/vault/entries/${e.id}'), headers: _jsonHeaders, body: jsonEncode(e.toJson()))) as Map<String, dynamic>);

  Future<VaultFile> addVaultFile(String entryId, String name, List<int> bytes) async {
    final req = http.MultipartRequest('POST', _u('/vault/entries/$entryId/files'))
      ..files.add(http.MultipartFile.fromBytes('file', bytes, filename: name));
    return VaultFile.fromJson((await _json(_http.send(req).then(http.Response.fromStream))) as Map<String, dynamic>);
  }

  Future<Uint8List> vaultFile(String entryId, String name) =>
      _bytes(_http.get(_u('/vault/entries/$entryId/files/${Uri.encodeComponent(name)}')), 'Download');

  Future<void> deleteVaultEntry(String id) => _json(_http.delete(_u('/vault/entries/$id')));

  Future<VaultSuggestion> vaultSuggest(String docId) async =>
      VaultSuggestion.fromJson(await _json(_http.get(_u('/vault/suggest/$docId'))) as Map<String, dynamic>);

  Future<List<VaultSuggestion>> vaultUnfiled() async {
    final j = await _json(_http.get(_u('/vault/unfiled')));
    return [for (final d in (j['documents'] as List)) VaultSuggestion.fromJson(d as Map<String, dynamic>)];
  }

  Future<void> addVaultSubcategory(
          {String? category, String? newCategoryName, required String name, List<String> topics = const [],
          String how = '', String when = ''}) =>
      _json(_http.post(_u('/vault/categories'),
          headers: _jsonHeaders,
          body: jsonEncode({
            'category': category ?? '',
            'category_name': newCategoryName ?? '',
            'name': name,
            'topics': topics,
            'how': how,
            'when': when,
          })));

  Future<void> deleteVaultSubcategory(String category, String sub) =>
      _json(_http.delete(_u('/vault/categories/$category/$sub')));

  Future<Uint8List> vaultIndexExcel() => _bytes(_http.get(_u('/vault/index.xlsx')), 'Excel index');

  Future<void> cleanup(String docId) => _json(_http.post(_u('/documents/$docId/cleanup')));
  Future<void> delete(String docId) => _json(_http.delete(_u('/documents/$docId')));
  Future<int> deleteAll() async =>
      ((await _json(_http.delete(_u('/documents', {'confirm': 'true'}))))['deleted'] as num).toInt();

  /// Whether a Gemini key is set and whether this app may change it. The key is never returned.
  Future<(String, List<String>)> dateFormat() async {
    final j = await _json(_http.get(_u('/settings/date-format')));
    return (j['format'].toString(), [for (final c in j['choices'] as List) c.toString()]);
  }

  Future<void> setDateFormat(String format) => _json(_http.put(_u('/settings/date-format'),
      headers: {'Content-Type': 'application/json'}, body: jsonEncode({'format': format})));

  Future<CloudSettings> cloudSettings() async =>
      CloudSettings.fromJson(await _json(_http.get(_u('/settings/cloud'))) as Map<String, dynamic>);

  /// Saves the key on this computer (the service's settings file) and applies it at once.
  /// Returns the service's check message (e.g. whether Google accepted the key).
  Future<(bool verified, String message)> setGeminiKey(String key) async {
    final j = await _json(_http.put(_u('/settings/gemini-key'),
        headers: {'Content-Type': 'application/json'}, body: jsonEncode({'api_key': key})));
    return (j['verified'] == true, (j['message'] ?? '').toString());
  }

  Future<void> removeGeminiKey() => _json(_http.delete(_u('/settings/gemini-key')));

  /// Versions, folders, reader status and the end of the service log (no document text, no keys).
  Future<Map<String, dynamic>> diagnostics() async =>
      (await _json(_http.get(_u('/diagnostics')))) as Map<String, dynamic>;
}

class CloudSettings {
  final bool geminiKeySet, editable;
  final String? settingsFile;
  CloudSettings(this.geminiKeySet, this.editable, this.settingsFile);
  factory CloudSettings.fromJson(Map<String, dynamic> j) => CloudSettings(
      j['gemini_key_set'] == true, j['settings_editable'] == true, j['settings_file'] as String?);
}

class SearchHit {
  final String documentId, filename;
  final int pageCount, matches;
  final bool nameMatch;
  final List<(int page, String text)> snippets;
  SearchHit(this.documentId, this.filename, this.pageCount, this.matches, this.nameMatch, this.snippets);
  factory SearchHit.fromJson(Map<String, dynamic> j) => SearchHit(
        j['document_id'] as String,
        j['filename'] as String,
        (j['page_count'] as num?)?.toInt() ?? 0,
        (j['matches'] as num?)?.toInt() ?? 0,
        j['name_match'] == true,
        [
          for (final s in (j['snippets'] as List? ?? const []))
            (((s as Map)['page_index'] as num?)?.toInt() ?? 0, s['text'].toString())
        ],
      );
}
