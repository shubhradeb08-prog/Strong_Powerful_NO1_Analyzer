import 'package:file_picker/file_picker.dart';
import 'package:material_ui/material_ui.dart';

import '../exports/export_service.dart';
import '../models/document_result.dart';
import '../providers/app_state.dart';
import '../services/api_client.dart';
import '../utils/format.dart';
import '../widgets/adjust_panel.dart';
import '../widgets/consent_dialog.dart';
import '../widgets/page_viewer.dart';
import '../widgets/region_panel.dart';
import 'ai_bridge_page.dart';
import 'process_dialog.dart';
import 'settings_screen.dart' show copyProblemReport;

class DocumentScreen extends StatefulWidget {
  const DocumentScreen({super.key, required this.api, required this.documentId, required this.state});
  final ApiClient api;
  final String documentId;
  final AppState state;

  @override
  State<DocumentScreen> createState() => _DocumentScreenState();
}

class _DocumentScreenState extends State<DocumentScreen> {
  DocumentResult? _doc;
  String? _error;
  int _page = 0;
  Region? _selected;
  bool _boxes = true;
  bool _cleaned = false;
  int _imageVersion = 0;
  NameSuggestion? _name;
  bool _nameAsked = false, _nameDismissed = false;
  int _sideTab = 1; // "To check"

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final d = await widget.api.result(widget.documentId);
      setState(() {
        _doc = d;
        _error = null;
        _imageVersion++;
        if (_page >= d.pages.length) _page = 0;
        if (_selected != null) {
          _selected = d.allRegions.where((r) => r.id == _selected!.id).firstOrNull;
        }
      });
      if (!_nameAsked && d.renamedFrom == null && d.status == 'completed') {
        _nameAsked = true;
        try {
          final n = await widget.api.suggestName(widget.documentId);
          if (mounted && n.name != d.filename) setState(() => _name = n);
        } on ApiException {
          // a name suggestion is optional
        }
      }
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
  }

  Future<void> _useName(String name) async {
    try {
      final stored = await widget.api.renameDocument(widget.documentId, name);
      _snack('Renamed to "$stored". The original file is kept as it was.');
      setState(() => _nameDismissed = true);
      await widget.state.refresh();
      await _load();
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _rename() async {
    NameSuggestion? n = _name;
    if (n == null) {
      try {
        n = await widget.api.suggestName(widget.documentId);
      } on ApiException {
        n = null;
      }
    }
    if (!mounted) return;
    final r = await showDialog<(String, bool)>(
        context: context, builder: (_) => RenameDialog(current: _doc!.filename, suggestion: n));
    if (r == null) return;
    await _useName(r.$1);
    if (r.$2 && mounted) {
      try {
        final bytes = await widget.api.originalFile(widget.documentId);
        await FilePicker.saveFile(dialogTitle: 'Save a renamed copy', fileName: _doc!.filename, bytes: bytes);
      } on ApiException catch (e) {
        _snack(e.message);
      }
    }
  }

  void _snack(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  Future<void> _save(Region r, String? text) async {
    try {
      await widget.api.correct(widget.documentId, r.id, text);
      _snack('Saved.');
      await _load();
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _setField(ExtractedField f, String? value) async {
    try {
      await widget.api.setFieldValue(widget.documentId, f.id, value: value);
      _snack(value == null ? 'Suggested spelling used.' : 'Saved.');
      await _load();
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  /// Reads the stored original again with this version (local readers only; nothing is uploaded).
  Future<void> _readAgain() async {
    try {
      final job = await widget.api.reprocess(widget.documentId);
      if (!mounted) return;
      await watchJobDialog(context, widget.api, widget.documentId, job, title: _doc!.filename);
      await _load();
      final n = _doc?.openSuggestions.length ?? 0;
      _snack('Read again with version ${widget.api.serviceVersion ?? ''}. '
          '${n == 0 ? 'No corrections to suggest.' : '$n suggested correction(s) under "To check".'} '
          'The earlier result is kept in the history.');
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _askAi() async {
    final changed = await Navigator.push<bool>(context, MaterialPageRoute(
        builder: (_) => AiBridgePage(api: widget.api, documentId: widget.documentId, filename: _doc!.filename,
            page: _page)));
    if (changed == true) {
      await _load();
      setState(() => _sideTab = 3);
      _snack('Saved. The values are in the Fields tab (marked "Checked"), in the Text tab and in exports. '
          'Reading again keeps them.');
    }
  }

  Future<void> _useAll(List<ExtractedField> fields, List<Region> lines) async {
    var done = 0;
    String? problem;
    for (final r in lines) {
      try {
        await widget.api.correct(widget.documentId, r.id, r.suggestion);
        done++;
      } on ApiException catch (e) {
        problem = e.message;
      }
    }
    for (final f in fields) {
      try {
        await widget.api.setFieldValue(widget.documentId, f.id);
        done++;
      } on ApiException catch (e) {
        problem = e.message;
      }
    }
    _snack(problem ?? '$done suggested correction(s) used. Check them against the card.');
    await _load();
  }

  Future<void> _export(ExportFormat f) async {
    try {
      final where = await exportDocument(widget.api, widget.documentId, _doc!.filename, f);
      if (where != null) _snack('Saved ${f.label}.');
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _cloudCheck() async {
    final cloud = widget.state.cloudReady.first;
    final local = widget.state.localOcr;
    if (!await confirmCloudUpload(context, cloud)) return;
    try {
      final job = await widget.api.reprocess(widget.documentId,
          providerIds: [if (local != null) local.id, cloud.id], allowCloud: true);
      if (!mounted) return;
      await watchJobDialog(context, widget.api, widget.documentId, job, title: _doc!.filename);
      await _load();
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _adjust() async {
    final adj = await showAdjustPanel(context, widget.api, widget.documentId, _page);
    if (adj == null || !mounted) return;
    try {
      final job = await widget.api.reprocess(widget.documentId, adjustments: adj);
      if (!mounted) return;
      await watchJobDialog(context, widget.api, widget.documentId, job, title: _doc!.filename);
      await _load();
      _snack('Read again with your adjustments. The earlier result is kept in the history.');
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _delete() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Delete this document?'),
        content: const Text('The original, page images and results are removed from the service.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Delete')),
        ],
      ),
    );
    if (ok != true) return;
    await widget.api.delete(widget.documentId);
    await widget.state.refresh();
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final d = _doc;
    if (d == null) {
      return Scaffold(
        appBar: AppBar(),
        body: Center(
          child: _error == null
              ? const CircularProgressIndicator()
              : ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 520),
                  child: Card(
                    child: Padding(
                      padding: const EdgeInsets.all(24),
                      child: Column(mainAxisSize: MainAxisSize.min, children: [
                        Icon(Icons.report_problem_outlined, size: 48, color: Theme.of(context).colorScheme.error),
                        const SizedBox(height: 12),
                        Text('This document could not be opened', style: Theme.of(context).textTheme.titleLarge),
                        const SizedBox(height: 8),
                        Text(_error!, textAlign: TextAlign.center),
                        const SizedBox(height: 20),
                        Wrap(spacing: 8, runSpacing: 8, alignment: WrapAlignment.center, children: [
                          FilledButton.icon(
                            onPressed: () {
                              setState(() => _error = null);
                              _load();
                            },
                            icon: const Icon(Icons.refresh),
                            label: const Text('Try again'),
                          ),
                          OutlinedButton.icon(
                            onPressed: () => copyProblemReport(context, widget.state),
                            icon: const Icon(Icons.bug_report_outlined),
                            label: const Text('Copy problem report'),
                          ),
                        ]),
                      ]),
                    ),
                  ),
                ),
        ),
      );
    }
    final canCloud = widget.state.cloudReady.isNotEmpty && !d.isWord;
    return Scaffold(
      appBar: AppBar(
        title: Text(d.filename, overflow: TextOverflow.ellipsis),
        actions: [
          if (d.pages.any((p) => p.hasImage))
            TextButton.icon(
                key: const Key('adjustButton'),
                onPressed: _adjust,
                icon: const Icon(Icons.tune),
                label: const Text('Adjust image')),
          if (d.pages.any((p) => p.hasImage))
            TextButton.icon(
                key: const Key('readAgainButton'),
                onPressed: _readAgain,
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('Read again')),
          if (d.pages.any((p) => p.hasImage))
            TextButton.icon(
                key: const Key('askAiButton'),
                onPressed: _askAi,
                icon: const Icon(Icons.forum_outlined),
                label: const Text('Ask an AI')),
          if (canCloud)
            TextButton.icon(onPressed: _cloudCheck, icon: const Icon(Icons.cloud_sync_outlined),
                label: const Text('Cloud check')),
          IconButton(
              key: const Key('renameButton'),
              tooltip: 'Rename from its contents',
              onPressed: _rename,
              icon: const Icon(Icons.drive_file_rename_outline)),
          PopupMenuButton<ExportFormat>(
            tooltip: 'Export',
            icon: const Icon(Icons.download_outlined),
            onSelected: _export,
            itemBuilder: (_) => [
              for (final f in exportFormats)
                if (!(d.isWord && f.id == 'pdf')) PopupMenuItem(value: f, child: Text(f.label)),
            ],
          ),
          IconButton(tooltip: 'Delete', onPressed: _delete, icon: const Icon(Icons.delete_outline)),
        ],
      ),
      body: LayoutBuilder(builder: (context, c) {
        final wide = c.maxWidth >= 900;
        final side = _SidePanel(
          doc: d,
          selected: _selected,
          onSelect: _select,
          onSave: _save,
          onSetField: _setField,
          onUseAll: _useAll,
          initialTab: _sideTab,
        );
        final viewer = _viewer(d);
        final svc = widget.api.serviceVersion;
        final old = !d.isWord && d.pages.any((p) => p.hasImage) && svc != null && d.readBy != svc;
        final oldBanner = old
            ? _OldReadBanner(readBy: d.readBy, now: svc, refreshed: d.fieldsRefreshed, onReadAgain: _readAgain)
            : null;
        final banner = _name != null && !_nameDismissed && d.renamedFrom == null
            ? _NameBanner(
                suggestion: _name!,
                onUse: () => _useName(_name!.name),
                onEdit: _rename,
                onDismiss: () => setState(() => _nameDismissed = true))
            : null;
        Widget body;
        if (wide) {
          body = Row(children: [
            Expanded(child: viewer),
            const VerticalDivider(width: 1),
            SizedBox(width: 440, child: side),
          ]);
        } else {
          body = DefaultTabController(
            length: 2,
            child: Column(children: [
              const TabBar(tabs: [Tab(text: 'Page'), Tab(text: 'Details')]),
              Expanded(child: TabBarView(children: [viewer, side])),
            ]),
          );
        }
        return Column(children: [?oldBanner, ?banner, Expanded(child: body)]);
      }),
    );
  }

  void _select(Region r) => setState(() {
        _selected = r;
        _page = r.pageIndex;
      });

  Widget _viewer(DocumentResult d) {
    if (d.pages.isEmpty) return const Center(child: Text('No pages.'));
    final page = d.pages[_page];
    return Column(children: [
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
        child: Row(children: [
          IconButton(onPressed: _page > 0 ? () => setState(() => _page--) : null, icon: const Icon(Icons.chevron_left)),
          Text('Page ${_page + 1} of ${d.pages.length}'),
          IconButton(
              onPressed: _page < d.pages.length - 1 ? () => setState(() => _page++) : null,
              icon: const Icon(Icons.chevron_right)),
          const Spacer(),
          if (page.hasEnhanced) ...[
            SegmentedButton<bool>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: false, label: Text('Original')),
                ButtonSegment(value: true, label: Text('Cleaned')),
              ],
              selected: {_cleaned},
              onSelectionChanged: (s) => setState(() => _cleaned = s.first),
            ),
            const SizedBox(width: 12),
          ],
          const _Legend(),
          const SizedBox(width: 12),
          FilterChip(label: const Text('Boxes'), selected: _boxes, onSelected: (v) => setState(() => _boxes = v)),
        ]),
      ),
      Expanded(
        child: Container(
          color: Theme.of(context).colorScheme.surfaceContainerHighest,
          padding: const EdgeInsets.all(12),
          child: page.hasImage
              ? PageViewer(
                  imageUrl: '${widget.api.pageImageUrl(d.documentId, page.index, enhanced: _cleaned && page.hasEnhanced)}'
                      '${_cleaned && page.hasEnhanced ? '&' : '?'}v=$_imageVersion',
                  page: page,
                  selectedId: _selected?.id,
                  onSelect: _select,
                  showBoxes: _boxes,
                  suggestions: {
                    for (final f in d.openSuggestions)
                      if (f.valueRegionId != null) f.valueRegionId!: f.suggestion!,
                  },
                )
              : _TextOnlyPage(page: page, onSelect: _select, selectedId: _selected?.id),
        ),
      ),
    ]);
  }
}

class _Legend extends StatelessWidget {
  const _Legend();
  @override
  Widget build(BuildContext context) {
    Widget dot(Color c, String t) => Padding(
          padding: const EdgeInsets.only(right: 10),
          child: Row(mainAxisSize: MainAxisSize.min, children: [
            Container(width: 10, height: 10, color: c),
            const SizedBox(width: 4),
            Text(t, style: const TextStyle(fontSize: 12)),
          ]),
        );
    return Wrap(children: [
      dot(tierColor(Tier.high), 'High'),
      dot(tierColor(Tier.medium), 'Medium'),
      dot(tierColor(Tier.low), 'Low'),
      dot(tierColor(Tier.unknown), 'Not read'),
      dot(const Color(0xFF1565C0), 'Checked'),
    ]);
  }
}

class _TextOnlyPage extends StatelessWidget {
  const _TextOnlyPage({required this.page, required this.onSelect, required this.selectedId});
  final PageResult page;
  final ValueChanged<Region> onSelect;
  final String? selectedId;
  @override
  Widget build(BuildContext context) {
    return Card(
      child: ListView(padding: const EdgeInsets.all(24), children: [
        for (final r in page.ordered)
          InkWell(
            onTap: () => onSelect(r),
            child: Container(
              color: r.id == selectedId ? Theme.of(context).colorScheme.primaryContainer : null,
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Text(r.text ?? '[not read]',
                  style: r.blockKind == 'heading' ? Theme.of(context).textTheme.titleMedium : null),
            ),
          ),
      ]),
    );
  }
}

class _SidePanel extends StatelessWidget {
  const _SidePanel({required this.doc, required this.selected, required this.onSelect, required this.onSave,
      required this.onSetField, required this.onUseAll, this.initialTab = 1});
  final int initialTab;
  final Future<void> Function(ExtractedField, String?) onSetField;
  final Future<void> Function(List<ExtractedField>, List<Region>) onUseAll;
  final DocumentResult doc;
  final Region? selected;
  final ValueChanged<Region> onSelect;
  final Future<void> Function(Region, String?) onSave;

  @override
  Widget build(BuildContext context) {
    final review = doc.allRegions.where((r) => r.needsReview && r.type != 'image').toList()
      ..sort((a, b) => (a.reviewRank ?? 1 << 30).compareTo(b.reviewRank ?? 1 << 30));
    final issues = [...doc.errors, ...doc.warnings, for (final p in doc.pages) ...p.issues];
    final open = doc.openSuggestions;
    final lines = doc.openLineSuggestions;
    final byRegion = {for (final f in open) if (f.valueRegionId != null) f.valueRegionId!: f};
    final selField = selected == null ? null : byRegion[selected!.id];
    return DefaultTabController(
      key: ValueKey('sideTab$initialTab'),
      length: 5,
      initialIndex: initialTab,
      child: Column(children: [
        TabBar(isScrollable: true, tabAlignment: TabAlignment.start, tabs: [
          const Tab(text: 'Selected'),
          Tab(text: 'To check (${review.length})'),
          const Tab(text: 'Text'),
          Tab(text: 'Fields (${doc.fields.length})'),
          Tab(text: 'Problems (${issues.length})'),
        ]),
        Expanded(
          child: TabBarView(children: [
            selected == null
                ? const Center(child: Padding(
                    padding: EdgeInsets.all(24),
                    child: Text('Tap a box on the page, or pick an item under "To check".', textAlign: TextAlign.center),
                  ))
                : Column(children: [
                    if (selField != null)
                      Padding(
                        padding: const EdgeInsets.fromLTRB(12, 12, 12, 0),
                        child: _SuggestionRow(field: selField, onUse: () => onSetField(selField, null)),
                      ),
                    Expanded(child: RegionPanel(key: ValueKey(selected!.id), region: selected!,
                        onSave: (t) => onSave(selected!, t))),
                  ]),
            _RegionList(
              regions: review,
              onSelect: onSelect,
              empty: 'Nothing left to check.',
              suggestions: byRegion,
              onUse: (f) => onSetField(f, null),
              onUseLine: (r) => onSave(r, r.suggestion),
              header: open.isEmpty && lines.isEmpty
                  ? null
                  : _SuggestionsCard(fields: open, lines: lines, onUse: (f) => onSetField(f, null),
                      onUseLine: (r) => onSave(r, r.suggestion), onUseAll: () => onUseAll(open, lines)),
            ),
            _FullText(doc: doc, onSelect: onSelect),
            _Fields(fields: doc.fields, onSet: onSetField),
            _Issues(issues: issues, doc: doc),
          ]),
        ),
      ]),
    );
  }
}

class _RegionList extends StatelessWidget {
  const _RegionList({required this.regions, required this.onSelect, required this.empty,
      this.suggestions = const {}, this.onUse, this.onUseLine, this.header});
  final List<Region> regions;
  final ValueChanged<Region> onSelect;
  final String empty;
  final Map<String, ExtractedField> suggestions;
  final void Function(ExtractedField)? onUse;
  final void Function(Region)? onUseLine;
  final Widget? header;
  @override
  Widget build(BuildContext context) {
    if (regions.isEmpty && header == null) return Center(child: Text(empty));
    final t = Theme.of(context);
    return ListView.separated(
      itemCount: regions.length + (header == null ? 0 : 1),
      separatorBuilder: (_, _) => const Divider(height: 1),
      itemBuilder: (_, i) {
        if (header != null) {
          if (i == 0) return header!;
          i--;
        }
        final r = regions[i];
        final f = suggestions[r.id];
        if (f == null && r.hasOpenSuggestion && onUseLine != null) {
          return ListTile(
            dense: true,
            leading: TierChip(r.tier, verified: r.humanVerified),
            title: Text(r.suggestion!, maxLines: 2, overflow: TextOverflow.ellipsis,
                style: TextStyle(fontWeight: FontWeight.w700, color: t.colorScheme.primary)),
            subtitle: Text('${r.suggestionKind} · read as "${r.text ?? ''}"', maxLines: 2, overflow: TextOverflow.ellipsis),
            trailing: FilledButton.tonal(key: Key('lineUse-${r.id}'), onPressed: () => onUseLine!(r), child: const Text('Use')),
            onTap: () => onSelect(r),
          );
        }
        return ListTile(
          dense: true,
          leading: TierChip(r.tier, verified: r.humanVerified),
          title: f == null
              ? Text(r.text ?? '[not read]', maxLines: 2, overflow: TextOverflow.ellipsis)
              : Text.rich(TextSpan(children: [
                  TextSpan(text: '${f.label}: ', style: const TextStyle(fontWeight: FontWeight.w600)),
                  TextSpan(text: f.suggestion, style: TextStyle(fontWeight: FontWeight.w700, color: t.colorScheme.primary)),
                ])),
          subtitle: Text(f == null
              ? 'Page ${r.pageIndex + 1} · ${uncertaintyLabel(r.uncertainty)}'
              : 'Suggested correction · read as "${r.text ?? ''}"'),
          trailing: f == null || onUse == null
              ? null
              : FilledButton.tonal(key: Key('listUse-${f.id}'), onPressed: () => onUse!(f), child: const Text('Use')),
          onTap: () => onSelect(r),
        );
      },
    );
  }
}

/// Top of "To check": the card's fields with a suggested correction, raw reading crossed out.
class _SuggestionsCard extends StatelessWidget {
  const _SuggestionsCard({required this.fields, required this.onUse, required this.onUseAll,
      this.lines = const [], this.onUseLine});
  final List<ExtractedField> fields;
  final List<Region> lines;
  final void Function(ExtractedField) onUse;
  final void Function(Region)? onUseLine;
  final VoidCallback onUseAll;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Container(
      key: const Key('suggestionsCard'),
      margin: const EdgeInsets.all(10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: t.colorScheme.secondary.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: t.colorScheme.secondary.withValues(alpha: 0.45)),
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Icon(Icons.auto_fix_high_rounded, color: t.colorScheme.secondary, size: 20),
          const SizedBox(width: 8),
          Expanded(child: Text('Suggested corrections (${fields.length + lines.length})', style: t.textTheme.titleSmall)),
          FilledButton(key: const Key('useAllSuggestions'), onPressed: onUseAll, child: const Text('Use all')),
        ]),
        const SizedBox(height: 4),
        Text('From the English name, the name list, the text printed on every NID card, address words and other '
            'readings of each line. Nothing changes until you press Use. Compare with the card.',
            style: t.textTheme.bodySmall),
        const SizedBox(height: 6),
        for (final f in fields) _SuggestionRow(field: f, onUse: () => onUse(f)),
        for (final r in lines)
          _SuggestionRow.line(region: r, onUse: onUseLine == null ? null : () => onUseLine!(r)),
      ]),
    );
  }
}

