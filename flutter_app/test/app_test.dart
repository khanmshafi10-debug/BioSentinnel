import 'dart:convert';

import 'package:flutter_3_project/app.dart';
import 'package:flutter_3_project/data/auth/auth_repository.dart';
import 'package:flutter_3_project/data/auth/password_hasher.dart';
import 'package:flutter_3_project/data/auth/secure_store.dart';
import 'package:flutter_3_project/data/content/site_content.dart';
import 'package:flutter_3_project/data/models/site_models.dart';
import 'package:flutter_3_project/viewmodels/cart_view_model.dart';
import 'package:flutter_3_project/viewmodels/home_view_model.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

/// A store that already holds a signed-in account, so layout tests skip the
/// login screen without running the slow password hash.
MemorySecureStore signedInStore() {
  final store = MemorySecureStore();
  store.values[AuthRepository.usersKey] = jsonEncode({
    'test@biosentinel.dev': {
      'name': 'Test User',
      'createdAt': '2026-01-01T00:00:00.000',
      'password': const PasswordHash(iterations: 1, salt: [0], hash: [0]).toJson(),
      'failed': 0,
    },
  });
  store.values[AuthRepository.sessionKey] = jsonEncode({
    'email': 'test@biosentinel.dev',
    'expiresAt': DateTime.now().add(const Duration(days: 1)).toIso8601String(),
  });
  return store;
}

Future<void> _pumpAt(WidgetTester tester, Size size) async {
  tester.view.physicalSize = size * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(BioSentinelApp(authRepository: AuthRepository(store: signedInStore())));
  await tester.pump(const Duration(milliseconds: 800));
}

Future<void> _scrollWholePage(WidgetTester tester) async {
  final scrollable = find.byType(Scrollable).first;
  for (var i = 0; i < 60; i++) {
    await tester.drag(scrollable, const Offset(0, -600), warnIfMissed: false);
    await tester.pump(const Duration(milliseconds: 120));
  }
}

void main() {
  group('layout', () {
    for (final size in const [Size(360, 640), Size(393, 851), Size(412, 915)]) {
      testWidgets('renders every section without overflow at ${size.width}x${size.height}', (tester) async {
        await _pumpAt(tester, size);
        expect(find.text('Learn more'), findsWidgets);
        await _scrollWholePage(tester);
        expect(find.text('Copyright © ${DateTime.now().year}'), findsOneWidget);
        expect(tester.takeException(), isNull);
      });
    }
  });

  testWidgets('hamburger opens menu and drills into Platform', (tester) async {
    await _pumpAt(tester, const Size(393, 851));
    await tester.tap(find.byTooltip('Open menu'));
    // The hero autoplays forever, so pump fixed frames instead of settling.
    await tester.pump(const Duration(milliseconds: 400));
    await tester.tap(find.text('Platform').last);
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('Visual Engine'), findsOneWidget);
    expect(find.text('Back'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  test('cart view model enforces single bundle and Go device cap', () {
    final cart = CartViewModel();
    final go = SiteContent.bundles[1];
    final pro = SiteContent.bundles[2];
    expect(cart.add(go, BillingPeriod.annual), AddToCartResult.added);
    expect(cart.count, 1);
    expect(cart.add(pro, BillingPeriod.annual), AddToCartResult.conflict);
    expect(cart.pending, pro);
    cart.keepCurrent();
    expect(cart.item!.bundle.id, 'falcon-go');
    for (var i = 0; i < 150; i++) {
      cart.increment();
    }
    expect(cart.count, CartViewModel.maxDevicesGo);
    expect(cart.total, closeTo(59.99 * 100, 0.001));
    cart.add(pro, BillingPeriod.monthly);
    cart.confirmSwap();
    expect(cart.item!.bundle.id, 'falcon-pro');
    expect(cart.total, closeTo(14.99, 0.001));
    cart.decrement();
    expect(cart.isEmpty, isTrue);
    cart.dispose();
  });

  test('home view model toggles billing and overlays', () {
    final vm = HomeViewModel();
    expect(vm.billing, BillingPeriod.annual);
    vm.toggleBilling();
    expect(vm.billing, BillingPeriod.monthly);
    vm.toggleOverlay(HeaderOverlay.events);
    expect(vm.eventsSeen, isTrue);
    vm.toggleOverlay(HeaderOverlay.events);
    expect(vm.overlay, HeaderOverlay.none);
    vm.dispose();
  });
}
