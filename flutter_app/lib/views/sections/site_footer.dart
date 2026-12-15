import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../common/brand_wordmark.dart';
import '../common/svg_icon.dart';
import '../overlays/language_sheet.dart';

/// Black footer: logo, accordion link groups, social icons, language
/// selector and legal row.
class SiteFooter extends StatefulWidget {
  const SiteFooter({super.key});

  @override
  State<SiteFooter> createState() => _SiteFooterState();
}

class _SiteFooterState extends State<SiteFooter> {
  final ValueNotifier<int?> _open = ValueNotifier<int?>(null);
  final ValueNotifier<Language> _language = ValueNotifier<Language>(
    SiteContent.languages.firstWhere((l) => l.label == 'English (US)'),
  );

  @override
  void dispose() {
    _open.dispose();
    _language.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final year = DateTime.now().year;
    return ColoredBox(
      color: AppColors.black,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 48, 16, 40),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              GestureDetector(
                onTap: () => InAppLinks.open(context, '${SiteContent.base}/'),
                child: const BrandWordmark(height: 32, color: AppColors.white),
              ),
              const SizedBox(height: 24),
              ValueListenableBuilder<int?>(
                valueListenable: _open,
                builder: (context, open, _) => Column(
                  children: [
                    for (var i = 0; i < SiteContent.footerGroups.length; i++)
                      _FooterAccordion(
                        section: SiteContent.footerGroups[i],
                        expanded: open == i,
                        onToggle: () => _open.value = open == i ? null : i,
                      ),
                  ],
                ),
              ),
              const SizedBox(height: 28),
              Row(
                children: [
                  for (final s in SiteContent.socialLinks)
                    IconButton(
                      tooltip: s.title,
                      onPressed: () => InAppLinks.open(context, s.url),
                      icon: SvgIcon(s.icon!, size: 22),
                    ),
                ],
              ),
              const SizedBox(height: 28),
              ValueListenableBuilder<Language>(
                valueListenable: _language,
                builder: (context, lang, _) => _LanguageButton(
                  label: lang.label,
                  onTap: () async {
                    final picked = await showLanguageSheet(context, current: lang);
                    if (picked == null) return;
                    _language.value = picked;
                    if (!context.mounted) return;
                    ScaffoldMessenger.of(context).showSnackBar(
                      SnackBar(content: Text('Language set to ${picked.label}')),
                    );
                  },
                ),
              ),
              const SizedBox(height: 32),
              Wrap(
                spacing: 24,
                runSpacing: 14,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  Text('Copyright © $year', style: _legalStyle),
                  for (final l in SiteContent.legalLinks)
                    InkWell(
                      onTap: () => InAppLinks.open(context, l.url),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Text(l.title, style: _legalStyle),
                          if (l.icon != null) ...[
                            const SizedBox(width: 6),
                            SvgIcon(l.icon!, width: 30, height: 14),
                          ],
                        ],
                      ),
                    ),
                ],
              ),
            ],
          ),
        ),
      ),
    );
  }
}

const TextStyle _legalStyle = TextStyle(
  fontFamily: AppText.body,
  fontSize: 14,
  fontWeight: FontWeight.w500,
  height: 1.3,
  color: AppColors.footerText,
);

class _FooterAccordion extends StatelessWidget {
  const _FooterAccordion({required this.section, required this.expanded, required this.onToggle});

  final NavSection section;
  final bool expanded;
  final VoidCallback onToggle;

  @override
  Widget build(BuildContext context) {
    final links = section.groups.expand((g) => g.links).toList();
    return Container(
      decoration: const BoxDecoration(
        border: Border(top: BorderSide(color: Color(0xFF3A3A3A))),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Semantics(
            button: true,
            expanded: expanded,
            child: InkWell(
              onTap: onToggle,
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 18),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        section.title,
                        style: const TextStyle(
                          fontFamily: AppText.body,
                          fontSize: 20,
                          fontWeight: FontWeight.w600,
                          height: 1.2,
                          letterSpacing: 0.2,
                          color: AppColors.white,
                        ),
                      ),
                    ),
                    AnimatedSwitcher(
                      duration: const Duration(milliseconds: 200),
                      child: SvgIcon(
                        expanded ? AppIcons.minusCircleWhite : AppIcons.plusCircleWhite,
                        key: ValueKey(expanded),
                        size: 22,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
          AnimatedSize(
            duration: const Duration(milliseconds: 250),
            curve: Curves.easeOutCubic,
            alignment: Alignment.topCenter,
            child: expanded
                ? Padding(
                    padding: const EdgeInsets.only(bottom: 16),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        for (final l in links)
                          InkWell(
                            onTap: () => InAppLinks.open(context, l.url),
                            child: Padding(
                              padding: const EdgeInsets.symmetric(vertical: 9),
                              child: Text(
                                l.title,
                                style: const TextStyle(
                                  fontFamily: AppText.body,
                                  fontSize: 16,
                                  fontWeight: FontWeight.w500,
                                  height: 1.2,
                                  color: Color(0xFFD9D9D9),
                                ),
                              ),
                            ),
                          ),
                      ],
                    ),
                  )
                : const SizedBox(width: double.infinity),
          ),
        ],
      ),
    );
  }
}

class _LanguageButton extends StatelessWidget {
  const _LanguageButton({required this.label, required this.onTap});

  final String label;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return Material(
      color: AppColors.white,
      borderRadius: BorderRadius.circular(8),
      child: InkWell(
        borderRadius: BorderRadius.circular(8),
        onTap: onTap,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
          child: Row(
            children: [
              const SvgIcon(AppIcons.globe, size: 20),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  label,
                  style: const TextStyle(
                    fontFamily: AppText.body,
                    fontSize: 16,
                    fontWeight: FontWeight.w500,
                    color: AppColors.black,
                  ),
                ),
              ),
              const SvgIcon(AppIcons.dropdownChevron, width: 14, height: 8),
            ],
          ),
        ),
      ),
    );
  }
}