class _SuggestionRow extends StatelessWidget {
  const _SuggestionRow({required ExtractedField this.field, required this.onUse}) : region = null;
  const _SuggestionRow.line({required Region this.region, required this.onUse}) : field = null;
  final ExtractedField? field;
  final Region? region;
  final VoidCallback? onUse;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(children: [
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(field?.label ?? region!.suggestionKind, style: t.textTheme.labelMedium),
            Text(field?.suggestion ?? region!.suggestion!,
                style: t.textTheme.bodyLarge?.copyWith(fontWeight: FontWeight.w700)),
            Text('read as: ${field != null ? field!.value ?? '' : region!.text ?? ''}',
                style: t.textTheme.bodySmall?.copyWith(decoration: TextDecoration.lineThrough)),
          ]),
        ),
        const SizedBox(width: 8),
        FilledButton.tonal(key: Key('cardUse-${field?.id ?? region!.id}'), onPressed: onUse, child: const Text('Use')),
      ]),
    );
  }
}

class _FullText extends StatelessWidget {
  const _FullText({required this.doc, required this.onSelect});
  final DocumentResult doc;
  final ValueChanged<Region> onSelect;
  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ListView(padding: const EdgeInsets.all(12), children: [
      for (final p in doc.pages) ...[
        Padding(padding: const EdgeInsets.symmetric(vertical: 8), child: Text('Page ${p.index + 1}', style: theme.textTheme.labelLarge)),
        for (final r in p.ordered)
          if (r.type != 'image' && r.type != 'checkbox')
            InkWell(
              onTap: () => onSelect(r),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 3),
                child: Text(
                  r.text ?? '[not read]',
                  style: TextStyle(
                    backgroundColor: r.needsReview && r.text != null ? const Color(0x33F9A825) : null,
                    color: r.text == null ? theme.colorScheme.outline : null,
                    fontWeight: r.blockKind == 'heading' ? FontWeight.w600 : null,
                  ),
                ),
              ),
            ),
      ],
    ]);
  }
}

