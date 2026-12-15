import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';

/// Dark "forensic console" palette for the scanner, built on the brand
/// red/blue tokens.
abstract final class SentinelStyle {
  static const Color bg = Color(0xFF0A0C11);
  static const Color card = Color(0xFF141821);
  static const Color cardRaised = Color(0xFF1B202B);
  static const Color border = Color(0xFF2A3140);
  static const Color text = Color(0xFFF3F5F8);
  static const Color textDim = Color(0xFF9AA3B2);
  static const Color red = AppColors.red;
  static const Color blue = Color(0xFF4D6BFF);
  static const Color green = Color(0xFF19C37D);
  static const Color amber = Color(0xFFFFB020);
  static const Color cyan = Color(0xFF3CC8F0);

  static const TextStyle title = TextStyle(
    fontFamily: AppText.display,
    fontSize: 20,
    fontWeight: FontWeight.w700,
    height: 1.25,
    color: text,
  );

  static const TextStyle sectionTitle = TextStyle(
    fontFamily: AppText.display,
    fontSize: 17,
    fontWeight: FontWeight.w700,
    height: 1.3,
    color: text,
  );

  static const TextStyle body = TextStyle(
    fontFamily: AppText.body,
    fontSize: 15,
    fontWeight: FontWeight.w500,
    height: 1.4,
    color: text,
  );

  static const TextStyle muted = TextStyle(
    fontFamily: AppText.body,
    fontSize: 13.5,
    fontWeight: FontWeight.w500,
    height: 1.4,
    color: textDim,
  );

  static const TextStyle label = TextStyle(
    fontFamily: AppText.body,
    fontSize: 12,
    fontWeight: FontWeight.w700,
    letterSpacing: 0.8,
    color: textDim,
  );

  static BoxDecoration cardDecoration({Color? borderColor}) => BoxDecoration(
        color: card,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: borderColor ?? border),
      );

  /// Colour for a fake score: green below the threshold, amber near it, red above.
  static Color forScore(double p, {double? threshold}) {
    final t = threshold ?? 0.5;
    if (p >= t) return red;
    if (p >= t - 0.1) return amber;
    return green;
  }
}

/// Rounded dark card with an optional heading row.
class SentinelCard extends StatelessWidget {
  const SentinelCard({
    super.key,
    required this.child,
    this.title,
    this.icon,
    this.trailing,
    this.padding = const EdgeInsets.all(16),
    this.borderColor,
  });

  final Widget child;
  final String? title;
  final IconData? icon;
  final Widget? trailing;
  final EdgeInsets padding;
  final Color? borderColor;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      decoration: SentinelStyle.cardDecoration(borderColor: borderColor),
      padding: padding,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (title != null) ...[
            Row(
              children: [
                if (icon != null) ...[
                  Icon(icon, size: 19, color: SentinelStyle.textDim),
                  const SizedBox(width: 8),
                ],
                Expanded(child: Text(title!, style: SentinelStyle.sectionTitle)),
                ?trailing,
              ],
            ),
            const SizedBox(height: 14),
          ],
          child,
        ],
      ),
    );
  }
}

/// Labelled horizontal score bar (0..1).
class ScoreBar extends StatelessWidget {
  const ScoreBar({super.key, required this.label, required this.value, this.threshold, this.caption});

  final String label;
  final double? value;
  final double? threshold;
  final String? caption;

  @override
  Widget build(BuildContext context) {
    final v = value;
    final color = v == null ? SentinelStyle.border : SentinelStyle.forScore(v, threshold: threshold);
    return Semantics(
      label: '$label: ${v == null ? 'not available' : '${(v * 100).round()} percent'}',
      excludeSemantics: true,
      child: Padding(
        padding: const EdgeInsets.only(bottom: 14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(child: Text(label, style: SentinelStyle.body.copyWith(fontSize: 14))),
                Text(
                  v == null ? 'n/a' : v.toStringAsFixed(2),
                  style: SentinelStyle.body.copyWith(fontWeight: FontWeight.w700, color: v == null ? SentinelStyle.textDim : color),
                ),
              ],
            ),
            const SizedBox(height: 6),
            LayoutBuilder(
              builder: (context, c) => Stack(
                clipBehavior: Clip.none,
                children: [
                  Container(
                    height: 8,
                    decoration: BoxDecoration(color: SentinelStyle.border, borderRadius: BorderRadius.circular(4)),
                  ),
                  if (v != null)
                    TweenAnimationBuilder<double>(
                      tween: Tween(begin: 0, end: v.clamp(0.0, 1.0)),
                      duration: const Duration(milliseconds: 700),
                      curve: Curves.easeOutCubic,
                      builder: (context, a, _) => Container(
                        height: 8,
                        width: c.maxWidth * a,
                        decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(4)),
                      ),
                    ),
                  if (threshold != null)
                    Positioned(
                      left: (c.maxWidth * threshold!.clamp(0.0, 1.0)) - 1,
                      top: -3,
                      child: Container(width: 2, height: 14, color: SentinelStyle.text),
                    ),
                ],
              ),
            ),
            if (caption != null) ...[
              const SizedBox(height: 6),
              Text(caption!, style: SentinelStyle.muted.copyWith(fontSize: 12)),
            ],
          ],
        ),
      ),
    );
  }
}

/// Small pill used for formats, branches and status.
class SentinelChip extends StatelessWidget {
  const SentinelChip(this.label, {super.key, this.color = SentinelStyle.textDim, this.icon});

  final String label;
  final Color color;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(20),
        border: Border.all(color: color.withValues(alpha: 0.35)),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[Icon(icon, size: 14, color: color), const SizedBox(width: 5)],
          Flexible(
            child: Text(
              label,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontFamily: AppText.body, fontSize: 12.5, fontWeight: FontWeight.w600, color: color),
            ),
          ),
        ],
      ),
    );
  }
}

/// Tinted notice box (warnings, errors, info).
class SentinelNotice extends StatelessWidget {
  const SentinelNotice({super.key, required this.text, this.color = SentinelStyle.amber, this.icon = Icons.warning_amber_rounded});

  final String text;
  final Color color;
  final IconData icon;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.fromLTRB(12, 11, 12, 11),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(10),
        border: Border.all(color: color.withValues(alpha: 0.4)),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 18, color: color),
          const SizedBox(width: 10),
          Expanded(child: Text(text, style: SentinelStyle.body.copyWith(fontSize: 13.5))),
        ],
      ),
    );
  }
}
