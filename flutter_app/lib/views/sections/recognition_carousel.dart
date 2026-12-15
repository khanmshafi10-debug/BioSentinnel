import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';

/// `.falcon-industry-validation-teaser`: analyst report cards (32px radius,
/// pattern background fading to black) in a swipeable carousel.
class RecognitionCarousel extends StatefulWidget {
  const RecognitionCarousel({super.key});

  @override
  State<RecognitionCarousel> createState() => _RecognitionCarouselState();
}

class _RecognitionCarouselState extends State<RecognitionCarousel> {
  final PageController _page = PageController(viewportFraction: 0.9);
  final ValueNotifier<int> _index = ValueNotifier<int>(0);

  @override
  void dispose() {
    _page.dispose();
    _index.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final cards = SiteContent.recognition;
    return ColoredBox(
      color: AppColors.black,
      child: Padding(
        padding: const EdgeInsets.only(top: 24, bottom: 40),
        child: Column(
          children: [
            const Padding(
              padding: EdgeInsets.symmetric(horizontal: 16),
              child: SectionTitle(SiteContent.recognitionTitle, color: AppColors.white),
            ),
            const SizedBox(height: 32),
            SizedBox(
              height: 488,
              child: PageView.builder(
                controller: _page,
                itemCount: cards.length,
                onPageChanged: (i) => _index.value = i,
                itemBuilder: (context, i) => Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 6),
                  child: _RecognitionCardView(card: cards[i]),
                ),
              ),
            ),
            const SizedBox(height: 16),
            ValueListenableBuilder<int>(
              valueListenable: _index,
              builder: (context, i, _) => BarIndicator(
                count: cards.length,
                index: i,
                barWidth: 56,
                onSelect: (t) => _page.animateToPage(
                  t,
                  duration: const Duration(milliseconds: 400),
                  curve: Curves.easeOutCubic,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _RecognitionCardView extends StatelessWidget {
  const _RecognitionCardView({required this.card});

  final RecognitionCard card;

  @override
  Widget build(BuildContext context) {
    return ClipRRect(
      borderRadius: BorderRadius.circular(32),
      child: Stack(
        fit: StackFit.expand,
        children: [
          Image.asset(card.background, fit: BoxFit.cover),
          const DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [Color(0x1A000000), Color(0x1A000000), AppColors.black],
                stops: [0, 0.4843, 1],
              ),
            ),
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(24, 16, 24, 32),
            child: Column(
                  children: [
                    Expanded(
                      child: Center(
                        child: Container(
                          decoration: BoxDecoration(
                            color: AppColors.white,
                            borderRadius: BorderRadius.circular(8),
                          ),
                          clipBehavior: Clip.antiAlias,
                          child: Image.asset(card.chart, fit: BoxFit.contain),
                        ),
                      ),
                    ),
                    const SizedBox(height: 20),
                    Text(
                      card.text,
                      textAlign: TextAlign.center,
                      maxLines: 4,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(
                        fontFamily: AppText.body,
                        fontSize: 20,
                        fontWeight: FontWeight.w600,
                        height: 26 / 20,
                        letterSpacing: 0.2,
                        color: AppColors.white,
                      ),
                    ),
                    const SizedBox(height: 20),
                    CsButton(
                      label: card.cta,
                      radius: 8,
                      onPressed: () => InAppLinks.open(context, card.url),
                    ),
                  ],
            ),
          ),
        ],
      ),
    );
  }
}
