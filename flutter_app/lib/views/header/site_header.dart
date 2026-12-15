import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../viewmodels/app_scope.dart';
import '../../viewmodels/home_view_model.dart';
import '../common/svg_icon.dart';
import '../sentinel/sentinel_page.dart';

/// 64px white mobile header: falcon logo, search, events calendar (badge),
/// cart and hamburger / close toggle.
class SiteHeader extends StatelessWidget {
  const SiteHeader({super.key, this.onLogoTap});

  static const double height = 64;
  final VoidCallback? onLogoTap;

  @override
  Widget build(BuildContext context) {
    final scope = AppScope.of(context);
    final home = scope.home;
    final cart = scope.cart;
    return Material(
      color: AppColors.white,
      child: SizedBox(
        height: height,
        child: ListenableBuilder(
          listenable: Listenable.merge([home, cart]),
          builder: (context, _) {
            final overlay = home.overlay;
            return Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Row(
                children: [
                  _HeaderButton(
                    tooltip: 'BioSentinel home',
                    onTap: () {
                      home.closeOverlay();
                      onLogoTap?.call();
                    },
                    child: const SvgIcon(AppIcons.logoEagle, width: 38, height: 30),
                  ),
                  const Spacer(),
                  _HeaderButton(
                    tooltip: 'Deepfake scanner',
                    onTap: () {
                      home.closeOverlay();
                      openSentinelScanner(context);
                    },
                    child: const Icon(Icons.document_scanner_outlined, size: 23, color: AppColors.black),
                  ),
                  _HeaderButton(
                    tooltip: 'Search',
                    onTap: () => home.toggleOverlay(HeaderOverlay.search),
                    child: const SvgIcon(AppIcons.search, size: 22),
                  ),
                  _HeaderButton(
                    tooltip: 'Upcoming events',
                    onTap: () => home.toggleOverlay(HeaderOverlay.events),
                    child: _Badged(
                      show: !home.eventsSeen,
                      label: '1',
                      color: AppColors.badgeYellow,
                      textColor: AppColors.black,
                      child: const SvgIcon(AppIcons.calendar, size: 21),
                    ),
                  ),
                  _HeaderButton(
                    tooltip: 'Cart',
                    onTap: () => home.toggleOverlay(HeaderOverlay.cart),
                    child: _Badged(
                      show: !cart.isEmpty,
                      label: '${cart.count > 99 ? '99+' : cart.count}',
                      color: AppColors.red,
                      textColor: AppColors.white,
                      child: const SvgIcon(AppIcons.cart, size: 23),
                    ),
                  ),
                  _HeaderButton(
                    tooltip: overlay == HeaderOverlay.menu ? 'Close menu' : 'Open menu',
                    onTap: () => overlay == HeaderOverlay.none
                        ? home.toggleOverlay(HeaderOverlay.menu)
                        : home.closeOverlay(),
                    child: AnimatedSwitcher(
                      duration: const Duration(milliseconds: 200),
                      transitionBuilder: (child, a) => RotationTransition(
                        turns: Tween(begin: 0.75, end: 1.0).animate(a),
                        child: FadeTransition(opacity: a, child: child),
                      ),
                      child: overlay == HeaderOverlay.menu
                          ? const SvgIcon(AppIcons.close, key: ValueKey('x'), size: 20)
                          : const SvgIcon(AppIcons.hamburger, key: ValueKey('h'), width: 25, height: 19),
                    ),
                  ),
                ],
              ),
            );
          },
        ),
      ),
    );
  }
}

class _HeaderButton extends StatelessWidget {
  const _HeaderButton({required this.child, required this.onTap, required this.tooltip});

  final Widget child;
  final VoidCallback onTap;
  final String tooltip;

  @override
  Widget build(BuildContext context) {
    return Tooltip(
      message: tooltip,
      child: InkResponse(
        onTap: onTap,
        radius: 24,
        child: SizedBox(width: 48, height: 48, child: Center(child: child)),
      ),
    );
  }
}

class _Badged extends StatelessWidget {
  const _Badged({
    required this.child,
    required this.show,
    required this.label,
    required this.color,
    required this.textColor,
  });

  final Widget child;
  final bool show;
  final String label;
  final Color color;
  final Color textColor;

  @override
  Widget build(BuildContext context) {
    return Stack(
      clipBehavior: Clip.none,
      children: [
        child,
        Positioned(
          right: -9,
          top: -10,
          child: AnimatedScale(
            scale: show ? 1 : 0,
            duration: const Duration(milliseconds: 200),
            curve: Curves.easeOutBack,
            child: Container(
              constraints: const BoxConstraints(minWidth: 17),
              height: 17,
              padding: const EdgeInsets.symmetric(horizontal: 4),
              decoration: BoxDecoration(color: color, borderRadius: BorderRadius.circular(9)),
              alignment: Alignment.center,
              child: Text(
                label,
                style: TextStyle(
                  fontFamily: AppText.body,
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  height: 1,
                  color: textColor,
                ),
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// Pins the header while the page scrolls (the announcement scrolls away).
class PinnedHeaderDelegate extends SliverPersistentHeaderDelegate {
  PinnedHeaderDelegate({required this.onLogoTap});

  final VoidCallback onLogoTap;

  @override
  double get minExtent => SiteHeader.height;

  @override
  double get maxExtent => SiteHeader.height;

  @override
  Widget build(BuildContext context, double shrinkOffset, bool overlapsContent) {
    return DecoratedBox(
      decoration: BoxDecoration(
        boxShadow: overlapsContent || shrinkOffset > 0
            ? const [BoxShadow(color: Color(0x14000000), blurRadius: 8, offset: Offset(0, 2))]
            : const [],
      ),
      child: SiteHeader(onLogoTap: onLogoTap),
    );
  }

  @override
  bool shouldRebuild(covariant PinnedHeaderDelegate oldDelegate) => oldDelegate.onLogoTap != onLogoTap;
}
