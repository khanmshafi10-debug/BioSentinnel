import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_3_project/app.dart';
import 'package:flutter_3_project/data/auth/auth_repository.dart';
import 'package:flutter_3_project/data/auth/secure_store.dart';
import 'package:flutter_3_project/data/sentinel/sentinel_client.dart';
import 'package:flutter_3_project/data/sentinel/sentinel_report.dart';
import 'package:flutter_3_project/viewmodels/app_scope.dart';
import 'package:flutter_3_project/viewmodels/sentinel_view_model.dart';
import 'package:flutter_3_project/views/sentinel/report_view.dart';
import 'package:flutter_3_project/views/sentinel/sentinel_page.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'app_test.dart' show signedInStore;

const _png1x1 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';

final Map<String, dynamic> healthOk = {
  'status': 'ok',
  'device': 'cuda',
  'branches': {'visual': true, 'pulse': true, 'audio': true, 'dfdc': true, 'document': true},
  'fusion_calibrated': true,
  'external_detector': null,
  'external_usage': null,
};

/// Shaped like `SentinelPipeline.analyze` output for a fake talking-head clip.
final Map<String, dynamic> videoReport = {
  'media': 'video',
  'verdict': 'fake',
  'verdict_source': 'models',
  'provenance': {'status': 'none', 'summary': 'No AI label found.', 'evidence': [], 'metadata_hits': [], 'c2pa': null,
    'watermark': {'stable_diffusion': {'checked': true, 'detected': false, 'bit_accuracy': 0.52}}},
  'external': {'enabled': false, 'note': 'not configured'},
  'quality': {'checked': true, 'reasons': [], 'width': 1280, 'height': 720, 'codec': 'h264', 'bitrate_kbps': 2400,
    'bits_per_pixel': 0.11},
  'p_fake': 0.87,
  'threshold': 0.42,
  'calibrated': true,
  'uncertain_band': [0.32, 0.52],
  'branches': {
    'visual': {'available': true, 'p_fake': 0.71},
    'pulse': {'available': true, 'p_fake': 0.93, 'bpm': 72.4, 'snr_db': -1.2},
    'audio': {'available': true, 'p_fake': 0.35},
    'dfdc': {'available': true, 'p_fake': 0.44, 'fused': false},
  },
  'segments': [
    {'start': 1.2, 'end': 3.4, 'source': 'pulse', 'score': 0.91},
    {'start': 4.0, 'end': 5.0, 'source': 'visual', 'score': 0.66},
  ],
  'heatmaps': [
    {'time': 1.5, 'score': 0.9, 'png_b64': _png1x1},
    {'time': 3.0, 'score': 0.8, 'png_b64': _png1x1},
  ],
  'pulse': {
    'fs': 30,
    't': [for (var i = 0; i < 60; i++) i / 10],
    'pos': [for (var i = 0; i < 60; i++) (i % 7) / 7 - 0.5],
    'chrom': [for (var i = 0; i < 60; i++) (i % 5) / 5 - 0.5],
    'bpm': 72.4,
    'snr_db': -1.2,
  },
  'video': {'duration': 6.0, 'fps': 25, 'face_coverage': 0.98},
  'timing_sec': {'total': 9.8},
  'warnings': ['The decision threshold was calibrated on only 60 real clips.'],
};

final Map<String, dynamic> audioReport = {
  'media': 'audio',
  'verdict': 'real',
  'verdict_source': 'models',
  'provenance': {'status': 'none', 'summary': 'No AI label found.'},
  'external': {'enabled': false, 'note': 'no external voice detector is configured'},
  'quality': {'checked': true, 'reasons': [], 'codec': 'mp3', 'sample_rate': 16000, 'bitrate_kbps': 192, 'lossless': false},
  'p_fake': 0.09,
  'threshold': 0.81,
  'calibrated': true,
  'uncertain_band': [0.62, 0.92],
  'branches': {
    'visual': {'available': false, 'p_fake': null},
    'pulse': {'available': false, 'p_fake': null, 'bpm': null, 'snr_db': null},
    'audio': {'available': true, 'p_fake': 0.09},
    'dfdc': {'available': false, 'p_fake': null, 'fused': false},
  },
  'segments': [],
  'heatmaps': [],
  'pulse': null,
  'video': null,
  'audio': {
    'duration': 7.5,
    'analysed_seconds': 7.5,
    'windows': [
      {'start': 0.0, 'end': 3.0, 'p_fake': 0.05},
      {'start': 1.5, 'end': 4.5, 'p_fake': 0.12},
      {'start': 3.0, 'end': 6.0, 'p_fake': 0.08},
    ],
    'calibration': {'chosen_on': 'per-domain dev', 'target_fpr': 0.03},
  },
  'timing_sec': {'total': 0.6},
  'warnings': [],
};

