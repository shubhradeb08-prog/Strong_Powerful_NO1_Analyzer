import 'dart:async';

import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../services/api_client.dart';
import '../theme/app_theme.dart';
import '../widgets/dashboard_widgets.dart';
import '../widgets/doc_row.dart';

enum _Filter { all, pdf, word, image, toCheck, failed }

enum _Sort { newest, oldest, name, toCheck }

/// All documents with search (file names and recognised text), filters and sorting.
class DocumentsPage extends StatefulWidget {
  const DocumentsPage({super.key, required this.state, required this.onOpenDoc, required this.onDelete,
      this.initialQuery = ''});
  final AppState state;
  final void Function(String docId) onOpenDoc;
  final Future<void> Function(DocSummary doc) onDelete;
  final String initialQuery;

  @override
  State<DocumentsPage> createState() => _DocumentsPageState();
}

class _DocumentsPageState extends State<DocumentsPage> {
  late final _q = TextEditingController(text: widget.initialQuery);
  _Filter _filter = _Filter.all;
  _Sort _sort = _Sort.newest;
  Timer? _debounce;
  List<SearchHit>? _hits;
  bool _searching = false;
  String? _searchError;

  @override
  void initState() {
    super.initState();
    if (widget.initialQuery.trim().isNotEmpty) _search();
  }

  @override
  void didUpdateWidget(covariant DocumentsPage old) {
    super.didUpdateWidget(old);
    if (widget.initialQuery != old.initialQuery && widget.initialQuery != _q.text) {
      _q.text = widget.initialQuery;
      _search();
    }
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _q.dispose();
    super.dispose();
  }

