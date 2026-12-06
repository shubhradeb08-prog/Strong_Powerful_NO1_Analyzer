import 'dart:io';

import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../services/desktop_actions.dart';
import '../services/folders.dart';
import '../widgets/dashboard_widgets.dart';
import '../widgets/folder_import.dart' show FoldersCard;
import '../widgets/save_output.dart';
import 'batch_dialog.dart' show PendingFile;

/// Work space over the folders of other programs (Loan Suite, My Vault), Google Drive, the files My Vault shares
/// through its shared folder, and any folder added in Settings: find files, open them, save copies, share them,
/// send copies to My Vault, bring them into the app.
/// This page never changes, moves or deletes anything in those folders. Changes are made in the program the
/// file belongs to, so that program's own rules and permissions apply. Sending to My Vault only adds a new file
/// to the shared folder's to-vault, which My Vault imports after the person approves there.
class FoldersPage extends StatefulWidget {
  const FoldersPage({super.key, required this.state, required this.onImport});
  final AppState state;
  final Future<void> Function(List<PendingFile>) onImport;

  @override
  State<FoldersPage> createState() => _FoldersPageState();
}

class _FoldersPageState extends State<FoldersPage> {
  FolderSettings? _s;
  String? _root;
  List<FolderFile> _files = const [];
  Map<String, VaultManifestRow> _manifest = const {};
  String _q = '';
  bool _loading = false;

  @override
  void initState() {
    super.initState();
    _reload();
  }

  /// The folder My Vault shares files in, when the shared folder is set.
  String? get _fromVault => _s?.vaultHub == null ? null : vaultHubFromVault(_s!.vaultHub!);

  List<String> get _roots => [?_s?.drive, ?_fromVault, ...?_s?.linked];

  Future<void> _reload() async {
    final s = await FolderSettings.load();
    if (!mounted) return;
    setState(() {
      _s = s;
      if (_root == null || !_roots.contains(_root)) _root = _roots.firstOrNull;
    });
    await _list();
  }

  Future<void> _list() async {
    final r = _root;
    if (r == null) return;
    setState(() => _loading = true);
    final files = Directory(r).existsSync() ? listImportable(r, allTypes: true, maxFiles: 2000) : <FolderFile>[];
    final hub = _s?.vaultHub;
    final manifest = hub != null && r == _fromVault ? readVaultManifest(hub) : const <String, VaultManifestRow>{};
    if (mounted) {
      setState(() {
        _files = files;
        _manifest = manifest;
        _loading = false;
      });
    }
  }