/// Shaped like `sentinel.document.analyze_document` output for an AI-written PDF.
/// Image report from a server without the plain-language `result` block.
final Map<String, dynamic> imageReport = {
  'media': 'image',
  'verdict': 'real',
  'verdict_source': 'image_model',
  'provenance': {'status': 'none', 'summary': 'No AI label found.'},
  'external': {'enabled': false},
  'quality': {'checked': true, 'reasons': [], 'width': 1080, 'height': 1350},
  'p_fake': null,
  'segments': [],
  'heatmaps': [],
  'warnings': [],
};

final Map<String, dynamic> documentReport = {
  'media': 'document',
  'verdict': 'fake',
  'verdict_source': 'models',
  'provenance': {'status': 'none', 'summary': 'No AI label in the document metadata.', 'evidence': [], 'metadata_hits': []},
  'external': {'enabled': false, 'note': 'No external detector is used for documents.'},
  'quality': {'checked': true, 'reasons': []},
  'p_fake': 0.91,
  'threshold': 0.5,
  'calibrated': false,
  'uncertain_band': [0.2, 0.8],
  'segments': [],
  'heatmaps': [],
  'document': {
    'format': 'pdf',
    'pages': 3,
    'words': 1180,
    'characters': 7400,
    'analysed_words': 1180,
    'encrypted': false,
    'metadata': {'producer': 'Microsoft Word', 'author': 'Sam Lee'},
    'ai_share': 0.68,
    'passages': [
      {'index': 1, 'page': 1, 'words': 380, 'p_fake': 0.97, 'preview': 'In today\'s rapidly evolving digital landscape'},
      {'index': 2, 'page': 2, 'words': 380, 'p_fake': 0.95, 'preview': 'Furthermore, organizations must leverage'},
      {'index': 3, 'page': 3, 'words': 420, 'p_fake': 0.32, 'preview': 'we tried this at the shop last spring'},
    ],
    'signals': [
      {'name': 'Markdown leftovers', 'strength': 'weak', 'detail': '**bold** marks in a formatted document.'},
    ],
    'model': 'fakespot-ai/roberta-base-ai-text-detection-v1',
  },
  'timing_sec': {'total': 0.4},
  'warnings': ['Document thresholds are provisional.'],
};

MockClient fakeApi({Map<String, dynamic>? report, int status = 200, String? detail}) => MockClient((req) async {
      if (req.url.path == '/health') return http.Response(jsonEncode(healthOk), 200);
      if (req.url.path == '/analyze') {
        if (status != 200) return http.Response(jsonEncode({'detail': detail}), status);
        return http.Response(jsonEncode(report ?? videoReport), 200);
      }
      return http.Response('not found', 404);
    });

PickedMedia media(String name, {int length = 2048}) => PickedMedia(
      name: name,
      length: length,
      openRead: () => Stream.value(List<int>.filled(length.clamp(0, 4096), 1)),
    );

SentinelViewModel vmWith(http.Client client, [MemorySecureStore? store]) =>
    SentinelViewModel(client: SentinelClient(httpClient: client), store: store ?? MemorySecureStore());

Future<void> pumpScanner(WidgetTester tester, SentinelViewModel vm, {Size size = const Size(360, 740)}) async {
  tester.view.physicalSize = size * 3;
  tester.view.devicePixelRatio = 3;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(AppScopeHost(
    authRepository: AuthRepository(store: MemorySecureStore()),
    sentinel: vm,
    child: const MaterialApp(home: SentinelPage()),
  ));
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
}

/// The status dot pulses forever while online, so pumpAndSettle would never return.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 20; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

