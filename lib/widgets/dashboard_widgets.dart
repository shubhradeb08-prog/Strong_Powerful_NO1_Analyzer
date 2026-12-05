import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../theme/app_theme.dart';

/// A KPI tile: icon in a tinted circle, big number, label and an optional hint line.
class StatCard extends StatelessWidget {
  const StatCard({super.key, required this.icon, required this.color, required this.value, required this.label,
      this.hint, this.onTap});
  final IconData icon;
  final Color color;
  final String value, label;
  final String? hint;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final fg = readable(context, color);
    return Card(
      clipBehavior: Clip.antiAlias,
      child: InkWell(
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.all(18),
          child: Row(children: [
            Container(
              width: 48,
              height: 48,
              decoration: BoxDecoration(color: tint(context, color), borderRadius: BorderRadius.circular(14)),
              child: Icon(icon, color: fg),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text(value, style: t.textTheme.headlineSmall, maxLines: 1, overflow: TextOverflow.ellipsis),
                Text(label, maxLines: 1, overflow: TextOverflow.ellipsis,
                    style: t.textTheme.bodyMedium?.copyWith(color: t.colorScheme.onSurfaceVariant, height: 1.25)),
                if (hint != null)
                  Text(hint!, style: t.textTheme.bodySmall?.copyWith(color: fg, fontWeight: FontWeight.w600), maxLines: 1,
                      overflow: TextOverflow.ellipsis),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

/// Card with a title row and content.
class SectionCard extends StatelessWidget {
  const SectionCard({super.key, required this.title, this.icon, this.trailing, required this.child});
  final String title;
  final IconData? icon;
  final Widget? trailing;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            if (icon != null) ...[Icon(icon, size: 20, color: t.colorScheme.primary), const SizedBox(width: 8)],
            Expanded(child: Text(title, style: t.textTheme.titleMedium)),
            ?trailing,
          ]),
          const SizedBox(height: 14),
          child,
        ]),
      ),
    );
  }
}

/// Documents per day as rounded bars, with day labels and the count on hover.
class ActivityChart extends StatelessWidget {
  const ActivityChart({super.key, required this.timeline, this.height = 170});
  final List<(DateTime, int)> timeline;
  final double height;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    if (timeline.isEmpty) {
      return SizedBox(height: height, child: const Center(child: Text('No activity yet')));
    }
    final maxV = math.max(1, timeline.map((e) => e.$2).reduce(math.max));
    const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    return SizedBox(
      height: height,
      child: Row(crossAxisAlignment: CrossAxisAlignment.end, children: [
        for (final (i, e) in timeline.indexed)
          Expanded(
            child: Tooltip(
              message: '${e.$1.day}/${e.$1.month}: ${e.$2} document${e.$2 == 1 ? '' : 's'}',
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 3),
                child: Column(mainAxisAlignment: MainAxisAlignment.end, children: [
                  if (e.$2 > 0) Text('${e.$2}', style: t.textTheme.labelSmall),
                  const SizedBox(height: 4),
                  Flexible(
                    child: FractionallySizedBox(
                      heightFactor: e.$2 == 0 ? 0.03 : math.max(0.06, e.$2 / maxV),
                      child: Container(
                        decoration: BoxDecoration(
                          gradient: i == timeline.length - 1
                              ? const LinearGradient(colors: [Brand.gold, Color(0xFFE6C766)],
                                  begin: Alignment.bottomCenter, end: Alignment.topCenter)
                              : LinearGradient(
                                  colors: t.brightness == Brightness.dark
                                      ? const [Color(0xFF2B4C8C), Color(0xFF6E93E0)]
                                      : const [Brand.navy, Brand.blue],
                                  begin: Alignment.bottomCenter, end: Alignment.topCenter),
                          borderRadius: BorderRadius.circular(6),
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(days[e.$1.weekday - 1].substring(0, timeline.length > 10 ? 1 : 3),
                      style: t.textTheme.labelSmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
                ]),
              ),
            ),
          ),
      ]),
    );
  }
}

/// Reading quality as a stacked bar (high / medium / low / not sure) with a legend.
class QualityBreakdown extends StatelessWidget {
  const QualityBreakdown({super.key, required this.tiers});
  final Map<String, int> tiers;

  static const _items = [
    ('high', 'High', Brand.green),
    ('medium', 'Medium', Brand.amber),
    ('low', 'Low', Brand.red),
    ('unknown', 'Not sure', Brand.slate),
  ];

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final total = tiers.values.fold<int>(0, (a, b) => a + b);
    if (total == 0) return const Text('Quality appears here after your first document.');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ClipRRect(
        borderRadius: BorderRadius.circular(8),
        child: SizedBox(
          height: 14,
          child: Row(children: [
            for (final (k, _, c) in _items)
              if ((tiers[k] ?? 0) > 0) Expanded(flex: tiers[k]!, child: Container(color: c)),
          ]),
        ),
      ),
      const SizedBox(height: 14),
      for (final (k, label, c) in _items)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Row(children: [
            Container(width: 10, height: 10, decoration: BoxDecoration(color: c, shape: BoxShape.circle)),
            const SizedBox(width: 8),
            Expanded(child: Text(label)),
            Text('${tiers[k] ?? 0}', style: t.textTheme.titleSmall),
            SizedBox(
              width: 52,
              child: Text('${((tiers[k] ?? 0) * 100 / total).round()}%', textAlign: TextAlign.right,
                  style: t.textTheme.bodySmall?.copyWith(color: t.colorScheme.onSurfaceVariant)),
            ),
          ]),
        ),
    ]);
  }
}