class _Fields extends StatelessWidget {
  const _Fields({required this.fields, required this.onSet});
  final List<ExtractedField> fields;
  final Future<void> Function(ExtractedField, String?) onSet;

  Future<void> _edit(BuildContext context, ExtractedField f) async {
    final c = TextEditingController(text: f.value ?? '');
    final v = await showDialog<String>(
      context: context,
      builder: (d) => AlertDialog(
        title: Text('Correct ${f.label}'),
        content: SizedBox(
          width: 420,
          child: TextField(controller: c, autofocus: true, decoration: const InputDecoration(labelText: 'Value')),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(d), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(d, c.text.trim()), child: const Text('Save')),
        ],
      ),
    );
    c.dispose();
    if (v != null && v.isNotEmpty && v != f.value) await onSet(f, v);
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    if (fields.isEmpty) return const Center(child: Text('No form fields found.'));
    return ListView.separated(
      itemCount: fields.length,
      separatorBuilder: (_, _) => const Divider(height: 1),
      itemBuilder: (_, i) {
        final f = fields[i];
        final warnings = f.warnings.where((w) => !w.startsWith('Suggested spelling')).toList();
        return ListTile(
          leading: Icon(
            f.valid == false ? Icons.error_outline : (f.valid == true ? Icons.check_circle_outline : Icons.remove),
            color: f.valid == false ? t.colorScheme.error : null,
          ),
          title: Row(children: [
            Flexible(child: Text(f.label)),
            if (f.humanVerified) ...[
              const SizedBox(width: 8),
              Container(
                key: Key('saved-${f.id}'),
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(color: const Color(0xFF1565C0), borderRadius: BorderRadius.circular(8)),
                child: const Text('Saved by you', style: TextStyle(color: Colors.white, fontSize: 11)),
              ),
            ],
          ]),
          subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(f.value ?? '(no value)', style: t.textTheme.bodyLarge),
            if (f.valueType == 'date' && f.displayValue != null && f.displayValue != f.value)
              Text('→ ${f.displayValue}', key: Key('dateShown-${f.id}'))
            else if (f.valueType != 'date' && f.normalizedValue != null && f.normalizedValue != f.value)
              Text('→ ${f.normalizedValue}'),
            for (final w in warnings) Text(w, style: t.textTheme.bodySmall),
            if (f.suggestion != null)
              Container(
                key: Key('suggestion-${f.id}'),
                margin: const EdgeInsets.only(top: 6),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: t.colorScheme.secondary.withValues(alpha: 0.12),
                  borderRadius: BorderRadius.circular(10),
                  border: Border.all(color: t.colorScheme.secondary.withValues(alpha: 0.4)),
                ),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text.rich(TextSpan(children: [
                    const TextSpan(text: 'Suggested: ', style: TextStyle(fontWeight: FontWeight.w600)),
                    TextSpan(text: f.suggestion, style: const TextStyle(fontWeight: FontWeight.w700)),
                  ])),
                  if (f.suggestionReason != null) Text(f.suggestionReason!, style: t.textTheme.bodySmall),
                  const SizedBox(height: 6),
                  Wrap(spacing: 8, children: [
                    FilledButton.tonal(
                      key: Key('useSuggestion-${f.id}'),
                      onPressed: () => onSet(f, null),
                      child: const Text('Use this spelling'),
                    ),
                    TextButton(onPressed: () => _edit(context, f), child: const Text('Type it myself')),
                  ]),
                ]),
              ),
          ]),
          trailing: Row(mainAxisSize: MainAxisSize.min, children: [
            IconButton(tooltip: 'Correct this value', onPressed: () => _edit(context, f), icon: const Icon(Icons.edit_outlined)),
            TierChip(f.tier, verified: f.humanVerified),
          ]),
        );
      },
    );
  }
}

