import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../../viewmodels/app_scope.dart';
import '../../viewmodels/cart_view_model.dart';
import '../../viewmodels/home_view_model.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';
import '../common/svg_icon.dart';
import '../overlays/update_cart_dialog.dart';

/// "Tailored bundles to stop breaches": monthly/annual toggle, the four
/// `.cmp-product-card-v2` bundles and the Falcon Complete MDR card.
class PricingSection extends StatefulWidget {
  const PricingSection({super.key});

  @override
  State<PricingSection> createState() => _PricingSectionState();
}

class _PricingSectionState extends State<PricingSection> {
  late final TapGestureRecognizer _phone = TapGestureRecognizer()
    ..onTap = () => InAppLinks.open(context, SiteContent.phoneTel);

  @override
  void dispose() {
    _phone.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final home = AppScope.of(context).home;
    return ColoredBox(
      color: AppColors.surface,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 40, 16, 40),
        child: Column(
          children: [
            const SectionTitle(SiteContent.pricingTitle),
            const SizedBox(height: 16),
            Text.rich(
              TextSpan(children: [
                const TextSpan(text: SiteContent.pricingIntro),
                TextSpan(
                  text: SiteContent.phoneDisplay,
                  recognizer: _phone,
                  style: const TextStyle(color: AppColors.red, fontWeight: FontWeight.w600),
                ),
              ]),
              textAlign: TextAlign.center,
              style: AppText.paragraph,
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
                  label: 'Explore all bundles',
                  variant: CsButtonVariant.outlineDark,
                  onPressed: () => InAppLinks.open(context, SiteContent.pricingUrl),
                ),
              ],
            ),
            const SizedBox(height: 32),
            ListenableBuilder(
              listenable: home,
              builder: (context, _) => Column(
                children: [
                  _BillingToggle(
                    period: home.billing,
                    onToggle: home.toggleBilling,
                    onSelect: home.setBilling,
                  ),
                  const SizedBox(height: 24),
                  AnimatedSwitcher(
                    duration: const Duration(milliseconds: 300),
                    switchInCurve: Curves.easeOut,
                    switchOutCurve: Curves.easeIn,
                    transitionBuilder: (child, a) => FadeTransition(opacity: a, child: child),
                    child: Column(
                      key: ValueKey(home.billing),
                      children: [
                        for (final b in SiteContent.bundles) ...[
                          _ProductCard(bundle: b, period: home.billing),
                          const SizedBox(height: 24),
                        ],
                      ],
                    ),
                  ),
                ],
              ),
            ),
            const _FalconCompleteCard(),
          ],
        ),
      ),
    );
  }
}

class _BillingToggle extends StatelessWidget {
  const _BillingToggle({required this.period, required this.onToggle, required this.onSelect});

  final BillingPeriod period;
  final VoidCallback onToggle;
  final ValueChanged<BillingPeriod> onSelect;

  @override
  Widget build(BuildContext context) {
    final annual = period == BillingPeriod.annual;
    TextStyle label(bool active) => TextStyle(
          fontFamily: AppText.body,
          fontSize: 18,
          height: 1.2,
          fontWeight: active ? FontWeight.w700 : FontWeight.w500,
          color: active ? AppColors.black : const Color(0xFF444444),
        );
    return FittedBox(
      fit: BoxFit.scaleDown,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          GestureDetector(
            onTap: () => onSelect(BillingPeriod.monthly),
            child: Text('Monthly pricing', style: label(!annual)),
          ),
          const SizedBox(width: 10),
          Semantics(
            toggled: annual,
            label: 'Annual pricing',
            child: GestureDetector(
              onTap: onToggle,
              child: AnimatedContainer(
                duration: const Duration(milliseconds: 200),
                width: 48,
                height: 28,
                padding: const EdgeInsets.all(3),
                decoration: BoxDecoration(
                  color: annual ? AppColors.red : AppColors.white,
                  borderRadius: BorderRadius.circular(14),
                  border: Border.all(color: annual ? AppColors.red : AppColors.black, width: 0.8),
                ),
                child: AnimatedAlign(
                  duration: const Duration(milliseconds: 200),
                  curve: Curves.easeOut,
                  alignment: annual ? Alignment.centerRight : Alignment.centerLeft,
                  child: Container(
                    width: 20,
                    height: 20,
                    decoration: BoxDecoration(
                      color: annual ? AppColors.white : AppColors.black,
                      shape: BoxShape.circle,
                    ),
                  ),
                ),
              ),
            ),
          ),
          const SizedBox(width: 10),
          GestureDetector(
            onTap: () => onSelect(BillingPeriod.annual),
            child: Text('Annual pricing', style: label(annual)),
          ),
        ],
      ),
    );
  }
}

class _ProductCard extends StatelessWidget {
  const _ProductCard({required this.bundle, required this.period});

