import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../data/sentinel/sentinel_report.dart';
import 'sentinel_charts.dart';
import 'sentinel_style.dart';

/// Colour and icon for a result label (ai, real, uncertain, none).
(Color, IconData) resultLook(String label) => switch (label) {
      'ai' => (SentinelStyle.red, Icons.gpp_bad_rounded),
      'real' => (SentinelStyle.green, Icons.verified_user_rounded),
      'uncertain' => (SentinelStyle.amber, Icons.help_rounded),
      _ => (SentinelStyle.blue, Icons.info_rounded),
    };

String _confidenceText(String? c) => switch (c) {
      'high' => 'High confidence',
      'medium' => 'Medium confidence',
      'low' => 'Low confidence',
      _ => '',
    };

/// Plain-text summary people can share (no scores, thresholds or model names).
String reportSummary(SentinelReport r, String fileName) {
  final res = r.result;
  return [
    'BioSentinel result for $fileName',
    '${res.headline}${res.confidence == null ? '' : ' (${_confidenceText(res.confidence).toLowerCase()})'}',
    if (res.aiScore != null) 'AI likelihood: ${(res.aiScore! * 100).round()}%',
    res.reason,
    '',
    'What we checked:',
    for (final c in res.checks) '- ${c.name}: ${c.detail}',
    if (res.tips.isNotEmpty) ...['', for (final t in res.tips) 'Tip: $t'],
    '',
    'A result is a strong hint, not proof.',
  ].join('\n');
}

/// The result of one analysis, written for people: verdict first, then what
/// was checked and the visual evidence. No raw scores or backend details.
class SentinelReportView extends StatelessWidget {
  const SentinelReportView({super.key, required this.report, required this.fileName, this.onNewScan});

  final SentinelReport report;
  final String fileName;
  final VoidCallback? onNewScan;

  @override
  Widget build(BuildContext context) {
    final r = report;
    final res = r.result;
    var i = 0;
    Widget enter(Widget child) => _Enter(index: i++, child: child);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        enter(_ResultHero(result: res, fileName: fileName, media: r.media)),
        const SizedBox(height: 12),
        enter(_Actions(report: r, fileName: fileName, onNewScan: onNewScan)),
        const SizedBox(height: 14),
        if (res.checks.isNotEmpty) ...[enter(_ChecksCard(checks: res.checks)), const SizedBox(height: 12)],
        for (final w in _evidence(r)) ...[enter(w), const SizedBox(height: 12)],
        for (final t in res.tips)
          enter(SentinelNotice(text: t, color: SentinelStyle.cyan, icon: Icons.lightbulb_outline_rounded)),
        const SizedBox(height: 6),
        Text(
          'A result is a strong hint, not proof.',
          textAlign: TextAlign.center,
          style: SentinelStyle.muted.copyWith(fontSize: 12),
        ),
      ],
    );
  }

  List<Widget> _evidence(SentinelReport r) {
    final out = <Widget>[];
    if (r.heatmaps.isNotEmpty) {
      out.add(SentinelCard(
        title: 'Where we saw signs',
        icon: Icons.center_focus_strong_rounded,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              height: 178,
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: r.heatmaps.length,
                separatorBuilder: (_, _) => const SizedBox(width: 10),
                itemBuilder: (context, i) => _HeatmapTile(heatmap: r.heatmaps[i]),
              ),
            ),
            const SizedBox(height: 4),
            Text('Warmer colours show the areas that influenced the result most. Tap to zoom.',
                style: SentinelStyle.muted.copyWith(fontSize: 12)),
          ],
        ),
      ));
    }
    final pulse = r.pulse;
    if (r.media == 'video' && pulse != null && pulse.t.length >= 2) {
      final bpm = pulse.bpm ?? r.branch('pulse').bpm;
      out.add(SentinelCard(
        title: 'Heartbeat signal',
        icon: Icons.monitor_heart_rounded,
        trailing: bpm == null
            ? null
            : SentinelChip('${bpm.round()} bpm', color: SentinelStyle.red, icon: Icons.favorite_rounded),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SentinelLineChart(
              semanticLabel: 'Heartbeat signal read from skin colour',
              height: 130,
              series: [ChartSeries('pulse from skin colour', SentinelStyle.red, pulse.t, pulse.pos)],
            ),
            const SizedBox(height: 6),
            Text(
              'Real faces show a steady rhythm from blood flow. Generated faces often show none, or noise.',
              style: SentinelStyle.muted.copyWith(fontSize: 12),
            ),
          ],
        ),
      ));
    }
    final windows = r.audio?.windows ?? const [];
    if (r.media == 'audio' && windows.length >= 2) {
      final t = r.threshold;
      double centred(double p) {
        if (t == null || t <= 0 || t >= 1) return p;
        double lg(double x) => math.log(x.clamp(1e-6, 1 - 1e-6) / (1 - x.clamp(1e-6, 1 - 1e-6)));
        return 1 / (1 + math.exp(-(lg(p) - lg(t))));
      }
      out.add(SentinelCard(
        title: 'Voice over time',
        icon: Icons.graphic_eq_rounded,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SentinelLineChart(
              semanticLabel: 'AI likelihood of the voice over time',
              height: 130,
              yMin: 0,
              yMax: 1,
              threshold: 0.5,
              series: [
                ChartSeries('AI likelihood', SentinelStyle.blue, [for (final w in windows) w.$1],
                    [for (final w in windows) centred(w.$2)]),
              ],
            ),
            const SizedBox(height: 6),
            Text('Parts above the dashed line sound synthetic.', style: SentinelStyle.muted.copyWith(fontSize: 12)),
          ],
        ),
      ));
    }
    if (r.segments.isNotEmpty && r.media != 'document') out.add(_MomentsCard(segments: r.segments));
    final d = r.document;
    if (r.media == 'document' && d != null && d.passages.isNotEmpty) {
      final passages = [...d.passages]..sort((a, b) => b.score.compareTo(a.score));
      out.add(SentinelCard(
        title: 'Most AI-like passages',
        icon: Icons.format_quote_rounded,
        child: Column(children: [for (final p in passages.take(4)) _PassageTile(passage: p)]),
      ));
    }
    return out;
  }
}

