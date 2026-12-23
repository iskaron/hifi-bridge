/// The app's Material theme from the web UI's theme tokens. Kept free of
/// platform code so the web build (lib/main_web.dart) can use it too.
library;

import 'package:flutter/material.dart';

import '../theming.dart';
import 'brand.dart';

ThemeData appTheme(Brightness brightness, [ThemeSpec? spec]) {
  final theme = spec ?? ThemeSpec.builtIn('spectrum');
  Color t(String name) => theme.token(brightness, name);
  final scheme =
      ColorScheme.fromSeed(
        seedColor: t('accent'),
        brightness: brightness,
      ).copyWith(
        primary: t('accent'),
        onPrimary: t('accent-ink'),
        primaryContainer: t('accent-soft'),
        onPrimaryContainer: t('ink'),
        secondaryContainer: t('accent-soft'),
        onSecondaryContainer: t('ink'),
        surface: t('bg'),
        onSurface: t('ink'),
        onSurfaceVariant: t('muted'),
        surfaceContainerLow: t('surface'),
        surfaceContainer: t('surface'),
        surfaceContainerHigh: t('surface'),
        surfaceContainerHighest: t('raised'),
        outlineVariant: t('line'),
        error: t('danger'),
      );
  final base = ThemeData(colorScheme: scheme);
  TextStyle? serif(TextStyle? style) =>
      theme.serifHeadings ? style?.copyWith(fontFamily: 'serif') : style;
  final text = base.textTheme;
  return base.copyWith(
    textTheme: text.copyWith(
      displayMedium: serif(text.displayMedium),
      headlineSmall: serif(text.headlineSmall),
      titleLarge: serif(text.titleLarge),
      titleMedium: serif(text.titleMedium),
    ),
    scaffoldBackgroundColor: scheme.surface,
    cardTheme: CardThemeData(
      elevation: 0,
      color: scheme.surfaceContainerHigh,
      margin: EdgeInsets.zero,
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(24)),
    ),
    inputDecorationTheme: const InputDecorationTheme(
      border: OutlineInputBorder(
        borderRadius: BorderRadius.all(Radius.circular(16)),
      ),
    ),
    extensions: [
      Brand(
        gradient: theme.gradient,
        tile: theme.tile,
        rule: !theme.serifHeadings,
        spec: theme,
      ),
    ],
  );
}
