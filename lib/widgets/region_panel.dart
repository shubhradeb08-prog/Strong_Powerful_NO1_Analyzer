import 'package:material_ui/material_ui.dart';

import '../models/document_result.dart';
import '../theme/app_theme.dart';
import '../utils/format.dart';

class TierChip extends StatelessWidget {
  const TierChip(this.tier, {super.key, this.verified = false});
  final Tier tier;
  final bool verified;
  @override
  Widget build(BuildContext context) {
    final c = readable(context, verified ? const Color(0xFF1565C0) : tierColor(tier));
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: c.withValues(alpha: 0.12), borderRadius: BorderRadius.circular(12),
          border: Border.all(color: c.withValues(alpha: 0.6))),
      child: Text(verified ? 'Checked' : tierLabel(tier),
          style: TextStyle(color: c, fontSize: 12, fontWeight: FontWeight.w600)),
    );
  }
}

/// Details of one region with a correction box.
class RegionPanel extends StatefulWidget {
  const RegionPanel({super.key, required this.region, required this.onSave});
  final Region region;
  final Future<void> Function(String? text) onSave;

  @override
  State<RegionPanel> createState() => _RegionPanelState();
}

class _RegionPanelState extends State<RegionPanel> {
  late final TextEditingController _c = TextEditingController(text: widget.region.text ?? '');
  bool _saving = false;

  @override
  void didUpdateWidget(covariant RegionPanel old) {
    super.didUpdateWidget(old);
    if (old.region.id != widget.region.id) _c.text = widget.region.text ?? '';
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  Future<void> _save(String? text) async {
    setState(() => _saving = true);
    try {
      await widget.onSave(text);
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.region;
    final theme = Theme.of(context);
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        Expanded(child: Text('Region ${r.id}', style: theme.textTheme.titleMedium)),
        TierChip(r.tier, verified: r.humanVerified),
      ]),
      const SizedBox(height: 8),
      Wrap(spacing: 12, runSpacing: 4, children: [
        Text('Source: ${sourceLabel(r.source)}'),
        if (r.providerId != null) Text('Engine: ${r.providerId}'),
        if (r.confidence != null) Text('Score: ${(r.confidence! * 100).toStringAsFixed(0)}%'),
        Text('Status: ${uncertaintyLabel(r.uncertainty)}'),
        if (r.type != 'unknown') Text('Type: ${r.type.replaceAll('_', ' ')}'),
      ]),
      if (r.warnings.isNotEmpty) ...[
        const SizedBox(height: 8),
        for (final w in r.warnings)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(Icons.info_outline, size: 16, color: theme.colorScheme.outline),
              const SizedBox(width: 6),
              Expanded(child: Text(w, style: theme.textTheme.bodySmall)),
            ]),
          ),
      ],
      if (r.hasOpenSuggestion) ...[
        const SizedBox(height: 8),
        Container(
          key: const Key('lineSuggestion'),
          padding: const EdgeInsets.all(10),
          decoration: BoxDecoration(
            color: theme.colorScheme.secondary.withValues(alpha: 0.10),
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: theme.colorScheme.secondary.withValues(alpha: 0.45)),
          ),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Suggested: ${r.suggestionKind}', style: theme.textTheme.labelLarge),
            const SizedBox(height: 4),
            Text(r.suggestion!, style: theme.textTheme.bodyLarge?.copyWith(fontWeight: FontWeight.w700)),
            if (r.suggestionReason != null) Text(r.suggestionReason!, style: theme.textTheme.bodySmall),
            const SizedBox(height: 6),
            Wrap(spacing: 8, children: [
              FilledButton.tonal(
                  key: const Key('useLineSuggestion'),
                  onPressed: _saving ? null : () => _save(r.suggestion),
                  child: const Text('Use')),
              TextButton(onPressed: () => _c.text = r.suggestion!, child: const Text('Put in the box to edit')),
            ]),
          ]),
        ),
      ],
      if (r.candidates.isNotEmpty) ...[
        const SizedBox(height: 8),
        Text('Other readings', style: theme.textTheme.labelLarge),
        Wrap(spacing: 8, children: [
          for (final c in r.candidates)
            ActionChip(label: Text(c.text), onPressed: () => _c.text = c.text,
                tooltip: 'Use this reading (from ${c.providerId ?? 'engine'})'),
        ]),
      ],
      const SizedBox(height: 16),
      TextField(
        controller: _c,
        minLines: 2,
        maxLines: 6,
        decoration: const InputDecoration(
          labelText: 'Correct text',
          helperText: 'Type exactly what the original shows. Saving marks it as checked.',
          border: OutlineInputBorder(),
        ),
      ),
      const SizedBox(height: 12),
      Row(children: [
        FilledButton.icon(
          onPressed: _saving ? null : () => _save(_c.text.trim().isEmpty ? null : _c.text),
          icon: const Icon(Icons.check),
          label: const Text('Save as checked'),
        ),
        const SizedBox(width: 8),
        TextButton(
          onPressed: _saving ? null : () => _save('[UNREADABLE]'),
          child: const Text('Mark unreadable'),
        ),
      ]),
    ]);
  }
}
