import 'package:flutter/material.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../data/content/topic_router.dart';
import '../../data/content/topics.dart';
import '../../data/models/topic.dart';
import '../common/cs_button.dart';
import '../common/decorations.dart';

/// In-app explainer: picture, key facts, the problem, the solution and
/// related topics. Opened by every button that used to go to the website.
class TopicPage extends StatelessWidget {
  const TopicPage({super.key, required this.resolved});

  final ResolvedTopic resolved;

  @override
  Widget build(BuildContext context) {
    final t = resolved.topic;
    return Scaffold(
      backgroundColor: AppColors.white,
      body: CustomScrollView(
        slivers: [
          SliverAppBar(
            pinned: true,
            expandedHeight: 280,
            backgroundColor: AppColors.black,
            foregroundColor: AppColors.white,
            leading: IconButton(
              tooltip: 'Back',
              icon: const Icon(Icons.arrow_back_rounded),
              onPressed: () => Navigator.of(context).maybePop(),
            ),
            title: Text(
              t.title,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: AppText.h3.copyWith(color: AppColors.white, fontSize: 18),
            ),
            flexibleSpace: FlexibleSpaceBar(
              collapseMode: CollapseMode.parallax,
              background: _Header(resolved: resolved),
            ),
          ),
          SliverToBoxAdapter(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 720),
                child: Padding(
                  padding: const EdgeInsets.fromLTRB(20, 28, 20, 40),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      if (resolved.summary != null && resolved.summary!.isNotEmpty) ...[
                        Text(resolved.summary!, style: AppText.paragraph.copyWith(color: AppColors.grey)),
                        const SizedBox(height: 16),
                      ],
                      Text(t.tagline, style: AppText.h3.copyWith(color: AppColors.black)),
                      const SizedBox(height: 24),
                      FadeInUp(child: _Facts(facts: t.facts)),
                      const SizedBox(height: 36),
                      FadeInUp(
                        delay: const Duration(milliseconds: 80),
                        child: _Section(
                          icon: Icons.report_gmailerrorred_rounded,
                          color: AppColors.red,
                          eyebrow: 'The problem',
                          body: t.problem,
                          child: Column(
                            children: [for (final p in t.problemPoints) _Point(text: p)],
                          ),
                        ),
                      ),
                      const SizedBox(height: 32),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(22),
                        child: AspectRatio(
                          aspectRatio: 16 / 9,
                          child: Stack(
                            fit: StackFit.expand,
                            children: [
                              Image.asset(t.image, fit: BoxFit.cover),
                              const DecoratedBox(
                                decoration: BoxDecoration(
                                  gradient: LinearGradient(
                                    begin: Alignment.topCenter,
                                    end: Alignment.bottomCenter,
                                    colors: [Color(0x00000000), Color(0xB3000000)],
                                  ),
                                ),
                              ),
                              Positioned(
                                left: 18,
                                right: 18,
                                bottom: 16,
                                child: Text(
                                  t.takeaway,
                                  style: AppText.paragraph.copyWith(
                                    color: AppColors.white,
                                    fontWeight: FontWeight.w500,
                                    height: 1.35,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 32),
                      FadeInUp(
                        delay: const Duration(milliseconds: 120),
                        child: _Section(
                          icon: Icons.verified_user_rounded,
                          color: AppColors.black,
                          eyebrow: 'The solution',
                          body: t.solution,
                          child: Column(
                            children: [
                              for (var i = 0; i < t.steps.length; i++) _Step(index: i + 1, step: t.steps[i]),
                            ],
                          ),
                        ),
                      ),
                      const SizedBox(height: 28),
                      _Takeaway(text: t.takeaway),
                      if (t.related.isNotEmpty) ...[
                        const SizedBox(height: 40),
                        Text('Keep learning', style: AppText.h2.copyWith(fontSize: 24)),
                        const SizedBox(height: 16),
                        for (final id in t.related) _RelatedTile(topic: Topics.byId(id)),
                      ],
                      const SizedBox(height: 32),
                      CsButton(
                        label: 'Back to home',
                        variant: CsButtonVariant.outlineDark,
                        expand: true,
                        padding: const EdgeInsets.symmetric(vertical: 12),
                        onPressed: () => Navigator.of(context).popUntil((r) => r.isFirst),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _Header extends StatelessWidget {
  const _Header({required this.resolved});

  final ResolvedTopic resolved;

  @override
  Widget build(BuildContext context) {
    return Stack(
      fit: StackFit.expand,
      children: [
        Image.asset(resolved.topic.image, fit: BoxFit.cover),
        const DecoratedBox(
          decoration: BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topCenter,
              end: Alignment.bottomCenter,
              colors: [Color(0x99000000), Color(0x33000000), Color(0xE6000000)],
              stops: [0, 0.45, 1],
            ),
          ),
        ),
        Positioned(
          left: 20,
          right: 20,
          bottom: 22,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                resolved.topic.title.toUpperCase(),
                style: AppText.eyebrow.copyWith(color: AppColors.red, letterSpacing: 1.4),
              ),
              const SizedBox(height: 8),
              Text(
                resolved.heading,
                maxLines: 3,
                overflow: TextOverflow.ellipsis,
                style: AppText.h2.copyWith(color: AppColors.white, fontSize: 26, height: 1.15),
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _Facts extends StatelessWidget {
  const _Facts({required this.facts});

  final List<TopicFact> facts;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, box) {
        final cols = box.maxWidth >= 520 ? 3 : 1;
        final w = (box.maxWidth - 12 * (cols - 1)) / cols;
        return Wrap(
          spacing: 12,
          runSpacing: 12,
          children: [
            for (final f in facts)
              SizedBox(
                width: w,
                child: Container(
                  padding: const EdgeInsets.all(18),
                  decoration: BoxDecoration(
                    color: AppColors.surface,
                    borderRadius: BorderRadius.circular(18),
                    border: const Border(left: BorderSide(color: AppColors.red, width: 4)),
                  ),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(f.value, style: AppText.h2.copyWith(color: AppColors.red, fontSize: 28)),
                            const SizedBox(height: 4),
                            Text(f.label, style: AppText.small.copyWith(color: AppColors.black, fontSize: 14)),
                          ],
                        ),
                      ),
                      if (f.note != null)
                        Container(
                          margin: const EdgeInsets.only(left: 8),
                          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(99),
                            border: Border.all(color: AppColors.divider),
                          ),
                          child: Text(f.note!, style: AppText.small.copyWith(fontSize: 11, color: AppColors.grey)),
                        ),
                    ],
                  ),
                ),
              ),
          ],
        );
      },
    );
  }
}

class _Section extends StatelessWidget {
  const _Section({
    required this.icon,
    required this.color,
    required this.eyebrow,
    required this.body,
    required this.child,
  });

  final IconData icon;
  final Color color;
  final String eyebrow;
  final String body;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Container(
              width: 40,
              height: 40,
              decoration: BoxDecoration(color: color, shape: BoxShape.circle),
              child: Icon(icon, color: AppColors.white, size: 22),
            ),
            const SizedBox(width: 12),
            Flexible(child: Text(eyebrow, style: AppText.h2.copyWith(fontSize: 26))),
          ],
        ),
        const SizedBox(height: 14),
        Text(body, style: AppText.paragraph),
        const SizedBox(height: 16),
        child,
      ],
    );
  }
}

class _Point extends StatelessWidget {
  const _Point({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Padding(
            padding: EdgeInsets.only(top: 2),
            child: Icon(Icons.close_rounded, size: 18, color: AppColors.red),
          ),
          const SizedBox(width: 10),
          Expanded(child: Text(text, style: AppText.paragraph.copyWith(fontSize: 15))),
        ],
      ),
    );
  }
}