  void _snack(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  String _label(String root) {
    if (root == _s?.drive) return 'Google Drive';
    if (root == _fromVault) return 'From My Vault';
    final name = root.split(RegExp(r'[\\/]')).where((x) => x.isNotEmpty).lastOrNull ?? root;
    return name;
  }

  Future<void> _open(FolderFile f) async {
    if (!await openWithDefault(f.path)) _snack('Could not open it.');
  }

  Future<void> _edit(FolderFile f) async {
    final exe = programFor(f.folder);
    final go = await showDialog<String>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Change this file'),
        content: SizedBox(
          width: 480,
          child: Text('"${f.name}" belongs to ${_label(f.folder)}. Changes are made there, so its own '
              'admin and permissions apply. This app does not change it.\n\n'
              '${exe == null ? 'Open the file in the program Windows uses for it, or open ${_label(f.folder)} yourself.' : 'Open ${_label(f.folder)}, or open the file in the program Windows uses for it.'}'),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
          if (exe != null)
            FilledButton.icon(
                onPressed: () => Navigator.pop(c, 'program'),
                icon: const Icon(Icons.launch_rounded),
                label: Text('Open ${_label(f.folder)}')),
          OutlinedButton(onPressed: () => Navigator.pop(c, 'file'), child: const Text('Open the file')),
        ],
      ),
    );
    if (go == 'program' && exe != null) {
      if (!await launchProgram(exe)) _snack('Could not start ${_label(f.folder)}.');
    } else if (go == 'file') {
      await _open(f);
    }
  }

  Future<void> _saveCopy(FolderFile f) async {
    try {
      final bytes = await File(f.path).readAsBytes();
      if (mounted) {
        await saveOutput(context, widget.state.api, bytes, f.name, 'application/octet-stream',
            title: 'Save a copy', driveSub: 'Shared from ${_label(f.folder)}');
      }
    } on FileSystemException catch (e) {
      _snack('Could not read it: ${e.osError?.message ?? e.message}');
    }
  }

  Future<void> _share(FolderFile f) async {
    final how = await showDialog<String>(
      context: context,
      builder: (c) => SimpleDialog(title: Text('Share "${f.name}"'), children: [
        ListTile(
          leading: const Icon(Icons.content_copy_rounded),
          title: const Text('Copy the file'),
          subtitle: const Text('Then press Ctrl+V in WhatsApp, Gmail, Outlook or a folder to attach it.'),
          onTap: () => Navigator.pop(c, 'clip'),
        ),
        ListTile(
          leading: const Icon(Icons.add_to_drive_rounded),
          title: const Text('Put a copy in Google Drive'),
          subtitle: const Text('Then share it from Google Drive with a link.'),
          enabled: _s?.drive != null,
          onTap: () => Navigator.pop(c, 'drive'),
        ),
        if (_s?.vaultHub != null && f.folder != _fromVault)
          ListTile(
            key: const Key('sendToMyVault'),
            leading: const Icon(Icons.drive_folder_upload_rounded),
            title: const Text('Send a copy to My Vault'),
            subtitle: const Text('Into the shared folder. My Vault imports it after you approve there.'),
            onTap: () => Navigator.pop(c, 'vault'),
          ),
        ListTile(
          leading: const Icon(Icons.folder_open_rounded),
          title: const Text('Show in its folder'),
          subtitle: const Text('Explorer opens with the file selected (right-click → Share).'),
          onTap: () => Navigator.pop(c, 'show'),
        ),
      ]),
    );
    switch (how) {
      case 'clip':
        _snack(await copyFileToClipboard(f.path)
            ? 'File copied. Press Ctrl+V in the chat or email to attach it.'
            : 'Could not copy the file here. Use "Show in its folder" instead.');
      case 'drive':
        try {
          final p = await saveIntoFolder(_s!.drive!, f.name, await File(f.path).readAsBytes(),
              sub: 'Shared from ${_label(f.folder)}');
          _snack('Copied to $p. Open Google Drive to share it.');
        } catch (e) {
          _snack('Could not copy: $e');
        }
      case 'vault':
        try {
          final p = await sendToMyVault(_s!.vaultHub!, f.name, await File(f.path).readAsBytes());
          _snack('Sent to My Vault as ${p.split(RegExp(r'[\\/]')).last}. Approve it in My Vault to import it.');
        } catch (e) {
          _snack('Could not send: $e');
        }
      case 'show':
        await showInFolder(f.path);
    }
  }

  Future<void> _import(FolderFile f) async {
    try {
      await widget.onImport([(name: f.name, bytes: await File(f.path).readAsBytes())]);
    } on FileSystemException catch (e) {
      _snack('Could not read it: ${e.osError?.message ?? e.message}');
    }
  }

  Future<void> _setUp() async {
    await showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Folders'),
        content: const SizedBox(width: 560, child: SingleChildScrollView(child: FoldersCard())),
        actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Done'))],
      ),
    );
    await _reload();
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final q = _q.trim().toLowerCase();
    final shown = q.isEmpty
        ? _files
        : _files.where((f) => _findText(f).contains(q)).toList();
    final roots = _roots;
    return ListView(padding: const EdgeInsets.fromLTRB(24, 8, 24, 32), children: [
      Row(children: [
        Expanded(child: Text('Folders', style: t.textTheme.headlineSmall)),
        OutlinedButton.icon(onPressed: _setUp, icon: const Icon(Icons.settings_outlined), label: const Text('Set up folders')),
      ]),
      const SizedBox(height: 4),
      Text('Files of Loan Suite, My Vault, Google Drive and other folders you add. Open, save a copy, share, send '
          'to My Vault, or bring them into this app. To change a file, use the program it belongs to: this app '
          'never changes, moves or deletes anything in these folders.', style: t.textTheme.bodyMedium),
      const SizedBox(height: 16),
      if (roots.isEmpty)
        SectionCard(
          title: 'No folders yet',
          icon: Icons.folder_off_outlined,
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            const Text('Add the folders of Loan Suite and My Vault, or set up Google Drive.'),
            const SizedBox(height: 8),
            FilledButton(onPressed: _setUp, child: const Text('Set up folders')),
          ]),
        )
      else ...[
        Wrap(spacing: 8, runSpacing: 8, children: [
          for (final r in roots)
            ChoiceChip(
              avatar: Icon(
                  r == _s?.drive
                      ? Icons.add_to_drive_rounded
                      : r == _fromVault
                          ? Icons.folder_shared_rounded
                          : Icons.folder_rounded,
                  size: 18),
              label: Text(_label(r)),
              tooltip: r,
              selected: r == _root,
              onSelected: (_) {
                setState(() => _root = r);
                _list();
              },
            ),
        ]),
        const SizedBox(height: 12),
        Row(children: [
          Expanded(
            child: TextField(
              key: const Key('folderSearch'),
              onChanged: (v) => setState(() => _q = v),
              decoration: const InputDecoration(prefixIcon: Icon(Icons.search_rounded), hintText: 'Find a file', isDense: true),
            ),
          ),
          IconButton(tooltip: 'Refresh', onPressed: _list, icon: const Icon(Icons.refresh_rounded)),
        ]),
        const SizedBox(height: 4),
        Text('${_root ?? ''} · ${shown.length} file(s)', style: t.textTheme.bodySmall),
        const SizedBox(height: 8),
        if (_loading)
          const Center(child: Padding(padding: EdgeInsets.all(24), child: CircularProgressIndicator()))
        else if (shown.isEmpty)
          const Padding(padding: EdgeInsets.all(24), child: Text('No papers found here (PDF, Word, Excel, pictures).'))
        else
          Card(
            child: Column(children: [
              for (final f in shown.take(500))
                ListTile(
                  key: Key('ff-${f.path}'),
                  leading: Icon(_icon(f.name)),
                  title: Text(_meta(f)?.title.isNotEmpty == true ? _meta(f)!.title : f.name,
                      maxLines: 1, overflow: TextOverflow.ellipsis),
                  subtitle: Text(
                      _meta(f) == null
                          ? '${_sub(f)} · ${_size(f.size)} · ${_date(f.modified)}'
                          : [f.name, if (_meta(f)!.summary.isNotEmpty) _meta(f)!.summary, _size(f.size)].join(' · '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis),
                  onTap: () => _open(f),
                  trailing: Wrap(spacing: 2, children: [
                    IconButton(tooltip: 'Open', onPressed: () => _open(f), icon: const Icon(Icons.open_in_new_rounded)),
                    IconButton(tooltip: 'Save a copy', onPressed: () => _saveCopy(f), icon: const Icon(Icons.download_rounded)),
                    IconButton(tooltip: 'Share', onPressed: () => _share(f), icon: const Icon(Icons.share_rounded)),
                    if (importExtensions.contains(f.name.split('.').last.toLowerCase()))
                      IconButton(
                          tooltip: 'Read it in this app (a copy)',
                          onPressed: () => _import(f),
                          icon: const Icon(Icons.document_scanner_outlined)),
                    IconButton(
                        tooltip: 'Change it (in its own program)',
                        onPressed: () => _edit(f),
                        icon: const Icon(Icons.edit_note_rounded)),
                  ]),
                ),
            ]),
          ),
      ],
    ]);
  }

  /// What the search box looks in: the path, and for files My Vault shared, their title and reference.
  String _findText(FolderFile f) {
    final m = _meta(f);
    return (m == null ? f.path : '${f.path} ${m.title} ${m.summary}').toLowerCase();
  }

  /// What My Vault's manifest says about a file it shared (title, reference, date), if anything.
  VaultManifestRow? _meta(FolderFile f) => f.folder == _fromVault ? _manifest[f.name] : null;

  String _sub(FolderFile f) {
    final rel = f.path.substring(f.folder.length).replaceAll(RegExp(r'^[\\/]+'), '');
    final i = rel.lastIndexOf(RegExp(r'[\\/]'));
    return i < 0 ? _label(f.folder) : '${_label(f.folder)} › ${rel.substring(0, i)}';
  }

  static String _size(int b) => b < 1024 * 1024 ? '${(b / 1024).ceil()} KB' : '${(b / 1048576).toStringAsFixed(1)} MB';
  static String _date(DateTime d) =>
      '${d.day.toString().padLeft(2, '0')}-${d.month.toString().padLeft(2, '0')}-${d.year}';
  static IconData _icon(String name) => switch (name.split('.').last.toLowerCase()) {
        'pdf' => Icons.picture_as_pdf_outlined,
        'doc' || 'docx' || 'rtf' || 'odt' || 'txt' => Icons.description_outlined,
        'xls' || 'xlsx' || 'csv' || 'ods' => Icons.table_chart_outlined,
        'zip' => Icons.folder_zip_outlined,
        _ => Icons.image_outlined,
      };
}
