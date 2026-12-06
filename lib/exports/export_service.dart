import 'package:file_picker/file_picker.dart';

import '../services/api_client.dart';

class ExportFormat {
  final String id, label, ext, mime;
  const ExportFormat(this.id, this.label, this.ext, this.mime);
}

const exportFormats = [
  ExportFormat('docx', 'Word (.docx)', 'docx',
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
  ExportFormat('docx_mj', 'Word, Bengali in SutonnyMJ (.docx)', 'docx',
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
  ExportFormat('pdf', 'Searchable PDF', 'pdf', 'application/pdf'),
  ExportFormat('txt', 'Plain text (.txt)', 'txt', 'text/plain'),
  ExportFormat('csv', 'Spreadsheet (.csv)', 'csv', 'text/csv'),
  ExportFormat('json', 'Full data (.json)', 'json', 'application/json'),
];

/// Fetches an export from the service and asks the user where to save it.
/// Returns the saved location, or null if the user cancelled.
Future<String?> exportDocument(ApiClient api, String docId, String filename, ExportFormat f) async {
  final bytes = f.id == 'docx_mj'
      ? await api.export(docId, 'docx', bengaliFont: 'sutonnymj')
      : await api.export(docId, f.id);
  final base = filename.contains('.') ? filename.substring(0, filename.lastIndexOf('.')) : filename;
  final uri = await FilePicker.saveFile(
    dialogTitle: 'Save ${f.label}',
    fileName: '${base}_extracted.${f.ext}',
    bytes: bytes,
    mimeType: f.mime,
  );
  return uri?.toString();
}
