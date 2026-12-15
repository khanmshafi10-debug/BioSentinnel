import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';

/// "Experience industry-leading solutions from one powerful platform":
/// stacked `.teaser--cs-sans-card-with-image` cards.
class SolutionsSection extends StatelessWidget {
  const SolutionsSection({super.key});

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: AppColors.surface,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 24, 16, 48),
        child: Column(
          children: [
            const SectionTitle(SiteContent.solutionsTitle),
            const SizedBox(height: 32),
            for (final s in SiteContent.solutions) ...[
              FadeInUp(child: _SolutionCardView(card: s)),
              const SizedBox(height: 24),
            ],
          ],
        ),
      ),
    );
  }
}

class _SolutionCardView extends StatelessWidget {
  const _SolutionCardView({required this.card});

  final SolutionCard card;

  @override
  Widget build(BuildContext context) {
    final isFirst = card.secondary == null;
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 520),
      child: Container(
        decoration: BoxDecoration(
          color: AppColors.white,
          borderRadius: BorderRadius.circular(16),
        ),
        clipBehavior: Clip.antiAlias,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            AspectRatio(
              aspectRatio: isFirst ? 1.65 : 1.55,
              child: ColoredBox(
                color: card.darkImage ? AppColors.black : const Color(0xFFE9E9E9),
                child: Image.asset(card.image, fit: BoxFit.cover),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 24, 20, 28),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (card.pretitle != null) ...[
                    Text(card.pretitle!, style: AppText.eyebrow),
                    const SizedBox(height: 8),
                  ],
                  Text(
                    card.title,
                    style: AppText.cardTitle.copyWith(fontSize: isFirst ? 32 : 28, fontWeight: FontWeight.w700),
                  ),
                  if (!isFirst) ...[
                    const SizedBox(height: 16),
                    const GradientDivider(height: 1.5),
                  ],
                  const SizedBox(height: 16),
                  Text(card.description, style: AppText.paragraph),
                  const SizedBox(height: 24),
                  if (isFirst)
                    CsButton(
                      label: card.primary.title,
                      expand: true,
                      onPressed: () => InAppLinks.open(context, card.primary.url),
                    )
                  else
                    Wrap(
                      spacing: 12,
                      runSpacing: 16,
                      children: [
                        CsButton(
                          label: card.primary.title,
                          onPressed: () => InAppLinks.open(context, card.primary.url),
                        ),
                        CsButton(
                          label: card.secondary!.title,
                          variant: CsButtonVariant.outlineDark,
                          onPressed: () => InAppLinks.open(context, card.secondary!.url),
                        ),
                      ],
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
