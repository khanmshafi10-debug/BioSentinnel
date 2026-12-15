import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';

import '../core/constants/app_assets.dart';
import '../core/theme/app_colors.dart';
import '../viewmodels/app_scope.dart';
import '../viewmodels/home_view_model.dart';
import 'header/announcement_bar.dart';
import 'header/site_header.dart';
import 'overlays/cart_panel.dart';
import 'overlays/events_panel.dart';
import 'overlays/mobile_menu.dart';
import 'overlays/search_panel.dart';
import 'sections/adversaries_section.dart';
import 'sections/hero_carousel.dart';
import 'sections/platform_sections.dart';
import 'sections/pricing_section.dart';
import 'sections/recognition_carousel.dart';
import 'sections/site_footer.dart';
import 'sections/solutions_section.dart';
import 'sections/testimonials_carousel.dart';
import 'sentinel/sentinel_page.dart';

/// The BioSentinel homepage, top to bottom, in the same order as the web
/// page's `#main-container`.
class HomePage extends StatefulWidget {
  const HomePage({super.key});

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> {
  final ScrollController _scroll = ScrollController();
  bool _precached = false;

  /// The Scan button shrinks to an icon while the user scrolls down so it
  /// covers less of the page, and grows back on scroll up or at the top.
  final ValueNotifier<bool> _fabExtended = ValueNotifier(true);

  bool _onScroll(ScrollNotification n) {
    if (n.depth != 0) return false;
    if (n is UserScrollNotification) {
      if (n.direction == ScrollDirection.reverse) _fabExtended.value = false;
      if (n.direction == ScrollDirection.forward) _fabExtended.value = true;
    }
    if (n.metrics.pixels < 80) _fabExtended.value = true;
    return false;
  }

  static final List<WidgetBuilder> _sections = [
    (_) => const HeroCarousel(),
    (_) => const PlatformSection(),
    (_) => const SiLabSection(),
    (_) => const RecognitionCarousel(),
    (_) => const PricingSection(),
    (_) => const TestimonialsCarousel(),
    (_) => const SolutionsSection(),
    (_) => const AdversariesSection(),
    (_) => const FootnotesSection(),
    (_) => const TrialBanner(),
    (_) => const SiteFooter(),
  ];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_precached) return;
    _precached = true;
    for (final path in AppImages.precache) {
      precacheImage(AssetImage(path), context);
    }
  }

  @override
  void dispose() {
    _scroll.dispose();
    _fabExtended.dispose();
    super.dispose();
  }

  void _scrollToTop() {
    if (!_scroll.hasClients) return;
    _scroll.animateTo(0, duration: const Duration(milliseconds: 500), curve: Curves.easeOutCubic);
  }

  @override
  Widget build(BuildContext context) {
    final home = AppScope.of(context).home;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.dark.copyWith(
        statusBarColor: Colors.transparent,
        systemNavigationBarColor: AppColors.black,
        systemNavigationBarIconBrightness: Brightness.light,
      ),
      child: ListenableBuilder(
        listenable: home,
        builder: (context, child) => PopScope(
          canPop: home.overlay == HeaderOverlay.none,
          onPopInvokedWithResult: (didPop, _) {
            if (didPop) return;
            if (home.menuSection != null) {
              home.backFromMenuSection();
            } else {
              home.closeOverlay();
            }
          },
          child: child!,
        ),
        child: Scaffold(
          backgroundColor: AppColors.white,
          body: Stack(
            children: [
              SafeArea(
                bottom: false,
                child: NotificationListener<ScrollNotification>(
                  onNotification: _onScroll,
                  child: CustomScrollView(
                    controller: _scroll,
                    scrollCacheExtent: const ScrollCacheExtent.pixels(800),
                    slivers: [
                      const SliverToBoxAdapter(child: AnnouncementBar()),
                      SliverPersistentHeader(pinned: true, delegate: PinnedHeaderDelegate(onLogoTap: _scrollToTop)),
                      SliverList.builder(
                        itemCount: _sections.length,
                        itemBuilder: (context, i) => _sections[i](context),
                      ),
                      // Room under the footer so the floating Scan button never
                      // hides its last links.
                      const SliverToBoxAdapter(
                        child: ColoredBox(color: AppColors.black, child: SizedBox(height: 80)),
                      ),
                    ],
                  ),
                ),
              ),
              _OverlayLayer(onLogoTap: _scrollToTop),
            ],
          ),
          floatingActionButton: ListenableBuilder(
            listenable: home,
            builder: (context, _) => AnimatedScale(
              scale: home.overlay == HeaderOverlay.none ? 1 : 0,
              duration: const Duration(milliseconds: 200),
              child: ValueListenableBuilder<bool>(
                valueListenable: _fabExtended,
                builder: (context, extended, _) => _ScanFab(extended: extended),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Gradient "Scan media" button that opens the live Deepfake Scanner.
/// Shrinks to a round icon button when [extended] is false.
class _ScanFab extends StatelessWidget {
  const _ScanFab({this.extended = true});

  final bool extended;

  @override
  Widget build(BuildContext context) {
    final reduceMotion = MediaQuery.maybeDisableAnimationsOf(context) ?? false;
    const radius = BorderRadius.all(Radius.circular(28));
    return Semantics(
      button: true,
      label: 'Scan media for deepfakes',
      excludeSemantics: true,
      // A soft brand glow instead of a grey elevation shadow, which showed
      // as a dull ring on the light sections of the page.
      child: DecoratedBox(
        decoration: const BoxDecoration(
          borderRadius: radius,
          boxShadow: [
            BoxShadow(color: Color(0x40EC0000), blurRadius: 18, offset: Offset(-4, 6), spreadRadius: -4),
            BoxShadow(color: Color(0x400024FF), blurRadius: 18, offset: Offset(4, 6), spreadRadius: -4),
          ],
        ),
        child: Material(
          type: MaterialType.transparency,
          child: Ink(
            decoration: const BoxDecoration(gradient: AppColors.brandGradient, borderRadius: radius),
            child: InkWell(
              key: const ValueKey('scan-fab'),
              borderRadius: radius,
              onTap: () => openSentinelScanner(context),
              child: SizedBox(
                height: 52,
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 15.5),
                  child: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.document_scanner_rounded, color: AppColors.white, size: 21),
                      AnimatedSize(
                        duration: reduceMotion ? Duration.zero : const Duration(milliseconds: 220),
                        curve: Curves.easeOutCubic,
                        child: extended
                            ? const Padding(
                                padding: EdgeInsets.only(left: 8, right: 2.5),
                                child: Text(
                                  'Scan media',
                                  maxLines: 1,
                                  softWrap: false,
                                  style: TextStyle(
                                    fontFamily: 'NeueHaas',
                                    fontSize: 15,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.white,
                                  ),
                                ),
                              )
                            : const SizedBox.shrink(),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

class _OverlayLayer extends StatelessWidget {
  const _OverlayLayer({required this.onLogoTap});

  final VoidCallback onLogoTap;

  @override
  Widget build(BuildContext context) {
    final home = AppScope.of(context).home;
    return ListenableBuilder(
      listenable: home,
      builder: (context, _) {
        final overlay = home.overlay;
        final Widget layer = switch (overlay) {
          HeaderOverlay.none => const SizedBox.shrink(key: ValueKey('none')),
          HeaderOverlay.menu || HeaderOverlay.search => ColoredBox(
            key: ValueKey(overlay),
            color: AppColors.white,
            child: SafeArea(
              bottom: false,
              child: Column(
                children: [
                  SiteHeader(onLogoTap: onLogoTap),
                  const Divider(height: 1),
                  Expanded(child: overlay == HeaderOverlay.menu ? const MobileMenu() : const SearchPanel()),
                ],
              ),
            ),
          ),
          HeaderOverlay.events => EventsPanel(key: const ValueKey('events'), onClose: home.closeOverlay),
          HeaderOverlay.cart => CartPanel(key: const ValueKey('cart'), onClose: home.closeOverlay),
        };
        final fromRight = overlay == HeaderOverlay.events || overlay == HeaderOverlay.cart;
        return Positioned.fill(
          child: IgnorePointer(
            ignoring: overlay == HeaderOverlay.none,
            child: AnimatedSwitcher(
              duration: const Duration(milliseconds: 260),
              switchInCurve: Curves.easeOutCubic,
              switchOutCurve: Curves.easeInCubic,
              transitionBuilder: (child, a) {
                if (child.key == const ValueKey('none')) return child;
                final slide = Tween(
                  begin: fromRight ? const Offset(1, 0) : const Offset(0, -0.03),
                  end: Offset.zero,
                ).animate(a);
                return FadeTransition(
                  opacity: a,
                  child: SlideTransition(position: slide, child: child),
                );
              },
              layoutBuilder: (current, previous) => Stack(fit: StackFit.expand, children: [...previous, ?current]),
              child: layer,
            ),
          ),
        );
      },
    );
  }
}
