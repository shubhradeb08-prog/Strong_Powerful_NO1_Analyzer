import 'dart:io';

import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../screens/batch_dialog.dart' show PendingFile;
import '../services/folders.dart';

Future<String?> _pickFolder(String title) async {
  final u = await FilePicker.pickDirectory(dialogTitle: title);
  return u?.toFilePath();
}

/// Settings: the Google Drive folder, the My Vault shared folder and the folders documents are imported from
/// (read only).
class FoldersCard extends StatefulWidget {
  const FoldersCard({super.key});
  @override
  State<FoldersCard> createState() => _FoldersCardState();
}

class _FoldersCardState extends State<FoldersCard> {
  FolderSettings? _s;

  @override
  void initState() {
    super.initState();
    FolderSettings.load().then((s) {
      if (mounted) setState(() => _s = s);
    });
  }

  Future<void> _save() async {
    await _s!.save();
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final s = _s;
    if (s == null) return const SizedBox.shrink();
    final detected = detectDriveFolder();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Google Drive', style: t.textTheme.titleSmall),
      ListTile(
        key: const Key('driveTile'),
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.add_to_drive_rounded),
        title: Text(s.drive ?? 'Not found'),
        subtitle: Text(s.drive == null
            ? 'Install Google Drive for desktop and sign in with your Google account, then press Refresh. '
                'Or choose the folder yourself.'
            : 'Outputs you save to Google Drive go into "$appFolderName" here, and Google Drive uploads them. '
                'Files here can be imported too. Your own Google sign-in is used; this app keeps no password.'),
        isThreeLine: true,
        trailing: Wrap(spacing: 6, children: [
          if (s.driveFolder != null && detected != null && detected != s.driveFolder)
            TextButton(onPressed: () {
              s.driveFolder = null;
              _save();
            }, child: const Text('Use detected')),
          OutlinedButton(
            onPressed: () async {
              final p = await _pickFolder('Choose your Google Drive folder');
              if (p == null) return;
              s.driveFolder = p;
              await _save();
            },
            child: const Text('Choose'),
          ),
          IconButton(tooltip: 'Refresh', onPressed: () => setState(() {}), icon: const Icon(Icons.refresh_rounded)),
        ]),
      ),
      const SizedBox(height: 8),
      Text('My Vault shared folder', style: t.textTheme.titleSmall),
      ListTile(
        key: const Key('vaultHubTile'),
        contentPadding: EdgeInsets.zero,
        leading: const Icon(Icons.folder_shared_rounded),
        title: Text(s.vaultHub ?? 'Not set'),
        subtitle: Text(s.vaultHub == null
            ? 'Choose the same folder as "Shared folder" in My Vault\'s Permission center. Files My Vault shares '
                'then show under Folders, and you can send files to My Vault.'
            : Directory(s.vaultHub!).existsSync()
                ? 'Files My Vault shares (from-vault) show under Folders and are only read. Files you send to My '
                    'Vault go into to-vault, and My Vault imports them after you approve there.'
                : 'Not found on this computer. Choose the folder again.'),
        isThreeLine: true,
        trailing: Wrap(spacing: 6, children: [
          if (s.vaultHub != null)
            TextButton(
              key: const Key('vaultHubClear'),
              onPressed: () {
                s.vaultHub = null;
                _save();
              },
              child: const Text('Remove'),
            ),
          OutlinedButton(
            key: const Key('vaultHubChoose'),
            onPressed: () async {
              final p = await _pickFolder('Choose the My Vault shared folder');
              if (p == null) return;
              s.vaultHub = p;
              await _save();
            },
            child: const Text('Choose'),
          ),
        ]),
      ),
      const SizedBox(height: 8),
      Text('Folders to import from (read only)', style: t.textTheme.titleSmall),
      Text('For example the folders of your other programs. The app only copies files from these folders; it never '
          'changes, moves or deletes anything in them.', style: t.textTheme.bodySmall),
      for (final f in s.linked)
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.folder_open_rounded),
          title: Text(f),
          subtitle: Directory(f).existsSync() ? null : const Text('Not found on this computer'),
          trailing: IconButton(
            tooltip: 'Stop importing from here (the folder is not touched)',
            onPressed: () {
              s.linked.remove(f);
              _save();
            },
            icon: const Icon(Icons.link_off_rounded),
          ),
        ),
      for (final f in suggestedLinkedFolders().where((f) => !s.linked.contains(f)))
        ListTile(
          dense: true,
          contentPadding: EdgeInsets.zero,
          leading: const Icon(Icons.lightbulb_outline_rounded),
          title: Text(f),
          subtitle: const Text('Found on this computer (another program\'s data). Add it to import from it?'),
          trailing: TextButton(
            onPressed: () {
              s.linked.add(f);
              _save();
            },
            child: const Text('Add'),
          ),
        ),
      TextButton.icon(
        key: const Key('addLinkedFolder'),
        onPressed: () async {
          final p = await _pickFolder('Choose a folder to import documents from');
          if (p == null || s.linked.contains(p)) return;
          s.linked.add(p);
          await _save();
        },
        icon: const Icon(Icons.create_new_folder_outlined),
        label: const Text('Add a folder'),
      ),
    ]);
  }
}

