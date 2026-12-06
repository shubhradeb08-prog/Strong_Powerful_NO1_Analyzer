import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../theme/app_theme.dart';
import '../widgets/dashboard_widgets.dart';
import '../widgets/doc_row.dart';

/// Documents with text the reader was unsure about, most work first.
class ReviewPage extends StatelessWidget {
  const ReviewPage({super.key, required this.state, required this.onOpenDoc});
  final AppState state;
  final void Function(String docId) onOpenDoc;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final docs = state.documents.where((d) => d.needsReview > 0).toList()
      ..sort((a, b) => b.needsReview.compareTo(a.needsReview));
    final total = docs.fold<int>(0, (a, d) => a + d.needsReview);
    return ListView(padding: const EdgeInsets.fromLTRB(24, 8, 24, 32), children: [
      Text('To check', style: t.textTheme.headlineSmall),
      const SizedBox(height: 4),
      Text('Parts the reader was not sure about. Open a document, click an item in "To check", type the right text '
          'and press "Save as checked".', style: t.textTheme.bodyMedium),
      const SizedBox(height: 16),
      if (docs.isEmpty)
        Card(
          child: Padding(
            padding: const EdgeInsets.all(40),
            child: Column(children: [
              const Icon(Icons.task_alt_rounded, size: 56, color: Brand.green),
              const SizedBox(height: 10),
              Text('All caught up', style: t.textTheme.titleLarge),
              const SizedBox(height: 4),
              const Text('Nothing is waiting for a check.'),
            ]),
          ),
        )
      else ...[
        Row(children: [
          Pill('$total parts', color: Brand.amber, icon: Icons.rate_review_outlined),
          const SizedBox(width: 8),
          Pill('${docs.length} document${docs.length == 1 ? '' : 's'}', color: Brand.blue),
        ]),
        const SizedBox(height: 12),
        Card(
          child: Padding(
            padding: const EdgeInsets.all(8),
            child: Column(children: [
              for (final (i, d) in docs.indexed) ...[
                if (i > 0) const Divider(indent: 64),
                DocRow(doc: d, onOpen: () => onOpenDoc(d.documentId)),
              ],
            ]),
          ),
        ),
      ],
    ]);
  }
}
