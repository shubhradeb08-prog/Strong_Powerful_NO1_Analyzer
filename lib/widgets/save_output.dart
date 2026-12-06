import 'dart:typed_data';

import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../models/vault.dart';
import '../services/api_client.dart';
import '../services/folders.dart';

/// Where to keep a file the app made (a filled bank format, a loan check workbook):
/// this computer, the Vault (with a vault entry), Google Drive (through Google Drive for desktop), or My Vault
/// (a copy in the shared folder's to-vault, which My Vault imports after the person approves there).
Future<void> saveOutput(BuildContext context, ApiClient api, Uint8List bytes, String name, String mime,
    {String title = 'Save', String driveSub = 'Loan files'}) async {
  final folders = await FolderSettings.load();
  final drive = folders.drive;
  final hub = folders.vaultHub;
  if (!context.mounted) return;
  final where = await showDialog<String>(
    context: context,
    builder: (c) => SimpleDialog(
      title: Text('$title: $name'),
      children: [
        ListTile(
          key: const Key('saveComputer'),
          leading: const Icon(Icons.computer_rounded),
          title: const Text('On this computer'),
          subtitle: const Text('Choose a folder.'),
          onTap: () => Navigator.pop(c, 'computer'),
        ),
        ListTile(
          key: const Key('saveVault'),
          leading: const Icon(Icons.inventory_2_outlined),
          title: const Text('In the Vault'),
          subtitle: const Text('Kept with a vault entry, for example the borrower\'s loan file.'),
          onTap: () => Navigator.pop(c, 'vault'),
        ),
        ListTile(
          key: const Key('saveDrive'),
          leading: const Icon(Icons.add_to_drive_rounded),
          title: const Text('In Google Drive'),
          subtitle: Text(drive == null
              ? 'Google Drive for desktop was not found. Install it and sign in, or choose the Drive folder in Settings.'
              : 'Into "$appFolderName/$driveSub" in $drive. Google Drive uploads it.'),
          enabled: drive != null,
          onTap: () => Navigator.pop(c, 'drive'),
        ),
        if (hub != null)
          ListTile(
            key: const Key('saveMyVault'),
            leading: const Icon(Icons.drive_folder_upload_rounded),
            title: const Text('Send to My Vault'),
            subtitle: const Text('A copy goes into the shared folder. My Vault imports it after you approve there.'),
            onTap: () => Navigator.pop(c, 'myvault'),
          ),
      ],
    ),
  );
  if (where == null || !context.mounted) return;
  final messenger = ScaffoldMessenger.of(context);
  try {
    switch (where) {
      case 'computer':
        final p = await FilePicker.saveFile(dialogTitle: title, fileName: name, bytes: bytes, mimeType: mime);
        if (p != null) messenger.showSnackBar(SnackBar(content: Text('Saved $name.')));
      case 'vault':
        final entry = await showDialog<VaultEntry>(context: context, builder: (_) => VaultEntryChooser(api: api));
        if (entry == null) return;
        final f = await api.addVaultFile(entry.id!, name, bytes);
        messenger.showSnackBar(SnackBar(content: Text('Kept in the Vault with "${entry.title}" as ${f.name}.')));
      case 'drive':
        final p = await saveIntoFolder(drive!, name, bytes, sub: driveSub);
        messenger.showSnackBar(SnackBar(content: Text('Saved to $p. Google Drive will upload it.')));
      case 'myvault':
        final p = await sendToMyVault(hub!, name, bytes);
        messenger.showSnackBar(SnackBar(content: Text('Sent to My Vault as ${p.split(RegExp(r'[\\/]')).last}. '
            'Approve it in My Vault to import it.')));
    }
  } on ApiException catch (e) {
    messenger.showSnackBar(SnackBar(content: Text(e.message)));
  } catch (e) {
    messenger.showSnackBar(SnackBar(content: Text('Could not save: $e')));
  }
}

/// Pick a vault entry (searchable), or make a new one in Loan papers.
class VaultEntryChooser extends StatefulWidget {
  const VaultEntryChooser({super.key, required this.api, this.withDocumentsOnly = false, this.multi = false});
  final ApiClient api;

  /// Show only entries that point to an analysed document (for picking loan documents).
  final bool withDocumentsOnly;

  /// Return a list of entries instead of one (pops a `List<VaultEntry>`).
  final bool multi;

  @override
  State<VaultEntryChooser> createState() => _VaultEntryChooserState();
}

