import 'dart:math' as math;

import 'package:flutter/material.dart';

import '../../core/theme/app_text_styles.dart';
import 'sentinel_style.dart';

class ChartSeries {
  const ChartSeries(this.label, this.color, this.xs, this.ys);

  final String label;
  final Color color;
  final List<double> xs;
  final List<double> ys;
}

/// Small dependency-free line chart for the rPPG pulse and per-window voice
/// scores. An optional dashed [threshold] line marks the decision limit.
class SentinelLineChart extends StatelessWidget {
  const SentinelLineChart({
    super.key,
    required this.series,
    this.threshold,
    this.yMin,
    this.yMax,
    this.xLabel = 'time (s)',
    this.height = 170,
    this.semanticLabel,
  });

  final List<ChartSeries> series;
  final double? threshold;
  final double? yMin;
  final double? yMax;
  final String xLabel;
  final double height;
  final String? semanticLabel;

  @override
  Widget build(BuildContext context) {
    final visible = series.where((s) => s.xs.length >= 2 && s.ys.length >= 2).toList();
    if (visible.isEmpty) {
      return SizedBox(
        height: 60,
        child: Center(child: Text('No data', style: SentinelStyle.muted)),
      );
    }
    return Semantics(
      label: semanticLabel,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            height: height,
            width: double.infinity,
            child: CustomPaint(
              painter: _LinePainter(visible, threshold: threshold, yMin: yMin, yMax: yMax),
            ),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 14,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              for (final s in visible) _Legend(color: s.color, label: s.label),
              if (threshold != null) const _Legend(color: SentinelStyle.amber, label: 'above = sounds AI', dashed: true),
              Text(xLabel, style: SentinelStyle.muted.copyWith(fontSize: 12)),
            ],
          ),
        ],
      ),
    );
  }
}

class _Legend extends StatelessWidget {
  const _Legend({required this.color, required this.label, this.dashed = false});

  final Color color;
  final String label;
  final bool dashed;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 14,
          height: dashed ? 2 : 3,
          decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(2)),
        ),
        const SizedBox(width: 6),
        Flexible(
          child: Text(
            label,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontFamily: AppText.body, fontSize: 12, color: SentinelStyle.textDim),
          ),
        ),
      ],
    );
  }
}

class _LinePainter extends CustomPainter {
  _LinePainter(this.series, {this.threshold, this.yMin, this.yMax});

  final List<ChartSeries> series;
  final double? threshold;
  final double? yMin;
  final double? yMax;

  static const double _left = 34;
  static const double _bottom = 18;

  @override
  void paint(Canvas canvas, Size size) {
    var x0 = double.infinity, x1 = -double.infinity, y0 = double.infinity, y1 = -double.infinity;
    for (final s in series) {
      final n = math.min(s.xs.length, s.ys.length);
      for (var i = 0; i < n; i++) {
        x0 = math.min(x0, s.xs[i]);
        x1 = math.max(x1, s.xs[i]);
        y0 = math.min(y0, s.ys[i]);
        y1 = math.max(y1, s.ys[i]);
      }
    }
    if (threshold != null) {
      y0 = math.min(y0, threshold!);
      y1 = math.max(y1, threshold!);
    }
    y0 = yMin ?? y0;
    y1 = yMax ?? y1;
    if (x1 - x0 < 1e-9) x1 = x0 + 1;
    if (y1 - y0 < 1e-9) {
      y0 -= 0.5;
      y1 += 0.5;
    }

    final plot = Rect.fromLTRB(_left, 4, size.width - 4, size.height - _bottom);
    double px(double x) => plot.left + (x - x0) / (x1 - x0) * plot.width;
    double py(double y) => plot.bottom - (y - y0) / (y1 - y0) * plot.height;

    final grid = Paint()
      ..color = SentinelStyle.border
      ..strokeWidth = 1;
    for (var i = 0; i <= 4; i++) {
      final y = plot.top + plot.height * i / 4;
      canvas.drawLine(Offset(plot.left, y), Offset(plot.right, y), grid);
    }

    _label(canvas, _fmt(y1), Offset(0, plot.top - 6));
    _label(canvas, _fmt(y0), Offset(0, plot.bottom - 8));
    _label(canvas, _fmt(x0), Offset(plot.left, plot.bottom + 3));
    final endLabel = _fmt(x1);
    _label(canvas, endLabel, Offset(plot.right - endLabel.length * 6.2, plot.bottom + 3));

    canvas.save();
    canvas.clipRect(plot.inflate(2));
    for (final s in series) {
      final n = math.min(s.xs.length, s.ys.length);
      final path = Path()..moveTo(px(s.xs[0]), py(s.ys[0]));
      for (var i = 1; i < n; i++) {
        path.lineTo(px(s.xs[i]), py(s.ys[i]));
      }
      canvas.drawPath(
        path,
        Paint()
          ..color = s.color
          ..style = PaintingStyle.stroke
          ..strokeWidth = 1.8
          ..strokeJoin = StrokeJoin.round
          ..isAntiAlias = true,
      );
    }
    if (threshold != null) {
      final y = py(threshold!);
      final dash = Paint()
        ..color = SentinelStyle.amber
        ..strokeWidth = 1.4;
      for (var x = plot.left; x < plot.right; x += 8) {
        canvas.drawLine(Offset(x, y), Offset(math.min(x + 4, plot.right), y), dash);
      }
    }
    canvas.restore();
  }

