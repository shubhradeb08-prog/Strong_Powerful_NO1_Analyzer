import 'package:flutter/foundation.dart';

import '../models/document_result.dart';
import '../services/api_client.dart';
import '../services/service_launcher.dart';
import '../services/updates.dart';

class DocSummary {
  final String documentId, filename, status, mediaType;
  final int pageCount, words, needsReview, verified, fields, invalidFields, sizeBytes;
  final double? avgConfidence;
  final Map<String, int> tiers;
  final bool uploadedToCloud;
  final DateTime? createdAt;
  DocSummary({
    required this.documentId,
    required this.filename,
    required this.status,
    this.mediaType = '',
    this.pageCount = 0,
    this.words = 0,
    this.needsReview = 0,
    this.verified = 0,
    this.fields = 0,
    this.invalidFields = 0,
    this.sizeBytes = 0,
    this.avgConfidence,
    this.tiers = const {},
    this.uploadedToCloud = false,
    this.createdAt,
  });

  static int _i(Object? v) => (v as num?)?.toInt() ?? 0;

  factory DocSummary.fromJson(Map<String, dynamic> j) => DocSummary(
        documentId: j['document_id'] as String,
        filename: j['filename'] as String,
        status: j['status'] as String,
        mediaType: (j['media_type'] as String?) ?? '',
        pageCount: _i(j['page_count']),
        words: _i(j['words']),
        needsReview: _i(j['needs_review']),
        verified: _i(j['verified']),
        fields: _i(j['fields']),
        invalidFields: _i(j['invalid_fields']),
        sizeBytes: _i(j['size_bytes']),
        avgConfidence: (j['avg_confidence'] as num?)?.toDouble(),
        tiers: {for (final e in ((j['tiers'] as Map?) ?? const {}).entries) e.key.toString(): _i(e.value)},
        uploadedToCloud: j['uploaded_to_cloud'] == true,
        createdAt: DateTime.tryParse(j['created_at']?.toString() ?? ''),
      );

  /// pdf, word, image or other (from the media type, else the file name).
  String get kind {
    final m = mediaType, n = filename.toLowerCase();
    if (m == 'application/pdf' || n.endsWith('.pdf')) return 'pdf';
    if (m.contains('word') || n.endsWith('.docx')) return 'word';
    if (m.startsWith('image/') || RegExp(r'\.(png|jpe?g|tiff?|bmp|heic|heif)$').hasMatch(n)) return 'image';
    return 'other';
  }
}

/// Dashboard numbers from the service's /stats.
class LibraryStats {
  final int documents, pages, words, needsReview, documentsToReview, verified, fields, invalidFields, failed, thisWeek;
  final double? avgConfidence;
  final Map<String, int> tiers, byKind;
  final List<(DateTime, int)> timeline;
  LibraryStats({
    this.documents = 0,
    this.pages = 0,
    this.words = 0,
    this.needsReview = 0,
    this.documentsToReview = 0,
    this.verified = 0,
    this.fields = 0,
    this.invalidFields = 0,
    this.failed = 0,
    this.thisWeek = 0,
    this.avgConfidence,
    this.tiers = const {},
    this.byKind = const {},
    this.timeline = const [],
  });

  static int _i(Object? v) => (v as num?)?.toInt() ?? 0;
  static Map<String, int> _m(Object? v) =>
      {for (final e in ((v as Map?) ?? const {}).entries) e.key.toString(): _i(e.value)};

  factory LibraryStats.fromJson(Map<String, dynamic> j) => LibraryStats(
        documents: _i(j['documents']),
        pages: _i(j['pages']),
        words: _i(j['words']),
        needsReview: _i(j['needs_review']),
        documentsToReview: _i(j['documents_to_review']),
        verified: _i(j['verified']),
        fields: _i(j['fields']),
        invalidFields: _i(j['invalid_fields']),
        failed: _i(j['failed']),
        thisWeek: _i(j['this_week']),
        avgConfidence: (j['avg_confidence'] as num?)?.toDouble(),
        tiers: _m(j['tiers']),
        byKind: _m(j['by_kind']),
        timeline: [
          for (final t in (j['timeline'] as List? ?? const []))
            if (DateTime.tryParse((t as Map)['date'].toString()) case final d?) (d, _i(t['documents']))
        ],
      );
}

/// App-wide state: service connection, provider status, recent documents.
/// UI side only; no provider SDK is ever called from the app.
class AppState extends ChangeNotifier {
  AppState(this.api, {this.launcher});

  final ApiClient api;

  /// Starts the bundled service in the installed app; null when running from source.
  final ServiceLauncher? launcher;
  bool? serviceOnline;

  /// True while the app is starting its bundled service (takes a few seconds).
  bool startingService = false;
  List<ProviderInfo> providers = const [];
  List<DocSummary> documents = const [];
  LibraryStats stats = LibraryStats();
  String? error;

  ProviderInfo? get localOcr => providers.where((p) => !p.isCloud && p.configured).firstOrNull;
  List<ProviderInfo> get cloudReady => providers.where((p) => p.isCloud && p.configured).toList();

  /// Newest release on GitHub, once checked; null when offline or not checked yet.
  UpdateInfo? update;
  bool updateDismissed = false;
  bool _updateAsked = false;

  Future<UpdateInfo?> checkUpdates() async {
    update = await checkForUpdate();
    notifyListeners();
    return update;
  }

  Future<void> refresh() async {
    if (!_updateAsked) {
      _updateAsked = true;
      checkUpdates();
    }
    serviceOnline = await api.health();
    final l = launcher;
    if (serviceOnline != true && l != null && l.available) {
      serviceOnline = null;
      startingService = true;
      notifyListeners();
      serviceOnline = await l.start(api);
      startingService = false;
    }
    error = null;
    if (serviceOnline == true) {
      try {
        providers = await api.providers();
        documents = (await api.listDocuments()).map(DocSummary.fromJson).toList();
        try {
          stats = LibraryStats.fromJson(await api.stats());
        } on ApiException {
          stats = LibraryStats(documents: documents.length); // older service without /stats
        }
      } on ApiException catch (e) {
        error = e.message;
      }
    }
    notifyListeners();
  }

  Future<void> setServiceUrl(String url) async {
    api.baseUrl = url.trim();
    await refresh();
  }
}