class _VaultEntryChooserState extends State<VaultEntryChooser> {
  List<VaultEntry>? _entries;
  VaultOverview? _overview;
  String _q = '';
  String? _error;
  final Set<String> _picked = {};

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final e = await widget.api.vaultEntries(query: _q);
      final o = _overview ?? await widget.api.vaultOverview();
      if (!mounted) return;
      setState(() {
        _entries = widget.withDocumentsOnly ? e.where((x) => x.documentId != null && !x.documentMissing).toList() : e;
        _overview = o;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _newEntry() async {
    final o = _overview;
    if (o == null) return;
    final loan = o.category('loan');
    final title = TextEditingController();
    var sub = loan?.subcategories.firstOrNull?.id ?? '';
    final made = await showDialog<VaultEntry>(
      context: context,
      builder: (c) => StatefulBuilder(builder: (c, set) {
        return AlertDialog(
          title: const Text('New vault entry'),
          content: SizedBox(
            width: 420,
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(
                  key: const Key('newEntryTitle'),
                  controller: title,
                  autofocus: true,
                  decoration: const InputDecoration(labelText: 'Title, e.g. Karim Hasan – SME loan 2026')),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: sub.isEmpty ? null : sub,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Loan papers ›'),
                items: [
                  for (final s in loan?.subcategories ?? const <VaultSubcategory>[])
                    DropdownMenuItem(value: s.id, child: Text(s.nameBn.isEmpty ? s.name : '${s.name} · ${s.nameBn}')),
                ],
                onChanged: (v) => set(() => sub = v ?? sub),
              ),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('Cancel')),
            FilledButton(
              onPressed: () async {
                if (title.text.trim().isEmpty || sub.isEmpty) return;
                try {
                  final e = await widget.api
                      .saveVaultEntry(VaultEntry(title: title.text.trim(), category: 'loan', subcategory: sub));
                  if (c.mounted) Navigator.pop(c, e);
                } on ApiException catch (err) {
                  if (c.mounted) ScaffoldMessenger.of(c).showSnackBar(SnackBar(content: Text(err.message)));
                }
              },
              child: const Text('Create'),
            ),
          ],
        );
      }),
    );
    title.dispose();
    if (made != null && mounted) Navigator.pop(context, made);
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final list = _entries;
    return AlertDialog(
      title: Text(widget.withDocumentsOnly ? 'Add documents from the Vault' : 'Keep it with which vault entry?'),
      content: SizedBox(
        width: 560,
        height: 460,
        child: Column(children: [
          TextField(
            key: const Key('vaultChooserSearch'),
            decoration: const InputDecoration(
                prefixIcon: Icon(Icons.search_rounded), hintText: 'Search names, titles, tags, text', isDense: true),
            onChanged: (v) {
              _q = v;
              _load();
            },
          ),
          const SizedBox(height: 8),
          Expanded(
            child: _error != null
                ? Center(child: Text(_error!))
                : list == null
                    ? const Center(child: CircularProgressIndicator())
                    : list.isEmpty
                        ? Center(
                            child: Text(widget.withDocumentsOnly
                                ? 'No vault entries with documents match.'
                                : 'No vault entries match. Make a new one below.'))
                        : ListView(children: [
                            for (final e in list)
                              widget.multi
                                  ? CheckboxListTile(
                                      dense: true,
                                      value: _picked.contains(e.id),
                                      onChanged: (v) => setState(() => v == true ? _picked.add(e.id!) : _picked.remove(e.id)),
                                      title: Text(e.title),
                                      subtitle: Text('${_overview?.label(e.category, e.subcategory) ?? e.category}'
                                          '${e.documentFilename == null ? '' : ' · ${e.documentFilename}'}'),
                                    )
                                  : ListTile(
                                      dense: true,
                                      leading: const Icon(Icons.folder_outlined),
                                      title: Text(e.title),
                                      subtitle: Text('${_overview?.label(e.category, e.subcategory) ?? e.category}'
                                          '${e.files.isEmpty ? '' : ' · ${e.files.length} file(s)'}'),
                                      onTap: () => Navigator.pop(context, e),
                                    ),
                          ]),
          ),
          if (!widget.withDocumentsOnly)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                  key: const Key('newVaultEntry'),
                  onPressed: _newEntry,
                  icon: const Icon(Icons.create_new_folder_outlined),
                  label: const Text('New entry in Loan papers')),
            ),
          if (widget.multi) Text('${_picked.length} chosen', style: t.textTheme.labelMedium),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
        if (widget.multi)
          FilledButton(
            key: const Key('vaultChooserAdd'),
            onPressed: _picked.isEmpty
                ? null
                : () => Navigator.pop(context, [for (final e in list ?? const <VaultEntry>[]) if (_picked.contains(e.id)) e]),
            child: const Text('Add'),
          ),
      ],
    );
  }
}
