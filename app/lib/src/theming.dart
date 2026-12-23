/// Built-in and imported colour themes. An imported theme is data only: a
/// strict schema of #rrggbb values and two enums, checked for readability.
/// The WebUI applies the same rules (brand/themes.json, theme-vectors.json).
library;

import 'dart:convert';
import 'dart:math';

import 'package:flutter/material.dart';

import 'theme_tokens.g.dart';

const themeLimit = 8192;

enum ThemeProblem { size, format, value, contrast }

class ThemeRejected implements Exception {
  const ThemeRejected(this.problem);
  final ThemeProblem problem;
  @override
  String toString() => 'ThemeRejected(${problem.name})';
}

double _luminance(String hex) => _color(hex).computeLuminance();

double contrastRatio(String a, String b) {
  final x = _luminance(a) + 0.05, y = _luminance(b) + 0.05;
  return max(x, y) / min(x, y);
}

Color _color(String hex) =>
    Color(0xFF000000 | int.parse(hex.substring(1), radix: 16));

final _hex = RegExp(r'^#[0-9a-fA-F]{6}$');
final _unsafeName = RegExp(r'[\x00-\x1f\x7f<>]');

class ThemeSpec {
  ThemeSpec._(this._json);

  final Map<String, Object?> _json;

  String get name => _json['name'] as String;
  bool get serifHeadings => _json['headings'] == 'serif';
  List<String> get _stops => (_json['gradient'] as List).cast<String>();
  List<Color> get gradient => [for (final c in _stops) _color(c)];

  Map<String, String> hex(Brightness brightness) =>
      (_json[brightness.name] as Map).cast<String, String>();
  Color token(Brightness brightness, String name) =>
      _color(hex(brightness)[name]!);

  /// The background of the mark: the same dark tile in light and dark.
  Color get tile => token(Brightness.dark, 'bg');

  static ThemeSpec builtIn(String family) =>
      ThemeSpec._({...builtInThemes[family] ?? builtInThemes['spectrum']!});

  /// The theme for stored preferences; anything unusable means Spectrum.
  static ThemeSpec resolve(String family, String? custom) {
    if (family != 'custom') return builtIn(family);
    try {
      return parse(custom ?? '');
    } on ThemeRejected {
      return builtIn('spectrum');
    }
  }

  static ThemeSpec parse(String text) {
    Never reject(ThemeProblem p) => throw ThemeRejected(p);
    if (text.length > themeLimit) reject(ThemeProblem.size);
    final Object? decoded;
    try {
      decoded = jsonDecode(text);
    } on FormatException {
      reject(ThemeProblem.format);
    }
    bool object(Object? o, List<String> keys) =>
        o is Map && o.length == keys.length && keys.every(o.containsKey);
    bool colour(Object? c) => c is String && _hex.hasMatch(c);

    const keys = [
      'format', 'version', 'name', 'headings', 'gradient', 'light', 'dark', //
    ];
    if (!object(decoded, keys)) reject(ThemeProblem.format);
    final j = (decoded as Map).cast<String, Object?>();
    if (j['format'] != themeFormat || j['version'] != themeVersion) {
      reject(ThemeProblem.format);
    }
    final name = j['name'], gradient = j['gradient'];
    if (name is! String ||
        name.trim().isEmpty ||
        name.length > 40 ||
        _unsafeName.hasMatch(name) ||
        (j['headings'] != 'sans' && j['headings'] != 'serif') ||
        gradient is! List ||
        gradient.length != 3 ||
        !gradient.every(colour)) {
      reject(ThemeProblem.value);
    }
    for (final mode in ['light', 'dark']) {
      final m = j[mode];
      if (!object(m, themeTokenNames) ||
          !themeTokenNames.every((k) => colour((m as Map)[k]))) {
        reject(ThemeProblem.value);
      }
      final t = (m as Map).cast<String, String>();
      for (final (fg, bg, least) in themeContrast) {
        if (contrastRatio(t[fg]!, t[bg]!) < least) {
          reject(ThemeProblem.contrast);
        }
      }
    }
    final tile = (j['dark'] as Map)['bg'] as String;
    if (gradient.any((c) => contrastRatio(c as String, tile) < 3)) {
      reject(ThemeProblem.contrast);
    }
    return ThemeSpec._(j);
  }

  String export() => const JsonEncoder.withIndent('  ').convert({
    'format': themeFormat,
    'version': themeVersion,
    for (final k in ['name', 'headings', 'gradient', 'light', 'dark'])
      k: _json[k],
  });

  /// What the home screen widgets need.
  String widgetPalette(String mode) => jsonEncode({
    'mode': mode,
    for (final b in Brightness.values)
      b.name: {
        for (final k in [
          'surface', 'ink', 'muted', 'accent', 'accent-ink', 'line', //
        ])
          k: hex(b)[k],
      },
  });
}
