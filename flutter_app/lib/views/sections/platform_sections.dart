import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';

/// `.container--bgImage`: "BioSentinel Forensic Platform" intro on the dark
/// texture background with the platform wheel graphic.
class PlatformSection extends StatelessWidget {
  const PlatformSection({super.key});

  @override
  Widget build(BuildContext context) {
    return DecoratedBox(
      decoration: const BoxDecoration(
        color: AppColors.black,
        image: DecorationImage(
          image: AssetImage(AppImages.platformTexture),
          fit: BoxFit.cover,
          alignment: Alignment.topCenter,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 56, 16, 24),
        child: FadeInUp(
          child: Column(
            children: [
              const Text(SiteContent.platformH1, textAlign: TextAlign.center, style: AppText.h1),
              Text(
                SiteContent.platformH2,
                textAlign: TextAlign.center,
                style: AppText.h2.copyWith(color: AppColors.white),
              ),
              const SizedBox(height: 24),
              Text(
                SiteContent.platformP1,
                textAlign: TextAlign.center,
                style: AppText.paragraph.copyWith(color: AppColors.white),
              ),
              const SizedBox(height: 19),
              Text(
                SiteContent.platformP2,
                textAlign: TextAlign.center,
                style: AppText.paragraph.copyWith(color: AppColors.white),
              ),
              const SizedBox(height: 32),
              CsButton(
                label: 'Explore now',
                onPressed: () => InAppLinks.open(context, SiteContent.platformUrl),
              ),
              const SizedBox(height: 32),
              Semantics(
                image: true,
                label: 'Graphic showing the BioSentinel forensic platform',
                child: Image.asset(AppImages.platformGraphic, fit: BoxFit.contain),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

/// Cyber Superintelligence Lab block on black.
class SiLabSection extends StatefulWidget {
  const SiLabSection({super.key});

  @override
  State<SiLabSection> createState() => _SiLabSectionState();
}

class _SiLabSectionState extends State<SiLabSection> {
  late final TapGestureRecognizer _labLink = TapGestureRecognizer()
    ..onTap = () => InAppLinks.open(context, SiteContent.siLabUrl);

  @override
  void dispose() {
    _labLink.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    const bold = TextStyle(fontWeight: FontWeight.w700);
    return ColoredBox(
      color: AppColors.black,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 40, 16, 48),
        child: Column(
          children: [
            Text(
              SiteContent.siLabTitle,
              textAlign: TextAlign.center,
              style: AppText.h2.copyWith(color: AppColors.white),
            ),
            const SizedBox(height: 24),
            Text.rich(
              TextSpan(
                children: [
                  const TextSpan(text: 'The '),
                  TextSpan(text: 'BioSentinel Research Lab', style: bold, recognizer: _labLink),
                  const TextSpan(
                    text:
                        ' brings together computer vision researchers, signal-processing engineers and forensic analysts. Its core breakthrough, ',
                  ),
                  const TextSpan(text: 'PulseTrace', style: bold),
                  const TextSpan(text: ', pairs '),
                  const TextSpan(text: 'rPPG blood-flow analysis with spatial-temporal vision', style: bold),
                  const TextSpan(
                    text:
                        ' so every verdict is checked against how a living human face really behaves.',
                  ),
                ],
              ),
              textAlign: TextAlign.center,
              style: AppText.paragraph.copyWith(color: AppColors.white),
            ),
            const SizedBox(height: 32),
            CsButton(
              label: 'Learn more',
              onPressed: () => InAppLinks.open(context, SiteContent.siLabUrl),
            ),
            const SizedBox(height: 40),
            Semantics(
              image: true,
              label: 'Forensic pipeline graphic',
              child: Image.asset(AppImages.siLabGraphic, fit: BoxFit.contain),
            ),
          ],
        ),
      ),
    );
  }
}