  static String _fmt(double v) {
    if (v.abs() >= 100) return v.toStringAsFixed(0);
    if (v.abs() >= 10) return v.toStringAsFixed(1);
    return v.toStringAsFixed(2);
  }

  static void _label(Canvas canvas, String text, Offset at) {
    final tp = TextPainter(
      text: TextSpan(
        text: text,
        style: const TextStyle(fontFamily: AppText.body, fontSize: 10, color: SentinelStyle.textDim),
      ),
      textDirection: TextDirection.ltr,
    )..layout(maxWidth: 60);
    tp.paint(canvas, at);
  }

  @override
  bool shouldRepaint(covariant _LinePainter old) =>
      old.series != series || old.threshold != threshold || old.yMin != yMin || old.yMax != yMax;
}

/// Semi-circular gauge: the fake score with the decision threshold marked.
class ScoreGauge extends StatelessWidget {
  const ScoreGauge(
      {super.key, required this.value, required this.color, this.threshold, this.size = 150, this.label = 'fake score'});

  final double value;
  final String label;
  final double? threshold;
  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      label: '${label[0].toUpperCase()}${label.substring(1)} ${(value * 100).round()} percent'
          '${threshold == null ? '' : ', threshold ${(threshold! * 100).round()} percent'}',
      child: SizedBox(
        width: size,
        height: size * 0.62,
        child: TweenAnimationBuilder<double>(
          tween: Tween(begin: 0, end: value.clamp(0.0, 1.0)),
          duration: const Duration(milliseconds: 900),
          curve: Curves.easeOutCubic,
          builder: (context, v, _) => CustomPaint(
            painter: _GaugePainter(v, threshold, color),
            child: Align(
              alignment: const Alignment(0, 0.95),
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Text(
                    '${(v * 100).round()}%',
                    style: TextStyle(
                      fontFamily: AppText.display,
                      fontSize: size * 0.2,
                      fontWeight: FontWeight.w700,
                      color: SentinelStyle.text,
                      height: 1,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(label, style: SentinelStyle.muted.copyWith(fontSize: 11)),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _GaugePainter extends CustomPainter {
  _GaugePainter(this.value, this.threshold, this.color);

  final double value;
  final double? threshold;
  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    const stroke = 12.0;
    final r = math.min(size.width / 2, size.height) - stroke / 2 - 2;
    final c = Offset(size.width / 2, r + stroke / 2 + 2);
    final rect = Rect.fromCircle(center: c, radius: r);
    final track = Paint()
      ..color = SentinelStyle.border
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round;
    canvas.drawArc(rect, math.pi, math.pi, false, track);
    final fill = Paint()
      ..color = color
      ..style = PaintingStyle.stroke
      ..strokeWidth = stroke
      ..strokeCap = StrokeCap.round;
    if (value > 0.001) canvas.drawArc(rect, math.pi, math.pi * value, false, fill);
    if (threshold != null) {
      final a = math.pi + math.pi * threshold!.clamp(0.0, 1.0);
      final inner = c + Offset(math.cos(a), math.sin(a)) * (r - stroke);
      final outer = c + Offset(math.cos(a), math.sin(a)) * (r + stroke * 0.9);
      canvas.drawLine(
        inner,
        outer,
        Paint()
          ..color = SentinelStyle.text
          ..strokeWidth = 2.5
          ..strokeCap = StrokeCap.round,
      );
    }
  }

  @override
  bool shouldRepaint(covariant _GaugePainter old) =>
      old.value != value || old.threshold != threshold || old.color != color;
}
