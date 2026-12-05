import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../models/vault.dart';
import '../providers/app_state.dart';
import '../services/api_client.dart';
import '../theme/app_theme.dart';
import '../widgets/dashboard_widgets.dart';
import '../widgets/save_output.dart';

const _xlsxMime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

String _date(DateTime d) =>
    '${d.day.toString().padLeft(2, '0')}/${d.month.toString().padLeft(2, '0')}/${d.year}';

List<String> _split(String s) => [for (final x in s.split(RegExp(r'[,;\n]'))) if (x.trim().isNotEmpty) x.trim()];

/// Documents vault: every paper filed by category and subcategory, with its key topics and
/// notes on how and when it is used. Papers that expire (trade licence, valuation) show when they are due.
class VaultPage extends StatefulWidget {
  const VaultPage({super.key, required this.state, required this.onOpenDoc});
  final AppState state;
  final void Function(String docId) onOpenDoc;

  @override
  State<VaultPage> createState() => VaultPageState();
}

class VaultPageState extends State<VaultPage> {
  ApiClient get api => widget.state.api;
  VaultOverview? _overview;
  List<VaultEntry> _entries = const [];
  String? _category, _sub;
  bool _dueOnly = false;
  String _query = '';
  String? _error;
  bool _busy = false;
  Timer? _debounce;
  int _seq = 0;

