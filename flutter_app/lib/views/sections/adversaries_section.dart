import 'dart:ui';

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../common/cs_button.dart';

/// `.cmp-embed-adversaries`: adversary artwork with a frosted dark box.
class AdversariesSection extends StatelessWidget {
  const AdversariesSection({super.key});

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: AppColors.black,
      child: Stack(
        children: [
          Positioned.fill(child: Image.asset(AppImages.adversaryBg, fit: BoxFit.cover)),
          Column(
            children: [
              Padding(
                padding: const EdgeInsets.only(top: 24),
                child: Image.asset(AppImages.adversaryGroup, fit: BoxFit.fitWidth),
              ),
              Transform.translate(
                offset: const Offset(0, -40),
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 22),
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(22),
                    child: BackdropFilter(
                      filter: ImageFilter.blur(sigmaX: 12, sigmaY: 12),
                      child: Container(
                        padding: const EdgeInsets.fromLTRB(24, 32, 24, 32),
                        decoration: BoxDecoration(
                          borderRadius: BorderRadius.circular(22),
                          gradient: const LinearGradient(
                            begin: Alignment.topLeft,
                            end: Alignment.bottomRight,
                            colors: [Color(0xE6113A40), Color(0xF0050F12)],
                          ),
                          border: Border.all(color: const Color(0x5539A0A8)),
                        ),
                        child: Column(
                          children: [
                            const Text(
                              'Know them. Find them.',
                              textAlign: TextAlign.center,
                              style: AppText.h3,
                            ),
                            Text(
                              'Stop them.',
                              textAlign: TextAlign.center,
                              style: AppText.h3.copyWith(color: AppColors.red),
                            ),
                            const SizedBox(height: 20),
                            Text(
                              SiteContent.adversaryText,
                              textAlign: TextAlign.center,
                              style: AppText.paragraph.copyWith(color: AppColors.white),
                            ),
                            const SizedBox(height: 28),
                            CsButton(
                              label: 'Explore Deepfake Universe',
                              radius: 8,
                              fontSize: 16,
                              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                              onPressed: () => InAppLinks.open(context, SiteContent.adversaryUrl),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Legal footnotes (Falcon Go limit + Gartner disclaimers).
class FootnotesSection extends StatefulWidget {
  const FootnotesSection({super.key});

  @override
  State<FootnotesSection> createState() => _FootnotesSectionState();
}

class _FootnotesSectionState extends State<FootnotesSection> {
  late final TapGestureRecognizer _terms = TapGestureRecognizer()
    ..onTap = () => InAppLinks.open(context, SiteContent.orderTermsUrl);

  @override
  void dispose() {
    _terms.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final style = AppText.small.copyWith(height: 18 / 14);
    return ColoredBox(
      color: AppColors.white,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 40, 16, 48),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text.rich(
              const TextSpan(children: [
                WidgetSpan(
                  alignment: PlaceholderAlignment.top,
                  child: Text('1', style: TextStyle(fontSize: 9)),
                ),
                TextSpan(text: SiteContent.footnoteGo),
              ]),
              style: style,
            ),
            const SizedBox(height: 14),
            Text.rich(
              TextSpan(children: [
                TextSpan(
                  text: 'See Online Order and Payment Terms',
                  style: const TextStyle(color: AppColors.red),
                  recognizer: _terms,
                ),
                const TextSpan(text: '.'),
              ]),
              style: style,
            ),
            const SizedBox(height: 14),
            Text(SiteContent.gartnerCitation, style: style),
            const SizedBox(height: 14),
            Text(SiteContent.gartnerDisclaimer, style: style),
            const SizedBox(height: 14),
            Text(SiteContent.gartnerGraphic, style: style),
          ],
        ),
      ),
    );
  }
}

/// Red gradient "Try BioSentinel free for 15 days" banner.
class TrialBanner extends StatelessWidget {
  const TrialBanner({super.key});

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: const BoxDecoration(
        color: Color(0xFF7A0000),
        image: DecorationImage(image: AssetImage(AppImages.redGradient), fit: BoxFit.cover),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 56, 16, 56),
        child: Column(
          children: [
            const FittedBox(
              fit: BoxFit.scaleDown,
              child: Text('Try BioSentinel free for 15 days', textAlign: TextAlign.center, style: AppText.h3),
            ),
            const SizedBox(height: 24),
            Wrap(
              alignment: WrapAlignment.center,
              spacing: 12,
              runSpacing: 12,
              children: [
                CsButton(
                  label: 'Start free trial',
                  onPressed: () => InAppLinks.open(context, SiteContent.trialUrl),
                ),
                CsButton(
                  label: 'Contact us',
                  variant: CsButtonVariant.outlineLight,
                  onPressed: () => InAppLinks.open(context, SiteContent.contactUrl),
                ),
              ],
            ),
            const SizedBox(height: 20),
            TextButton(
              onPressed: () => InAppLinks.open(context, SiteContent.pricingUrl),
              style: TextButton.styleFrom(foregroundColor: AppColors.white),
              child: const Text('View pricing', style: AppText.button),
            ),
          ],
        ),
      ),
    );
  }
}