class _Issues extends StatelessWidget {
  const _Issues({required this.issues, required this.doc});
  final List<Issue> issues;
  final DocumentResult doc;
  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return ListView(padding: const EdgeInsets.all(12), children: [
      Text('Status: ${doc.status}. Readers used: ${doc.providersUsed.isEmpty ? 'none' : doc.providersUsed.join(', ')}. '
          'Sent to cloud: ${doc.uploadedToCloud ? 'yes' : 'no'}.'),
      for (final p in doc.pages)
        if (p.enhancement.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text('Page ${p.index + 1} image cleaning: ${p.enhancement.join(', ')}.',
                style: theme.textTheme.bodySmall),
          ),
      const SizedBox(height: 8),
      if (issues.isEmpty) const Text('No problems found.'),
      for (final i in issues)
        ListTile(
          dense: true,
          leading: Icon(
            i.severity == 'error' ? Icons.error_outline : (i.severity == 'warning' ? Icons.warning_amber : Icons.info_outline),
            color: i.severity == 'error' ? theme.colorScheme.error : null,
          ),
          title: Text(i.message),
          subtitle: Text(i.pageIndex != null ? 'Page ${i.pageIndex! + 1} · ${i.code}' : i.code),
        ),
    ]);
  }
}


/// Shown when the document was read by an older version than the service now running.
class _OldReadBanner extends StatelessWidget {
  const _OldReadBanner({required this.readBy, required this.now, required this.refreshed, required this.onReadAgain});
  final String? readBy;
  final String now;
  final bool refreshed;
  final VoidCallback onReadAgain;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Material(
      key: const Key('oldReadBanner'),
      color: t.colorScheme.errorContainer,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
        child: Row(children: [
          Icon(Icons.history_rounded, color: t.colorScheme.onErrorContainer),
          const SizedBox(width: 12),
          Expanded(
            child: Text(
              'This was read by ${readBy == null ? 'an older version' : 'version $readBy'}; you now have $now. '
              '${refreshed ? 'The suggestions were updated, but ' : ''}reading it again with this version gives '
              'better results. Values you saved (typed, suggestions, Ask an AI) are kept, and so is the earlier result.',
              style: TextStyle(color: t.colorScheme.onErrorContainer),
            ),
          ),
          const SizedBox(width: 8),
          FilledButton.icon(
              key: const Key('bannerReadAgain'),
              onPressed: onReadAgain,
              icon: const Icon(Icons.refresh_rounded),
              label: const Text('Read again now')),
        ]),
      ),
    );
  }
}