  @override
  void initState() {
    super.initState();
    reload();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  void _snack(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  Future<void> reload() async {
    final seq = ++_seq;
    setState(() => _busy = true);
    try {
      final o = await api.vaultOverview();
      final e = await api.vaultEntries(category: _category, subcategory: _sub, query: _query, dueSoon: _dueOnly);
      if (!mounted || seq != _seq) return;
      setState(() {
        _overview = o;
        _entries = e;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted && seq == _seq) setState(() => _error = e.message);
    } finally {
      if (mounted && seq == _seq) setState(() => _busy = false);
    }
  }

  void _select(String? cat, String? sub, {bool due = false}) {
    setState(() {
      _category = cat;
      _sub = sub;
      _dueOnly = due;
    });
    reload();
  }

  Future<void> _edit([VaultEntry? e]) async {
    final o = _overview;
    if (o == null) return;
    final saved = await showDialog<bool>(
      context: context,
      builder: (_) => VaultEntryEditor(
        api: api,
        overview: o,
        documents: widget.state.documents.where((d) => d.status == 'completed').toList(),
        entry: e ??
            VaultEntry(
              title: '',
              category: _category ?? 'other',
              subcategory: _sub ?? (o.category(_category ?? 'other')?.subcategories.first.id ?? 'general'),
            ),
      ),
    );
    if (saved == true) reload();
  }

  Future<void> _saveFile(VaultEntry e, VaultFile f) async {
    try {
      final bytes = await api.vaultFile(e.id!, f.name);
      if (mounted) await saveOutput(context, api, bytes, f.name, 'application/octet-stream', title: 'Save a copy');
    } on ApiException catch (x) {
      _snack(x.message);
    }
  }

  Future<void> _addFile(VaultEntry e) async {
    final files = await FilePicker.pickFiles(dialogTitle: 'Choose files (you can select several) to keep with "${e.title}"');
    if (files.isEmpty) return;
    try {
      for (final f in files) {
        await api.addVaultFile(e.id!, f.name, await f.readAsBytes());
      }
      _snack('${files.length} file(s) kept with "${e.title}". Your originals are not changed.');
      reload();
    } on ApiException catch (x) {
      _snack(x.message);
    }
  }

  Future<void> _delete(VaultEntry e) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Remove from the vault?'),
        content: Text('"${e.title}" is removed from the vault. The document itself is not deleted, and the entry with its '
            'files is kept in the vault\'s _removed folder.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Remove')),
        ],
      ),
    );
    if (ok != true) return;
    try {
      await api.deleteVaultEntry(e.id!);
      reload();
    } on ApiException catch (x) {
      _snack(x.message);
    }
  }

  Future<void> _fileUnfiled() async {
    final o = _overview;
    if (o == null) return;
    final n = await showDialog<int>(
        context: context, builder: (_) => UnfiledDialog(api: api, overview: o, documents: widget.state.documents));
    if (n != null && n > 0) {
      _snack('Filed $n document${n == 1 ? '' : 's'} in the vault.');
      reload();
    }
  }

  Future<void> _excel() async {
    try {
      final bytes = await api.vaultIndexExcel();
      final where = await FilePicker.saveFile(
          dialogTitle: 'Save the vault index', fileName: 'documents_vault.xlsx', bytes: bytes, mimeType: _xlsxMime);
      if (where != null && mounted) _snack('Saved documents_vault.xlsx.');
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _addSub() async {
    final o = _overview;
    if (o == null) return;
    final ok = await showDialog<bool>(
        context: context, builder: (_) => SubcategoryDialog(api: api, overview: o, category: _category));
    if (ok == true) reload();
  }

  Future<void> _deleteSub(String cat, String sub) async {
    try {
      await api.deleteVaultSubcategory(cat, sub);
      _select(cat, null);
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final o = _overview;
    if (o == null) {
      return Center(
        child: _error == null
            ? const CircularProgressIndicator()
            : Column(mainAxisSize: MainAxisSize.min, children: [
                Text(_error!),
                const SizedBox(height: 12),
                FilledButton(onPressed: reload, child: const Text('Try again')),
              ]),
      );
    }
    final wide = MediaQuery.sizeOf(context).width >= 1100;
    final header = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Text('Documents vault', style: t.textTheme.headlineSmall),
      const SizedBox(height: 4),
      Text('Every paper filed by category and subcategory, with its key topics and how and when it is used. '
          'Set a valid-until date on papers that expire, and the vault shows them when they are due.',
          style: t.textTheme.bodyMedium),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SizedBox(
          width: 320,
          child: TextField(
            key: const Key('vaultSearch'),
            decoration: const InputDecoration(
                hintText: 'Search titles, topics, notes and document text', isDense: true,
                prefixIcon: Icon(Icons.search_rounded)),
            onChanged: (v) {
              _query = v;
              _debounce?.cancel();
              _debounce = Timer(const Duration(milliseconds: 350), reload);
            },
          ),
        ),
        FilledButton.icon(
          key: const Key('vaultNew'),
          onPressed: () => _edit(),
          icon: const Icon(Icons.add_rounded),
          label: const Text('New entry'),
        ),
        FilledButton.tonalIcon(
          key: const Key('vaultFileAll'),
          onPressed: o.unfiled == 0 ? null : _fileUnfiled,
          icon: const Icon(Icons.auto_awesome_rounded),
          label: Text(o.unfiled == 0 ? 'All documents filed' : 'File my documents (${o.unfiled})'),
        ),
        OutlinedButton.icon(onPressed: o.entries == 0 ? null : _excel, icon: const Icon(Icons.table_chart_outlined),
            label: const Text('Excel index')),
        if (_busy) const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
      ]),
    ]);
    final tree = _Tree(
      overview: o,
      category: _category,
      sub: _sub,
      dueOnly: _dueOnly,
      onSelect: _select,
      onAdd: _addSub,
      onDeleteSub: _deleteSub,
    );
    final sub = _category != null && _sub != null ? o.sub(_category!, _sub!) : null;
    final list = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (sub != null) ...[_Guidance(sub: sub), const SizedBox(height: 16)],
      if (_entries.isEmpty)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(32),
            child: Column(children: [
              Icon(Icons.inventory_2_outlined, size: 40, color: t.colorScheme.onSurfaceVariant),
              const SizedBox(height: 8),
              Text(_query.isNotEmpty
                  ? 'Nothing in the vault matches "$_query".'
                  : _dueOnly
                      ? 'No papers are expired or due in the next 30 days.'
                      : o.entries == 0
                          ? 'The vault is empty. Use "File my documents" to file your analysed documents in one go.'
                          : 'Nothing filed here yet.',
                  textAlign: TextAlign.center),
            ]),
          ),
        )
      else
        for (final e in _entries)
          _EntryCard(
            entry: e,
            path: o.label(e.category, e.subcategory),
            onEdit: () => _edit(e),
            onDelete: () => _delete(e),
            onFile: (f) => _saveFile(e, f),
            onAddFile: () => _addFile(e),
            onOpenDoc: e.documentId != null && !e.documentMissing ? () => widget.onOpenDoc(e.documentId!) : null,
          ),
    ]);
    if (wide) {
      return ListView(padding: const EdgeInsets.fromLTRB(24, 8, 24, 32), children: [
        header,
        const SizedBox(height: 16),
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(width: 320, child: tree),
          const SizedBox(width: 16),
          Expanded(child: list),
        ]),
      ]);
    }
    return ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 32), children: [
      header,
      const SizedBox(height: 16),
      tree,
      const SizedBox(height: 16),
      list,
    ]);
  }
}

