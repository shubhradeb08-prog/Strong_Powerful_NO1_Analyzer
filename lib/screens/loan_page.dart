import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../models/loan.dart';
import '../providers/app_state.dart';
import '../services/api_client.dart';
import '../theme/app_theme.dart';
import '../widgets/dashboard_widgets.dart';
import '../models/vault.dart';
import '../widgets/save_output.dart';

const _xlsxMime = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const _docxMime = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document';

/// Loan and bank tools: check a loan file against a template (found, missing, different between
/// documents, amount in words), fill the bank's own Word/Excel format, and export many documents to Excel.
class LoanPage extends StatefulWidget {
  const LoanPage({super.key, required this.state, required this.onOpenDoc});
  final AppState state;
  final void Function(String docId) onOpenDoc;

  @override
  State<LoanPage> createState() => LoanPageState();
}

class LoanPageState extends State<LoanPage> {
  ApiClient get api => widget.state.api;
  LoanTemplates? _templates;
  String _templateId = 'loan_file';
  final Set<String> selected = {};
  LoanCheck? _check;
  String? _error;
  bool _busy = false;
  String _filter = '';
  Timer? _debounce;
  int _seq = 0;

  @override
  void initState() {
    super.initState();
    _loadTemplates();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  void _snack(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  Future<void> _loadTemplates() async {
    try {
      final t = await api.loanTemplates();
      if (!mounted) return;
      setState(() {
        _templates = t;
        if (!t.templates.any((x) => x.id == _templateId) && t.templates.isNotEmpty) _templateId = t.templates.first.id;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    }
  }

  void _changed() {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 300), runCheck);
    setState(() {});
  }

  Future<void> runCheck() async {
    final seq = ++_seq;
    if (selected.isEmpty) {
      setState(() => _check = null);
      return;
    }
    setState(() => _busy = true);
    try {
      final c = await api.loanCheck(selected.toList(), _templateId);
      if (mounted && seq == _seq) setState(() => _check = c);
    } on ApiException catch (e) {
      if (mounted && seq == _seq) _snack(e.message);
    } finally {
      if (mounted && seq == _seq) setState(() => _busy = false);
    }
  }

  String get _baseName {
    final docs = widget.state.documents.where((d) => selected.contains(d.documentId)).toList();
    if (docs.length != 1) return 'loan_file';
    final f = docs.single.filename;
    return f.contains('.') ? f.substring(0, f.lastIndexOf('.')) : f;
  }

  Future<void> _save(Uint8List bytes, String name, String mime, String title) async {
    final where = await FilePicker.saveFile(dialogTitle: title, fileName: name, bytes: bytes, mimeType: mime);
    if (where != null && mounted) _snack('Saved $name.');
  }

  Future<void> _fill() async {
    final files = await FilePicker.pickFiles(
      dialogTitle: "Choose the bank's Word or Excel format",
      type: FileType.custom,
      allowedExtensions: const ['docx', 'xlsx'],
    );
    if (files.isEmpty || !mounted) return;
    final f = files.first;
    setState(() => _busy = true);
    try {
      final res = await api.fillFormat(f.name, await f.readAsBytes(), selected.toList(), _templateId);
      if (!mounted) return;
      final base = f.name.contains('.') ? f.name.substring(0, f.name.lastIndexOf('.')) : f.name;
      final save = await showDialog<bool>(context: context, builder: (_) => FillReportDialog(result: res));
      if (save == true) {
        if (mounted) {
          await saveOutput(context, api, Uint8List.fromList(res.bytes), '${base}_filled.${res.kind}', res.mime,
              title: 'Save the filled copy');
        }
      }
    } on ApiException catch (e) {
      _snack(e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _excel() async {
    setState(() => _busy = true);
    try {
      final bytes = await api.loanBatchExcel(selected.toList(), _templateId);
      if (mounted) {
        await saveOutput(context, api, bytes, '${_baseName}_loan_check.xlsx', _xlsxMime, title: 'Save the Excel workbook');
      }
    } on ApiException catch (e) {
      _snack(e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _sample(String kind) async {
    try {
      final bytes = await api.sampleFormat(kind);
      await _save(bytes, 'sample_loan_format.$kind', kind == 'docx' ? _docxMime : _xlsxMime, 'Save the sample format');
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  /// Adds the documents of the chosen vault entries to this loan file.
  Future<void> _fromVault() async {
    final picked = await showDialog<List<VaultEntry>>(
        context: context, builder: (_) => VaultEntryChooser(api: api, withDocumentsOnly: true, multi: true));
    if (picked == null || picked.isEmpty) return;
    final have = widget.state.documents.map((d) => d.documentId).toSet();
    final ids = [for (final e in picked) if (e.documentId != null && have.contains(e.documentId)) e.documentId!];
    selected.addAll(ids);
    _snack('${ids.length} document(s) added from the Vault.');
    _changed();
  }

  Future<void> _newTemplate() async {
    final t = _templates;
    if (t == null) return;
    final made = await showDialog<LoanTemplate>(
        context: context, builder: (_) => TemplateEditor(api: api, known: t.knownFields));
    if (made == null) return;
    _templateId = made.id;
    await _loadTemplates();
    _changed();
  }

  Future<void> _deleteTemplate(LoanTemplate t) async {
    try {
      await api.deleteLoanTemplate(t.id);
      _templateId = 'loan_file';
      await _loadTemplates();
      _changed();
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final wide = MediaQuery.sizeOf(context).width >= 1100;
    final templates = _templates;
    if (templates == null) {
      return Center(
        child: _error == null
            ? const CircularProgressIndicator()
            : Column(mainAxisSize: MainAxisSize.min, children: [
                Text(_error!),
                const SizedBox(height: 12),
                FilledButton(onPressed: _loadTemplates, child: const Text('Try again')),
              ]),
      );
    }
    final template = templates.templates.firstWhere((x) => x.id == _templateId, orElse: () => templates.templates.first);
    final picker = _DocPicker(
      docs: widget.state.documents.where((d) => d.status == 'completed').toList(),
      selected: selected,
      filter: _filter,
      onFilter: (v) => setState(() => _filter = v),
      onToggle: (id, on) {
        on ? selected.add(id) : selected.remove(id);
        _changed();
      },
      onFromVault: _fromVault,
      onAll: (ids) {
        selected
          ..clear()
          ..addAll(ids);
        _changed();
      },
    );
    final setup = SectionCard(
      title: '1. Documents and template',
      icon: Icons.fact_check_outlined,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          Expanded(
            child: DropdownButtonFormField<String>(
              key: const Key('templatePicker'),
              initialValue: template.id,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Template', isDense: true),
              items: [
                for (final x in templates.templates)
                  DropdownMenuItem(value: x.id, child: Text(x.builtin ? x.name : '${x.name} (yours)')),
              ],
              onChanged: (v) {
                if (v == null) return;
                _templateId = v;
                _changed();
              },
            ),
          ),
          const SizedBox(width: 8),
          IconButton(tooltip: 'New template', onPressed: _newTemplate, icon: const Icon(Icons.playlist_add_rounded)),
          if (!template.builtin)
            IconButton(
                tooltip: 'Delete this template',
                onPressed: () => _deleteTemplate(template),
                icon: const Icon(Icons.delete_outline)),
        ]),
        const SizedBox(height: 6),
        Text('${template.description.isEmpty ? '' : '${template.description} '}'
            '${template.fields.length} fields, ${template.fields.where((f) => f.required).length} required.',
            style: t.textTheme.bodySmall),
        const SizedBox(height: 12),
        picker,
      ]),
    );
    final actions = SectionCard(
      title: '2. Use the values',
      icon: Icons.auto_awesome_motion_outlined,
      child: Wrap(spacing: 8, runSpacing: 8, children: [
        FilledButton.icon(
          key: const Key('fillFormat'),
          onPressed: selected.isEmpty || _busy ? null : _fill,
          icon: const Icon(Icons.edit_document),
          label: const Text('Fill bank format (Word / Excel)'),
        ),
        OutlinedButton.icon(
          key: const Key('exportExcel'),
          onPressed: selected.isEmpty || _busy ? null : _excel,
          icon: const Icon(Icons.table_chart_outlined),
          label: const Text('Export to Excel'),
        ),
        MenuAnchor(
          builder: (context, c, _) => TextButton.icon(
            onPressed: () => c.isOpen ? c.close() : c.open(),
            icon: const Icon(Icons.download_outlined),
            label: const Text('Sample formats'),
          ),
          menuChildren: [
            MenuItemButton(onPressed: () => _sample('docx'), child: const Text('Sample Word format (.docx)')),
            MenuItemButton(onPressed: () => _sample('xlsx'), child: const Text('Sample Excel format (.xlsx)')),
          ],
        ),
      ]),
    );
    final result = _ResultCard(check: _check, busy: _busy, onOpenDoc: widget.onOpenDoc, anySelected: selected.isNotEmpty);
    final words = Column(children: [AmountWordsCard(api: api), const SizedBox(height: 16), BanglaConverterCard(api: api)]);
    final header = Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Loan tools', style: t.textTheme.headlineSmall),
      const SizedBox(height: 4),
      Text('Pick the documents of one loan file (for example the NID card and the application). The app shows what '
          'is found, missing, different between documents, and whether the amount in words matches the figures. '
          "Then fill the bank's own Word or Excel format, or export everything to Excel.",
          style: t.textTheme.bodyMedium),
    ]);
    if (wide) {
      return ListView(padding: const EdgeInsets.fromLTRB(24, 8, 24, 32), children: [
        header,
        const SizedBox(height: 16),
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          SizedBox(width: 420, child: Column(children: [setup, const SizedBox(height: 16), actions,
              const SizedBox(height: 16), words])),
          const SizedBox(width: 16),
          Expanded(child: result),
        ]),
      ]);
    }
    return ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 32), children: [
      header,
      const SizedBox(height: 16),
      setup,
      const SizedBox(height: 16),
      actions,
      const SizedBox(height: 16),
      result,
      const SizedBox(height: 16),
      words,
    ]);
  }
}

class _DocPicker extends StatelessWidget {
  const _DocPicker({required this.docs, required this.selected, required this.filter, required this.onFilter,
      required this.onToggle, required this.onAll, required this.onFromVault});
  final VoidCallback onFromVault;
  final List<DocSummary> docs;
  final Set<String> selected;
  final String filter;
  final ValueChanged<String> onFilter;
  final void Function(String id, bool on) onToggle;
  final void Function(Iterable<String> ids) onAll;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    if (docs.isEmpty) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 16),
        child: Text('No analysed documents yet. Open a document first, then come back here.'),
      );
    }
    final q = filter.trim().toLowerCase();
    final shown = q.isEmpty ? docs : docs.where((d) => d.filename.toLowerCase().contains(q)).toList();
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(children: [
        Expanded(
          child: TextField(
            onChanged: onFilter,
            decoration: const InputDecoration(hintText: 'Filter', isDense: true,
                prefixIcon: Icon(Icons.filter_list_rounded)),
          ),
        ),
        const SizedBox(width: 8),
        TextButton.icon(
            key: const Key('fromVault'),
            onPressed: onFromVault,
            icon: const Icon(Icons.inventory_2_outlined, size: 18),
            label: const Text('From Vault')),
        TextButton(onPressed: () => onAll(shown.map((d) => d.documentId)), child: const Text('All')),
        TextButton(onPressed: selected.isEmpty ? null : () => onAll(const []), child: const Text('None')),
      ]),
      const SizedBox(height: 6),
      Text('${selected.length} selected', style: t.textTheme.labelMedium),
      ConstrainedBox(
        constraints: const BoxConstraints(maxHeight: 320),
        child: ListView(shrinkWrap: true, children: [
          for (final d in shown)
            CheckboxListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              controlAffinity: ListTileControlAffinity.leading,
              value: selected.contains(d.documentId),
              onChanged: (v) => onToggle(d.documentId, v == true),
              title: Text(d.filename, maxLines: 1, overflow: TextOverflow.ellipsis),
              subtitle: Text('${d.fields} field${d.fields == 1 ? '' : 's'} · ${d.pageCount} page'
                  '${d.pageCount == 1 ? '' : 's'}'),
            ),
        ]),
      ),
    ]);
  }
}

