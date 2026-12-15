import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';

/// `.cmp-separator` with `data-start-gradient=#EC0000 data-end-gradient=#0024FF`.
class GradientDivider extends StatelessWidget {
  const GradientDivider({super.key, this.height = 2});

  final double height;

  @override
  Widget build(BuildContext context) {
    return Container(
      height: height,
      decoration: const BoxDecoration(gradient: AppColors.brandGradient),
    );
  }
}

/// Bar-style carousel pagination used by the hero, analyst and testimonial
/// carousels. The active bar is red; [progress] fills it while autoplaying.
class BarIndicator extends StatelessWidget {
  const BarIndicator({
    super.key,
    required this.count,
    required this.index,
    required this.onSelect,
    this.progress,
    this.barWidth = 56,
    this.inactiveColor = AppColors.white,
  });

  final int count;
  final int index;
  final ValueChanged<int> onSelect;
  final Animation<double>? progress;
  final double barWidth;
  final Color inactiveColor;

  @override
  Widget build(BuildContext context) {
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: List.generate(count, (i) {
        final active = i == index;
        return Semantics(
          button: true,
          selected: active,
          label: 'Slide ${i + 1} of $count',
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: () => onSelect(i),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 12),
              child: SizedBox(
                width: barWidth,
                height: 4,
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(2),
                  child: active && progress != null
                      ? AnimatedBuilder(
                          animation: progress!,
                          builder: (context, _) => Stack(
                            fit: StackFit.expand,
                            children: [
                              ColoredBox(color: inactiveColor),
                              FractionallySizedBox(
                                alignment: Alignment.centerLeft,
                                widthFactor: progress!.value.clamp(0.0, 1.0),
                                child: const ColoredBox(color: AppColors.red),
                              ),
                            ],
                          ),
                        )
                      : AnimatedContainer(
                          duration: const Duration(milliseconds: 250),
                          color: active ? AppColors.red : inactiveColor,
                        ),
                ),
              ),
            ),
          ),
        );
      }),
    );
  }
}

/// Section heading used across the page (Sharp Sans 28/34, centered).
class SectionTitle extends StatelessWidget {
  const SectionTitle(this.text, {super.key, this.color = AppColors.black});

  final String text;
  final Color color;

  @override
  Widget build(BuildContext context) {
    return Text(
      text,
      textAlign: TextAlign.center,
      style: TextStyle(
        fontFamily: 'SharpSans',
        fontSize: 28,
        fontWeight: FontWeight.w700,
        height: 34 / 28,
        color: color,
      ),
    );
  }
}

/// Lightweight fade+rise when a section first builds, like the site's
/// scroll-in animation library.
class FadeInUp extends StatefulWidget {
  const FadeInUp({super.key, required this.child, this.delay = Duration.zero});

  final Widget child;
  final Duration delay;

  @override
  State<FadeInUp> createState() => _FadeInUpState();
}

class _FadeInUpState extends State<FadeInUp> with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 600),
  );
  late final Animation<double> _fade = CurvedAnimation(parent: _c, curve: Curves.easeOut);
  late final Animation<Offset> _slide = Tween(begin: const Offset(0, 0.08), end: Offset.zero)
      .animate(CurvedAnimation(parent: _c, curve: Curves.easeOutCubic));

  @override
  void initState() {
    super.initState();
    Future<void>.delayed(widget.delay, () {
      if (mounted) _c.forward();
    });
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return FadeTransition(
      opacity: _fade,
      child: SlideTransition(position: _slide, child: widget.child),
    );
  }
}
