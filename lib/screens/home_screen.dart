import 'dart:io';

import 'package:desktop_drop/desktop_drop.dart';
import 'package:file_picker/file_picker.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../services/api_client.dart';
import '../services/updates.dart';
import '../widgets/folder_import.dart';
import '../theme/app_theme.dart';
import 'batch_dialog.dart';
import 'dashboard_page.dart';
import 'document_screen.dart';
import 'documents_page.dart';
import 'folders_page.dart';
import 'loan_page.dart';
import 'process_dialog.dart';
import 'review_page.dart';
import 'settings_screen.dart';
import 'vault_page.dart';

const allowedExtensions = ['pdf', 'docx', 'jpg', 'jpeg', 'png', 'tif', 'tiff', 'bmp', 'heic', 'heif'];

/// The app window: side menu (Dashboard, Documents, To check, Loan tools, Vault, Settings), top bar
/// with search, and drag-and-drop of files anywhere in the window.
class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.state});
  final AppState state;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  AppState get s => widget.state;
  int _tab = 0;
  bool _dragging = false;
  String _query = '';
  final _search = TextEditingController();

  @override
  void initState() {
    super.initState();
    s.addListener(_changed);
    s.refresh();
  }

  @override
  void dispose() {
    s.removeListener(_changed);
    _search.dispose();
    super.dispose();
  }

  void _changed() => setState(() {});

  Future<void> _pick() async {
    final files = await FilePicker.pickFiles(
      dialogTitle: 'Choose documents (you can select several)',
      type: FileType.custom,
      allowedExtensions: allowedExtensions,
    );
    if (files.isEmpty || !mounted) return;
    final pending = <PendingFile>[];
    for (final f in files) {
      pending.add((name: f.name, bytes: await f.readAsBytes()));
    }
    await _process(pending);
  }

  Future<void> _importFolders() async {
    final files = await showFolderImport(context, s);
    if (files.isNotEmpty && mounted) await _process(files);
  }

  Future<void> _dropped(DropDoneDetails d) async {
    setState(() => _dragging = false);
    if (s.serviceOnline != true) return;
    final pending = <PendingFile>[];
    final skipped = <String>[];
    for (final f in d.files) {
      final ext = f.name.contains('.') ? f.name.split('.').last.toLowerCase() : '';
      if (!allowedExtensions.contains(ext) || (f.path.isNotEmpty && FileSystemEntity.isDirectorySync(f.path))) {
        skipped.add(f.name);
        continue;
      }
      pending.add((name: f.name, bytes: await f.readAsBytes()));
    }
    if (skipped.isNotEmpty && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(
          content: Text('Skipped ${skipped.length} file(s) that are not PDF, Word or photos: ${skipped.take(3).join(', ')}')));
    }
    if (pending.isNotEmpty) await _process(pending);
  }

  Future<void> _process(List<PendingFile> files) async {
    if (files.length == 1) {
      final docId = await runProcessing(context, s.api, files.single.name, files.single.bytes);
      await s.refresh();
      if (docId != null && mounted) _openDoc(docId);
      return;
    }
    final done = await runBatch(context, s.api, files);
    await s.refresh();
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('${done.length} document(s) ready.')));
    setState(() => _tab = 1);
  }

  Future<void> _openDoc(String docId) async {
    await Navigator.of(context).push(MaterialPageRoute(
      builder: (_) => DocumentScreen(api: s.api, documentId: docId, state: s),
    ));
    await s.refresh();
  }

  Future<void> _delete(DocSummary d) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Delete this document?'),
        content: Text('"${d.filename}", its page images and results are removed from this computer. '
            'Files you exported are kept.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Delete')),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await s.api.delete(d.documentId);
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
    await s.refresh();
  }

  void _goto(int tab) => setState(() => _tab = tab);

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final width = MediaQuery.sizeOf(context).width;
    final toCheck = s.stats.needsReview;
    final page = switch (_tab) {
      0 => DashboardPage(
          state: s,
          onAnalyse: _pick,
          onOpenDoc: _openDoc,
          onGoto: _goto,
          onRetryService: s.refresh,
          onProblemReport: () => copyProblemReport(context, s),
        ),
      1 => DocumentsPage(state: s, onOpenDoc: _openDoc, onDelete: _delete, initialQuery: _query),
      2 => ReviewPage(state: s, onOpenDoc: _openDoc),
      3 => LoanPage(state: s, onOpenDoc: _openDoc),
      4 => VaultPage(state: s, onOpenDoc: _openDoc),
      5 => FoldersPage(state: s, onImport: _process),
      _ => SettingsScreen(state: s, embedded: true),
    };
    return DropTarget(
      onDragEntered: (_) => setState(() => _dragging = true),
      onDragExited: (_) => setState(() => _dragging = false),
      onDragDone: _dropped,
      child: Scaffold(
        body: Stack(children: [
          Row(children: [
            NavigationRail(
              extended: width >= 1150,
              minExtendedWidth: 220,
              selectedIndex: _tab,
              onDestinationSelected: _goto,
              leading: Padding(
                padding: const EdgeInsets.fromLTRB(8, 16, 8, 24),
                child: _Logo(extended: width >= 1150),
              ),
              trailing: Expanded(
                child: Align(
                  alignment: Alignment.bottomCenter,
                  child: Padding(padding: const EdgeInsets.only(bottom: 16), child: _ServiceDot(state: s)),
                ),
              ),
              destinations: [
                const NavigationRailDestination(
                    icon: Icon(Icons.space_dashboard_outlined),
                    selectedIcon: Icon(Icons.space_dashboard_rounded),
                    label: Text('Dashboard')),
                const NavigationRailDestination(
                    icon: Icon(Icons.folder_open_outlined),
                    selectedIcon: Icon(Icons.folder_rounded),
                    label: Text('Documents')),
                NavigationRailDestination(
                    icon: Badge(isLabelVisible: toCheck > 0, label: Text('$toCheck'),
                        child: const Icon(Icons.rate_review_outlined)),
                    selectedIcon: const Icon(Icons.rate_review_rounded),
                    label: const Text('To check')),
                const NavigationRailDestination(
                    icon: Icon(Icons.account_balance_outlined),
                    selectedIcon: Icon(Icons.account_balance_rounded),
                    label: Text('Loan tools')),
                const NavigationRailDestination(
                    icon: Icon(Icons.inventory_2_outlined),
                    selectedIcon: Icon(Icons.inventory_2_rounded),
                    label: Text('Vault')),
                const NavigationRailDestination(
                    icon: Icon(Icons.folder_shared_outlined),
                    selectedIcon: Icon(Icons.folder_shared_rounded),
                    label: Text('Folders')),
                const NavigationRailDestination(
                    icon: Icon(Icons.settings_outlined),
                    selectedIcon: Icon(Icons.settings_rounded),
                    label: Text('Settings')),
              ],
            ),
            const VerticalDivider(width: 1),
            Expanded(
              child: Column(children: [
                if (s.update?.isNewer == true && !s.updateDismissed)
                  UpdateBanner(info: s.update!, onDismiss: () => setState(() => s.updateDismissed = true)),
                _TopBar(
                  controller: _search,
                  online: s.serviceOnline == true,
                  onSearch: (q) => setState(() {
                    _query = q;
                    _tab = 1;
                  }),
                  onRefresh: s.refresh,
                  onAnalyse: _pick,
                  onImport: _importFolders,
                ),
                Expanded(child: page),
              ]),
            ),
          ]),
          if (_dragging)
            Positioned.fill(
              child: IgnorePointer(
                child: Container(
                  margin: const EdgeInsets.all(16),
                  decoration: BoxDecoration(
                    color: t.colorScheme.primary.withValues(alpha: 0.10),
                    borderRadius: BorderRadius.circular(24),
                    border: Border.all(color: Brand.gold, width: 3),
                  ),
                  child: Center(
                    child: Column(mainAxisSize: MainAxisSize.min, children: [
                      const Icon(Icons.file_download_rounded, size: 64, color: Brand.gold),
                      const SizedBox(height: 12),
                      Text(s.serviceOnline == true ? 'Drop to analyse' : 'The analysis service is not running',
                          style: t.textTheme.headlineSmall),
                    ]),
                  ),
                ),
              ),
            ),
        ]),
      ),
    );
  }
}