(Color, IconData, String) loanStatusStyle(String status) => switch (status) {
      'ok' || 'match' => (Brand.green, Icons.check_circle_rounded, status == 'ok' ? 'Found' : 'Matches'),
      'check' || 'unreadable' => (Brand.amber, Icons.help_rounded, status == 'check' ? 'Check' : 'Unreadable'),
      'conflict' => (Brand.red, Icons.compare_arrows_rounded, 'Different'),
      'missing' => (Brand.red, Icons.cancel_rounded, 'Missing'),
      'mismatch' => (Brand.red, Icons.error_rounded, 'Does not match'),
      'no_figure' => (Brand.slate, Icons.info_outline_rounded, 'No figures'),
      _ => (Brand.slate, Icons.remove_circle_outline, 'Not found'),
    };

class _ResultCard extends StatelessWidget {
  const _ResultCard({required this.check, required this.busy, required this.onOpenDoc, required this.anySelected});
  final LoanCheck? check;
  final bool busy, anySelected;
  final void Function(String docId) onOpenDoc;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = check;
    Widget body;
    if (c == null) {
      body = Padding(
        padding: const EdgeInsets.symmetric(vertical: 40),
        child: Center(
          child: busy
              ? const CircularProgressIndicator()
              : Text(anySelected ? 'Checking...' : 'Tick one or more documents to check the loan file.'),
        ),
      );
    } else {
      body = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Wrap(spacing: 8, runSpacing: 8, children: [
          c.ready
              ? const Pill('Ready: nothing to fix', color: Brand.green, icon: Icons.verified_rounded)
              : Pill('${c.problems} to fix or check', color: Brand.amber, icon: Icons.rule_rounded),
          Pill('${c.counts['ok'] ?? 0} found', color: Brand.green),
          if ((c.counts['missing'] ?? 0) > 0) Pill('${c.counts['missing']} missing', color: Brand.red),
          if ((c.counts['conflict'] ?? 0) > 0) Pill('${c.counts['conflict']} different', color: Brand.red),
          if ((c.counts['check'] ?? 0) > 0) Pill('${c.counts['check']} to check', color: Brand.amber),
        ]),
        const SizedBox(height: 12),
        for (final r in c.rows) _RowTile(row: r, onOpenDoc: onOpenDoc),
        if (c.amounts.isNotEmpty) ...[
          const Divider(height: 28),
          Text('Amount in words', style: t.textTheme.titleSmall),
          const SizedBox(height: 6),
          for (final a in c.amounts) _AmountTile(a: a),
        ],
        if (c.suggestions.isNotEmpty) ...[
          const Divider(height: 28),
          Text('Loan amount in words (for your forms)', style: t.textTheme.titleSmall),
          for (final v in c.suggestions.values) _CopyLine(text: v),
        ],
      ]);
    }
    return SectionCard(
      title: c == null ? 'Loan file check' : 'Loan file check: ${c.templateName}',
      icon: Icons.task_alt_rounded,
      trailing: busy && c != null ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)) : null,
      child: body,
    );
  }
}

