/// The classic web UI's look as Flutter values: colour tokens (brand/themes.json
/// through ThemeSpec), the type scale, spacing and shadows of
/// bridge/btbridge/webui/static/app.css. 1 rem = 16 logical px.
library;

import 'dart:math' as math;
import 'package:flutter/material.dart';

import '../theming.dart';
import '../ui/brand.dart';
import 'strings.g.dart';

const double rem = 16;
const String fontFamily = 'BridgeSans';

/// CSS `clamp(min, vw * factor, max)`.
double clampVw(double vw, double min, double factor, double max) =>
    (vw * factor).clamp(min, max).toDouble();

/// A CSS `box-shadow` blur radius as Flutter's [BoxShadow.blurRadius]
/// (CSS: sigma = blur / 2; Flutter: sigma = blurRadius * 0.57735 + 0.5).
double cssBlur(double blur) => math.max(0, (blur / 2 - 0.5) / 0.57735);

@immutable
class WebLook {
  WebLook(this.spec, this.brightness, {this.lang = 'de', this.native = false})
    : _strings = statusStrings[lang] ?? statusStrings['en']!;

  final ThemeSpec spec;
  final Brightness brightness;
  final String lang;

  /// The Android app's own design: the same pages and models, drawn with the app's Material components, type and colours (no web
  /// frame, no pixel replica of the CSS). The web build never sets it.
  final bool native;
  final Map<String, String> _strings;

  Color _t(String name) => spec.token(brightness, name);
  Color get bg => _t('bg');
  Color get surface => _t('surface');
  Color get raised => _t('raised');
  Color get ink => _t('ink');
  Color get muted => _t('muted');
  Color get line => _t('line');
  Color get accent => _t('accent');
  Color get accentInk => _t('accent-ink');
  Color get accentSoft => _t('accent-soft');
  Color get warn => _t('warn');
  Color get ok => _t('ok');
  Color get danger => _t('danger');
  Color get focus => _t('focus');
  List<Color> get gradient => spec.gradient;
  bool get dark => brightness == Brightness.dark;

  /// `--shadow`.
  List<BoxShadow> get shadow => dark
      ? [
          BoxShadow(
            color: const Color(0x66000000),
            offset: const Offset(0, 1),
            blurRadius: cssBlur(2),
          ),
          BoxShadow(
            color: const Color(0x59000000),
            offset: const Offset(0, 10),
            blurRadius: cssBlur(30),
          ),
        ]
      : [
          BoxShadow(
            color: const Color(0x0F281E0A),
            offset: const Offset(0, 1),
            blurRadius: cssBlur(2),
          ),
          BoxShadow(
            color: const Color(0x0F281E0A),
            offset: const Offset(0, 8),
            blurRadius: cssBlur(24),
          ),
        ];

  /// `body { font: 16px/1.55 var(--sans) }`.
  TextStyle get body => native
      ? TextStyle(
          fontSize: .95 * rem,
          height: 1.35,
          color: ink,
          fontWeight: FontWeight.w400,
        )
      : TextStyle(
          fontFamily: fontFamily,
          fontSize: rem,
          height: 1.55,
          color: ink,
          fontWeight: FontWeight.w400,
          leadingDistribution: TextLeadingDistribution.even,
        );

  /// `h2`: 1.15rem, weight 600 (Liberation Sans has 400 and 700; browsers use 700).
  TextStyle get h2 => native
      ? body.copyWith(fontSize: 1.05 * rem, fontWeight: FontWeight.w600)
      : body.copyWith(
          fontSize: 1.15 * rem,
          fontWeight: FontWeight.w700,
          letterSpacing: .005 * 1.15 * rem,
        );

  /// `.eyebrow`, `.facts dt`, `.metrics dt`: small caps-like labels.
  TextStyle label({double spacing = .1}) => body.copyWith(
    fontSize: .75 * rem,
    letterSpacing: spacing * .75 * rem,
    color: muted,
  );

  /// `.help`, `.muted`.
  TextStyle get help => body.copyWith(fontSize: .9 * rem, color: muted);

  /// `button`: 600 1rem/1.
  TextStyle get button => body.copyWith(fontWeight: FontWeight.w700, height: 1);

  TextStyle get tabular =>
      const TextStyle(fontFeatures: [FontFeature.tabularFigures()]);

  String t(String key, [Map<String, Object> vars = const {}]) {
    var s = _strings[key] ?? key;
    vars.forEach((k, v) => s = s.replaceAll('{$k}', '$v'));
    return s;
  }