  final PricingBundle bundle;
  final BillingPeriod period;

  Future<void> _addToCart(BuildContext context) async {
    final scope = AppScope.of(context);
    final result = scope.cart.add(bundle, period);
    if (result == AddToCartResult.conflict) {
      final current = scope.cart.item;
      if (current == null) return;
      final swap = await showUpdateCartDialog(
        context,
        currentName: 'Sentinel ${current.bundle.name}',
        newName: 'Sentinel ${bundle.name}',
      );
      if (swap) {
        scope.cart.confirmSwap();
        scope.home.toggleOverlay(HeaderOverlay.cart);
      } else {
        scope.cart.keepCurrent();
      }
      return;
    }
    scope.home.toggleOverlay(HeaderOverlay.cart);
  }

  @override
  Widget build(BuildContext context) {
    final price = bundle.priceFor(period);
    final priceText = price == null ? 'Free' : '\$${price.toStringAsFixed(2)}';
    final sub = bundle.isTrial
        ? 'No credit card required'
        : period == BillingPeriod.monthly
            ? 'per device, billed monthly'
            : 'per device, billed annually';

    final body = Container(
      padding: const EdgeInsets.fromLTRB(32, 40, 32, 40),
      decoration: BoxDecoration(
        color: AppColors.white,
        borderRadius: BorderRadius.circular(bundle.isTrial ? 20 : 22),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(bundle.eyebrow, style: AppText.eyebrow),
          const SizedBox(height: 12),
          const Text(
            'Sentinel',
            style: TextStyle(
              fontFamily: AppText.body,
              fontSize: 36,
              fontWeight: FontWeight.w500,
              height: 1.15,
            ),
          ),
          Text(
            bundle.name,
            style: const TextStyle(
              fontFamily: AppText.display,
              fontSize: 36,
              fontWeight: FontWeight.w700,
              height: 1.15,
            ),
          ),
          const SizedBox(height: 16),
          const GradientDivider(),
          const SizedBox(height: 24),
          Text(
            priceText,
            style: const TextStyle(
              fontFamily: AppText.display,
              fontSize: 28,
              fontWeight: FontWeight.w700,
              height: 35 / 28,
              color: AppColors.red,
            ),
          ),
          const SizedBox(height: 4),
          Text.rich(
            TextSpan(children: [
              TextSpan(text: sub),
              if (bundle.footnote)
                const WidgetSpan(
                  alignment: PlaceholderAlignment.top,
                  child: Text('1', style: TextStyle(fontSize: 8, color: AppColors.grey)),
                ),
            ]),
            style: const TextStyle(
              fontFamily: AppText.display,
              fontSize: 12,
              fontWeight: FontWeight.w500,
              height: 18 / 12,
              color: AppColors.grey,
            ),
          ),
          const SizedBox(height: 24),
          if (bundle.isTrial)
            CsButton(
              label: 'Start free trial',
              variant: CsButtonVariant.gradient,
              expand: true,
              onPressed: () => InAppLinks.open(context, bundle.trialUrl),
            )
          else ...[
            CsButton(
              label: 'Add to cart',
              expand: true,
              onPressed: () => _addToCart(context),
            ),
            const SizedBox(height: 12),
            CsButton(
              label: 'Try free',
              variant: CsButtonVariant.outlineDark,
              expand: true,
              onPressed: () => InAppLinks.open(context, bundle.trialUrl),
            ),
          ],
          const SizedBox(height: 20),
          const Divider(color: Color(0xFFE5E5E5)),
          const SizedBox(height: 16),
          for (var i = 0; i < SiteContent.bundleFeatures.length; i++)
            _FeatureRow(
              feature: SiteContent.bundleFeatures[i],
              included: bundle.included.contains(i),
            ),
        ],
      ),
    );

    final shadowed = DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(22),
        boxShadow: const [BoxShadow(color: Color(0x0D000000), blurRadius: 50)],
      ),
      child: bundle.isTrial
          ? Container(
              padding: const EdgeInsets.all(2),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(22),
                gradient: const LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [AppColors.red, AppColors.blue],
                ),
              ),
              child: body,
            )
          : body,
    );
    return ConstrainedBox(constraints: const BoxConstraints(maxWidth: 420), child: shadowed);
  }
}

class _FeatureRow extends StatelessWidget {
  const _FeatureRow({required this.feature, required this.included});

  final BundleFeature feature;
  final bool included;