class _Logo extends StatelessWidget {
  const _Logo({required this.extended});
  final bool extended;

  @override
  Widget build(BuildContext context) {
    final mark = Container(
      width: 40,
      height: 40,
      decoration: BoxDecoration(
          gradient: Brand.heroGradient,
          borderRadius: BorderRadius.circular(12),
          border: Border.all(color: Brand.gold.withValues(alpha: 0.6))),
      child: const Icon(Icons.document_scanner_rounded, color: Brand.goldLight, size: 24),
    );
    if (!extended) return mark;
    final t = Theme.of(context);
    return Row(mainAxisSize: MainAxisSize.min, children: [
      mark,
      const SizedBox(width: 10),
      Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Document', style: t.textTheme.titleMedium?.copyWith(color: Colors.white, fontWeight: FontWeight.w800, height: 1.1)),
        Text('Analyzer', style: t.textTheme.titleMedium?.copyWith(color: Brand.goldLight, fontWeight: FontWeight.w800,
            height: 1.1)),
      ]),
    ]);
  }
}

class _ServiceDot extends StatelessWidget {
  const _ServiceDot({required this.state});
  final AppState state;

  @override
  Widget build(BuildContext context) {
    final on = state.serviceOnline;
    final (c, msg) = switch (on) {
      true => (Brand.green, 'Analysis service running'),
      false => (Brand.red, 'Analysis service not running'),
      null => (Brand.amber, 'Starting the analysis service'),
    };
    return Tooltip(
      message: msg,
      child: Container(width: 12, height: 12, decoration: BoxDecoration(color: c, shape: BoxShape.circle,
          boxShadow: [BoxShadow(color: c.withValues(alpha: 0.5), blurRadius: 8)])),
    );
  }
}

