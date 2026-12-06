import 'package:file_picker/file_picker.dart';
import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../models/ai_bridge.dart';
import '../services/api_client.dart';
import '../theme/app_theme.dart' show bengaliFallback;
import '../services/clipboard_image.dart';
import '../services/updates.dart' show openInBrowser;

/// Ask AI sites (Claude, Gemini, ChatGPT, Grok, Perplexity) by hand, with no API keys: the person gives the
/// AI the picture and the prompt, pastes the answer back, and the answers are compared field by field.
class AiBridgePage extends StatefulWidget {
  const AiBridgePage({super.key, required this.api, required this.documentId, required this.filename, this.page = 0});
  final ApiClient api;
  final String documentId, filename;
  final int page;

  @override
  State<AiBridgePage> createState() => _AiBridgePageState();
}

class _AiBridgePageState extends State<AiBridgePage> {
  AiBridge? _b;
  String _ai = 'gemini';
  String? _error;
  bool _busy = false;
  final _answer = TextEditingController();

  /// Values the person picked, by field key (starts as the proposed value).
  final Map<String, String> _pick = {};
  final Set<String> _use = {};
  bool _changed = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _answer.dispose();
    super.dispose();
  }

  void _snack(String m) => ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(m)));

  void _set(AiBridge b) {
    _b = b;
    _pick.clear();
    _use.clear();
    for (final r in b.rows) {
      if (r.chosen != null) {
        _pick[r.key] = r.chosen!;
        if (!r.humanVerified && r.chosen != r.appReading && r.status == 'agreed') _use.add(r.key);
      }
    }
  }

  Future<void> _load() async {
    try {
      final b = await widget.api.aiBridge(widget.documentId, _ai);
      setState(() {
        _set(b);
        _error = null;
      });
    } on ApiException catch (e) {
      setState(() => _error = e.message);
    }
  }

  AiSite? get _site => _b?.sites.where((s) => s.id == _ai).firstOrNull;
  String get _aiName => _site?.name ?? _ai;

  Future<void> _copyPicture() async {
    try {
      final png = await widget.api.pageImage(widget.documentId, widget.page);
      if (await copyImageToClipboard(png)) {
        _snack('Picture copied. In the $_aiName chat press Ctrl+V to paste it, then come back for the prompt.');
      } else {
        _snack('Could not copy the picture here. Use "Save picture" and add the file in the $_aiName chat.');
      }
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _savePicture() async {
    try {
      final png = await widget.api.pageImage(widget.documentId, widget.page);
      final base = widget.filename.replaceAll(RegExp(r'\.[^.]+$'), '');
      final where = await FilePicker.saveFile(dialogTitle: 'Save the picture for the AI', fileName: '$base.png', bytes: png);
      if (where != null) _snack('Saved. In the $_aiName chat use the + or paper-clip button to add it.');
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _copyPrompt() async {
    await Clipboard.setData(ClipboardData(text: _b!.prompt));
    _snack('Prompt copied. Paste it in the $_aiName chat (Ctrl+V) under the picture and send.');
  }

  Future<void> _open() async {
    final s = _site;
    if (s == null) return;
    if (!await openInBrowser(s.url)) {
      await Clipboard.setData(ClipboardData(text: s.url));
      _snack('Link copied: paste it in your browser.');
    }
  }

  Future<void> _pasteFromClipboard() async {
    final d = await Clipboard.getData(Clipboard.kTextPlain);
    if (d?.text != null) setState(() => _answer.text = d!.text!);
  }

  Future<void> _addAnswer() async {
    final text = _answer.text.trim();
    if (text.isEmpty) return;
    setState(() => _busy = true);
    try {
      final b = await widget.api.addAiAnswer(widget.documentId, _ai, text, _b!);
      setState(() {
        _set(b);
        _answer.clear();
      });
      _snack('Answer from $_aiName added.');
    } on ApiException catch (e) {
      _snack(e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _remove(AiAnswer a) async {
    try {
      final b = await widget.api.removeAiAnswer(widget.documentId, a.id, _b!);
      setState(() => _set(b));
    } on ApiException catch (e) {
      _snack(e.message);
    }
  }

  Future<void> _accept() async {
    final values = {for (final k in _use) if (_pick[k] != null) k: _pick[k]!};
    if (values.isEmpty) return;
    setState(() => _busy = true);
    try {
      final (updated, b) = await widget.api.acceptAiValues(widget.documentId, values, _b!);
      setState(() {
        _set(b);
        _changed = _changed || updated.isNotEmpty;
      });
      if (updated.isEmpty) {
        _snack('Nothing changed: those values were already saved.');
      } else if (mounted) {
        await showDialog<void>(
          context: context,
          builder: (c) => AlertDialog(
            title: Text('${updated.length} value(s) saved'),
            content: SizedBox(
              width: 480,
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                for (final k in updated) Text('• ${b.rows.where((r) => r.key == k).firstOrNull?.label ?? k}: ${values[k]}'),
                const SizedBox(height: 12),
                const Text('Where to find them: open the document, tab "Fields" (each one marked "Saved by you"). '
                    'The card\'s line in the "Text" tab is corrected too, and Export (Word, Excel, PDF) and Loan tools '
                    'use these values. Reading the card again keeps them.'),
              ]),
            ),
            actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('OK'))],
          ),
        );
      }
    } on ApiException catch (e) {
      _snack(e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _typeValue(AiRow r) async {
    final c = TextEditingController(text: _pick[r.key] ?? r.appReading ?? '');
    final v = await showDialog<String>(
      context: context,
      builder: (d) => AlertDialog(
        title: Text(r.label),
        content: SizedBox(width: 420, child: TextField(controller: c, autofocus: true)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(d), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(d, c.text.trim()), child: const Text('OK')),
        ],
      ),
    );
    c.dispose();
    if (v != null && v.isNotEmpty) {
      setState(() {
        _pick[r.key] = v;
        _use.add(r.key);
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final b = _b;
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) Navigator.pop(context, _changed);
      },
      child: Scaffold(
        appBar: AppBar(title: Text('Ask an AI · ${widget.filename}', overflow: TextOverflow.ellipsis)),
        body: b == null
            ? Center(child: _error == null ? const CircularProgressIndicator() : Text(_error!))
            : LayoutBuilder(builder: (context, c) {
                final steps = _steps(context, b);
                final table = _comparison(context, b);
                if (c.maxWidth < 1000) {
                  return ListView(padding: const EdgeInsets.all(16), children: [steps, const SizedBox(height: 16), table]);
                }
                return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  SizedBox(width: 440, child: ListView(padding: const EdgeInsets.all(16), children: [steps])),
                  const VerticalDivider(width: 1),
                  Expanded(child: ListView(padding: const EdgeInsets.all(16), children: [table])),
                ]);
              }),
      ),
    );
  }

  Widget _step(BuildContext context, int n, String title, List<Widget> children) {
    final t = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        CircleAvatar(radius: 13, backgroundColor: t.colorScheme.primary,
            child: Text('$n', style: TextStyle(color: t.colorScheme.onPrimary, fontSize: 13, fontWeight: FontWeight.w700))),
        const SizedBox(width: 10),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text(title, style: t.textTheme.titleSmall),
            const SizedBox(height: 6),
            ...children,
          ]),
        ),
      ]),
    );
  }

  Widget _steps(BuildContext context, AiBridge b) {
    final t = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      _step(context, 1, 'Pick an AI', [
        Wrap(spacing: 8, runSpacing: 8, children: [
          for (final s in b.sites)
            ChoiceChip(
              key: Key('ai-${s.id}'),
              label: Text(s.name),
              selected: _ai == s.id,
              onSelected: (_) async {
                setState(() => _ai = s.id);
                await _load();
              },
            ),
        ]),
        const SizedBox(height: 6),
        Text('Use your own account on the AI site. This app sends nothing: you give the AI the picture yourself. '
            'The picture holds personal details, so use an AI you trust.', style: t.textTheme.bodySmall),
      ]),
      _step(context, 2, 'Give $_aiName the picture and the prompt', [
        Wrap(spacing: 8, runSpacing: 8, children: [
          FilledButton.icon(key: const Key('openAi'), onPressed: _open, icon: const Icon(Icons.open_in_new_rounded),
              label: Text('Open $_aiName')),
          OutlinedButton.icon(key: const Key('copyPicture'), onPressed: _copyPicture,
              icon: const Icon(Icons.image_outlined), label: const Text('Copy picture')),
          OutlinedButton.icon(onPressed: _savePicture, icon: const Icon(Icons.save_alt_rounded),
              label: const Text('Save picture')),
          OutlinedButton.icon(key: const Key('copyPrompt'), onPressed: _copyPrompt,
              icon: const Icon(Icons.content_copy_rounded), label: const Text('Copy prompt')),
        ]),
        const SizedBox(height: 6),
        Text('Open the AI, copy the picture and paste it there (Ctrl+V), then copy the prompt, paste it and send.',
            style: t.textTheme.bodySmall),
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          title: const Text('See the prompt'),
          children: [
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(color: t.colorScheme.surfaceContainerHighest, borderRadius: BorderRadius.circular(8)),
              child: SelectableText(b.prompt, style: const TextStyle(fontFamily: 'monospace', fontSize: 12, fontFamilyFallback: bengaliFallback)),
            ),
          ],
        ),
      ]),
      _step(context, 3, "Paste $_aiName's answer here", [
        TextField(
          key: const Key('answerField'),
          controller: _answer,
          minLines: 4,
          maxLines: 10,
          decoration: const InputDecoration(
              hintText: 'Copy the whole answer in the AI chat and paste it here', border: OutlineInputBorder()),
        ),
        const SizedBox(height: 8),
        Wrap(spacing: 8, children: [
          FilledButton(key: const Key('addAnswer'), onPressed: _busy ? null : _addAnswer,
              child: Text('Add answer from $_aiName')),
          TextButton.icon(onPressed: _pasteFromClipboard, icon: const Icon(Icons.content_paste_rounded),
              label: const Text('Paste')),
        ]),
      ]),
      if (b.answers.isNotEmpty)
        _step(context, 4, 'Answers so far', [
          Wrap(spacing: 8, runSpacing: 4, children: [
            for (final a in b.answers)
              InputChip(
                label: Text('${a.aiName} · ${a.fields.values.where((v) => v != null).length} items'),
                onDeleted: () => _remove(a),
                deleteButtonTooltipMessage: 'Remove this answer',
              ),
          ]),
          const SizedBox(height: 6),
          Text('If the answers do not agree, pick another AI above and do steps 2 and 3 again.',
              style: t.textTheme.bodySmall),
        ]),
    ]);
  }

  Widget _comparison(BuildContext context, AiBridge b) {
    final t = Theme.of(context);
    final cs = t.colorScheme;
    (IconData, Color, String) status(String s) => switch (s) {
          'agreed' => (Icons.check_circle_rounded, const Color(0xFF2E7D32), 'Readings agree'),
          'conflict' => (Icons.error_rounded, cs.error, 'Answers disagree'),
          'single' => (Icons.help_rounded, const Color(0xFFB26A00), 'Needs a second AI'),
          'waiting' => (Icons.hourglass_empty_rounded, cs.outline, 'No AI answer yet'),
          _ => (Icons.remove_circle_outline, cs.outline, 'No answer'),
        };
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Compare and choose', style: t.textTheme.titleMedium),
      const SizedBox(height: 4),
      Container(
        key: const Key('aiAdvice'),
        width: double.infinity,
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(color: cs.secondary.withValues(alpha: 0.10), borderRadius: BorderRadius.circular(10)),
        child: Text(b.advice),
      ),
      const SizedBox(height: 8),
      for (final r in b.rows)
        Card(
          key: Key('aiRow-${r.key}'),
          margin: const EdgeInsets.only(bottom: 8),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Row(children: [
                Checkbox(
                  value: _use.contains(r.key),
                  onChanged: _pick[r.key] == null ? null : (v) => setState(() => v == true ? _use.add(r.key) : _use.remove(r.key)),
                ),
                Expanded(child: Text(r.label, style: t.textTheme.titleSmall)),
                if (r.humanVerified) ...[
                  Container(
                    key: Key('aiSaved-${r.key}'),
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                    decoration: BoxDecoration(color: const Color(0xFF1565C0), borderRadius: BorderRadius.circular(8)),
                    child: const Text('Saved ✓', style: TextStyle(color: Colors.white, fontSize: 11)),
                  ),
                  const SizedBox(width: 8),
                ],
                Icon(status(r.status).$1, color: status(r.status).$2, size: 18),
                const SizedBox(width: 4),
                Text(status(r.status).$3, style: t.textTheme.labelMedium?.copyWith(color: status(r.status).$2)),
              ]),
              Padding(
                padding: const EdgeInsets.only(left: 48),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(_pick[r.key] ?? '(nothing yet)',
                      style: t.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.w700)),
                  Text(r.why, style: t.textTheme.bodySmall),
                  const SizedBox(height: 6),
                  Text('App read: ${r.appReading ?? '(not found)'}${r.humanVerified ? '  (checked by you)' : ''}',
                      style: t.textTheme.bodySmall),
                  for (final a in b.answers)
                    Text('${a.aiName}: ${r.answers[a.id] ?? '-'}', style: t.textTheme.bodySmall),
                  const SizedBox(height: 4),
                  Wrap(spacing: 6, runSpacing: 4, children: [
                    for (final o in r.options)
                      if (o.value != _pick[r.key])
                        ActionChip(
                          label: Text('Use "${o.value}"'),
                          tooltip: o.sources.join(', '),
                          onPressed: () => setState(() {
                            _pick[r.key] = o.value;
                            _use.add(r.key);
                          }),
                        ),
                    ActionChip(label: const Text('Type it'), avatar: const Icon(Icons.edit_outlined, size: 16),
                        onPressed: () => _typeValue(r)),
                  ]),
                ]),
              ),
            ]),
          ),
        ),
      const SizedBox(height: 8),
      Row(children: [
        FilledButton.icon(
          key: const Key('acceptAi'),
          onPressed: _busy || _use.isEmpty ? null : _accept,
          icon: const Icon(Icons.done_all_rounded),
          label: Text('Use these values (${_use.length})'),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Text('Only ticked items are saved. Compare with the card first.', style: t.textTheme.bodySmall),
        ),
      ]),
    ]);
  }
}
