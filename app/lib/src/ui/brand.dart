/// The bridge mark, drawn from the canonical geometry (brand/mark.svg).
library;

import 'package:flutter/material.dart';

import '../theme_tokens.g.dart';
import '../theming.dart';

/// Theme colours that Material has no role for.
class Brand extends ThemeExtension<Brand> {
  const Brand({
    required this.gradient,
    required this.tile,
    required this.rule,
    this.spec,
  });
  final List<Color> gradient;

  /// The colour tokens the theme was built from (the shared pages draw with them in the app's own design).
  final ThemeSpec? spec;
  final Color tile;

  /// Whether the header carries the thin gradient line.
  final bool rule;

  @override
  Brand copyWith() => this;

  @override
  Brand lerp(Brand? other, double t) => t < 0.5 || other == null ? this : other;
}

class BrandMark extends StatelessWidget {
  const BrandMark({super.key, this.size = 32});
  final double size;

  @override
  Widget build(BuildContext context) => ExcludeSemantics(
    child: CustomPaint(
      size: Size.square(size),
      painter: _MarkPainter(Theme.of(context).extension<Brand>()!),
    ),
  );
}

class _MarkPainter extends CustomPainter {
  const _MarkPainter(this.brand);
  final Brand brand;

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 64);
    canvas.drawRRect(
      RRect.fromLTRBR(0, 0, 64, 64, const Radius.circular(14)),
      Paint()..color = brand.tile,
    );
    canvas.translate(32, 32);
    canvas.scale(0.82);
    canvas.translate(-markCentre.$1, -markCentre.$2);
    final shader = LinearGradient(
      colors: brand.gradient,
    ).createShader(Rect.fromLTRB(markSpan.$1, 0, markSpan.$2, 64));
    final fill = Paint()..shader = shader;
    for (final (x, y, w, h, r) in markBars) {
      canvas.drawRRect(
        RRect.fromRectAndRadius(Rect.fromLTWH(x, y, w, h), Radius.circular(r)),
        fill,
      );
    }
    final path = Path();
    for (final (x0, y0, cx, cy, x1, y1) in markArches) {
      path
        ..moveTo(x0, y0)
        ..quadraticBezierTo(cx, cy, x1, y1);
    }
    for (final (x0, y0, x1, y1) in markPiers) {
      path
        ..moveTo(x0, y0)
        ..lineTo(x1, y1);
    }
    canvas.drawPath(
      path,
      Paint()
        ..shader = shader
        ..style = PaintingStyle.stroke
        ..strokeWidth = markStroke
        ..strokeCap = StrokeCap.round,
    );
  }

  @override
  bool shouldRepaint(_MarkPainter old) => old.brand != brand;
}