class _RowTile extends StatelessWidget {
  const _RowTile({required this.row, required this.onOpenDoc});
  final LoanRow row;
  final void Function(String docId) onOpenDoc;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final (color, icon, word) = loanStatusStyle(row.status);
    final src = row.source;
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      leading: Tooltip(message: word, child: Icon(icon, color: readable(context, color))),
      title: Row(children: [
        Text(row.label, style: const TextStyle(fontWeight: FontWeight.w600)),
        if (!row.required) Text('  optional', style: t.textTheme.labelSmall),
      ]),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (row.value != null) SelectableText(row.value!, style: t.textTheme.bodyMedium),
        if (row.note != null) Text(row.note!, style: TextStyle(color: readable(context, color))),
      ]),
      trailing: src == null
          ? null
          : TextButton(
              onPressed: () => onOpenDoc(src.documentId),
              child: Text('${src.filename}, p.${src.pageIndex + 1}', overflow: TextOverflow.ellipsis),
            ),
    );
  }
}

class _AmountTile extends StatelessWidget {
  const _AmountTile({required this.a});
  final AmountCheck a;

  @override
  Widget build(BuildContext context) {
    final (color, icon, word) = loanStatusStyle(a.status);
    return ListTile(
      dense: true,
      contentPadding: EdgeInsets.zero,
      leading: Tooltip(message: word, child: Icon(icon, color: readable(context, color))),
      title: Text('"${a.words}"'),
      subtitle: Text([
        if (a.wordsAmount != null) 'Words = ${a.wordsAmount}',
        if (a.figureValue != null) 'Figures (${a.figureLabel}) = ${a.figureValue}',
        a.note,
        '${a.filename}, page ${a.pageIndex + 1}',
      ].join('\n')),
    );
  }
}