class _Step extends StatelessWidget {
  const _Step({required this.index, required this.step});

  final int index;
  final TopicStep step;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: AppColors.white,
        borderRadius: BorderRadius.circular(16),
        boxShadow: const [BoxShadow(color: Color(0x14000000), blurRadius: 24, offset: Offset(0, 6))],
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Container(
            width: 32,
            height: 32,
            alignment: Alignment.center,
            decoration: const BoxDecoration(color: AppColors.red, shape: BoxShape.circle),
            child: Text('$index', style: AppText.button.copyWith(color: AppColors.white)),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(step.title, style: AppText.h3.copyWith(fontSize: 17, color: AppColors.black)),
                const SizedBox(height: 4),
                Text(step.body, style: AppText.paragraph.copyWith(fontSize: 15, color: AppColors.grey)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _Takeaway extends StatelessWidget {
  const _Takeaway({required this.text});

  final String text;

  @override
  Widget build(BuildContext context) {
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(22),
      decoration: BoxDecoration(
        color: AppColors.darkPanel,
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: AppColors.panelBorder),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Icon(Icons.lightbulb_rounded, color: AppColors.badgeYellow),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('Key takeaway', style: AppText.h3.copyWith(color: AppColors.white)),
                const SizedBox(height: 6),
                Text(text, style: AppText.paragraph.copyWith(color: AppColors.white)),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _RelatedTile extends StatelessWidget {
  const _RelatedTile({required this.topic});

  final Topic topic;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Material(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(16),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: () => Navigator.of(context).push(
            MaterialPageRoute<void>(
              settings: RouteSettings(name: '/topic/${topic.id}'),
              builder: (_) => TopicPage(resolved: TopicRouter.forTopic(topic.id)),
            ),
          ),
          child: Row(
            children: [
              SizedBox(width: 92, height: 92, child: Image.asset(topic.image, fit: BoxFit.cover)),
              const SizedBox(width: 14),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(topic.title, style: AppText.h3.copyWith(fontSize: 16, color: AppColors.black)),
                      const SizedBox(height: 4),
                      Text(
                        topic.tagline,
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: AppText.small.copyWith(color: AppColors.grey),
                      ),
                    ],
                  ),
                ),
              ),
              const Padding(
                padding: EdgeInsets.only(right: 12),
                child: Icon(Icons.chevron_right_rounded, color: AppColors.red),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
