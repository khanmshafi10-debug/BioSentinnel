// Renders app screens to PNG with the real fonts, for visual review.
// Run: flutter test tool/screens_test.dart --dart-define=SHOTS=<dir>
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_3_project/app.dart';
import 'package:flutter_3_project/data/auth/auth_repository.dart';
import 'package:flutter_3_project/data/auth/secure_store.dart';
import 'package:flutter_3_project/viewmodels/sentinel_view_model.dart';
import 'package:flutter_test/flutter_test.dart';

import '../test/app_test.dart' show signedInStore;
import '../test/sentinel_test.dart' show fakeApi, vmWith, media, documentReport;

const outDir = String.fromEnvironment('SHOTS');
const only = String.fromEnvironment('ONLY');

Future<void> loadFonts() async {
  Future<void> family(String name, List<String> files) async {
    final loader = FontLoader(name);
    for (final f in files) {
      loader.addFont(Future.value(ByteData.sublistView(File(f).readAsBytesSync())));
    }
    await loader.load();
  }

  await family('NeueHaas', [for (final w in ['Light', 'Roman', 'Medium', 'Bold']) 'assets/fonts/NeueHaasDisplay-$w.ttf']);
  await family('SharpSans', ['assets/fonts/SharpSans-Medium.ttf', 'assets/fonts/SharpSans-Bold.ttf']);
  await family('MaterialIcons', ['C:/flutter/bin/cache/artifacts/material_fonts/materialicons-regular.otf']);
  await family('Roboto', ['C:/flutter/bin/cache/artifacts/material_fonts/roboto-regular.ttf']);
}

Future<void> real(WidgetTester t, [int rounds = 4]) async {
  for (var i = 0; i < rounds; i++) {
    await t.pump(const Duration(milliseconds: 120));
    await t.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 120)));
  }
  await t.pump(const Duration(milliseconds: 50));
}

Future<void> shot(WidgetTester t, String name) async {
  await real(t, 2);
  final element = t.binding.rootElement!;
  await t.runAsync(() async {
    final image = await captureImage(element);
    final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
    File('$outDir/$name.png').writeAsBytesSync(bytes!.buffer.asUint8List());
  });
}

void setSize(WidgetTester t, Size size) {
  t.view.physicalSize = size * 2;
  t.view.devicePixelRatio = 2;
  addTearDown(t.view.reset);
}

Future<SentinelViewModel> pumpHome(WidgetTester t, Size size, {bool signedIn = true}) async {
  setSize(t, size);
  final vm = vmWith(fakeApi());
  await t.pumpWidget(BioSentinelApp(
    authRepository: AuthRepository(store: signedIn ? signedInStore() : MemorySecureStore()),
    sentinel: vm,
  ));
  await real(t, 8);
  return vm;
}

bool want(String name) => only.isEmpty || only.split(',').contains(name);

