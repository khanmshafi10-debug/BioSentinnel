import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../../data/models/site_models.dart';
import '../../viewmodels/app_scope.dart';
import '../common/cs_button.dart';
import '../common/svg_icon.dart';
import '../auth/account_sheet.dart';
import '../sentinel/sentinel_page.dart';

/// `.header-nav-tablet-mobile__hamburger-menu`: top-level sections with
/// drill-down panels, utility links and a pinned "Start free trial" CTA.
class MobileMenu extends StatelessWidget {
  const MobileMenu({super.key});

  @override
  Widget build(BuildContext context) {
    final home = AppScope.of(context).home;
    return ColoredBox(
      color: AppColors.white,
      child: Column(
        children: [
          Expanded(
            child: ListenableBuilder(
              listenable: home,
              builder: (context, _) {
                final section = home.menuSection;
                return AnimatedSwitcher(
                  duration: const Duration(milliseconds: 260),
                  transitionBuilder: (child, a) {
                    final forward = child.key == const ValueKey('detail');
                    return SlideTransition(
                      position: Tween(
                        begin: Offset(forward ? 1 : -1, 0),
                        end: Offset.zero,
                      ).animate(CurvedAnimation(parent: a, curve: Curves.easeOutCubic)),
                      child: child,
                    );
                  },
                  child: section == null
                      ? const _RootMenu(key: ValueKey('root'))
                      : _SectionMenu(
                          key: const ValueKey('detail'),
                          section: SiteContent.navSections[section],
                          onBack: home.backFromMenuSection,
                        ),
                );
              },
            ),
          ),
          SafeArea(
            top: false,
            child: Container(
              padding: const EdgeInsets.fromLTRB(28, 12, 28, 16),
              decoration: const BoxDecoration(
                color: AppColors.white,
                boxShadow: [BoxShadow(color: Color(0x14000000), blurRadius: 12, offset: Offset(0, -4))],
              ),
              child: CsButton(
                label: 'Start free trial',
                expand: true,
                padding: const EdgeInsets.symmetric(vertical: 11),
                onPressed: () => InAppLinks.open(context, SiteContent.trialUrl),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _RootMenu extends StatelessWidget {
  const _RootMenu({super.key});

  @override
  Widget build(BuildContext context) {
    final home = AppScope.of(context).home;
    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 12, 20, 24),
      children: [
        InkWell(
          onTap: () {
            home.closeOverlay();
            openSentinelScanner(context);
          },
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 16),
            child: Row(
              children: [
                const Icon(Icons.document_scanner_rounded, color: AppColors.red, size: 24),
                const SizedBox(width: 10),
                Expanded(
                  child: Text('Deepfake Scanner', style: AppText.navPrimary.copyWith(color: AppColors.red)),
                ),
                const SvgIcon(AppIcons.arrowRed, width: 14, height: 12),
              ],
            ),
          ),
        ),
        const Divider(),
        for (var i = 0; i < SiteContent.navSections.length; i++)
          InkWell(
            onTap: () => home.openMenuSection(i),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 16),
              child: Row(
                children: [
                  Expanded(child: Text(SiteContent.navSections[i].title, style: AppText.navPrimary)),
                  const SvgIcon(AppIcons.chevronRightBlack, width: 8, height: 14),
                ],
              ),
            ),
          ),
        const SizedBox(height: 12),
        const Divider(),
        const SizedBox(height: 12),
        for (final l in SiteContent.utilityLinks)
          InkWell(
            onTap: () => l.title == 'My account' ? showAccountSheet(context) : InAppLinks.open(context, l.url),
            child: Padding(
              padding: const EdgeInsets.symmetric(vertical: 12),
              child: Text(
                l.title,
                style: const TextStyle(fontFamily: AppText.body, fontSize: 18, fontWeight: FontWeight.w500),
              ),
            ),
          ),
      ],
    );
  }
}

class _SectionMenu extends StatelessWidget {
  const _SectionMenu({super.key, required this.section, required this.onBack});

  final NavSection section;
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context) {
    return ListView(
      padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
      children: [
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            onPressed: onBack,
            style: TextButton.styleFrom(
              foregroundColor: AppColors.black,
              padding: const EdgeInsets.symmetric(vertical: 12),
            ),
            icon: const SvgIcon(AppIcons.chevronLeftRed, width: 7, height: 12),
            label: const Text(
              'Back',
              style: TextStyle(fontFamily: AppText.body, fontSize: 18, fontWeight: FontWeight.w600),
            ),
          ),
        ),
        InkWell(
          onTap: () => InAppLinks.open(context, section.url),
          child: Padding(
            padding: const EdgeInsets.symmetric(vertical: 12),
            child: Row(
              children: [
                Flexible(child: Text(section.title, style: AppText.navPrimary)),
                const SizedBox(width: 10),
                const SvgIcon(AppIcons.arrowRed, width: 14, height: 12),
              ],
            ),
          ),
        ),
        const SizedBox(height: 8),
        const Divider(),
        for (final g in section.groups) ...[
          if (g.heading != null)
            Padding(
              padding: const EdgeInsets.only(top: 28, bottom: 8),
              child: Text(
                g.heading!,
                style: const TextStyle(
                  fontFamily: AppText.body,
                  fontSize: 16,
                  fontWeight: FontWeight.w400,
                  color: Color(0xFF666666),
                ),
              ),
            )
          else
            const SizedBox(height: 16),
          for (final l in g.links) _MenuLinkTile(link: l),
          if (g.cta != null)
            InkWell(
              onTap: () => InAppLinks.open(context, g.cta!.url),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 14),
                child: Row(
                  children: [
                    Text(
                      g.cta!.title,
                      style: const TextStyle(
                        fontFamily: AppText.body,
                        fontSize: 16,
                        fontWeight: FontWeight.w700,
                        color: AppColors.red,
                      ),
                    ),
                    const SizedBox(width: 8),
                    const SvgIcon(AppIcons.arrowRed, width: 12, height: 10),
                  ],
                ),
              ),
            ),
        ],
      ],
    );
  }
}

class _MenuLinkTile extends StatelessWidget {
  const _MenuLinkTile({required this.link});

  final NavLink link;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: () => InAppLinks.open(context, link.url),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 13),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.center,
          children: [
            if (link.icon != null) ...[
              SvgIcon(link.icon!, size: 30),
              const SizedBox(width: 14),
            ],
            Flexible(
              child: Text(
                link.title,
                style: const TextStyle(
                  fontFamily: AppText.display,
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                  height: 1.25,
                ),
              ),
            ),
            if (link.badge != null) ...[
              const SizedBox(width: 8),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                decoration: BoxDecoration(color: AppColors.red, borderRadius: BorderRadius.circular(10)),
                child: Text(
                  link.badge!,
                  style: const TextStyle(
                    fontFamily: AppText.body,
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                    color: AppColors.white,
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
