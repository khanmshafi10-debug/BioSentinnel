import 'package:flutter/foundation.dart';

import '../data/models/site_models.dart';

@immutable
class CartItem {
  const CartItem({required this.bundle, required this.period, required this.quantity});

  final PricingBundle bundle;
  final BillingPeriod period;
  final int quantity;

  double get unitPrice => bundle.priceFor(period) ?? 0;
  double get total => unitPrice * quantity;
  String get termLabel =>
      period == BillingPeriod.annual ? 'per endpoint / per year' : 'per endpoint / per month';

  CartItem copyWith({int? quantity, BillingPeriod? period}) => CartItem(
        bundle: bundle,
        period: period ?? this.period,
        quantity: quantity ?? this.quantity,
      );
}

enum AddToCartResult { added, updated, conflict }

/// Mirrors the site's cart rules: only one bundle at a time, Falcon Go is
/// capped at 100 devices.
class CartViewModel extends ChangeNotifier {
  static const int maxDevicesGo = 100;
  static const int maxDevices = 9999;

  CartItem? _item;
  PricingBundle? _pending;
  BillingPeriod? _pendingPeriod;

  CartItem? get item => _item;
  bool get isEmpty => _item == null;
  int get count => _item?.quantity ?? 0;
  double get total => _item?.total ?? 0;

  /// Bundle waiting for the "Update Cart?" confirmation.
  PricingBundle? get pending => _pending;

  int maxFor(PricingBundle bundle) => bundle.id == 'falcon-go' ? maxDevicesGo : maxDevices;

  AddToCartResult add(PricingBundle bundle, BillingPeriod period) {
    final current = _item;
    if (current == null) {
      _item = CartItem(bundle: bundle, period: period, quantity: 1);
      notifyListeners();
      return AddToCartResult.added;
    }
    if (current.bundle.id == bundle.id) {
      final next = (current.quantity + 1).clamp(1, maxFor(bundle));
      _item = current.copyWith(quantity: next, period: period);
      notifyListeners();
      return AddToCartResult.updated;
    }
    _pending = bundle;
    _pendingPeriod = period;
    notifyListeners();
    return AddToCartResult.conflict;
  }

  void confirmSwap() {
    final bundle = _pending;
    final period = _pendingPeriod;
    if (bundle == null || period == null) return;
    _item = CartItem(bundle: bundle, period: period, quantity: 1);
    _pending = null;
    _pendingPeriod = null;
    notifyListeners();
  }

  void keepCurrent() {
    if (_pending == null) return;
    _pending = null;
    _pendingPeriod = null;
    notifyListeners();
  }

  void increment() {
    final current = _item;
    if (current == null) return;
    if (current.quantity >= maxFor(current.bundle)) return;
    _item = current.copyWith(quantity: current.quantity + 1);
    notifyListeners();
  }

  void decrement() {
    final current = _item;
    if (current == null) return;
    if (current.quantity <= 1) {
      remove();
      return;
    }
    _item = current.copyWith(quantity: current.quantity - 1);
    notifyListeners();
  }

  void remove() {
    if (_item == null) return;
    _item = null;
    notifyListeners();
  }
}
