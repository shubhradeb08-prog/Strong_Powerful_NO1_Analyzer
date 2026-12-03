import 'package:flutter/foundation.dart';

import '../models/document_result.dart';
import '../services/api_client.dart';
import '../services/service_launcher.dart';

class DocSummary {
  final String documentId, filename, status;
  final int pageCount;
  final DateTime? createdAt;
  DocSummary(this.documentId, this.filename, this.status, this.pageCount, this.createdAt);
  factory DocSummary.fromJson(Map<String, dynamic> j) => DocSummary(
        j['document_id'] as String,
        j['filename'] as String,
        j['status'] as String,
        (j['page_count'] as int?) ?? 0,
        DateTime.tryParse(j['created_at']?.toString() ?? ''),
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
  String? error;

  ProviderInfo? get localOcr => providers.where((p) => !p.isCloud && p.configured).firstOrNull;
  List<ProviderInfo> get cloudReady => providers.where((p) => p.isCloud && p.configured).toList();

  Future<void> refresh() async {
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
