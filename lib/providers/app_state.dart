import 'package:flutter/foundation.dart';

import '../models/document_result.dart';
import '../services/api_client.dart';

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
  AppState(this.api);

  final ApiClient api;
  bool? serviceOnline;
  List<ProviderInfo> providers = const [];
  List<DocSummary> documents = const [];
  String? error;

  ProviderInfo? get localOcr => providers.where((p) => !p.isCloud && p.configured).firstOrNull;
  List<ProviderInfo> get cloudReady => providers.where((p) => p.isCloud && p.configured).toList();

  Future<void> refresh() async {
    serviceOnline = await api.health();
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
