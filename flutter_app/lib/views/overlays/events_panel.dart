import 'package:flutter/material.dart';

import '../../core/constants/app_assets.dart';
import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../core/navigation/in_app_links.dart';
import '../../data/content/site_content.dart';
import '../common/decorations.dart';
import '../common/svg_icon.dart';

/// `.cmp-events-calendar__dialog`: "Upcoming events" flyout.
class EventsPanel extends StatelessWidget {
  const EventsPanel({super.key, required this.onClose});

  final VoidCallback onClose;

  @override
  Widget build(BuildContext context) {
    return ColoredBox(
      color: AppColors.white,
      child: SafeArea(
        child: ListView(
          padding: const EdgeInsets.fromLTRB(20, 8, 20, 24),
          children: [
            Align(
              alignment: Alignment.centerRight,
              child: IconButton(
                tooltip: 'Close events',
                onPressed: onClose,
                icon: const SvgIcon(AppIcons.close, size: 20),
              ),
            ),
            const Text(
              'Upcoming events',
              style: TextStyle(
                fontFamily: AppText.display,
                fontSize: 26,
                fontWeight: FontWeight.w700,
                height: 1.2,
              ),
            ),
            const SizedBox(height: 24),
            const GradientDivider(),
            InkWell(
              onTap: () => InAppLinks.open(context, SiteContent.allEventsUrl),
              child: const Padding(
                padding: EdgeInsets.symmetric(vertical: 24),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        'View all events',
                        style: TextStyle(fontFamily: AppText.body, fontSize: 16, fontWeight: FontWeight.w600),
                      ),
                    ),
                    SvgIcon(AppIcons.chevronRightRed, width: 8, height: 14),
                  ],
                ),
              ),
            ),
            const Divider(),
            for (final e in SiteContent.events) ...[
              InkWell(
                onTap: () => InAppLinks.open(context, e.url),
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 24),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              e.label,
                              style: AppText.eyebrow.copyWith(fontSize: 14, fontWeight: FontWeight.w700),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              e.title,
                              style: const TextStyle(
                                fontFamily: AppText.display,
                                fontSize: 20,
                                fontWeight: FontWeight.w700,
                                height: 1.25,
                              ),
                            ),
                            const SizedBox(height: 6),
                            Text(
                              e.description,
                              style: AppText.paragraph.copyWith(fontSize: 18, color: const Color(0xFF555555)),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 12),
                      const SvgIcon(AppIcons.chevronRightRed, width: 8, height: 14),
                    ],
                  ),
                ),
              ),
              const Divider(),
            ],
          ],
        ),
      ),
    );
  }
}