void main() {
  setUpAll(loadFonts);

  for (final size in const [Size(360, 740), Size(412, 915)]) {
    final tag = size.width.toInt();

    if (want('home')) {
      testWidgets('home $tag', (t) async {
        await pumpHome(t, size);
        final s = find.byType(Scrollable).first;
        for (var i = 0; i < 30; i++) {
          await shot(t, 'home_${tag}_${i.toString().padLeft(2, '0')}');
          await t.drag(s, Offset(0, -size.height * 0.75), warnIfMissed: false);
          await real(t, 3);
        }
      });
    }

    if (want('overlays')) {
      testWidgets('overlays $tag', (t) async {
        await pumpHome(t, size);
        await t.tap(find.byTooltip('Open menu'));
        await real(t, 4);
        await shot(t, 'menu_${tag}_0');
        await t.tap(find.text('Platform').last);
        await real(t, 4);
        await shot(t, 'menu_${tag}_1');
      });
    }

    for (final tip in ['Search', 'Upcoming events', 'Cart']) {
      if (!want('overlays')) continue;
      testWidgets('overlay $tip $tag', (t) async {
        await pumpHome(t, size);
        await t.tap(find.byTooltip(tip).first, warnIfMissed: false);
        await real(t, 5);
        await shot(t, 'ov_${tip.split(' ').last.toLowerCase()}_$tag');
      });
    }

    if (want('scanner')) {
      testWidgets('scanner $tag', (t) async {
        final vm = await pumpHome(t, size);
        await t.tap(find.byKey(const ValueKey('scan-fab')));
        await real(t, 8);
        await shot(t, 'scan_${tag}_0');
        vm.selectFile(media('talking_head_interview_final_v2.mp4'));
        await real(t, 3);
        await shot(t, 'scan_${tag}_1');
        final s = find.byType(Scrollable).first;
        await t.tap(find.byKey(const ValueKey('sentinel-analyze')));
        await real(t, 10);
        for (var i = 0; i < 14; i++) {
          await shot(t, 'scan_${tag}_r${i.toString().padLeft(2, '0')}');
          await t.drag(s, Offset(0, -size.height * 0.75), warnIfMissed: false);
          await real(t, 3);
        }
      });
    }

    if (want('more')) {
      testWidgets('more $tag', (t) async {
        final vm = await pumpHome(t, size);
        final hero = find.byType(PageView).first;
        for (var i = 1; i < 4; i++) {
          await t.drag(hero, Offset(-size.width, 0), warnIfMissed: false);
          await real(t, 6);
          await shot(t, 'more_${tag}_hero$i');
        }
        await t.tap(find.byTooltip('Open menu'));
        await real(t, 4);
        await t.tap(find.text('My account'));
        await real(t, 6);
        await shot(t, 'more_${tag}_account');
        await t.tapAt(const Offset(10, 10));
        await real(t, 6);
        await t.tap(find.byKey(const ValueKey('scan-fab')));
        await real(t, 8);
        vm.selectFile(media('clip.mp4'));
        await real(t, 3);
        await t.tap(find.byKey(const ValueKey('sentinel-analyze')));
        await real(t, 10);
        final s = find.byType(Scrollable).first;
        for (final title in ['External detector (Sightengine)', 'Provenance (embedded AI labels)', 'Quality check']) {
          await t.scrollUntilVisible(find.text(title), 300, scrollable: s);
          await t.tap(find.text(title));
          await real(t, 4);
        }
        await t.drag(s, const Offset(0, 500), warnIfMissed: false);
        await real(t, 3);
        await shot(t, 'more_${tag}_sections0');
        await t.drag(s, Offset(0, -size.height * 0.7), warnIfMissed: false);
        await real(t, 3);
        await shot(t, 'more_${tag}_sections1');
      });
    }

    if (want('document')) {
      testWidgets('document ', (t) async {
        setSize(t, size);
        final vm = vmWith(fakeApi(report: documentReport));
        await t.pumpWidget(BioSentinelApp(authRepository: AuthRepository(store: signedInStore()), sentinel: vm));
        await real(t, 8);
        await t.tap(find.byKey(const ValueKey('scan-fab')));
        await real(t, 8);
        await shot(t, 'doc_${tag}_0');
        vm.selectFile(media('quarterly_report.pdf'));
        await real(t, 3);
        await t.tap(find.byKey(const ValueKey('sentinel-analyze')));
        await real(t, 10);
        final s = find.byType(Scrollable).first;
        for (var i = 1; i < 6; i++) {
          await shot(t, 'doc_${tag}_$i');
          await t.drag(s, Offset(0, -size.height * 0.7), warnIfMissed: false);
          await real(t, 3);
        }
      });
    }

    if (want('login')) {
      testWidgets('login $tag', (t) async {
        await pumpHome(t, size, signedIn: false);
        await shot(t, 'login_${tag}_0');
        await t.drag(find.byType(Scrollable).first, Offset(0, -size.height * 0.75), warnIfMissed: false);
        await real(t, 3);
        await shot(t, 'login_${tag}_1');
        await t.tap(find.text('Create account').first);
        await real(t, 3);
        await shot(t, 'login_${tag}_2');
      });
    }
  }
}
