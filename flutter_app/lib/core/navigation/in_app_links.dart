import 'package:flutter/material.dart';

import '../../data/content/topic_router.dart';
import '../../views/sentinel/sentinel_page.dart';
import '../../views/topic/topic_page.dart';

/// Every link and button in the app opens an in-app page with a back button:
/// the Deepfake Scanner for "Spotted a deepfake?" links, an explainer
/// otherwise. Nothing opens the website.
abstract final class InAppLinks {
  static Future<void> open(BuildContext context, String url) {
    if (scannerUrls.any(url.contains)) return openSentinelScanner(context);
    return _push(context, TopicRouter.resolve(url));
  }

  /// Links that open the live Deepfake Scanner instead of an explainer.
  static const List<String> scannerUrls = ['/services/experienced-a-breach/', '#scanner'];

  static Future<void> openTopic(BuildContext context, String topicId) =>
      _push(context, TopicRouter.forTopic(topicId));

  static Future<void> _push(BuildContext context, ResolvedTopic resolved) {
    return Navigator.of(context).push(
      MaterialPageRoute<void>(
        settings: RouteSettings(name: '/topic/${resolved.topic.id}'),
        builder: (_) => TopicPage(resolved: resolved),
      ),
    );
  }
}