class _CopyLine extends StatelessWidget {
  const _CopyLine({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) => Row(children: [
        Expanded(child: SelectableText(text)),
        IconButton(
          tooltip: 'Copy',
          icon: const Icon(Icons.copy_rounded, size: 18),
          onPressed: () {
            Clipboard.setData(ClipboardData(text: text));
            ScaffoldMessenger.of(context).showSnackBar(const SnackBar(content: Text('Copied.')));
          },
        ),
      ]);
}

/// Type an amount, get the words in English and Bengali (lakh/crore system).
class AmountWordsCard extends StatefulWidget {
  const AmountWordsCard({super.key, required this.api});
  final ApiClient api;

  @override
  State<AmountWordsCard> createState() => _AmountWordsCardState();
}

class _AmountWordsCardState extends State<AmountWordsCard> {
  Map<String, dynamic>? _r;
  String? _err;
  Timer? _t;

  @override
  void dispose() {
    _t?.cancel();
    super.dispose();
  }

  void _changed(String v) {
    _t?.cancel();
    _t = Timer(const Duration(milliseconds: 300), () async {
      if (v.trim().isEmpty) {
        setState(() {
          _r = null;
          _err = null;
        });
        return;
      }
      try {
        final r = await widget.api.amountWords(v.trim());
        if (mounted) {
          setState(() {
            _r = r;
            _err = null;
          });
        }
      } on ApiException catch (e) {
        if (mounted) {
          setState(() {
            _r = null;
            _err = e.status == 400 ? 'Not an amount.' : e.message;
          });
        }
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    return SectionCard(
      title: 'Amount to words',
      icon: Icons.spellcheck_rounded,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        TextField(
          key: const Key('amountWordsInput'),
          onChanged: _changed,
          decoration: const InputDecoration(hintText: 'e.g. 1,25,000 or ১২৫০০০', isDense: true, prefixText: '৳ '),
        ),
        const SizedBox(height: 8),
        if (_err != null) Text(_err!, style: const TextStyle(color: Brand.red)),
        if (_r != null) ...[
          _CopyLine(text: _r!['words_en'].toString()),
          _CopyLine(text: _r!['words_bn'].toString()),
        ],
      ]),
    );
  }
}

/// Unicode Bengali <-> SutonnyMJ (Bijoy) codes, for bank files typed in SutonnyMJ.
class BanglaConverterCard extends StatefulWidget {
  const BanglaConverterCard({super.key, required this.api});
  final ApiClient api;