  /// views.duration_text: "5 Minuten" / "90 Sekunden".
  String duration(int seconds) {
    if (seconds % 60 != 0) return t('duration.seconds', {'n': seconds});
    return seconds == 60
        ? t('duration.minute')
        : t('duration.minutes', {'n': seconds ~/ 60});
  }

  /// views.fmt: the number as sent plus the unit, "–" if unknown.
  static String fmt(num? v, [String unit = '']) => v == null ? '–' : '$v$unit';

  static WebLook of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<WebLookScope>()!.look;

  /// The look of the Android app: the user's theme (the tokens the Material theme was built from) in the app's own design.
  static WebLook forApp(BuildContext context) {
    final theme = Theme.of(context);
    final lang = Localizations.localeOf(context).languageCode == 'en'
        ? 'en'
        : 'de';
    return WebLook(
      theme.extension<Brand>()?.spec ?? ThemeSpec.builtIn('spectrum'),
      theme.brightness,
      lang: lang,
      native: true,
    );
  }
}

class WebLookScope extends InheritedWidget {
  const WebLookScope({super.key, required this.look, required super.child});
  final WebLook look;

  @override
  bool updateShouldNotify(WebLookScope old) =>
      old.look.spec != look.spec ||
      old.look.brightness != look.brightness ||
      old.look.native != look.native ||
      old.look.lang != look.lang;
}

/// CSS `filter: grayscale(a) brightness(b)` (Filter Effects 1, sRGB values),
/// as a colour matrix for [ColorFilter.matrix].
List<double> cssGrayscaleBrightness(double a, double b) {
  final k = 1 - a;
  final m = [
    0.2126 + 0.7874 * k,
    0.7152 - 0.7152 * k,
    0.0722 - 0.0722 * k,
    0.2126 - 0.2126 * k,
    0.7152 + 0.2848 * k,
    0.0722 - 0.0722 * k,
    0.2126 - 0.2126 * k,
    0.7152 - 0.7152 * k,
    0.0722 + 0.9278 * k,
  ];
  return [
    m[0] * b,
    m[1] * b,
    m[2] * b,
    0,
    0,
    m[3] * b,
    m[4] * b,
    m[5] * b,
    0,
    0,
    m[6] * b,
    m[7] * b,
    m[8] * b,
    0,
    0,
    0,
    0,
    0,
    1,
    0,
  ];
}

/// [Text] whose lines are as tall as CSS makes them. Flutter rounds every line
/// box to whole pixels (16 px x 1.55 = 24.8 -> 25), CSS keeps the fraction;
/// over a page that moves blocks by a few pixels. Here each line gets the whole
/// pixels and the fraction is added once as padding, split above and below
/// (single-line texts are then exact).
class CssText extends StatelessWidget {
  const CssText(
    String this.text, {
    super.key,
    this.style,
    this.textAlign,
    this.semanticsLabel,
    this.softWrap,
  }) : span = null;

  const CssText.rich(
    InlineSpan this.span, {
    super.key,
    this.style,
    this.textAlign,
    this.semanticsLabel,
    this.softWrap,
  }) : text = null;

  final String? text;
  final InlineSpan? span;
  final TextStyle? style;
  final TextAlign? textAlign;
  final String? semanticsLabel;
  final bool? softWrap;

  @override
  Widget build(BuildContext context) {
    if (context
            .dependOnInheritedWidgetOfExactType<WebLookScope>()
            ?.look
            .native ??
        false) {
      return text != null
          ? Text(
              text!,
              style: style,
              textAlign: textAlign,
              semanticsLabel: semanticsLabel,
              softWrap: softWrap,
            )
          : Text.rich(
              span!,
              style: style,
              textAlign: textAlign,
              semanticsLabel: semanticsLabel,
              softWrap: softWrap,
            );
    }
    final s = DefaultTextStyle.of(context).style.merge(style);
    final size = s.fontSize ?? rem;
    final line = size * (s.height ?? 1);
    final whole = line.floorToDouble();
    final fixed = s.copyWith(height: whole / size);
    final child = text != null
        ? Text(
            text!,
            style: fixed,
            textAlign: textAlign,
            semanticsLabel: semanticsLabel,
            softWrap: softWrap,
          )
        : Text.rich(
            span!,
            style: fixed,
            textAlign: textAlign,
            semanticsLabel: semanticsLabel,
            softWrap: softWrap,
          );
    return whole == line
        ? child
        : Padding(
            padding: EdgeInsets.symmetric(vertical: (line - whole) / 2),
            child: child,
          );
  }
}
