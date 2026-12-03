import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../services/api_client.dart';
import 'document_screen.dart';
import 'process_dialog.dart';
import 'settings_screen.dart';

const _allowed = ['pdf', 'docx', 'jpg', 'jpeg', 'png', 'tif', 'tiff', 'bmp', 'heic', 'heif'];

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.state});
  final AppState state;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  AppState get s => widget.state;

  @override
  void initState() {
    super.initState();
    s.addListener(_changed);
    s.refresh();
  }

  @override
  void dispose() {
    s.removeListener(_changed);
    super.dispose();
  }

  void _changed() => setState(() {});

  Future<void> _open() async {
    final f = await FilePicker.pickFile(
      dialogTitle: 'Choose a document',
      type: FileType.custom,
      allowedExtensions: _allowed,
    );
    if (f == null || !mounted) return;
    final bytes = await f.readAsBytes();
    if (!mounted) return;
    final docId = await runProcessing(context, s.api, f.name, bytes);
    await s.refresh();
    if (docId != null && mounted) _show(docId);
  }

  void _show(String docId) => Navigator.of(context).push(MaterialPageRoute(
        builder: (_) => DocumentScreen(api: s.api, documentId: docId, state: s),
      ));

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final online = s.serviceOnline;
    return Scaffold(
      appBar: AppBar(
        title: const Text('Document Analyzer'),
        actions: [
          IconButton(tooltip: 'Refresh', onPressed: s.refresh, icon: const Icon(Icons.refresh)),
          IconButton(
            tooltip: 'Settings',
            icon: const Icon(Icons.settings_outlined),
            onPressed: () => Navigator.of(context).push(MaterialPageRoute(builder: (_) => SettingsScreen(state: s))),
          ),
        ],
      ),
      floatingActionButton: FloatingActionButton.extended(
        onPressed: online == true ? _open : null,
        icon: const Icon(Icons.upload_file),
        label: const Text('Open document'),
      ),
      body: ListView(padding: const EdgeInsets.fromLTRB(16, 16, 16, 96), children: [
        Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 960),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              _StatusCard(state: s),
              const SizedBox(height: 16),
              Text('Recent documents', style: theme.textTheme.titleMedium),
              const SizedBox(height: 8),
              if (online == true && s.documents.isEmpty)
                const Card(child: Padding(
                  padding: EdgeInsets.all(24),
                  child: Text('No documents yet. Press "Open document" to analyse a PDF, Word file or photo.'),
                )),
              for (final d in s.documents)
                Card(
                  child: ListTile(
                    leading: Icon(_icon(d.filename)),
                    title: Text(d.filename),
                    subtitle: Text('${d.pageCount} page(s) · ${d.status}'
                        '${d.createdAt != null ? ' · ${_date(d.createdAt!)}' : ''}'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => _show(d.documentId),
                  ),
                ),
            ]),
          ),
        ),
      ]),
    );
  }

  IconData _icon(String name) {
    final n = name.toLowerCase();
    if (n.endsWith('.pdf')) return Icons.picture_as_pdf_outlined;
    if (n.endsWith('.docx')) return Icons.description_outlined;
    return Icons.image_outlined;
  }

  String _date(DateTime d) {
    final l = d.toLocal();
    String two(int v) => v.toString().padLeft(2, '0');
    return '${l.year}-${two(l.month)}-${two(l.day)} ${two(l.hour)}:${two(l.minute)}';
  }
}

class _StatusCard extends StatelessWidget {
  const _StatusCard({required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    final online = state.serviceOnline;
    final theme = Theme.of(context);
    final ocr = state.localOcr;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Icon(
              online == true ? Icons.check_circle : (online == false ? Icons.error_outline : Icons.hourglass_empty),
              color: online == true ? const Color(0xFF2E7D32) : theme.colorScheme.error,
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                online == null
                    ? (state.startingService
                        ? 'Starting the analysis service (first start can take a minute)...'
                        : 'Connecting to the analysis service...')
                    : online
                        ? 'Analysis service is running on this computer'
                        : 'Analysis service is not running at ${state.api.baseUrl}',
                style: theme.textTheme.titleSmall,
              ),
            ),
          ]),
          if (online == false)
            Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text(state.launcher?.available == true
                  ? 'It did not start. Press Refresh to try again. If it still fails, reinstall Document Analyzer.'
                  : 'Start it with run_service.bat (see the setup guide), then press Refresh.'),
            ),
          if (online == false)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: OutlinedButton.icon(
                onPressed: () => copyProblemReport(context, state),
                icon: const Icon(Icons.bug_report_outlined),
                label: const Text('Copy problem report'),
              ),
            ),
          if (online == true) ...[
            const SizedBox(height: 12),
            Text(
              ocr != null
                  ? 'Text reader: ${ocr.name}. Documents stay on this computer.'
                  : 'Text reader not installed: scans and photos will show text areas but not read them.',
            ),
            const SizedBox(height: 4),
            Text(
              state.cloudReady.isEmpty
                  ? 'Cloud second opinion: off. To turn it on, add a free Gemini key in Settings (gear icon).'
                  : 'Cloud second opinion available: ${state.cloudReady.map((p) => p.name).join(', ')}. '
                      'You are asked before anything is sent.',
              style: theme.textTheme.bodySmall,
            ),
          ],
          if (state.error != null)
            Padding(padding: const EdgeInsets.only(top: 8),
                child: Text(state.error!, style: TextStyle(color: theme.colorScheme.error))),
        ]),
      ),
    );
  }
}

String friendlyError(Object e) => e is ApiException ? e.message : 'Something went wrong: $e';
