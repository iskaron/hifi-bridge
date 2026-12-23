import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/theming.dart';
import 'package:hifi_bridge/src/ui/brand.dart';
import 'package:hifi_bridge/src/ui/common.dart';

import '../test_support/fakes.dart';

double contrast(Color a, Color b) {
  final x = a.computeLuminance() + 0.05, y = b.computeLuminance() + 0.05;
  return x > y ? x / y : y / x;
}

void main() {
  // Generated from brand/themes.json; the WebUI test judges the same files.
  final vectors =
      jsonDecode(File('test_support/theme-vectors.json').readAsStringSync())
          as Map<String, dynamic>;

  test('every valid theme file is accepted and survives export', () {
    for (final text in (vectors['valid'] as List).cast<String>()) {
      final theme = ThemeSpec.parse(text);
      expect(ThemeSpec.parse(theme.export()).export(), theme.export());
    }
  });

  test('every malformed theme file is rejected', () {
    for (final entry in (vectors['invalid'] as Map).entries) {
      expect(
        () => ThemeSpec.parse(entry.value as String),
        throwsA(isA<ThemeRejected>()),
        reason: entry.key as String,
      );
      expect(
        ThemeSpec.resolve('custom', entry.value as String).name,
        'Spectrum',
      );
    }
  });

  test('both built-in themes keep text readable in light and dark', () {
    for (final family in ['spectrum', 'classic']) {
      final spec = ThemeSpec.builtIn(family);
      expect(ThemeSpec.parse(spec.export()).name, spec.name);
      for (final brightness in Brightness.values) {
        final s = appTheme(brightness, spec).colorScheme;
        for (final (fg, bg) in [
          (s.onSurface, s.surface),
          (s.onSurface, s.surfaceContainerHigh),
          (s.onSurfaceVariant, s.surfaceContainerHigh),
          (s.onPrimary, s.primary),
          (s.primary, s.surface),
          (s.onPrimaryContainer, s.primaryContainer),
          (s.onSecondaryContainer, s.secondaryContainer),
          (s.error, s.surfaceContainerHigh),
        ]) {
          expect(
            contrast(fg, bg),
            greaterThanOrEqualTo(4.5),
            reason: '$family $brightness $fg on $bg',
          );
        }
      }
    }
  });

  group('stored preferences', () {
    test('an older install gets Spectrum and keeps light/dark', () async {
      final kv = MemoryStore();
      await kv.write('theme', 'dark');
      await kv.write('language', 'de');
      final p = await BridgeStore(kv).preferences();
      expect(
        (p.theme, p.language, p.family, p.custom),
        ('dark', 'de', 'spectrum', null),
      );
    });

    test('a damaged theme or unknown family falls back', () async {
      final kv = MemoryStore();
      await kv.write('themeFamily', 'custom');
      await kv.write('customTheme', '{"format":"x"}');
      final p = await BridgeStore(kv).preferences();
      expect((p.family, p.custom), ('spectrum', null));
      await kv.write('themeFamily', 'neon');
      expect((await BridgeStore(kv).preferences()).family, 'spectrum');
    });

    test('import, classic and reset round trip', () async {
      final store = BridgeStore(MemoryStore());
      final file = (vectors['valid'] as List).first as String;
      await store.setPreferences(const Preferences().imported(file));
      expect((await store.preferences()).family, 'custom');
      await store.setPreferences(
        (await store.preferences()).copyWith(family: 'classic'),
      );
      expect((await store.preferences()).custom, file);
      await store.setPreferences((await store.preferences()).resetTheme());
      final p = await store.preferences();
      expect((p.family, p.custom), ('spectrum', null));
    });
  });

  testWidgets('import in the settings rejects, applies and resets', (
    tester,
  ) async {
    final rig = Rig();
    Future<void> settle() async {
      for (var i = 0; i < 8; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
    }

    Future<void> tap(Finder f) async {
      await tester.ensureVisible(f);
      await settle();
      await tester.tap(f);
      await settle();
    }

    await tester.pumpWidget(HifiBridgeApp(services: rig.services));
    await settle();
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    Color tile() => Theme.of(
      tester.element(find.byType(BrandMark)),
    ).extension<Brand>()!.tile;
    expect(tile(), const Color(0xFF111827));

    await tap(find.byKey(const Key('menu')));
    await tap(find.text('App settings'));
    await tap(find.byKey(const Key('themeImport')));
    await tester.enterText(
      find.byKey(const Key('themeText')),
      (vectors['invalid'] as Map)['injection'] as String,
    );
    await tap(find.byKey(const Key('themeApply')));
    expect(find.textContaining('not allowed'), findsOneWidget);
    expect(tile(), const Color(0xFF111827));

    await tester.enterText(
      find.byKey(const Key('themeText')),
      (vectors['valid'] as List)[1] as String, // the Classic export
    );
    await tap(find.byKey(const Key('themeApply')));
    expect(tile(), isNot(const Color(0xFF111827)));
    expect((await rig.store.preferences()).family, 'custom');
    expect(rig.widgets.themes.last, contains('"surface"'));

    await tap(find.byKey(const Key('themeReset')));
    expect(tile(), const Color(0xFF111827));
    expect((await rig.store.preferences()).custom, null);
  });
}