void main() {
  group('SentinelClient', () {
    test('normalizes and validates addresses', () {
      expect(SentinelClient.normalizeBaseUrl(' 192.168.1.20:8000/ '), 'http://192.168.1.20:8000');
      expect(SentinelClient.isValidBaseUrl('http://10.0.2.2:8000'), isTrue);
      expect(SentinelClient.isValidBaseUrl('ftp://x'), isFalse);
      expect(SentinelClient.isValidBaseUrl(''), isFalse);
    });

    test('parses /health', () async {
      final h = await SentinelClient(httpClient: fakeApi()).health('http://pc:8000');
      expect(h.ok, isTrue);
      expect(h.branches['pulse'], isTrue);
      expect(h.fusionCalibrated, isTrue);
    });

    test('reports an unreachable server', () async {
      final client = SentinelClient(httpClient: MockClient((_) async => throw http.ClientException('refused')));
      await expectLater(
        client.health('http://10.0.2.2:8000'),
        throwsA(isA<SentinelException>().having((e) => e.unreachable, 'unreachable', isTrue)),
      );
    });

    test('uploads multipart and surfaces FastAPI error details', () async {
      String? field;
      final ok = SentinelClient(httpClient: MockClient((req) async {
        field = req.headers['content-type'];
        return http.Response(jsonEncode(videoReport), 200);
      }));
      final progress = <double>[];
      final r = await ok.analyze(
        baseUrl: 'http://pc:8000',
        filename: 'clip.mp4',
        bytes: Stream.value(List<int>.filled(100, 0)),
        length: 100,
        onUploadProgress: progress.add,
      );
      expect(field, startsWith('multipart/form-data'));
      expect(progress.last, 1.0);
      expect(r.verdict, 'fake');

      final bad = SentinelClient(httpClient: fakeApi(status: 422, detail: 'No usable face found: none'));
      await expectLater(
        bad.analyze(baseUrl: 'http://pc:8000', filename: 'c.mp4', bytes: Stream.value([1]), length: 1),
        throwsA(isA<SentinelException>()
            .having((e) => e.message, 'message', contains('No usable face'))
            .having((e) => e.statusCode, 'status', 422)),
      );
    });
  });

  group('SentinelReport', () {
    test('reads video branches, pulse and heatmaps', () {
      final r = SentinelReport.fromJson(videoReport);
      expect(r.branch('pulse').bpm, closeTo(72.4, 1e-9));
      expect(r.branch('dfdc').available, isTrue);
      expect(r.heatmaps.first.png, isNotNull);
      expect(r.pulse!.pos.length, 60);
      expect(r.uncertainBand, (0.32, 0.52));
      expect(r.result.label, 'ai');
      expect(r.result.headline, 'Likely AI-generated');
      final summary = reportSummary(r, 'clip.mp4');
      expect(summary, contains('Likely AI-generated'));
      for (final jargon in ['threshold', 'fused', 'Sightengine', 'EfficientNet', 'JSON']) {
        expect(summary, isNot(contains(jargon)));
      }
    });

    test('uses the server result when present', () {
      final r = SentinelReport.fromJson({
        ...imageReport,
        'result': {
          'label': 'real',
          'headline': 'Looks real',
          'ai_score': 0.04,
          'confidence': 'high',
          'reason': 'No signs of AI or manipulation were found in this image.',
          'checks': [
            {'name': 'AI-image scan', 'status': 'real', 'detail': 'Looks like a real photo (3% AI).'},
          ],
          'tips': ['No detector is perfect.'],
        },
      });
      expect(r.result.headline, 'Looks real');
      expect(r.result.aiScore, closeTo(0.04, 1e-9));
      expect(r.result.checks.single.status, 'real');
      expect(reportSummary(r, 'p.jpg'), contains('AI-image scan: Looks like a real photo'));
    });

    test('reads documents and maps every document verdict', () {
      expect(SentinelFormats.kindOf('essay.PDF'), 'document');
      expect(SentinelFormats.kindOf('notes.docx'), 'document');
      final r = SentinelReport.fromJson(documentReport);
      expect(r.document!.passages.length, 3);
      expect(r.document!.aiShare, closeTo(0.68, 1e-9));
      expect(r.result.headline, 'Likely AI-written');
      SentinelReport doc(Map<String, dynamic> m) => SentinelReport.fromJson({...documentReport, ...m});
      expect(doc({'verdict': 'real'}).result.headline, 'Likely human-written');
      // An older server's "uncertain" still gets a clear answer, from the score and its line.
      expect(doc({'verdict': 'uncertain'}).result.headline, 'Likely AI-written');
      expect(doc({'verdict': 'uncertain'}).result.confidence, 'low');
      expect(doc({'verdict': 'uncertain', 'p_fake': 0.3}).result.headline, 'Likely human-written');
      expect(doc({'verdict_source': 'provenance'}).result.headline, 'AI-generated');
      expect(doc({'verdict': 'no_text', 'verdict_source': 'none'}).result.headline, 'No text found');
      expect(doc({'verdict': 'no_verdict', 'verdict_source': 'length'}).result.headline, 'Too little text');
    });

    test('maps every verdict the server can return', () {
      SentinelReport rep(Map<String, dynamic> m) => SentinelReport.fromJson({...videoReport, ...m});
      expect(rep({'verdict': 'real'}).result.label, 'real');
      expect(rep({'verdict': 'uncertain'}).result.label, isIn(['ai', 'real']));
      expect(rep({'verdict': 'uncertain', 'p_fake': null}).result.label, 'uncertain'); // nothing to decide by
      expect(rep({'verdict': 'no_face', 'verdict_source': 'none'}).result.headline, 'Not enough to decide');
      expect(rep({'verdict': 'fake', 'verdict_source': 'provenance'}).result.headline, 'AI-generated');
      expect(rep({'verdict': 'uncalibrated'}).result.label, 'none');
      expect(SentinelReport.fromJson(const {}).verdict, 'no_verdict');
    });
  });

  group('SentinelViewModel', () {
    test('rejects unsupported, empty and oversized files', () {
      final vm = vmWith(fakeApi());
      expect(vm.selectFile(media('notes.rtf')), contains('Unsupported'));
      expect(vm.selectFile(media('big.mp4', length: SentinelFormats.maxBytes + 1)), contains('100 MB'));
      expect(vm.selectFile(media('empty.wav', length: 0)), contains('empty'));
      expect(vm.selectFile(media('voice.MP3')), isNull);
      expect(vm.file!.kind, 'audio');
    });

    test('analyzes, keeps the report and saves history and server address', () async {
      final store = MemorySecureStore();
      final vm = vmWith(fakeApi(), store);
      await vm.ensureLoaded();
      expect(vm.serverReady, isTrue);
      vm.selectFile(media('clip.mp4'));
      await vm.analyze();
      expect(vm.phase, AnalysisPhase.done);
      expect(vm.report!.isFake, isTrue);
      expect(vm.history.single.file, 'clip.mp4');
      expect(store.values[SentinelViewModel.historyKey], contains('clip.mp4'));

      await vm.setBaseUrl('192.168.1.20:8000');
      expect(vm.baseUrl, 'http://192.168.1.20:8000');
      expect(store.values[SentinelViewModel.serverKey], 'http://192.168.1.20:8000');
    });

    test('shows the server error and allows a retry', () async {
      final vm = vmWith(fakeApi(status: 400, detail: 'Video must be 5-30 s long.'));
      vm.selectFile(media('short.webm'));
      await vm.analyze();
      expect(vm.phase, AnalysisPhase.failed);
      expect(vm.error, contains('5-30 s'));
      expect(vm.file, isNotNull);
    });
  });

  group('scanner screen', () {
    for (final size in const [Size(360, 740), Size(412, 915)]) {
      testWidgets('runs a video analysis and renders the report at ${size.width}', (tester) async {
        final vm = vmWith(fakeApi());
        await pumpScanner(tester, vm, size: size);
        await settle(tester);
        expect(find.text('AI engine online'), findsOneWidget);
        expect(find.text('Tap to choose a file'), findsOneWidget);

        vm.selectFile(media('talking_head.mp4'));
        await tester.pump();
        expect(find.text('talking_head.mp4'), findsOneWidget);

        await tester.ensureVisible(find.byKey(const ValueKey('sentinel-analyze')));
        await tester.pump();
        await tester.tap(find.byKey(const ValueKey('sentinel-analyze')));
        await tester.pump();
        await settle(tester);

        expect(find.text('Likely AI-generated'), findsOneWidget);
        expect(find.text('Copy JSON'), findsNothing);
        await tester.scrollUntilVisible(find.text('Heartbeat signal'), 300,
            scrollable: find.byType(Scrollable).first);
        expect(find.text('What we checked'), findsOneWidget);
        expect(find.text('72 bpm'), findsOneWidget);
        expect(find.textContaining('EfficientNet'), findsNothing);
        await tester.scrollUntilVisible(find.text('Recent analyses'), 300, scrollable: find.byType(Scrollable).first);
        expect(tester.takeException(), isNull);
      });
    }

    for (final size in const [Size(360, 740), Size(412, 915)]) {
      testWidgets('runs a document analysis and renders the writing report at ${size.width}', (tester) async {
        final vm = vmWith(fakeApi(report: documentReport));
        await pumpScanner(tester, vm, size: size);
        await settle(tester);
        expect(find.text('Documents'), findsOneWidget);
        vm.selectFile(media('quarterly_report.pdf'));
        await tester.pump();
        expect(find.text('Document · 2 KB'), findsOneWidget);
        await tester.ensureVisible(find.byKey(const ValueKey('sentinel-analyze')));
        await tester.pump();
        await tester.tap(find.byKey(const ValueKey('sentinel-analyze')));
        await settle(tester);
        expect(find.text('Likely AI-written'), findsOneWidget);
        final scroll = find.byType(Scrollable).first;
        await tester.scrollUntilVisible(find.text('Most AI-like passages'), 300, scrollable: scroll);
        expect(tester.takeException(), isNull);
      });
    }

    testWidgets('renders a voice report and an offline server', (tester) async {
      final vm = vmWith(fakeApi(report: audioReport));
      await pumpScanner(tester, vm);
      await settle(tester);
      vm.selectFile(media('call.wav'));
      await tester.pump();
      await tester.ensureVisible(find.byKey(const ValueKey('sentinel-analyze')));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('sentinel-analyze')));
      await settle(tester);
      expect(find.text('Likely real'), findsOneWidget);
      await tester.scrollUntilVisible(find.text('Voice over time'), 300, scrollable: find.byType(Scrollable).first);
      expect(tester.takeException(), isNull);
    });

    testWidgets('reconnects on its own when the API starts later', (tester) async {
      var up = false;
      final vm = vmWith(MockClient((req) async {
        if (!up) throw http.ClientException('refused');
        return http.Response(jsonEncode(healthOk), 200);
      }));
      await pumpScanner(tester, vm);
      await settle(tester);
      expect(find.text('AI engine offline'), findsOneWidget);
      expect(find.byKey(const ValueKey('sentinel-reconnecting')), findsOneWidget);

      up = true; // the API finished starting
      await tester.pump(SentinelViewModel.offlineRetry);
      await settle(tester);
      expect(find.text('AI engine online'), findsOneWidget);
      expect(find.byKey(const ValueKey('sentinel-reconnecting')), findsNothing);

      // Leaving the screen stops the background checks (the test fails on pending timers).
      await tester.pumpWidget(const SizedBox());
    });

    test('a newer server address wins over a slower, older check', () async {
      final slow = Completer<http.Response>();
      final vm = vmWith(MockClient((req) {
        if (req.url.host == 'old') return slow.future;
        return Future.value(http.Response(jsonEncode(healthOk), 200));
      }));
      await vm.setBaseUrl('http://old:8000').timeout(const Duration(milliseconds: 10), onTimeout: () {});
      await vm.setBaseUrl('http://new:8000');
      slow.complete(http.Response('{"status":"degraded","detail":"stale"}', 200));
      await Future<void>.delayed(Duration.zero);
      expect(vm.baseUrl, 'http://new:8000');
      expect(vm.serverReady, isTrue);
      expect(vm.checkingHealth, isFalse);
    });

    testWidgets('explains an offline server and a failed upload', (tester) async {
      final offline = vmWith(MockClient((_) async => throw http.ClientException('refused')));
      await pumpScanner(tester, offline);
      await settle(tester);
      expect(find.text('AI engine offline'), findsOneWidget);
      expect(find.textContaining("We can't reach the AI server"), findsOneWidget);
      expect(find.textContaining('Cannot reach the analysis server'), findsNothing);

      offline.selectFile(media('clip.mp4'));
      await tester.pump();
      await tester.ensureVisible(find.byKey(const ValueKey('sentinel-analyze')));
      await tester.pump();
      await tester.tap(find.byKey(const ValueKey('sentinel-analyze')));
      await settle(tester);
      expect(offline.phase, AnalysisPhase.failed);
      expect(find.text('Try again'), findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('home page Scan media button opens the scanner', (tester) async {
      tester.view.physicalSize = const Size(393, 851) * 3;
      tester.view.devicePixelRatio = 3;
      addTearDown(tester.view.reset);
      await tester.pumpWidget(BioSentinelApp(
        authRepository: AuthRepository(store: signedInStore()),
        sentinel: vmWith(fakeApi()),
      ));
      await tester.pump(const Duration(milliseconds: 800));
      await tester.tap(find.byKey(const ValueKey('scan-fab')));
      await settle(tester);
      expect(find.text('Deepfake Scanner'), findsOneWidget);
      expect(find.text('AI engine online'), findsOneWidget);
    });
  });
}
