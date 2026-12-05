import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

/// Brand colours: midnight navy with a warm gold accent, like a private-banking statement.
class Brand {
  static const navy = Color(0xFF0B1F44);
  static const navyDeep = Color(0xFF071430);
  static const blue = Color(0xFF2557D6);
  static const gold = Color(0xFFC9A227);
  static const goldLight = Color(0xFFE6C766);
  static const green = Color(0xFF1E9E6A);
  static const amber = Color(0xFFE8A317);
  static const red = Color(0xFFD64545);
  static const slate = Color(0xFF64748B);
  static const violet = Color(0xFF7C5CDB);
  static const teal = Color(0xFF0E9AA7);

  static const heroGradient = LinearGradient(
    colors: [Color(0xFF071430), Color(0xFF0F2A5C), Color(0xFF173B7D)],
    stops: [0, 0.55, 1],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );

  /// The side menu is midnight navy in both light and dark mode.
  static const sidebar = Color(0xFF0A1A3A);
  static const sidebarText = Color(0xFFC9D3E6);
}

/// [c] adjusted so text and icons drawn in it stay easy to read on the current background:
/// darker on light pages, lighter on dark pages.
Color readable(BuildContext context, Color c) {
  final dark = Theme.of(context).brightness == Brightness.dark;
  final hsl = HSLColor.fromColor(c);
  if (dark) {
    return hsl.withLightness(math.max(hsl.lightness, 0.74)).withSaturation(math.min(hsl.saturation, 0.8)).toColor();
  }
  return hsl.withLightness(math.min(hsl.lightness, 0.36)).toColor();
}

/// Soft background for a coloured badge or icon tile.
Color tint(BuildContext context, Color c) =>
    c.withValues(alpha: Theme.of(context).brightness == Brightness.dark ? 0.22 : 0.11);

class _Palette {
  final Color bg, card, border, text, muted, primary, onPrimary, input;
  const _Palette(this.bg, this.card, this.border, this.text, this.muted, this.primary, this.onPrimary, this.input);
}

const _light = _Palette(Color(0xFFF3F5F9), Colors.white, Color(0xFFD9E0EB), Color(0xFF0F172A), Color(0xFF3E4A5E),
    Brand.navy, Colors.white, Colors.white);
const _dark = _Palette(Color(0xFF0A0F1D), Color(0xFF131B2E), Color(0xFF2B3753), Color(0xFFF1F4F9), Color(0xFFB7C3D7),
    Brand.goldLight, Color(0xFF1B1405), Color(0xFF182238));

