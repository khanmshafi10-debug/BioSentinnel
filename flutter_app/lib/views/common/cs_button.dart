import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import 'svg_icon.dart';

enum CsButtonVariant { primary, gradient, outlineDark, outlineLight, light }

enum CsButtonTrailing { arrow, play, none }

/// The site's `.cmp-button` / `.cmp-teaser__action-link` CTA:
/// 14px semibold label, 6px radius, trailing arrow that nudges on press.
class CsButton extends StatefulWidget {
  const CsButton({
    super.key,
    required this.label,
    required this.onPressed,
    this.variant = CsButtonVariant.primary,
    this.trailing = CsButtonTrailing.arrow,
    this.expand = false,
    this.radius = 6,
    this.padding = const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
    this.fontSize = 14,
  });

  final String label;
  final VoidCallback? onPressed;
  final CsButtonVariant variant;
  final CsButtonTrailing trailing;
  final bool expand;
  final double radius;
  final EdgeInsets padding;
  final double fontSize;

  @override
  State<CsButton> createState() => _CsButtonState();
}

class _CsButtonState extends State<CsButton> {
  // Disabled: neutral grey that reads as inactive on both light and dark
  // pages, with text that still meets 4.5:1 contrast.
  static const Color _disabledBg = Color(0xFFE2E2E2);
  static const Color _disabledFg = Color(0xFF5C5C5C);
  static const Color _disabledBorder = Color(0xFFBDBDBD);

  bool _pressed = false;

  void _setPressed(bool value) {
    if (_pressed == value) return;
    setState(() => _pressed = value);
  }

  @override
  Widget build(BuildContext context) {
    final v = widget.variant;
    final disabled = widget.onPressed == null;
    final Color fg = disabled
        ? (v == CsButtonVariant.outlineLight ? const Color(0xB3FFFFFF) : _disabledFg)
        : switch (v) {
            CsButtonVariant.primary || CsButtonVariant.gradient || CsButtonVariant.outlineLight => AppColors.white,
            CsButtonVariant.outlineDark || CsButtonVariant.light => AppColors.black,
          };
    final Color? bg = disabled
        ? (v == CsButtonVariant.outlineLight ? Colors.transparent : _disabledBg)
        : switch (v) {
            CsButtonVariant.primary => _pressed ? AppColors.redHover : AppColors.red,
            CsButtonVariant.gradient => null,
            CsButtonVariant.outlineDark ||
            CsButtonVariant.light => _pressed ? const Color(0xFFEDEDED) : AppColors.white,
            CsButtonVariant.outlineLight => _pressed ? const Color(0x33FFFFFF) : Colors.transparent,
          };
    final Border? border = disabled
        ? Border.all(color: _disabledBorder, width: 0.8)
        : switch (v) {
            CsButtonVariant.primary => Border.all(color: _pressed ? AppColors.redHover : AppColors.red, width: 0.8),
            CsButtonVariant.outlineDark || CsButtonVariant.light => Border.all(color: AppColors.black, width: 0.8),
            CsButtonVariant.outlineLight => Border.all(color: AppColors.white, width: 0.8),
            CsButtonVariant.gradient => null,
          };
    final String arrowAsset = fg == AppColors.white ? AppIcons.arrowWhite : AppIcons.arrowBlack;
    final bool showArrow = !disabled;

    final label = Text(
      widget.label,
      maxLines: 2,
      overflow: TextOverflow.ellipsis,
      textAlign: TextAlign.center,
      style: AppText.button.copyWith(color: fg, fontSize: widget.fontSize),
    );

    Widget? trailing;
    switch (widget.trailing) {
      case CsButtonTrailing.arrow when !showArrow:
        trailing = null;
      case CsButtonTrailing.arrow:
        trailing = AnimatedSlide(
          duration: const Duration(milliseconds: 150),
          offset: Offset(_pressed ? 0.35 : 0, 0),
          child: SvgIcon(arrowAsset, width: 11, height: 10),
        );
      case CsButtonTrailing.play:
        trailing = const SvgIcon(AppIcons.playCircleWhite, size: 16);
      case CsButtonTrailing.none:
        trailing = null;
    }

    final content = Row(
      mainAxisSize: widget.expand ? MainAxisSize.max : MainAxisSize.min,
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Flexible(child: label),
        if (trailing != null) ...[const SizedBox(width: 8), trailing],
      ],
    );

    return Semantics(
      button: true,
      enabled: !disabled,
      label: widget.label,
      excludeSemantics: true,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        excludeFromSemantics: disabled,
        onTapDown: widget.onPressed == null ? null : (_) => _setPressed(true),
        onTapUp: widget.onPressed == null ? null : (_) => _setPressed(false),
        onTapCancel: () => _setPressed(false),
        onTap: widget.onPressed,
        child: ConstrainedBox(
          constraints: const BoxConstraints(minHeight: 32),
          child: AnimatedContainer(
            duration: const Duration(milliseconds: 150),
            padding: widget.padding,
            decoration: BoxDecoration(
              color: bg,
              gradient: v == CsButtonVariant.gradient && !disabled
                  ? LinearGradient(
                      colors: _pressed
                          ? const [AppColors.redHover, Color(0xFF001BD0)]
                          : const [AppColors.red, AppColors.blue],
                    )
                  : null,
              border: border,
              borderRadius: BorderRadius.circular(widget.radius),
            ),
            child: content,
          ),
        ),
      ),
    );
  }
}
