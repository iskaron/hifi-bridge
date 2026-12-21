/// `views.sparkline`: a trend line over the width of its card with a text
/// summary (min, max, now) that screen readers get as well.
library;

import 'package:flutter/material.dart';

import 'look.dart';

class Sparkline extends StatelessWidget {
  const Sparkline({
    super.key,
    required this.values,
    required this.label,
    required this.unit,
  });
  final List<num?> values;
  final String label, unit;

  static String _g(num v) =>
      v == v.roundToDouble() ? '${v.toInt()}' : v.toString();

  @override
  Widget build(BuildContext context) {
    final look = WebLook.of(context);
    final pts = [for (final v in values) ?v];
    if (pts.length < 2) {
      return Padding(
        padding: const EdgeInsets.only(bottom: .5 * rem),
        child: CssText('$label: –', style: look.help),
      );
    }
    final lo = pts.reduce((a, b) => a < b ? a : b);
    final hi = pts.reduce((a, b) => a > b ? a : b);
    final summary =
        '$label: min ${_g(lo)}$unit, max ${_g(hi)}$unit, now ${_g(pts.last)}$unit';
    return Padding(
      padding: const EdgeInsets.only(bottom: .75 * rem),
      child: Semantics(
        container: true,
        image: true,
        label: summary,
        child: ExcludeSemantics(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              SizedBox(
                height: 56,
                child: CustomPaint(
                  painter: _SparkPainter(values, lo, hi, look.accent),
                ),
              ),
              CssText(summary, style: look.help),
            ],
          ),
        ),
      ),
    );
  }
}

class _SparkPainter extends CustomPainter {
  _SparkPainter(this.values, this.lo, this.hi, this.color);
  final List<num?> values;
  final num lo, hi;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final span = (hi - lo) == 0 ? 1.0 : (hi - lo).toDouble();
    final step = size.width / (values.length - 1);
    final path = Path();
    var first = true;
    for (var i = 0; i < values.length; i++) {
      final v = values[i];
      if (v == null) continue;
      final x = i * step;
      final y = size.height - 4 - (v - lo) / span * (size.height - 8);
      if (first) {
        path.moveTo(x, y);
        first = false;
      } else {
        path.lineTo(x, y);
      }
    }
    canvas.drawPath(
      path,
      Paint()
        ..color = color
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..strokeJoin = StrokeJoin.round,
    );
  }

  @override
  bool shouldRepaint(_SparkPainter old) =>
      old.values != values || old.color != color;
}