/// Fades and lifts each block in, one after another. Instant with reduced motion.
class _Enter extends StatelessWidget {
  const _Enter({required this.index, required this.child});

  final int index;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    if (MediaQuery.disableAnimationsOf(context)) return child;
    final ms = 380 + 70 * index.clamp(0, 8);
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: Duration(milliseconds: ms),
      curve: Interval(math.min(0.6, index * 0.08), 1, curve: Curves.easeOutCubic),
      builder: (context, v, c) => Opacity(
        opacity: v,
        child: Transform.translate(offset: Offset(0, 16 * (1 - v)), child: c),
      ),
      child: child,
    );
  }
}

class _ResultHero extends StatelessWidget {
  const _ResultHero({required this.result, required this.fileName, required this.media});

  final SentinelResult result;
  final String fileName;
  final String media;

  @override
  Widget build(BuildContext context) {
    final (color, icon) = resultLook(result.label);
    final conf = _confidenceText(result.confidence);
    return Semantics(
      container: true,
      label: 'Result: ${result.headline}. ${result.reason}',
      child: Container(
        padding: const EdgeInsets.fromLTRB(18, 18, 18, 16),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(20),
          gradient: LinearGradient(
            begin: Alignment.topLeft,
            end: Alignment.bottomRight,
            colors: [color.withValues(alpha: 0.30), SentinelStyle.card, SentinelStyle.card],
          ),
          border: Border.all(color: color.withValues(alpha: 0.65), width: 1.2),
          boxShadow: [BoxShadow(color: color.withValues(alpha: 0.18), blurRadius: 28, offset: const Offset(0, 10))],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Container(
                  width: 46,
                  height: 46,
                  decoration: BoxDecoration(color: color.withValues(alpha: 0.18), shape: BoxShape.circle),
                  child: Icon(icon, color: color, size: 28),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        result.headline,
                        key: const ValueKey('sentinel-verdict'),
                        style: SentinelStyle.title.copyWith(color: color, fontSize: 23),
                      ),
                      const SizedBox(height: 2),
                      Text(fileName, maxLines: 1, overflow: TextOverflow.ellipsis, style: SentinelStyle.muted),
                    ],
                  ),
                ),
              ],
            ),
            if (result.aiScore != null) ...[
              const SizedBox(height: 14),
              Center(
                child: ScoreGauge(value: result.aiScore!, threshold: 0.5, color: color, label: 'AI likelihood'),
              ),
            ],
            const SizedBox(height: 12),
            Text(result.reason, style: SentinelStyle.body.copyWith(fontSize: 15.5)),
            if (conf.isNotEmpty) ...[
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 8,
                children: [
                  SentinelChip(conf, color: color, icon: Icons.insights_rounded),
                  SentinelChip(switch (media) {
                    'audio' => 'Voice recording',
                    'image' => 'Photo',
                    'document' => 'Document',
                    _ => 'Video',
                  }),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _ChecksCard extends StatelessWidget {
  const _ChecksCard({required this.checks});

  final List<ResultCheck> checks;

  static (Color, IconData) _look(String s) => switch (s) {
        'ai' => (SentinelStyle.red, Icons.error_rounded),
        'real' => (SentinelStyle.green, Icons.check_circle_rounded),
        'clean' => (SentinelStyle.green, Icons.check_circle_outline_rounded),
        'note' => (SentinelStyle.amber, Icons.info_outline_rounded),
        'unsure' => (SentinelStyle.amber, Icons.help_rounded),
        _ => (SentinelStyle.textDim, Icons.remove_circle_outline_rounded),
      };

  @override
  Widget build(BuildContext context) {
    return SentinelCard(
      title: 'What we checked',
      icon: Icons.fact_check_rounded,
      child: Column(
        children: [
          for (final (i, c) in checks.indexed) ...[
            if (i > 0) const Divider(color: SentinelStyle.border, height: 18),
            Semantics(
              label: '${c.name}: ${c.detail}',
              excludeSemantics: true,
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Padding(
                    padding: const EdgeInsets.only(top: 1),
                    child: Icon(_look(c.status).$2, color: _look(c.status).$1, size: 20),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(c.name, style: SentinelStyle.body.copyWith(fontSize: 14.5, fontWeight: FontWeight.w700)),
                        const SizedBox(height: 2),
                        Text(c.detail, style: SentinelStyle.muted.copyWith(fontSize: 13)),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _Actions extends StatelessWidget {
  const _Actions({required this.report, required this.fileName, this.onNewScan});

  final SentinelReport report;
  final String fileName;
  final VoidCallback? onNewScan;

  @override
  Widget build(BuildContext context) {
    final style = OutlinedButton.styleFrom(
      foregroundColor: SentinelStyle.text,
      side: const BorderSide(color: SentinelStyle.border),
      minimumSize: const Size(0, 46),
      padding: const EdgeInsets.symmetric(horizontal: 14),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
    );
    return Row(
      children: [
        Expanded(
          child: OutlinedButton.icon(
            style: style,
            onPressed: () async {
              await Clipboard.setData(ClipboardData(text: reportSummary(report, fileName)));
              if (!context.mounted) return;
              HapticFeedback.selectionClick();
              ScaffoldMessenger.of(context)
                ..hideCurrentSnackBar()
                ..showSnackBar(const SnackBar(content: Text('Result copied — paste it anywhere to share')));
            },
            icon: const Icon(Icons.ios_share_rounded, size: 18),
            label: const Text('Share result'),
          ),
        ),
        if (onNewScan != null) ...[
          const SizedBox(width: 10),
          Expanded(
            child: OutlinedButton.icon(
              style: style,
              onPressed: onNewScan,
              icon: const Icon(Icons.add_rounded, size: 20),
              label: const Text('New scan'),
            ),
          ),
        ],
      ],
    );
  }
}

class _MomentsCard extends StatelessWidget {
  const _MomentsCard({required this.segments});

  final List<Segment> segments;

  static String _t(double s) => '${s ~/ 60}:${(s % 60).floor().toString().padLeft(2, '0')}';

  static String _what(String source) => switch (source) {
        'visual' => 'Face',
        'pulse' => 'Heartbeat',
        'voice' || 'audio' => 'Voice',
        _ => 'Signal',
      };

  @override
  Widget build(BuildContext context) {
    final shown = segments.take(6).toList();
    return SentinelCard(
      title: 'Suspicious moments',
      icon: Icons.timeline_rounded,
      child: Column(
        children: [
          for (final s in shown)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                children: [
                  Container(
                    width: 4,
                    height: 30,
                    decoration: BoxDecoration(color: SentinelStyle.red, borderRadius: BorderRadius.circular(2)),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text('${_t(s.start)} – ${_t(s.end)}',
                        style: SentinelStyle.body.copyWith(fontSize: 14, fontWeight: FontWeight.w600)),
                  ),
                  SentinelChip(_what(s.source), color: SentinelStyle.red),
                ],
              ),
            ),
          if (segments.length > shown.length)
            Align(
              alignment: Alignment.centerLeft,
              child: Text('and ${segments.length - shown.length} more', style: SentinelStyle.muted),
            ),
        ],
      ),
    );
  }
}

class _PassageTile extends StatelessWidget {
  const _PassageTile({required this.passage});

  final DocumentPassage passage;

  @override
  Widget build(BuildContext context) {
    final p = passage;
    final color = p.score >= 0.8
        ? SentinelStyle.red
        : p.score <= 0.2
            ? SentinelStyle.green
            : SentinelStyle.amber;
    return Semantics(
      label: 'Passage ${p.index}${p.page == null ? '' : ' on page ${p.page}'}: '
          '${(p.score * 100).round()} percent AI-like',
      excludeSemantics: true,
      child: Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: 4,
              height: 54,
              decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(2)),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(p.page == null ? 'Passage ${p.index}' : 'Page ${p.page}',
                            style: SentinelStyle.body.copyWith(fontSize: 13.5, fontWeight: FontWeight.w600)),
                      ),
                      SentinelChip('${(p.score * 100).round()}% AI-like', color: color),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text('“${p.preview}…”',
                      maxLines: 3, overflow: TextOverflow.ellipsis, style: SentinelStyle.muted.copyWith(fontSize: 12.5)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _HeatmapTile extends StatelessWidget {
  const _HeatmapTile({required this.heatmap});

  final Heatmap heatmap;

  @override
  Widget build(BuildContext context) {
    final png = heatmap.png;
    final caption = 'at ${heatmap.time.toStringAsFixed(1)} s';
    return GestureDetector(
      onTap: png == null
          ? null
          : () => showDialog<void>(
                context: context,
                builder: (context) => Dialog(
                  backgroundColor: SentinelStyle.card,
                  insetPadding: const EdgeInsets.all(16),
                  child: Padding(
                    padding: const EdgeInsets.all(12),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        InteractiveViewer(
                          maxScale: 5,
                          child: Image.memory(png, gaplessPlayback: true, filterQuality: FilterQuality.medium),
                        ),
                        const SizedBox(height: 10),
                        Text(caption, style: SentinelStyle.muted),
                        TextButton(onPressed: () => Navigator.of(context).pop(), child: const Text('Close')),
                      ],
                    ),
                  ),
                ),
              ),
      child: SizedBox(
        width: 140,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(12),
              child: Container(
                width: 140,
                height: 140,
                color: SentinelStyle.cardRaised,
                child: png == null
                    ? const Icon(Icons.broken_image_rounded, color: SentinelStyle.textDim)
                    : Image.memory(png, fit: BoxFit.cover, gaplessPlayback: true),
              ),
            ),
            const SizedBox(height: 6),
            Text(caption, maxLines: 1, style: SentinelStyle.muted.copyWith(fontSize: 11.5)),
          ],
        ),
      ),
    );
  }
}