  @override
  State<BanglaConverterCard> createState() => _BanglaConverterCardState();
}

class _BanglaConverterCardState extends State<BanglaConverterCard> {
  final _in = TextEditingController();
  String _to = 'bijoy';
  String? _out, _err;
  Timer? _t;

  @override
  void dispose() {
    _t?.cancel();
    _in.dispose();
    super.dispose();
  }

  void _run() {
    _t?.cancel();
    _t = Timer(const Duration(milliseconds: 300), () async {
      final v = _in.text;
      if (v.trim().isEmpty) {
        setState(() {
          _out = null;
          _err = null;
        });
        return;
      }
      try {
        final r = await widget.api.convertBangla(v, _to);
        if (mounted) {
          setState(() {
            _out = r;
            _err = null;
          });
        }
      } on ApiException catch (e) {
        if (mounted) {
          setState(() {
            _out = null;
            _err = e.message;
          });
        }
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return SectionCard(
      title: 'Unicode ↔ SutonnyMJ (Bijoy)',
      icon: Icons.translate_rounded,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SegmentedButton<String>(
          key: const Key('banglaDirection'),
          segments: const [
            ButtonSegment(value: 'bijoy', label: Text('Unicode → SutonnyMJ')),
            ButtonSegment(value: 'unicode', label: Text('SutonnyMJ → Unicode')),
          ],
          selected: {_to},
          onSelectionChanged: (s) {
            setState(() => _to = s.first);
            _run();
          },
        ),
        const SizedBox(height: 8),
        TextField(
          key: const Key('banglaInput'),
          controller: _in,
          minLines: 2,
          maxLines: 5,
          onChanged: (_) => _run(),
          decoration: InputDecoration(
              isDense: true, hintText: _to == 'bijoy' ? 'করিম হাসান' : 'Kwig nvmvb (text copied from a SutonnyMJ file)'),
        ),
        const SizedBox(height: 8),
        if (_err != null) Text(_err!, style: const TextStyle(color: Brand.red)),
        if (_out != null) _CopyLine(text: _out!),
        Text(
            _to == 'bijoy'
                ? 'Paste the result into Word or Excel and set its font to SutonnyMJ. It looks like English letters '
                    'here because this app shows it without the SutonnyMJ font.'
                : 'Real Bengali: readable in any program and in any Unicode font (Nikosh, Kalpurush, Nirmala UI).',
            style: t.textTheme.bodySmall),
      ]),
    );
  }
}

/// Shows what was filled before the user saves the new file.
class FillReportDialog extends StatelessWidget {
  const FillReportDialog({super.key, required this.result});
  final FillResult result;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final r = result;
    return AlertDialog(
      title: Text('Filled ${r.filled.length} place${r.filled.length == 1 ? '' : 's'}'),
      content: SizedBox(
        width: 560,
        child: ListView(shrinkWrap: true, children: [
          Text('Your format is not changed; the filled copy is saved as a new file. Please read it before printing.',
              style: t.textTheme.bodySmall),
          for (final w in r.warnings)
            ListTile(dense: true, leading: const Icon(Icons.warning_amber_rounded, color: Brand.amber), title: Text(w)),
          const SizedBox(height: 8),
          for (final f in r.filled)
            ListTile(
              dense: true,
              leading: const Icon(Icons.check_rounded, color: Brand.green),
              title: Text('${f['spot']} → ${f['value']}'),
              subtitle: Text('${f['where']}'),
            ),
          for (final f in r.noValue)
            ListTile(
              dense: true,
              leading: const Icon(Icons.remove_circle_outline, color: Brand.amber),
              title: Text('${f['placeholder']}: no value found'),
              subtitle: Text('${f['where']}'),
            ),
          if (r.unknown.isNotEmpty)
            ListTile(
              dense: true,
              leading: const Icon(Icons.help_outline),
              title: Text('Not a known field, left as is: ${r.unknown.map((u) => '{{$u}}').join(', ')}'),
            ),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
        FilledButton.icon(
          key: const Key('saveFilled'),
          onPressed: () => Navigator.pop(context, true),
          icon: const Icon(Icons.save_alt_rounded),
          label: const Text('Save filled copy'),
        ),
      ],
    );
  }
}

/// Make your own template: pick the fields a loan file must have, or add your own labels.
class TemplateEditor extends StatefulWidget {
  const TemplateEditor({super.key, required this.api, required this.known});
  final ApiClient api;
  final List<KnownField> known;

