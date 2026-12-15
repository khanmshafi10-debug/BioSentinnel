import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';
import '../common/svg_icon.dart';

/// `#homepage-hero-carousel`: four autoplaying slides on black, with the
/// bar pagination filling red as each slide's timer runs, followed by the
/// overlapping dark news slider.
class HeroCarousel extends StatefulWidget {
  const HeroCarousel({super.key});

  static const Duration slideDuration = Duration(seconds: 7);

  @override
  State<HeroCarousel> createState() => _HeroCarouselState();
}

class _HeroCarouselState extends State<HeroCarousel> with TickerProviderStateMixin {
  final PageController _page = PageController();
  late final AnimationController _timer = AnimationController(
    vsync: this,
    duration: HeroCarousel.slideDuration,
  )..addStatusListener(_onTimer);
  late final AnimationController _textIn = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 700),
  );
  final ValueNotifier<int> _index = ValueNotifier<int>(0);

  List<HeroSlide> get _slides => SiteContent.heroSlides;

  @override
  void initState() {
    super.initState();
    _timer.forward();
    _textIn.forward();
  }

  void _onTimer(AnimationStatus status) {
    if (status == AnimationStatus.completed && mounted) {
      _goTo((_index.value + 1) % _slides.length);
    }
  }

  void _goTo(int i) {
    if (!_page.hasClients) return;
    _page.animateToPage(i, duration: const Duration(milliseconds: 550), curve: Curves.easeInOutCubic);
  }

  void _onPageChanged(int i) {
    _index.value = i;
    _timer.forward(from: 0);
    _textIn.forward(from: 0);
  }

  @override
  void dispose() {
    _timer.removeStatusListener(_onTimer);
    _timer.dispose();
    _textIn.dispose();
    _page.dispose();
    _index.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: AppColors.black,
      child: Column(
        children: [
          SizedBox(
            height: 520,
            child: Stack(
              children: [
                Positioned.fill(
                  child: NotificationListener<ScrollStartNotification>(
                    onNotification: (n) {
                      if (n.dragDetails != null) _timer.stop();
                      return false;
                    },
                    child: PageView.builder(
                      controller: _page,
                      onPageChanged: _onPageChanged,
                      itemCount: _slides.length,
                      itemBuilder: (context, i) => _HeroSlideView(
                        slide: _slides[i],
                        textIn: _textIn,
                        index: i,
                        current: _index,
                      ),
                    ),
                  ),
                ),
                Positioned(
                  left: 0,
                  right: 0,
                  bottom: 6,
                  child: Center(
                    child: ValueListenableBuilder<int>(
                      valueListenable: _index,
                      builder: (context, i, _) => BarIndicator(
                        count: _slides.length,
                        index: i,
                        progress: _timer,
                        barWidth: 54,
                        onSelect: (target) {
                          if (target == i) {
                            _timer.forward(from: 0);
                          } else {
                            _goTo(target);
                          }
                        },
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
          const _NewsSlider(),
        ],
      ),
    );
  }
}

class _HeroSlideView extends StatelessWidget {
  const _HeroSlideView({
    required this.slide,
    required this.textIn,
    required this.index,
    required this.current,
  });

  final HeroSlide slide;
  final Animation<double> textIn;
  final int index;
  final ValueListenable<int> current;

  @override
  Widget build(BuildContext context) {
    final fade = CurvedAnimation(parent: textIn, curve: const Interval(0.1, 1, curve: Curves.easeOut));
    final rise = Tween(begin: const Offset(0.12, 0), end: Offset.zero)
        .animate(CurvedAnimation(parent: textIn, curve: Curves.easeOutCubic));
    return Stack(
      fit: StackFit.expand,
      children: [
        Image.asset(
          slide.image,
          fit: BoxFit.cover,
          alignment: Alignment.bottomRight,
          filterQuality: FilterQuality.medium,
        ),
        const DecoratedBox(
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: [Color(0xCC000000), Color(0x66000000), Color(0x00000000)],
              stops: [0, 0.45, 0.8],
            ),
          ),
        ),
        SafeArea(
          top: false,
          bottom: false,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(24, 40, 24, 64),
            child: ValueListenableBuilder<int>(
              valueListenable: current,
              builder: (context, cur, child) {
                final animate = cur == index;
                return animate
                    ? FadeTransition(
                        opacity: fade,
                        child: SlideTransition(position: rise, child: child),
                      )
                    : child!;
              },
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 300),
                    child: Text(
                      slide.title,
                      style: AppText.heroTitle,
                      maxLines: 7,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  const Spacer(),
                  CsButton(
                    label: 'Learn more',
                    onPressed: () => InAppLinks.open(context, slide.url),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}

/// `.container--inset-shadow.container--blur.container--border`: dark panel
/// with horizontally scrolling article teasers separated by hairlines.
class _NewsSlider extends StatelessWidget {
  const _NewsSlider();

  @override
  Widget build(BuildContext context) {
    final items = SiteContent.news;
    return Container(
      margin: const EdgeInsets.only(left: 0, top: 8),
      decoration: const BoxDecoration(
        color: AppColors.darkPanel,
        borderRadius: BorderRadius.only(topLeft: Radius.circular(22)),
        border: Border(
          top: BorderSide(color: AppColors.panelBorder),
          left: BorderSide(color: AppColors.panelBorder),
        ),
      ),
      child: SizedBox(
        height: 216,
        child: ListView.separated(
          scrollDirection: Axis.horizontal,
          padding: const EdgeInsets.symmetric(horizontal: 30, vertical: 24),
          itemCount: items.length,
          separatorBuilder: (_, _) => const Padding(
            padding: EdgeInsets.symmetric(horizontal: 20),
            child: VerticalDivider(color: AppColors.panelBorder, width: 1, thickness: 1),
          ),
          itemBuilder: (context, i) => _NewsTeaserTile(teaser: items[i]),
        ),
      ),
    );
  }
}

class _NewsTeaserTile extends StatefulWidget {
  const _NewsTeaserTile({required this.teaser});

  final NewsTeaser teaser;

  @override
  State<_NewsTeaserTile> createState() => _NewsTeaserTileState();
}

class _NewsTeaserTileState extends State<_NewsTeaserTile> {
  bool _pressed = false;

  @override
  Widget build(BuildContext context) {
    return Semantics(
      link: true,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTapDown: (_) => setState(() => _pressed = true),
        onTapCancel: () => setState(() => _pressed = false),
        onTapUp: (_) => setState(() => _pressed = false),
        onTap: () => InAppLinks.open(context, widget.teaser.url),
        child: SizedBox(
          width: 262,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(widget.teaser.pretitle, style: AppText.eyebrow),
              const SizedBox(height: 12),
              Expanded(
                child: Text(
                  widget.teaser.title,
                  maxLines: 4,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontFamily: AppText.body,
                    fontSize: 16,
                    fontWeight: FontWeight.w600,
                    height: 27 / 16,
                    color: AppColors.white,
                    decoration: _pressed ? TextDecoration.underline : TextDecoration.none,
                    decorationColor: AppColors.white,
                  ),
                ),
              ),
              AnimatedSlide(
                duration: const Duration(milliseconds: 150),
                offset: Offset(_pressed ? 0.4 : 0, 0),
                child: const SvgIcon(AppIcons.arrowWhite, width: 14, height: 12),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