/// "Suggested name" strip shown once after a document is read.
class _NameBanner extends StatelessWidget {
  const _NameBanner({required this.suggestion, required this.onUse, required this.onEdit, required this.onDismiss});
  final NameSuggestion suggestion;
  final VoidCallback onUse, onEdit, onDismiss;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Material(
      key: const Key('nameBanner'),
      color: t.colorScheme.surfaceContainerHigh,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
        child: Row(children: [
          Icon(Icons.drive_file_rename_outline, color: t.colorScheme.primary),
          const SizedBox(width: 12),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
              Text(suggestion.kind == 'circular' ? 'Suggested name (circular)' : 'Suggested name',
                  style: t.textTheme.labelMedium),
              SelectableText(suggestion.name, style: t.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w600)),
              if (suggestion.why.isNotEmpty)
                Text(suggestion.why.join(' '), style: t.textTheme.bodySmall, maxLines: 2, overflow: TextOverflow.ellipsis),
            ]),
          ),
          const SizedBox(width: 8),
          FilledButton(key: const Key('useNameButton'), onPressed: onUse, child: const Text('Use this name')),
          const SizedBox(width: 6),
          OutlinedButton(onPressed: onEdit, child: const Text('Edit')),
          IconButton(tooltip: 'Not now', onPressed: onDismiss, icon: const Icon(Icons.close)),
        ]),
      ),
    );
  }
}