class _Tree extends StatelessWidget {
  const _Tree({required this.overview, required this.category, required this.sub, required this.dueOnly,
      required this.onSelect, required this.onAdd, required this.onDeleteSub});
  final VaultOverview overview;
  final String? category, sub;
  final bool dueOnly;
  final void Function(String? cat, String? sub, {bool due}) onSelect;
  final VoidCallback onAdd;
  final void Function(String cat, String sub) onDeleteSub;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final o = overview;
    Widget count(int n) => Text('$n', style: t.textTheme.labelMedium?.copyWith(fontWeight: FontWeight.w700));
    return SectionCard(
      title: 'Categories',
      icon: Icons.account_tree_outlined,
      trailing: IconButton(
          tooltip: 'Add your own subcategory', onPressed: onAdd, icon: const Icon(Icons.create_new_folder_outlined)),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        ListTile(
          dense: true,
          selected: category == null && !dueOnly,
          leading: const Icon(Icons.all_inbox_rounded),
          title: const Text('All papers'),
          trailing: count(o.entries),
          onTap: () => onSelect(null, null),
        ),
        ListTile(
          key: const Key('vaultDue'),
          dense: true,
          selected: dueOnly,
          leading: Icon(Icons.event_busy_rounded, color: o.expired > 0 ? Brand.red : Brand.amber),
          title: const Text('Expired or due soon'),
          trailing: count(o.expired + o.dueSoon),
          onTap: () => onSelect(null, null, due: true),
        ),
        const Divider(),
        for (final c in o.categories)
          ExpansionTile(
            key: ValueKey('vault-${c.id}-${c.id == category}'),
            dense: true,
            initiallyExpanded: c.id == category,
            tilePadding: const EdgeInsets.symmetric(horizontal: 8),
            title: InkWell(
              onTap: () => onSelect(c.id, null),
              child: Text(c.name,
                  style: TextStyle(fontWeight: c.id == category && sub == null ? FontWeight.w700 : FontWeight.w500)),
            ),
            subtitle: c.nameBn.isEmpty ? null : Text(c.nameBn, style: t.textTheme.bodySmall),
            trailing: count(c.count),
            children: [
              for (final s in c.subcategories)
                ListTile(
                  dense: true,
                  selected: c.id == category && s.id == sub,
                  contentPadding: const EdgeInsets.only(left: 24, right: 8),
                  title: Text(s.name),
                  subtitle: s.nameBn.isEmpty ? null : Text(s.nameBn),
                  trailing: Row(mainAxisSize: MainAxisSize.min, children: [
                    if (!s.builtin && s.count == 0)
                      IconButton(
                        tooltip: 'Delete this subcategory',
                        visualDensity: VisualDensity.compact,
                        onPressed: () => onDeleteSub(c.id, s.id),
                        icon: const Icon(Icons.delete_outline, size: 18),
                      ),
                    count(s.count),
                  ]),
                  onTap: () => onSelect(c.id, s.id),
                ),
            ],
          ),
      ]),
    );
  }
}

class _Guidance extends StatelessWidget {
  const _Guidance({required this.sub});
  final VaultSubcategory sub;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    Widget block(IconData icon, String title, String text) => Padding(
          padding: const EdgeInsets.only(top: 10),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(icon, size: 18, color: t.colorScheme.primary),
            const SizedBox(width: 8),
            Expanded(child: Text.rich(TextSpan(children: [
              TextSpan(text: '$title  ', style: const TextStyle(fontWeight: FontWeight.w700)),
              TextSpan(text: text),
            ]))),
          ]),
        );
    return SectionCard(
      title: sub.nameBn.isEmpty ? sub.name : '${sub.name}  ·  ${sub.nameBn}',
      icon: Icons.menu_book_rounded,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (sub.topics.isNotEmpty)
          Wrap(spacing: 6, runSpacing: 6, children: [
            for (final x in sub.topics) Pill(x, color: Brand.blue, icon: Icons.label_outline_rounded),
          ]),
        if (sub.how.isNotEmpty) block(Icons.build_circle_outlined, 'How to use', sub.how),
        if (sub.when.isNotEmpty) block(Icons.schedule_rounded, 'When it is needed', sub.when),
      ]),
    );
  }
}

