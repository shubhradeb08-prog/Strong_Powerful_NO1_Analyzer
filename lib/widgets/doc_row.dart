import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../utils/bytes.dart';
import 'dashboard_widgets.dart';

/// One document in a list: type badge, name, details, quality, status and a menu.
class DocRow extends StatelessWidget {
  const DocRow({super.key, required this.doc, required this.onOpen, this.onDelete, this.dense = false});
  final DocSummary doc;
  final VoidCallback onOpen;
  final VoidCallback? onDelete;
  final bool dense;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final muted = t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant);
    final details = [
      '${doc.pageCount} page${doc.pageCount == 1 ? '' : 's'}',
      if (doc.words > 0) '${compactNumber(doc.words)} words',
      if (doc.fields > 0) '${doc.fields} fields',
      if (!dense && doc.sizeBytes > 0) formatBytes(doc.sizeBytes),
      relativeDate(doc.createdAt),
    ].join('  ·  ');
    return InkWell(
      borderRadius: BorderRadius.circular(12),
      onTap: onOpen,
      child: Padding(
        padding: EdgeInsets.symmetric(horizontal: 8, vertical: dense ? 8 : 12),
        child: LayoutBuilder(builder: (context, c) {
          final wide = c.maxWidth > 620;
          return Row(children: [
            DocTypeBadge(kind: doc.kind, size: dense ? 36 : 42),
            const SizedBox(width: 14),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(doc.filename, maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: t.textTheme.titleSmall?.copyWith(fontWeight: FontWeight.w600)),
                const SizedBox(height: 2),
                Text(details, maxLines: 1, overflow: TextOverflow.ellipsis, style: muted),
              ]),
            ),
            if (wide) ...[
              const SizedBox(width: 12),
              Tooltip(message: 'Average reading quality', child: ConfidenceMeter(value: doc.avgConfidence, width: 70)),
              if (doc.uploadedToCloud) ...[
                const SizedBox(width: 10),
                const Tooltip(message: 'Parts were checked by Gemini (cloud)', child: Icon(Icons.cloud_done_outlined, size: 18)),
              ],
            ],
            const SizedBox(width: 12),
            docStatusPill(doc),
            if (onDelete != null)
              PopupMenuButton<String>(
                tooltip: 'More',
                icon: const Icon(Icons.more_vert),
                onSelected: (v) => v == 'open' ? onOpen() : onDelete!(),
                itemBuilder: (_) => const [
                  PopupMenuItem(value: 'open', child: ListTile(leading: Icon(Icons.open_in_new), title: Text('Open'))),
                  PopupMenuItem(value: 'delete', child: ListTile(leading: Icon(Icons.delete_outline), title: Text('Delete'))),
                ],
              )
            else
              const Padding(padding: EdgeInsets.only(left: 8), child: Icon(Icons.chevron_right)),
          ]);
        }),
      ),
    );
  }
}
