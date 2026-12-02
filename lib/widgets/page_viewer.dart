import 'package:material_ui/material_ui.dart';

import '../models/document_result.dart';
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
  });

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
                if (showBoxes) CustomPaint(painter: _BoxPainter(boxed, selectedId)),
              ]),
            );
          }),
        ),
      ),
    );
  }
}

class _BoxPainter extends CustomPainter {
  _BoxPainter(this.regions, this.selectedId);
  final List<Region> regions;
  final String? selectedId;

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
  }

  @override
  bool shouldRepaint(covariant _BoxPainter old) => old.selectedId != selectedId || old.regions != regions;
}