class _TopBar extends StatelessWidget {
  const _TopBar({required this.controller, required this.online, required this.onSearch, required this.onRefresh,
      required this.onAnalyse, required this.onImport});
  final VoidCallback onImport;
  final TextEditingController controller;
  final bool online;
  final void Function(String) onSearch;
  final VoidCallback onRefresh, onAnalyse;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(24, 16, 24, 8),
      child: Row(children: [
        Expanded(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 560),
            child: TextField(
              controller: controller,
              onSubmitted: onSearch,
              textInputAction: TextInputAction.search,
              decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search_rounded),
                hintText: 'Search all documents...',
                isDense: true,
              ),
            ),
          ),
        ),
        const Spacer(),
        IconButton(tooltip: 'Refresh', onPressed: onRefresh, icon: const Icon(Icons.refresh_rounded)),
        const SizedBox(width: 8),
        if (MediaQuery.sizeOf(context).width >= 1200)
          OutlinedButton.icon(
            key: const Key('importFolders'),
            onPressed: online ? onImport : null,
            icon: const Icon(Icons.drive_folder_upload_rounded),
            label: const Text('Import from Drive / folders'),
          )
        else
          IconButton(
            key: const Key('importFolders'),
            tooltip: 'Import from Google Drive or your folders',
            onPressed: online ? onImport : null,
            icon: const Icon(Icons.drive_folder_upload_rounded),
          ),
        const SizedBox(width: 8),
        FilledButton.icon(
          onPressed: online ? onAnalyse : null,
          icon: const Icon(Icons.add_rounded),
          label: const Text('Open document'),
        ),
      ]),
    );
  }
}

/// "A newer version is ready" strip at the top of the main window.
class UpdateBanner extends StatelessWidget {
  const UpdateBanner({super.key, required this.info, required this.onDismiss});
  final UpdateInfo info;
  final VoidCallback onDismiss;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Material(
      key: const Key('updateBanner'),
      color: t.colorScheme.tertiaryContainer,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(24, 8, 12, 8),
        child: Row(children: [
          Icon(Icons.system_update_alt_rounded, color: t.colorScheme.onTertiaryContainer),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              'Version ${info.latest} is ready (you have $appVersion). Install it, then open each document '
              'and press "Read again" to get the newest corrections.',
              style: TextStyle(color: t.colorScheme.onTertiaryContainer),
            ),
          ),
          const SizedBox(width: 8),
          FilledButton.icon(
            onPressed: () => downloadUpdate(context, info),
            icon: const Icon(Icons.download_rounded),
            label: const Text('Download update'),
          ),
          IconButton(tooltip: 'Not now', onPressed: onDismiss, icon: const Icon(Icons.close)),
        ]),
      ),
    );
  }
}

/// Opens the installer download (or the release page) in the browser; copies the link if that fails.
Future<void> downloadUpdate(BuildContext context, UpdateInfo info) async {
  final url = info.installerUrl ?? info.pageUrl;
  final messenger = ScaffoldMessenger.of(context);
  if (await openInBrowser(url)) {
    messenger.showSnackBar(const SnackBar(
        content: Text('Downloading in your browser. Close this app, then run the downloaded Setup file.')));
  } else {
    await Clipboard.setData(ClipboardData(text: url));
    messenger.showSnackBar(const SnackBar(content: Text('Download link copied. Paste it into your browser.')));
  }
}