  @override
  State<TemplateEditor> createState() => _TemplateEditorState();
}

class _TemplateEditorState extends State<TemplateEditor> {
  final _name = TextEditingController();
  final _custom = TextEditingController();
  final Map<String, bool> _picked = {}; // key -> required
  final List<String> _customLabels = [];
  String? _err;

  @override
  void dispose() {
    _name.dispose();
    _custom.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    final fields = [
      for (final k in widget.known)
        if (_picked.containsKey(k.key)) LoanTemplateField(k.key, k.label, _picked[k.key]!),
      for (final c in _customLabels) LoanTemplateField('custom:$c', c, true),
    ];
    try {
      final t = await widget.api.createLoanTemplate(_name.text, fields);
      if (mounted) Navigator.pop(context, t);
    } on ApiException catch (e) {
      setState(() => _err = e.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('New loan template'),
      content: SizedBox(
        width: 520,
        height: 520,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          TextField(controller: _name, decoration: const InputDecoration(labelText: 'Template name')),
          const SizedBox(height: 8),
          const Text('Tick the fields it needs. Switch off "required" for optional ones.'),
          Expanded(
            child: ListView(children: [
              for (final k in widget.known)
                Row(children: [
                  Checkbox(
                    value: _picked.containsKey(k.key),
                    onChanged: (v) => setState(() => v == true ? _picked[k.key] = true : _picked.remove(k.key)),
                  ),
                  Expanded(child: Text(k.label)),
                  if (_picked.containsKey(k.key)) ...[
                    const Text('required'),
                    Switch(value: _picked[k.key]!, onChanged: (v) => setState(() => _picked[k.key] = v)),
                  ],
                ]),
              for (final c in _customLabels)
                ListTile(
                  dense: true,
                  leading: const Icon(Icons.label_outline),
                  title: Text(c),
                  trailing: IconButton(
                      icon: const Icon(Icons.close), onPressed: () => setState(() => _customLabels.remove(c))),
                ),
            ]),
          ),
          Row(children: [
            Expanded(
              child: TextField(
                controller: _custom,
                decoration: const InputDecoration(labelText: 'Other label, exactly as printed (e.g. Trade Licence No)',
                    isDense: true),
              ),
            ),
            IconButton(
              tooltip: 'Add',
              icon: const Icon(Icons.add),
              onPressed: () => setState(() {
                final v = _custom.text.trim();
                if (v.isNotEmpty && !_customLabels.contains(v)) _customLabels.add(v);
                _custom.clear();
              }),
            ),
          ]),
          if (_err != null) Text(_err!, style: const TextStyle(color: Brand.red)),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Cancel')),
        FilledButton(onPressed: _save, child: const Text('Save template')),
      ],
    );
  }
}
