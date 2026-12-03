import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import '../models/document_result.dart';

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

  Future<bool> health() async {
    try {
      final j = await _json(_http.get(_u('/health')));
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

  Future<String> reprocess(String docId,
      {List<String>? providerIds, bool allowCloud = false, Map<String, dynamic>? adjustments}) async {
    final opts = <String, dynamic>{'allow_cloud_upload': allowCloud};
    if (providerIds != null) opts['provider_ids'] = providerIds;
    if (adjustments != null) opts['adjustments'] = adjustments;
    final j = await _json(_http.post(_u('/documents/$docId/reprocess'),
        headers: {'Content-Type': 'application/json'}, body: jsonEncode(opts)));
    return j['job_id'] as String;
  }

  Future<Uint8List> export(String docId, String fmt) async {
    final r = await _http.get(_u('/documents/$docId/export/$fmt')).timeout(const Duration(minutes: 2));
    if (r.statusCode >= 400) {
      String msg = 'Export failed (${r.statusCode})';
      try {
        msg = jsonDecode(utf8.decode(r.bodyBytes))['detail'].toString();
      } catch (_) {}
      throw ApiException(msg, status: r.statusCode);
    }
    return r.bodyBytes;
  }

  Future<void> cleanup(String docId) => _json(_http.post(_u('/documents/$docId/cleanup')));
  Future<void> delete(String docId) => _json(_http.delete(_u('/documents/$docId')));
  Future<int> deleteAll() async =>
      ((await _json(_http.delete(_u('/documents', {'confirm': 'true'}))))['deleted'] as num).toInt();

  /// Whether a Gemini key is set and whether this app may change it. The key is never returned.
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
