import 'package:flutter/foundation.dart';

import '../data/models/site_models.dart';

/// Which full-screen layer sits on top of the page (mirrors the site's
/// hamburger menu, search, events calendar and cart flyouts).
enum HeaderOverlay { none, menu, search, events, cart }

class HomeViewModel extends ChangeNotifier {
  bool _announcementVisible = true;
  BillingPeriod _billing = BillingPeriod.annual;
  HeaderOverlay _overlay = HeaderOverlay.none;
  int? _menuSection;
  bool _eventsSeen = false;

  bool get announcementVisible => _announcementVisible;
  BillingPeriod get billing => _billing;
  HeaderOverlay get overlay => _overlay;

  /// Index into [SiteContent.navSections] when a menu section is drilled into.
  int? get menuSection => _menuSection;

  /// The events calendar shows a "1" badge until it has been opened.
  bool get eventsSeen => _eventsSeen;

  void dismissAnnouncement() {
    if (!_announcementVisible) return;
    _announcementVisible = false;
    notifyListeners();
  }

  void setBilling(BillingPeriod value) {
    if (_billing == value) return;
    _billing = value;
    notifyListeners();
  }

  void toggleBilling() => setBilling(
        _billing == BillingPeriod.annual ? BillingPeriod.monthly : BillingPeriod.annual,
      );

  void toggleOverlay(HeaderOverlay target) {
    _overlay = _overlay == target ? HeaderOverlay.none : target;
    _menuSection = null;
    if (_overlay == HeaderOverlay.events) _eventsSeen = true;
    notifyListeners();
  }

  void closeOverlay() {
    if (_overlay == HeaderOverlay.none && _menuSection == null) return;
    _overlay = HeaderOverlay.none;
    _menuSection = null;
    notifyListeners();
  }

  void openMenuSection(int index) {
    _menuSection = index;
    notifyListeners();
  }

  void backFromMenuSection() {
    if (_menuSection == null) return;
    _menuSection = null;
    notifyListeners();
  }
}