/// File-type icon in a coloured rounded square.
class DocTypeBadge extends StatelessWidget {
  const DocTypeBadge({super.key, required this.kind, this.size = 40});
  final String kind;
  final double size;

  static (IconData, Color, String) style(String kind) => switch (kind) {
        'pdf' => (Icons.picture_as_pdf_rounded, Brand.red, 'PDF'),
        'word' => (Icons.description_rounded, Brand.blue, 'Word'),
        'image' => (Icons.image_rounded, Brand.teal, 'Photo'),
        _ => (Icons.insert_drive_file_rounded, Brand.slate, 'File'),
      };

  @override
  Widget build(BuildContext context) {
    final (icon, color, _) = style(kind);
    return Container(
      width: size,
      height: size,
      decoration: BoxDecoration(color: tint(context, color), borderRadius: BorderRadius.circular(size / 3.5)),
      child: Icon(icon, color: readable(context, color), size: size * 0.55),
    );
  }
}

/// Small coloured label, e.g. "3 to check" or "Done".
class Pill extends StatelessWidget {
  const Pill(this.text, {super.key, required this.color, this.icon});
  final String text;
  final Color color;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final fg = readable(context, color);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
          color: tint(context, color),
          borderRadius: BorderRadius.circular(20),
          border: Border.all(color: fg.withValues(alpha: 0.25))),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (icon != null) ...[Icon(icon, size: 14, color: fg), const SizedBox(width: 4)],
        Flexible(child: Text(text, style: TextStyle(color: fg, fontSize: 12.5, fontWeight: FontWeight.w600))),
      ]),
    );
  }
}

/// Status pill for a document summary.
Widget docStatusPill(DocSummary d) {
  if (d.status == 'failed') return const Pill('Failed', color: Brand.red, icon: Icons.error_outline);
  if (d.status != 'completed') return Pill(_cap(d.status), color: Brand.blue, icon: Icons.hourglass_top);
  if (d.needsReview > 0) {
    return Pill('${d.needsReview} to check', color: Brand.amber, icon: Icons.rate_review_outlined);
  }
  return const Pill('Ready', color: Brand.green, icon: Icons.check_circle_outline);
}

String _cap(String s) => s.isEmpty ? s : s[0].toUpperCase() + s.substring(1).replaceAll('_', ' ');

/// Reading quality as a short bar and percent.
class ConfidenceMeter extends StatelessWidget {
  const ConfidenceMeter({super.key, required this.value, this.width = 90});
  final double? value;
  final double width;

  @override
  Widget build(BuildContext context) {
    final v = value;
    if (v == null) {
      return Text('—', style: TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant));
    }
    final c = v >= 0.85 ? Brand.green : (v >= 0.55 ? Brand.amber : Brand.red);
    return Row(mainAxisSize: MainAxisSize.min, children: [
      SizedBox(
        width: width,
        child: ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(value: v, minHeight: 6, color: c, backgroundColor: c.withValues(alpha: 0.15)),
        ),
      ),
      const SizedBox(width: 8),
      Text('${(v * 100).round()}%', style: TextStyle(color: readable(context, c), fontWeight: FontWeight.w700, fontSize: 12.5)),
    ]);
  }
}

String relativeDate(DateTime? d) {
  if (d == null) return '';
  final l = d.toLocal(), now = DateTime.now();
  final diff = now.difference(l);
  String two(int v) => v.toString().padLeft(2, '0');
  if (diff.inMinutes < 1) return 'just now';
  if (diff.inMinutes < 60) return '${diff.inMinutes} min ago';
  if (diff.inHours < 24 && l.day == now.day) return 'today ${two(l.hour)}:${two(l.minute)}';
  if (diff.inDays < 2 && now.day != l.day) return 'yesterday ${two(l.hour)}:${two(l.minute)}';
  const m = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  return '${l.day} ${m[l.month - 1]} ${l.year}';
}

String compactNumber(int n) {
  if (n >= 1000000) return '${(n / 1000000).toStringAsFixed(1)}M';
  if (n >= 10000) return '${(n / 1000).toStringAsFixed(0)}k';
  if (n >= 1000) return '${(n / 1000).toStringAsFixed(1)}k';
  return '$n';
}