class _EntryCard extends StatelessWidget {
  const _EntryCard({required this.entry, required this.path, required this.onEdit, required this.onDelete,
      this.onOpenDoc, required this.onFile, required this.onAddFile});
  final void Function(VaultFile) onFile;
  final VoidCallback onAddFile;
  final VaultEntry entry;
  final String path;
  final VoidCallback onEdit, onDelete;
  final VoidCallback? onOpenDoc;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final e = entry;
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: InkWell(
        borderRadius: BorderRadius.circular(16),
        onTap: onEdit,
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text(e.title, style: t.textTheme.titleMedium)),
              if (onOpenDoc != null)
                IconButton(tooltip: 'Open the document', onPressed: onOpenDoc, icon: const Icon(Icons.open_in_new)),
              IconButton(tooltip: 'Keep a file with this entry', onPressed: onAddFile,
                  icon: const Icon(Icons.attach_file_rounded)),
              IconButton(tooltip: 'Edit', onPressed: onEdit, icon: const Icon(Icons.edit_outlined)),
              IconButton(tooltip: 'Remove from the vault', onPressed: onDelete, icon: const Icon(Icons.delete_outline)),
            ]),
            Wrap(spacing: 6, runSpacing: 6, children: [
              Pill(path, color: Brand.navy, icon: Icons.folder_outlined),
              if (e.due == 'expired' && e.validUntil != null)
                Pill('Expired ${_date(e.validUntil!)}', color: Brand.red, icon: Icons.event_busy_rounded),
              if (e.due == 'due_soon' && e.validUntil != null)
                Pill('Due ${_date(e.validUntil!)}', color: Brand.amber, icon: Icons.event_rounded),
              if (e.due == null && e.validUntil != null)
                Pill('Valid until ${_date(e.validUntil!)}', color: Brand.green, icon: Icons.event_available_rounded),
              if (e.documentFilename != null)
                Pill(e.documentFilename!, color: Brand.slate, icon: Icons.description_outlined),
              if (e.documentMissing) const Pill('Document deleted', color: Brand.red, icon: Icons.link_off_rounded),
              if (e.matchIn == 'document')
                const Pill('Found in the document text', color: Brand.violet, icon: Icons.search_rounded),
              for (final g in e.tags) Pill('#$g', color: Brand.teal),
            ]),
            if (e.topics.isNotEmpty) ...[
              const SizedBox(height: 10),
              Text('Key topics: ${e.topics.join(' · ')}', style: t.textTheme.bodyMedium),
            ],
            if (e.howToUse.isNotEmpty) ...[
              const SizedBox(height: 6),
              Text('How: ${e.howToUse}', maxLines: 2, overflow: TextOverflow.ellipsis, style: t.textTheme.bodySmall),
            ],
            if (e.whenToUse.isNotEmpty)
              Text('When: ${e.whenToUse}', maxLines: 2, overflow: TextOverflow.ellipsis, style: t.textTheme.bodySmall),
            if (e.files.isNotEmpty) ...[
              const SizedBox(height: 8),
              Wrap(spacing: 6, runSpacing: 6, children: [
                for (final f in e.files)
                  ActionChip(
                    avatar: const Icon(Icons.description_outlined, size: 16),
                    label: Text(f.name),
                    tooltip: 'Save a copy (computer or Google Drive)',
                    onPressed: () => onFile(f),
                  ),
              ]),
            ],
          ]),
        ),
      ),
    );
  }
}

/// Add or edit one vault entry. "Suggest" reads the chosen document and proposes where it belongs.
class VaultEntryEditor extends StatefulWidget {
  const VaultEntryEditor({super.key, required this.api, required this.overview, required this.documents,
      required this.entry});
  final ApiClient api;
  final VaultOverview overview;
  final List<DocSummary> documents;
  final VaultEntry entry;

  @override
  State<VaultEntryEditor> createState() => _VaultEntryEditorState();
}

class _VaultEntryEditorState extends State<VaultEntryEditor> {
  late final VaultEntry e = widget.entry;
  late final _title = TextEditingController(text: e.title);
  late final _topics = TextEditingController(text: e.topics.join(', '));
  late final _how = TextEditingController(text: e.howToUse);
  late final _when = TextEditingController(text: e.whenToUse);
  late final _notes = TextEditingController(text: e.notes);
  late final _tags = TextEditingController(text: e.tags.join(', '));
  late String _cat = e.category;
  late String _sub = e.subcategory;
  late String? _doc = e.documentId;
  late DateTime? _valid = e.validUntil;
  String? _why, _error;
  bool _busy = false;

