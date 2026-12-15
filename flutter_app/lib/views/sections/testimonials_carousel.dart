import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';

/// `.cmp-carousel--testimonial-video-carousel`: full-bleed photo cards with
/// quote, attribution, video launcher and bar pagination inside the card.
class TestimonialsCarousel extends StatefulWidget {
  const TestimonialsCarousel({super.key});

  @override
  State<TestimonialsCarousel> createState() => _TestimonialsCarouselState();
}

class _TestimonialsCarouselState extends State<TestimonialsCarousel> {
  final PageController _page = PageController();
  final ValueNotifier<int> _index = ValueNotifier<int>(0);

  @override
  void dispose() {
    _page.dispose();
    _index.dispose();
    super.dispose();
  }

  void _go(int i) => _page.animateToPage(
        i,
        duration: const Duration(milliseconds: 450),
        curve: Curves.easeOutCubic,
      );

  @override
  Widget build(BuildContext context) {
    final items = SiteContent.testimonials;
    return ColoredBox(
      color: AppColors.surface,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 48, 16, 40),
        child: Column(
          children: [
            const SectionTitle(SiteContent.testimonialsTitle),
            const SizedBox(height: 32),
            ClipRRect(
              borderRadius: BorderRadius.circular(32),
              child: SizedBox(
                height: 650,
                child: Stack(
                  children: [
                    PageView.builder(
                      controller: _page,
                      itemCount: items.length,
                      onPageChanged: (i) => _index.value = i,
                      itemBuilder: (context, i) => _TestimonialCard(item: items[i]),
                    ),
                    Positioned(
                      left: 0,
                      right: 0,
                      bottom: 28,
                      child: Center(
                        child: ValueListenableBuilder<int>(
                          valueListenable: _index,
                          builder: (context, i, _) => BarIndicator(
                            count: items.length,
                            index: i,
                            barWidth: 64,
                            onSelect: _go,
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _TestimonialCard extends StatelessWidget {
  const _TestimonialCard({required this.item});

  final Testimonial item;

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        Image.asset(item.image, fit: BoxFit.cover, alignment: Alignment.center),
        const DecoratedBox(
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: [Color(0x8C000000), Color(0x40000000), Color(0x73000000)],
              stops: [0, 0.55, 1],
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(32, 48, 32, 80),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Flexible(
                child: Text(
                  item.quote,
                  maxLines: 8,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontFamily: AppText.body,
                    fontSize: 26,
                    fontWeight: FontWeight.w600,
                    height: 30 / 26,
                    color: AppColors.white,
                  ),
                ),
              ),
              const SizedBox(height: 24),
              Text(
                item.person,
                style: const TextStyle(
                  fontFamily: AppText.body,
                  fontSize: 16,
                  fontWeight: FontWeight.w600,
                  height: 19 / 16,
                  color: AppColors.white,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                item.company,
                style: const TextStyle(
                  fontFamily: AppText.body,
                  fontSize: 16,
                  fontWeight: FontWeight.w500,
                  height: 19 / 16,
                  color: AppColors.white,
                ),
              ),
              const SizedBox(height: 28),
              CsButton(
                label: 'See how it works',
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 11),
                onPressed: () => InAppLinks.openTopic(context, item.topicId),
              ),
              const SizedBox(height: 24),
              CsButton(
                label: 'View all case studies',
                variant: CsButtonVariant.light,
                padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 11),
                onPressed: () => InAppLinks.open(context, SiteContent.customerStoriesUrl),
              ),
            ],
          ),
        ),
      ],
    );
  }
}