ThemeData buildTheme(Brightness b) {
  final dark = b == Brightness.dark;
  final p = dark ? _dark : _light;
  final scheme = ColorScheme.fromSeed(
    seedColor: Brand.navy,
    brightness: b,
    primary: p.primary,
    onPrimary: p.onPrimary,
    secondary: dark ? const Color(0xFF9DBBFF) : const Color(0xFF9A7116),
    surface: p.bg,
    onSurface: p.text,
    onSurfaceVariant: p.muted,
    outline: p.border,
    outlineVariant: p.border,
    surfaceContainerLowest: p.card,
    surfaceContainerLow: p.card,
    surfaceContainer: p.card,
    surfaceContainerHigh: dark ? const Color(0xFF1A2339) : const Color(0xFFF7F9FC),
    surfaceContainerHighest: dark ? const Color(0xFF212B44) : const Color(0xFFEDF1F7),
  );
  final base = ThemeData(colorScheme: scheme, useMaterial3: true, brightness: b);
  final text = base.textTheme.apply(bodyColor: p.text, displayColor: p.text);
  final radius = BorderRadius.circular(14);
  final disabledBg = p.text.withValues(alpha: dark ? 0.14 : 0.10);
  final disabledFg = p.text.withValues(alpha: 0.55);
  return base.copyWith(
    scaffoldBackgroundColor: p.bg,
    cardTheme: CardThemeData(
      elevation: dark ? 0 : 1.5,
      shadowColor: Brand.navy.withValues(alpha: 0.10),
      color: p.card,
      surfaceTintColor: Colors.transparent,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(18), side: BorderSide(color: p.border)),
    ),
    dialogTheme: DialogThemeData(
      backgroundColor: p.card,
      surfaceTintColor: Colors.transparent,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(22), side: BorderSide(color: p.border)),
      titleTextStyle: text.headlineSmall?.copyWith(fontWeight: FontWeight.w700, color: p.text),
    ),
    dividerTheme: DividerThemeData(color: p.border, space: 1),
    appBarTheme: AppBarTheme(
      backgroundColor: p.bg,
      foregroundColor: p.text,
      surfaceTintColor: Colors.transparent,
      elevation: 0,
      centerTitle: false,
      titleTextStyle: text.titleLarge?.copyWith(fontWeight: FontWeight.w700, color: p.text),
    ),
    navigationRailTheme: NavigationRailThemeData(
      backgroundColor: Brand.sidebar,
      indicatorColor: Brand.gold.withValues(alpha: 0.20),
      indicatorShape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      selectedIconTheme: const IconThemeData(color: Brand.goldLight),
      unselectedIconTheme: const IconThemeData(color: Brand.sidebarText),
      selectedLabelTextStyle: const TextStyle(color: Brand.goldLight, fontWeight: FontWeight.w700, fontSize: 14),
      unselectedLabelTextStyle: const TextStyle(color: Brand.sidebarText, fontWeight: FontWeight.w500, fontSize: 14),
    ),
    inputDecorationTheme: InputDecorationTheme(
      filled: true,
      fillColor: p.input,
      hintStyle: TextStyle(color: p.muted),
      labelStyle: TextStyle(color: p.muted),
      prefixIconColor: p.muted,
      border: OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide(color: p.border)),
      enabledBorder: OutlineInputBorder(borderRadius: BorderRadius.circular(12), borderSide: BorderSide(color: p.border)),
      focusedBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12), borderSide: BorderSide(color: dark ? Brand.goldLight : Brand.navy, width: 1.6)),
      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
    ),
    filledButtonTheme: FilledButtonThemeData(
      style: FilledButton.styleFrom(
        backgroundColor: p.primary,
        foregroundColor: p.onPrimary,
        disabledBackgroundColor: disabledBg,
        disabledForegroundColor: disabledFg,
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
        padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    ),
    outlinedButtonTheme: OutlinedButtonThemeData(
      style: OutlinedButton.styleFrom(
        foregroundColor: dark ? p.text : Brand.navy,
        disabledForegroundColor: disabledFg,
        side: BorderSide(color: dark ? const Color(0xFF3B4866) : const Color(0xFFB9C3D4)),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: dark ? Brand.goldLight : const Color(0xFF173B7D),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
      ),
    ),
    iconTheme: IconThemeData(color: p.muted),
    listTileTheme: ListTileThemeData(
      iconColor: p.muted,
      textColor: p.text,
      selectedColor: dark ? Brand.goldLight : Brand.navy,
      selectedTileColor: (dark ? Brand.goldLight : Brand.navy).withValues(alpha: dark ? 0.12 : 0.07),
      shape: RoundedRectangleBorder(borderRadius: radius),
    ),
    checkboxTheme: CheckboxThemeData(
      fillColor: WidgetStateProperty.resolveWith((s) => s.contains(WidgetState.selected) ? p.primary : null),
      checkColor: WidgetStatePropertyAll(p.onPrimary),
    ),
    progressIndicatorTheme: ProgressIndicatorThemeData(color: dark ? Brand.goldLight : Brand.navy),
    tooltipTheme: TooltipThemeData(
      decoration: BoxDecoration(color: Brand.navyDeep, borderRadius: BorderRadius.circular(8)),
      textStyle: const TextStyle(color: Colors.white, fontSize: 13),
    ),
    snackBarTheme: const SnackBarThemeData(
      backgroundColor: Brand.navyDeep,
      contentTextStyle: TextStyle(color: Colors.white),
      actionTextColor: Brand.goldLight,
      behavior: SnackBarBehavior.floating,
    ),
    chipTheme: base.chipTheme.copyWith(shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20))),
    textTheme: text.copyWith(
      headlineSmall: text.headlineSmall?.copyWith(fontWeight: FontWeight.w700, letterSpacing: -0.2),
      titleLarge: text.titleLarge?.copyWith(fontWeight: FontWeight.w700),
      titleMedium: text.titleMedium?.copyWith(fontWeight: FontWeight.w600),
      bodyMedium: text.bodyMedium?.copyWith(fontSize: 14.5, height: 1.4),
      bodySmall: text.bodySmall?.copyWith(fontSize: 13, color: p.muted, height: 1.35),
      labelMedium: text.labelMedium?.copyWith(color: p.muted),
    ),
  );
}