/// Lists files in Google Drive and the linked folders that are not in the app yet; returns the chosen
/// ones as copies (the files in those folders are only read).
Future<List<PendingFile>> showFolderImport(BuildContext context, AppState state) async {
  final s = await FolderSettings.load();
  final roots = [?s.drive, ...s.linked];
  if (!context.mounted) return const [];
  final chosen = await showDialog<List<FolderFile>>(
      context: context, builder: (_) => _ImportDialog(roots: roots, state: state, drive: s.drive));
  final out = <PendingFile>[];
  for (final f in chosen ?? const <FolderFile>[]) {
    try {
      out.add((name: f.name, bytes: await File(f.path).readAsBytes()));
    } catch (_) {}
  }
  return out;
}

class _ImportDialog extends StatefulWidget {
  const _ImportDialog({required this.roots, required this.state, this.drive});
  final List<String> roots;
  final AppState state;
  final String? drive;
  @override
  State<_ImportDialog> createState() => _ImportDialogState();
}

class _ImportDialogState extends State<_ImportDialog> {
  late final Map<String, List<FolderFile>> _files = {
    for (final r in widget.roots) r: Directory(r).existsSync() ? listImportable(r) : <FolderFile>[],
  };
  final Set<String> _picked = {};
  bool _showAll = false;

  bool _known(FolderFile f) =>
      widget.state.documents.any((d) => d.filename == f.name && (d.sizeBytes == 0 || d.sizeBytes == f.size));

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final all = [for (final l in _files.values) ...l];
    return AlertDialog(
      title: const Text('Import from folders'),
      content: SizedBox(
        width: 640,
        height: 480,
        child: widget.roots.isEmpty
            ? const Center(
                child: Text('No folders yet. In Settings, set up Google Drive or add a folder to import from.',
                    textAlign: TextAlign.center))
            : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Files are copied into the app. Nothing in these folders is changed.', style: t.textTheme.bodySmall),
                SwitchListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  value: _showAll,
                  onChanged: (v) => setState(() => _showAll = v),
                  title: const Text('Also show files already in the app'),
                ),
                Expanded(
                  child: ListView(children: [
                    for (final r in widget.roots) ...[
                      Padding(
                        padding: const EdgeInsets.only(top: 8, bottom: 2),
                        child: Text(r == widget.drive ? 'Google Drive · $r' : r, style: t.textTheme.labelLarge),
                      ),
                      if ((_files[r] ?? const []).isEmpty) const Text('  No PDF, Word or picture files here.'),
                      for (final f in _files[r] ?? const <FolderFile>[])
                        if (_showAll || !_known(f))
                          CheckboxListTile(
                            dense: true,
                            value: _picked.contains(f.path),
                            onChanged: (v) => setState(() => v == true ? _picked.add(f.path) : _picked.remove(f.path)),
                            title: Text(f.name),
                            subtitle: Text('${f.path.substring(r.length).replaceAll(f.name, '').replaceAll(RegExp(r'^[\\/]+'), '')}'
                                '${_known(f) ? ' · already in the app' : ''} · ${(f.size / 1024).ceil()} KB'),
                          ),
                    ],
                  ]),
                ),
              ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
        FilledButton(
          key: const Key('importChosen'),
          onPressed: _picked.isEmpty ? null : () => Navigator.pop(context, [for (final f in all) if (_picked.contains(f.path)) f]),
          child: Text('Import ${_picked.length}'),
        ),
      ],
    );
  }
}