  void _changed(String _) {
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 350), _search);
    setState(() {});
  }

  Future<void> _search() async {
    final q = _q.text.trim();
    if (q.isEmpty) {
      setState(() {
        _hits = null;
        _searchError = null;
      });
      return;
    }
    setState(() => _searching = true);
    try {
      final hits = await widget.state.api.search(q);
      if (mounted && _q.text.trim() == q) {
        setState(() {
          _hits = hits;
          _searchError = null;
        });
      }
    } on ApiException catch (e) {
      if (mounted) setState(() => _searchError = e.message);
    } finally {
      if (mounted) setState(() => _searching = false);
    }
  }

  List<DocSummary> get _visible {
    final docs = widget.state.documents.where((d) => switch (_filter) {
          _Filter.all => true,
          _Filter.pdf => d.kind == 'pdf',
          _Filter.word => d.kind == 'word',
          _Filter.image => d.kind == 'image',
          _Filter.toCheck => d.needsReview > 0,
          _Filter.failed => d.status == 'failed',
        }).toList();
    final epoch = DateTime.fromMillisecondsSinceEpoch(0);
    docs.sort((a, b) => switch (_sort) {
          _Sort.newest => (b.createdAt ?? epoch).compareTo(a.createdAt ?? epoch),
          _Sort.oldest => (a.createdAt ?? epoch).compareTo(b.createdAt ?? epoch),
          _Sort.name => a.filename.toLowerCase().compareTo(b.filename.toLowerCase()),
          _Sort.toCheck => b.needsReview.compareTo(a.needsReview),
        });
    return docs;
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final docs = widget.state.documents;
    int count(_Filter f) => switch (f) {
          _Filter.all => docs.length,
          _Filter.pdf => docs.where((d) => d.kind == 'pdf').length,
          _Filter.word => docs.where((d) => d.kind == 'word').length,
          _Filter.image => docs.where((d) => d.kind == 'image').length,
          _Filter.toCheck => docs.where((d) => d.needsReview > 0).length,
          _Filter.failed => docs.where((d) => d.status == 'failed').length,
        };
    const labels = {
      _Filter.all: ('All', Icons.apps_rounded),
      _Filter.pdf: ('PDF', Icons.picture_as_pdf_rounded),
      _Filter.word: ('Word', Icons.description_rounded),
      _Filter.image: ('Photos', Icons.image_rounded),
      _Filter.toCheck: ('To check', Icons.rate_review_rounded),
      _Filter.failed: ('Failed', Icons.error_outline_rounded),
    };
    final searching = _q.text.trim().isNotEmpty;
    return ListView(padding: const EdgeInsets.fromLTRB(24, 8, 24, 32), children: [
      Text('Documents', style: t.textTheme.headlineSmall),
      const SizedBox(height: 4),
      Text('${docs.length} stored on this computer', style: t.textTheme.bodyMedium),
      const SizedBox(height: 16),
      TextField(
        controller: _q,
        onChanged: _changed,
        onSubmitted: (_) => _search(),
        decoration: InputDecoration(
          prefixIcon: const Icon(Icons.search_rounded),
          hintText: 'Search by file name or any word inside (Bengali or English)',
          suffixIcon: searching
              ? IconButton(
                  tooltip: 'Clear',
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () {
                    _q.clear();
                    _search();
                  })
              : null,
        ),
      ),
      const SizedBox(height: 12),
      if (!searching)
        Row(children: [
          Expanded(
            child: Wrap(spacing: 8, runSpacing: 8, children: [
              for (final f in _Filter.values)
                if (f == _Filter.all || count(f) > 0)
                  FilterChip(
                    avatar: Icon(labels[f]!.$2, size: 16),
                    label: Text('${labels[f]!.$1}  ${count(f)}'),
                    selected: _filter == f,
                    showCheckmark: false,
                    onSelected: (_) => setState(() => _filter = f),
                  ),
            ]),
          ),
          const SizedBox(width: 8),
          DropdownButton<_Sort>(
            value: _sort,
            underline: const SizedBox.shrink(),
            borderRadius: BorderRadius.circular(12),
            items: const [
              DropdownMenuItem(value: _Sort.newest, child: Text('Newest first')),
              DropdownMenuItem(value: _Sort.oldest, child: Text('Oldest first')),
              DropdownMenuItem(value: _Sort.name, child: Text('Name A-Z')),
              DropdownMenuItem(value: _Sort.toCheck, child: Text('Most to check')),
            ],
            onChanged: (v) => setState(() => _sort = v ?? _sort),
          ),
        ]),
      const SizedBox(height: 12),
      if (searching) ..._searchResults(t) else _list(_visible),
    ]);
  }

  Widget _list(List<DocSummary> docs) {
    if (docs.isEmpty) {
      return const Card(child: Padding(padding: EdgeInsets.all(32), child: Center(child: Text('No documents here.'))));
    }
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(8),
        child: Column(children: [
          for (final (i, d) in docs.indexed) ...[
            if (i > 0) const Divider(indent: 64),
            DocRow(doc: d, onOpen: () => widget.onOpenDoc(d.documentId), onDelete: () => widget.onDelete(d)),
          ],
        ]),
      ),
    );
  }

  List<Widget> _searchResults(ThemeData t) {
    if (_searchError != null) return [Text(_searchError!, style: TextStyle(color: t.colorScheme.error))];
    final hits = _hits;
    if (hits == null || _searching && hits.isEmpty) {
      return [const Padding(padding: EdgeInsets.all(24), child: Center(child: CircularProgressIndicator()))];
    }
    if (hits.isEmpty) {
      return [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(32),
            child: Column(children: [
              Icon(Icons.search_off_rounded, size: 40, color: t.colorScheme.onSurfaceVariant),
              const SizedBox(height: 8),
              Text('Nothing found for "${_q.text.trim()}"'),
            ]),
          ),
        ),
      ];
    }
    final byId = {for (final d in widget.state.documents) d.documentId: d};
    return [
      Text('${hits.length} document${hits.length == 1 ? '' : 's'} found', style: t.textTheme.titleSmall),
      const SizedBox(height: 8),
      for (final h in hits)
        Padding(
          padding: const EdgeInsets.only(bottom: 10),
          child: Card(
            clipBehavior: Clip.antiAlias,
            child: InkWell(
              onTap: () => widget.onOpenDoc(h.documentId),
              child: Padding(
                padding: const EdgeInsets.all(14),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  DocTypeBadge(kind: byId[h.documentId]?.kind ?? 'other'),
                  const SizedBox(width: 14),
                  Expanded(
                    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Row(children: [
                        Expanded(child: Text(h.filename, style: t.textTheme.titleSmall)),
                        if (h.matches > 0)
                          Pill('${h.matches} match${h.matches == 1 ? '' : 'es'}', color: Brand.violet),
                        if (h.nameMatch) ...[
                          const SizedBox(width: 6),
                          const Pill('Name', color: Brand.blue),
                        ],
                      ]),
                      for (final (page, text) in h.snippets)
                        Padding(
                          padding: const EdgeInsets.only(top: 6),
                          child: Text.rich(TextSpan(children: [
                            TextSpan(text: 'p.${page + 1}  ', style: TextStyle(color: t.colorScheme.onSurfaceVariant,
                                fontWeight: FontWeight.w600)),
                            ..._highlight(text, _q.text.trim(), t),
                          ])),
                        ),
                    ]),
                  ),
                ]),
              ),
            ),
          ),
        ),
    ];
  }

  List<TextSpan> _highlight(String text, String query, ThemeData t) {
    final terms = query.toLowerCase().split(RegExp(r'\s+')).where((s) => s.isNotEmpty).toList();
    if (terms.isEmpty) return [TextSpan(text: text)];
    final lower = text.toLowerCase();
    final spans = <TextSpan>[];
    var i = 0;
    while (i < text.length) {
      var best = -1, len = 0;
      for (final term in terms) {
        final j = lower.indexOf(term, i);
        if (j >= 0 && (best < 0 || j < best)) {
          best = j;
          len = term.length;
        }
      }
      if (best < 0) {
        spans.add(TextSpan(text: text.substring(i)));
        break;
      }
      if (best > i) spans.add(TextSpan(text: text.substring(i, best)));
      spans.add(TextSpan(
        text: text.substring(best, best + len),
        style: TextStyle(backgroundColor: Brand.gold.withValues(alpha: 0.35), fontWeight: FontWeight.w700),
      ));
      i = best + len;
    }
    return spans;
  }
}