  @override
  void dispose() {
    for (final c in [_title, _topics, _how, _when, _notes, _tags]) {
      c.dispose();
    }
    super.dispose();
  }

  void _useGuidance() {
    final s = widget.overview.sub(_cat, _sub);
    if (s == null) return;
    setState(() {
      if (_topics.text.trim().isEmpty) _topics.text = s.topics.join(', ');
      if (_how.text.trim().isEmpty) _how.text = s.how;
      if (_when.text.trim().isEmpty) _when.text = s.when;
      if (_title.text.trim().isEmpty) _title.text = s.name;
    });
  }

  Future<void> _suggest() async {
    final d = _doc;
    if (d == null) return;
    setState(() => _busy = true);
    try {
      final s = await widget.api.vaultSuggest(d);
      if (!mounted) return;
      setState(() {
        _cat = s.draft.category;
        _sub = s.draft.subcategory;
        _title.text = s.draft.title;
        _topics.text = s.draft.topics.join(', ');
        _how.text = s.draft.howToUse;
        _when.text = s.draft.whenToUse;
        _why = s.subcategoryName == null
            ? 'No known paper type was recognised in this document; choose the category yourself.'
            : '${s.strength == 'strong' ? 'Looks like' : 'Might be'} ${s.subcategoryName}, because the document says: '
                '${s.matchedWords.take(4).map((w) => '"$w"').join(', ')}.';
      });
    } on ApiException catch (x) {
      setState(() => _error = x.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save() async {
    e
      ..title = _title.text.trim()
      ..category = _cat
      ..subcategory = _sub
      ..documentId = _doc
      ..topics = _split(_topics.text)
      ..howToUse = _how.text.trim()
      ..whenToUse = _when.text.trim()
      ..notes = _notes.text.trim()
      ..tags = _split(_tags.text)
      ..validUntil = _valid;
    setState(() => _busy = true);
    try {
      await widget.api.saveVaultEntry(e);
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (x) {
      if (mounted) setState(() => _error = x.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final d = await showDatePicker(
        context: context,
        initialDate: _valid ?? now.add(const Duration(days: 365)),
        firstDate: DateTime(now.year - 30),
        lastDate: DateTime(now.year + 50));
    if (d != null) setState(() => _valid = d);
  }

  @override
  Widget build(BuildContext context) {
    final o = widget.overview;
    final cat = o.category(_cat) ?? o.categories.last;
    final subs = cat.subcategories;
    if (!subs.any((s) => s.id == _sub)) _sub = subs.first.id;
    final docs = widget.documents;
    final docKnown = _doc == null || docs.any((d) => d.documentId == _doc);
    InputDecoration dec(String label, [String? hint]) => InputDecoration(labelText: label, hintText: hint, isDense: true);
    return AlertDialog(
      title: Text(e.id == null ? 'New vault entry' : 'Edit vault entry'),
      content: SizedBox(
        width: 620,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Row(children: [
              Expanded(
                child: DropdownButtonFormField<String?>(
                  key: const Key('vaultDoc'),
                  initialValue: docKnown ? _doc : null,
                  isExpanded: true,
                  decoration: dec('Document (optional)'),
                  items: [
                    const DropdownMenuItem(value: null, child: Text('No document: a note on its own')),
                    for (final d in docs)
                      DropdownMenuItem(value: d.documentId, child: Text(d.filename, overflow: TextOverflow.ellipsis)),
                  ],
                  onChanged: (v) => setState(() => _doc = v),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton.tonalIcon(
                key: const Key('vaultSuggest'),
                onPressed: _doc == null || _busy ? null : _suggest,
                icon: const Icon(Icons.auto_awesome_rounded),
                label: const Text('Suggest'),
              ),
            ]),
            if (_why != null)
              Padding(padding: const EdgeInsets.only(top: 6), child: Text(_why!, style: Theme.of(context).textTheme.bodySmall)),
            const SizedBox(height: 12),
            Row(children: [
              Expanded(
                child: DropdownButtonFormField<String>(
                  key: ValueKey('cat-$_cat'),
                  initialValue: cat.id,
                  isExpanded: true,
                  decoration: dec('Category'),
                  items: [for (final c in o.categories) DropdownMenuItem(value: c.id, child: Text(c.name))],
                  onChanged: (v) => setState(() {
                    _cat = v!;
                    _sub = o.category(v)!.subcategories.first.id;
                  }),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: DropdownButtonFormField<String>(
                  key: ValueKey('sub-$_cat-$_sub'),
                  initialValue: _sub,
                  isExpanded: true,
                  decoration: dec('Subcategory'),
                  items: [for (final s in subs) DropdownMenuItem(value: s.id, child: Text(s.name))],
                  onChanged: (v) => setState(() => _sub = v!),
                ),
              ),
            ]),
            Align(
              alignment: Alignment.centerRight,
              child: TextButton.icon(
                  onPressed: _useGuidance,
                  icon: const Icon(Icons.menu_book_outlined, size: 18),
                  label: const Text('Fill empty boxes from the guidance')),
            ),
            TextField(key: const Key('vaultTitle'), controller: _title, decoration: dec('Title', 'e.g. NID - Karim Hasan')),
            const SizedBox(height: 10),
            TextField(controller: _topics, decoration: dec('Key topics', 'separate with commas')),
            const SizedBox(height: 10),
            TextField(controller: _how, minLines: 2, maxLines: 5, decoration: dec('How to use')),
            const SizedBox(height: 10),
            TextField(controller: _when, minLines: 2, maxLines: 5, decoration: dec('When it is needed')),
            const SizedBox(height: 10),
            TextField(controller: _notes, minLines: 2, maxLines: 6, decoration: dec('Notes')),
            const SizedBox(height: 10),
            TextField(controller: _tags, decoration: dec('Tags', 'e.g. customer name, branch, file number')),
            const SizedBox(height: 10),
            Row(children: [
              const Icon(Icons.event_outlined, size: 20),
              const SizedBox(width: 8),
              Expanded(child: Text(_valid == null ? 'No valid-until date' : 'Valid until ${_date(_valid!)}')),
              TextButton(onPressed: _pickDate, child: Text(_valid == null ? 'Set date' : 'Change')),
              if (_valid != null) TextButton(onPressed: () => setState(() => _valid = null), child: const Text('Clear')),
            ]),
            if (_error != null)
              Padding(padding: const EdgeInsets.only(top: 8), child: Text(_error!, style: const TextStyle(color: Brand.red))),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
        FilledButton(key: const Key('vaultSave'), onPressed: _busy ? null : _save, child: const Text('Save')),
      ],
    );
  }
}

/// Analysed documents that are not in the vault yet, each with where it probably belongs and why.
class UnfiledDialog extends StatefulWidget {
  const UnfiledDialog({super.key, required this.api, required this.overview, required this.documents});
  final ApiClient api;
  final VaultOverview overview;
  final List<DocSummary> documents;

  @override
  State<UnfiledDialog> createState() => _UnfiledDialogState();
}

class _UnfiledDialogState extends State<UnfiledDialog> {
  List<VaultSuggestion>? _items;
  final Set<String> _on = {};
  String? _error;
  bool _busy = false;
  int _filed = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final items = await widget.api.vaultUnfiled();
      if (!mounted) return;
      setState(() {
        _items = items;
        _on
          ..clear()
          ..addAll(items.where((s) => s.strength == 'strong').map((s) => s.documentId)); // only sure ones
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  Future<void> _edit(VaultSuggestion s) async {
    final saved = await showDialog<bool>(
        context: context,
        builder: (_) => VaultEntryEditor(
            api: widget.api,
            overview: widget.overview,
            documents: widget.documents.where((d) => d.status == 'completed').toList(),
            entry: s.draft));
    if (saved == true && mounted) {
      setState(() {
        _filed++;
        _items!.remove(s);
        _on.remove(s.documentId);
      });
    }
  }

  Future<void> _fileSelected() async {
    setState(() => _busy = true);
    try {
      for (final s in [...?_items]) {
        if (!_on.contains(s.documentId)) continue;
        await widget.api.saveVaultEntry(s.draft);
        _filed++;
      }
      if (mounted) Navigator.pop(context, _filed);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final items = _items;
    return AlertDialog(
      title: const Text('File my documents'),
      content: SizedBox(
        width: 680,
        child: items == null
            ? Center(
                heightFactor: 3,
                child: _error == null ? const CircularProgressIndicator() : Text(_error!))
            : items.isEmpty
                ? const Text('Every analysed document is already in the vault.')
                : Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                    Text('The suggestion comes from words read on each document. Sure ones are ticked; tick the others '
                        'if they are right, or press Edit to change them before filing.', style: t.textTheme.bodySmall),
                    const SizedBox(height: 8),
                    Flexible(
                      child: ListView(shrinkWrap: true, children: [
                        for (final s in items)
                          CheckboxListTile(
                            controlAffinity: ListTileControlAffinity.leading,
                            value: _on.contains(s.documentId),
                            onChanged: (v) => setState(() => v == true ? _on.add(s.documentId) : _on.remove(s.documentId)),
                            title: Text(s.filename, maxLines: 1, overflow: TextOverflow.ellipsis),
                            subtitle: Text(s.subcategoryName == null
                                ? 'Not recognised: goes to Other › General unless you edit it'
                                : '${s.categoryName} › ${s.subcategoryName}'
                                    '${s.strength == 'strong' ? '' : ' (possible)'} · '
                                    'read: ${s.matchedWords.take(3).map((w) => '"$w"').join(', ')}'),
                            secondary: TextButton(onPressed: () => _edit(s), child: const Text('Edit')),
                          ),
                      ]),
                    ),
                    if (_error != null) Text(_error!, style: const TextStyle(color: Brand.red)),
                  ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, _filed), child: const Text('Close')),
        FilledButton(
          key: const Key('vaultFileSelected'),
          onPressed: _busy || _on.isEmpty ? null : _fileSelected,
          child: Text('File ${_on.length} selected'),
        ),
      ],
    );
  }
}

/// Add your own subcategory, in an existing category or a new one.
class SubcategoryDialog extends StatefulWidget {
  const SubcategoryDialog({super.key, required this.api, required this.overview, this.category});
  final ApiClient api;
  final VaultOverview overview;
  final String? category;

  @override
  State<SubcategoryDialog> createState() => _SubcategoryDialogState();
}

class _SubcategoryDialogState extends State<SubcategoryDialog> {
  static const _newCat = '__new__';
  late String _cat = widget.category ?? widget.overview.categories.first.id;
  final _catName = TextEditingController();
  final _name = TextEditingController();
  final _topics = TextEditingController();
  final _how = TextEditingController();
  final _when = TextEditingController();
  String? _error;

  @override
  void dispose() {
    for (final c in [_catName, _name, _topics, _how, _when]) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _save() async {
    try {
      await widget.api.addVaultSubcategory(
        category: _cat == _newCat ? null : _cat,
        newCategoryName: _cat == _newCat ? _catName.text.trim() : null,
        name: _name.text.trim(),
        topics: _split(_topics.text),
        how: _how.text.trim(),
        when: _when.text.trim(),
      );
      if (mounted) Navigator.pop(context, true);
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    InputDecoration dec(String label, [String? hint]) => InputDecoration(labelText: label, hintText: hint, isDense: true);
    return AlertDialog(
      title: const Text('Add your own subcategory'),
      content: SizedBox(
        width: 520,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            DropdownButtonFormField<String>(
              initialValue: _cat,
              isExpanded: true,
              decoration: dec('Category'),
              items: [
                for (final c in widget.overview.categories) DropdownMenuItem(value: c.id, child: Text(c.name)),
                const DropdownMenuItem(value: _newCat, child: Text('A new category...')),
              ],
              onChanged: (v) => setState(() => _cat = v!),
            ),
            if (_cat == _newCat) ...[
              const SizedBox(height: 10),
              TextField(controller: _catName, decoration: dec('New category name', 'e.g. Staff files')),
            ],
            const SizedBox(height: 10),
            TextField(controller: _name, decoration: dec('Subcategory name', 'e.g. Import LC')),
            const SizedBox(height: 10),
            TextField(controller: _topics, decoration: dec('Key topics', 'separate with commas')),
            const SizedBox(height: 10),
            TextField(controller: _how, minLines: 2, maxLines: 4, decoration: dec('How to use')),
            const SizedBox(height: 10),
            TextField(controller: _when, minLines: 2, maxLines: 4, decoration: dec('When it is needed')),
            if (_error != null)
              Padding(padding: const EdgeInsets.only(top: 8), child: Text(_error!, style: const TextStyle(color: Brand.red))),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
        FilledButton(onPressed: _save, child: const Text('Add')),
      ],
    );
  }
}
