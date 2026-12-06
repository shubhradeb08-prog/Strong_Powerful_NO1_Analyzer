import 'package:material_ui/material_ui.dart';

import '../models/document_result.dart';
import '../theme/app_theme.dart' show bengaliFallback;
import '../utils/format.dart';

/// Shows a rendered page with region boxes coloured by confidence tier.
/// Tapping a box selects that region.
class PageViewer extends StatelessWidget {
  const PageViewer({
    super.key,
    required this.imageUrl,
    required this.page,
    required this.selectedId,
    required this.onSelect,
    this.showBoxes = true,
    this.suggestions = const {},
  });

  /// Suggested corrections by region id, drawn as a label on the box.
  final Map<String, String> suggestions;

  final String imageUrl;
  final PageResult page;
  final String? selectedId;
  final ValueChanged<Region> onSelect;
  final bool showBoxes;

  @override
  Widget build(BuildContext context) {
    final w = (page.widthPx ?? 1000).toDouble();
    final h = (page.heightPx ?? 1400).toDouble();
    final boxed = page.regions.where((r) => r.bbox != null && r.bbox!.area < 0.5).toList();
    return InteractiveViewer(
      maxScale: 6,
      child: Center(
        child: AspectRatio(
          aspectRatio: w / h,
          child: LayoutBuilder(builder: (context, c) {
            return GestureDetector(
              onTapUp: (d) {
                final x = d.localPosition.dx / c.maxWidth, y = d.localPosition.dy / c.maxHeight;
                final hit = boxed.where((r) => r.bbox!.contains(x, y)).toList()
                  ..sort((a, b) => a.bbox!.area.compareTo(b.bbox!.area));
                if (hit.isNotEmpty) onSelect(hit.first);
              },
              child: Stack(fit: StackFit.expand, children: [
                DecoratedBox(
                  decoration: BoxDecoration(color: Colors.white, boxShadow: [
                    BoxShadow(color: Colors.black.withValues(alpha: 0.15), blurRadius: 8),
                  ]),
                  child: Image.network(imageUrl, fit: BoxFit.fill, errorBuilder: (context, _, _) {
                    return const Center(child: Text('Page image not available'));
                  }),
                ),
                if (showBoxes) CustomPaint(painter: _BoxPainter(boxed, selectedId, suggestions)),
              ]),
            );
          }),
        ),
      ),
    );
  }
}

class _BoxPainter extends CustomPainter {
  _BoxPainter(this.regions, this.selectedId, this.suggestions);
  final List<Region> regions;
  final String? selectedId;
  final Map<String, String> suggestions;

  static const _labelColor = Color(0xFF5B6B1E); // olive: a suggested correction

  void _label(Canvas canvas, Size size, Rect box, String text) {
    final fontSize = (box.height * 0.55).clamp(10.0, 16.0);
    final tp = TextPainter(
      text: TextSpan(text: '✎ $text', style: TextStyle(color: Colors.white, fontSize: fontSize, fontWeight: FontWeight.w600,
          fontFamilyFallback: bengaliFallback)),
      textDirection: TextDirection.ltr,
      maxLines: 1,
      ellipsis: '…',
    )..layout(maxWidth: size.width);
    // beside the box when there is room, so the printed text stays visible; else above it
    var left = box.right + 6;
    var top = box.center.dy - tp.height / 2 - 1;
    if (left + tp.width + 8 > size.width) {
      left = box.left.clamp(0.0, (size.width - tp.width - 8).clamp(0.0, size.width));
      top = box.top - tp.height - 4;
      if (top < 0) top = box.bottom + 2;
    }
    final bg = RRect.fromRectAndRadius(Rect.fromLTWH(left, top, tp.width + 8, tp.height + 2), const Radius.circular(4));
    canvas.drawRRect(bg, Paint()..color = _labelColor.withValues(alpha: 0.92));
    tp.paint(canvas, Offset(left + 4, top + 1));
  }

  @override
  void paint(Canvas canvas, Size size) {
    for (final r in regions) {
      final b = r.bbox!;
      final rect = Rect.fromLTRB(b.x0 * size.width, b.y0 * size.height, b.x1 * size.width, b.y1 * size.height);
      final color = r.humanVerified ? const Color(0xFF1565C0) : tierColor(r.tier);
      final selected = r.id == selectedId;
      canvas.drawRect(rect, Paint()..color = color.withValues(alpha: selected ? 0.28 : 0.10));
      canvas.drawRect(
        rect,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = selected ? 2.5 : 1.2
          ..color = color,
      );
    }
    for (final r in regions) {
      final t = suggestions[r.id];
      if (t == null) continue;
      final b = r.bbox!;
      _label(canvas, size, Rect.fromLTRB(b.x0 * size.width, b.y0 * size.height, b.x1 * size.width, b.y1 * size.height), t);
    }
  }

  @override
  bool shouldRepaint(covariant _BoxPainter old) =>
      old.selectedId != selectedId || old.regions != regions || old.suggestions != suggestions;
}