  @override
  Widget build(BuildContext context) {
    final text = Text(
      feature.name,
      style: TextStyle(
        fontFamily: AppText.body,
        fontSize: 16,
        height: 20 / 16,
        fontWeight: included ? FontWeight.w600 : FontWeight.w500,
        color: included ? AppColors.black : AppColors.greyLight,
        decoration: included ? TextDecoration.underline : TextDecoration.none,
        decorationStyle: TextDecorationStyle.dotted,
        decorationColor: AppColors.black,
      ),
    );
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SvgIcon(included ? AppIcons.checkCircleRed : AppIcons.xCircleGrey, size: 19),
          const SizedBox(width: 10),
          Expanded(
            child: included && feature.description.isNotEmpty
                ? Tooltip(
                    triggerMode: TooltipTriggerMode.tap,
                    showDuration: const Duration(seconds: 5),
                    preferBelow: false,
                    padding: const EdgeInsets.all(14),
                    margin: const EdgeInsets.symmetric(horizontal: 24),
                    decoration: BoxDecoration(
                      color: AppColors.white,
                      borderRadius: BorderRadius.circular(8),
                      boxShadow: const [BoxShadow(color: Color(0x33000000), blurRadius: 18)],
                    ),
                    textStyle: AppText.small.copyWith(height: 1.35),
                    message: feature.description,
                    child: Align(alignment: Alignment.centerLeft, child: text),
                  )
                : text,
          ),
        ],
      ),
    );
  }
}

class _FalconCompleteCard extends StatefulWidget {
  const _FalconCompleteCard();

  @override
  State<_FalconCompleteCard> createState() => _FalconCompleteCardState();
}

class _FalconCompleteCardState extends State<_FalconCompleteCard> {
  late final TapGestureRecognizer _identity = TapGestureRecognizer()
    ..onTap = () => InAppLinks.open(context, SiteContent.identityUrl);
  late final TapGestureRecognizer _siem = TapGestureRecognizer()
    ..onTap = () => InAppLinks.open(context, SiteContent.siemUrl);

  @override
  void dispose() {
    _identity.dispose();
    _siem.dispose();
    super.dispose();
  }

  Widget _bullet(InlineSpan span) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const SvgIcon(AppIcons.checkCircleRed, size: 19),
            const SizedBox(width: 10),
            Expanded(
              child: Text.rich(
                span,
                style: const TextStyle(
                  fontFamily: AppText.body,
                  fontSize: 14,
                  fontWeight: FontWeight.w600,
                  height: 17 / 14,
                  color: AppColors.black,
                ),
              ),
            ),
          ],
        ),
      );

  @override
  Widget build(BuildContext context) {
    const link = TextStyle(color: AppColors.red, fontWeight: FontWeight.w700);
    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 420),
      child: Container(
        decoration: BoxDecoration(
          color: AppColors.white,
          borderRadius: BorderRadius.circular(16),
          boxShadow: const [BoxShadow(color: Color(0x0D000000), blurRadius: 50)],
        ),
        clipBehavior: Clip.antiAlias,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 20, 20, 0),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(12),
                child: Stack(
                  children: [
                    Positioned.fill(child: Image.asset(AppImages.threatHuntingBg, fit: BoxFit.cover)),
                    Padding(
                      padding: const EdgeInsets.all(14),
                      child: ClipRRect(
                        borderRadius: BorderRadius.circular(6),
                        child: Image.asset(AppImages.falconCompleteUi, fit: BoxFit.contain),
                      ),
                    ),
                  ],
                ),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 28, 24, 32),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Fully Managed Forensics', style: AppText.eyebrow),
                  const SizedBox(height: 12),
                  const Text(
                    'Sentinel',
                    style: TextStyle(fontFamily: AppText.body, fontSize: 36, fontWeight: FontWeight.w500, height: 1.15),
                  ),
                  const Text(
                    'Complete',
                    style: TextStyle(
                      fontFamily: AppText.display,
                      fontSize: 36,
                      fontWeight: FontWeight.w700,
                      height: 1.15,
                    ),
                  ),
                  const SizedBox(height: 20),
                  _bullet(const TextSpan(text: '24/7 analyst-reviewed deepfake verdicts for high-stakes media')),
                  _bullet(TextSpan(children: [
                    const TextSpan(text: 'Even more add-on modules available, such as '),
                    TextSpan(text: 'Executive Impersonation Monitoring', style: link, recognizer: _identity),
                    const TextSpan(text: ' and '),
                    TextSpan(text: 'Bulk API Analysis', style: link, recognizer: _siem),
                  ])),
                  _bullet(const TextSpan(text: 'Evidence-grade forensic reports')),
                  const SizedBox(height: 12),
                  CsButton(
                    label: 'Contact sales',
                    expand: true,
                    onPressed: () => InAppLinks.open(context, SiteContent.contactUrl),
                  ),
                  const SizedBox(height: 12),
                  CsButton(
                    label: 'Schedule a demo',
                    variant: CsButtonVariant.outlineDark,
                    expand: true,
                    onPressed: () => InAppLinks.open(context, SiteContent.demoUrl),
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
