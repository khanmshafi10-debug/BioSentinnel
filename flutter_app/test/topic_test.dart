import 'package:flutter_3_project/app.dart';
import 'package:flutter_3_project/data/auth/auth_repository.dart';
import 'package:flutter_3_project/data/content/site_content.dart';
import 'package:flutter_3_project/data/content/topic_router.dart';
import 'package:flutter_3_project/data/content/topics.dart';
import 'package:flutter_3_project/views/topic/topic_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'app_test.dart' show signedInStore;

void main() {
  test('every link on the page maps to an in-app topic', () {
    for (final link in SiteContent.searchIndex) {
      final r = TopicRouter.resolve(link.url);
      expect(Topics.all, contains(r.topic), reason: link.title);
    }
  });

  test('links go to the right topic', () {
    String idFor(String url) => TopicRouter.resolve(url).topic.id;
    expect(idFor('${SiteContent.base}/platform/endpoint-security/'), 'visual');
    expect(idFor('${SiteContent.base}/platform/next-gen-identity-security/'), 'rppg');
    expect(idFor('${SiteContent.base}/platform/cloud-security/'), 'audio');
    expect(idFor(SiteContent.trialUrl), 'plans');
    expect(idFor(SiteContent.phoneTel), 'support');
    expect(idFor(SiteContent.adversaryUrl), 'adversary');
    expect(idFor('https://example.com/unknown'), 'about');
  });

  for (final size in const [Size(320, 640), Size(800, 1280)]) {
    testWidgets('every topic page renders without overflow at ${size.width.toInt()} wide', (tester) async {
      tester.view.physicalSize = size * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      for (final t in Topics.all) {
        await tester.pumpWidget(MaterialApp(home: TopicPage(resolved: TopicRouter.forTopic(t.id))));
        await tester.pump(const Duration(milliseconds: 700));
        for (var i = 0; i < 12; i++) {
          await tester.drag(find.byType(Scrollable).first, const Offset(0, -500), warnIfMissed: false);
          await tester.pump(const Duration(milliseconds: 60));
        }
        expect(find.text('Back to home'), findsOneWidget, reason: t.id);
        expect(tester.takeException(), isNull, reason: t.id);
      }
    });
  }

  testWidgets('a button opens an in-app page and Back returns home', (tester) async {
    tester.view.physicalSize = const Size(393, 851) * 3;
    tester.view.devicePixelRatio = 3;
    addTearDown(tester.view.reset);
    await tester.pumpWidget(BioSentinelApp(authRepository: AuthRepository(store: signedInStore())));
    await tester.pump(const Duration(milliseconds: 800));

    await tester.tap(find.text('Learn more').first);
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1500));
    expect(find.byType(TopicPage), findsOneWidget);
    expect(find.text('The problem'), findsOneWidget);

    await tester.tap(find.byTooltip('Back'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 1500));
    expect(find.byType(TopicPage), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
