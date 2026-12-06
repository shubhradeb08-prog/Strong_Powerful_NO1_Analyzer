import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

/// Bundled Bengali font, used for every Bengali letter (Latin text keeps the system font).
const bengaliFallback = ['HindSiliguri'];

/// Brand colours: deep maroon with an olive green accent. (Names kept for older code:
/// `navy` is the maroon, `gold` the olive.)
class Brand {
  static const navy = Color(0xFF6B1A2C);
  static const navyDeep = Color(0xFF2E0A13);
  static const blue = Color(0xFFA33A52);
  static const gold = Color(0xFF9AAA3E);
  static const goldLight = Color(0xFFC5D27E);
  static const green = Color(0xFF1E9E6A);
  static const amber = Color(0xFFE8A317);
  static const red = Color(0xFFD64545);
  static const slate = Color(0xFF64748B);
  static const violet = Color(0xFF7C5CDB);
  static const teal = Color(0xFF0E9AA7);

  static const heroGradient = LinearGradient(
    colors: [Color(0xFF2E0A13), Color(0xFF5A1626), Color(0xFF7E2237)],
    stops: [0, 0.55, 1],
    begin: Alignment.topLeft,
    end: Alignment.bottomRight,
  );

  /// The side menu is deep maroon in both light and dark mode.
  static const sidebar = Color(0xFF3A0D18);
  static const sidebarText = Color(0xFFEAD9DD);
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

const _light = _Palette(Color(0xFFF6F4EC), Colors.white, Color(0xFFE0D9C8), Color(0xFF24161A), Color(0xFF55474B),
    Brand.navy, Colors.white, Colors.white);
const _dark = _Palette(Color(0xFF150C0F), Color(0xFF221519), Color(0xFF45303A), Color(0xFFF5EFF0), Color(0xFFCFC0C4),
    Brand.goldLight, Color(0xFF1B2005), Color(0xFF2A1A1F));

ThemeData buildTheme(Brightness b) {
  final dark = b == Brightness.dark;
  final p = dark ? _dark : _light;
  final scheme = ColorScheme.fromSeed(
    seedColor: Brand.navy,
    brightness: b,
    primary: p.primary,
    onPrimary: p.onPrimary,
    secondary: dark ? const Color(0xFFE3A3B2) : const Color(0xFF55611C),
    surface: p.bg,
    onSurface: p.text,
    onSurfaceVariant: p.muted,
    outline: p.border,
    outlineVariant: p.border,
    surfaceContainerLowest: p.card,
    surfaceContainerLow: p.card,
    surfaceContainer: p.card,
    surfaceContainerHigh: dark ? const Color(0xFF2A1A1F) : const Color(0xFFFAF8F2),
    surfaceContainerHighest: dark ? const Color(0xFF332127) : const Color(0xFFEFEADF),
  );
  final base = ThemeData(colorScheme: scheme, useMaterial3: true, brightness: b, fontFamilyFallback: bengaliFallback);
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
        side: BorderSide(color: dark ? const Color(0xFF5A4048) : const Color(0xFFC9BBB0)),
        textStyle: const TextStyle(fontWeight: FontWeight.w600),
        padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      ),
    ),
    textButtonTheme: TextButtonThemeData(
      style: TextButton.styleFrom(
        foregroundColor: dark ? Brand.goldLight : const Color(0xFF55611C),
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