/// Edit the suggested name; optionally also save a renamed copy of the original file.
class RenameDialog extends StatefulWidget {
  const RenameDialog({super.key, required this.current, this.suggestion});
  final String current;
  final NameSuggestion? suggestion;

  @override
  State<RenameDialog> createState() => _RenameDialogState();
}

class _RenameDialogState extends State<RenameDialog> {
  late final TextEditingController _c = TextEditingController(text: widget.suggestion?.name ?? widget.current);
  bool _copy = false;

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final s = widget.suggestion;
    return AlertDialog(
      title: const Text('Rename document'),
      content: SizedBox(
        width: 560,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Now: ${widget.current}', style: t.textTheme.bodySmall),
          const SizedBox(height: 8),
          TextField(key: const Key('renameField'), controller: _c, autofocus: true, maxLines: 2, minLines: 1),
          if (s != null && s.why.isNotEmpty) ...[
            const SizedBox(height: 10),
            Text('Why this name', style: t.textTheme.labelMedium),
            for (final w in s.why) Text('• $w', style: t.textTheme.bodySmall),
          ],
          const SizedBox(height: 6),
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            value: _copy,
            onChanged: (v) => setState(() => _copy = v ?? false),
            title: const Text('Also save a copy of the original file with this name'),
            subtitle: const Text('Your original file stays where it is, unchanged.'),
          ),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
        FilledButton(
            onPressed: _c.text.trim().isEmpty ? null : () => Navigator.pop(context, (_c.text.trim(), _copy)),
            child: const Text('Rename')),
      ],
    );
  }
}
