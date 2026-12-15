import 'dart:convert';

import 'package:flutter_3_project/data/auth/secure_store.dart';
import 'package:flutter_3_project/data/sentinel/cloud_store.dart';
import 'package:flutter_3_project/data/sentinel/sentinel_client.dart';
import 'package:flutter_3_project/data/sentinel/sentinel_report.dart';
import 'package:flutter_3_project/viewmodels/sentinel_view_model.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'sentinel_test.dart' show healthOk, media, videoReport;

/// In-memory stand-in for Firestore with the same contract.
class FakeScanStore implements ScanStore {
  FakeScanStore([List<StoredScan>? initial]) : scans = [...?initial];

  final List<StoredScan> scans;
  int _next = 0;

  @override
  Future<List<StoredScan>> load({int limit = 50}) async => scans.take(limit).toList();

  @override
  String add(HistoryEntry entry, SentinelReport report) {
    final id = 'scan-${_next++}';
    scans.insert(0, StoredScan(entry.withId(id), compactReportJson(report)));
    return id;
  }

  @override
  Future<void> remove(String id) async => scans.removeWhere((s) => s.entry.id == id);

  @override
  Future<void> clear(Iterable<String> ids) async => scans.removeWhere((s) => ids.contains(s.entry.id));
}

class FakeDirectory implements ServerDirectory {
  FakeDirectory(this.url, {this.online = true, this.updatedAt, this.fallbackUrl});

  String? url;
  String? fallbackUrl;
  bool online;
  DateTime? updatedAt;
  int lookups = 0;

  @override
  Future<ServerStatus?> status() async {
    lookups++;
    return ServerStatus(url: url, online: online, updatedAt: updatedAt ?? DateTime.now(), fallbackUrl: fallbackUrl);
  }
}

void main() {
  test('compact reports drop heatmap images but keep everything else', () {
    final json = compactReportJson(SentinelReport.fromJson(videoReport));
    final back = jsonDecode(json) as Map<String, dynamic>;
    expect((back['heatmaps'] as List).first, isNot(contains('png_b64')));
    expect((back['heatmaps'] as List).first['score'], 0.9);
    expect(back['pulse'], isNotNull);
    expect(back['verdict'], 'fake');
  });

  group('cloud history', () {
    test('loads the account, saves new scans to it and reopens their reports', () async {
      final old = StoredScan(
        HistoryEntry(time: DateTime(2026, 12, 1), file: 'old.mp4', media: 'video', verdict: 'real', id: 'a1'),
        jsonEncode({...videoReport, 'verdict': 'real'}),
      );
      final store = FakeScanStore([old]);
      final vm = SentinelViewModel(
        client: SentinelClient(httpClient: MockClient((req) async {
          if (req.url.path == '/health') return http.Response(jsonEncode(healthOk), 200);
          return http.Response(jsonEncode(videoReport), 200);
        })),
        store: MemorySecureStore(),
      );
      await vm.attachAccount(store);
      expect(vm.cloudHistory, isTrue);
      expect(vm.history.single.file, 'old.mp4');

      // A saved report opens again, on any device.
      expect(vm.openFromHistory(vm.history.single), isTrue);
      expect(vm.report!.verdict, 'real');
      expect(vm.reportFile, 'old.mp4');

      vm.selectFile(media('new.mp4'));
      await vm.analyze();
      expect(vm.history.first.file, 'new.mp4');
      expect(vm.history.first.id, 'scan-0');
      expect(store.scans.first.entry.file, 'new.mp4');
      expect(store.scans.first.reportJson, isNot(contains('png_b64')));

      await vm.clearHistory();
      expect(vm.history, isEmpty);
      expect(store.scans, isEmpty);
    });

    test('signing out hides the history and the last report', () async {
      final vm = SentinelViewModel(
        client: SentinelClient(httpClient: MockClient((req) async => http.Response(jsonEncode(videoReport), 200))),
        store: MemorySecureStore(),
      );
      await vm.attachAccount(FakeScanStore());
      vm.selectFile(media('clip.mp4'));
      await vm.analyze();
      expect(vm.report, isNotNull);
      await vm.attachAccount(null);
      expect(vm.history, isEmpty);
      expect(vm.report, isNull);
      expect(vm.cloudHistory, isFalse);
    });

    test('a failed load is reported, not hidden', () async {
      final vm = SentinelViewModel(store: MemorySecureStore());
      await vm.attachAccount(_BrokenStore());
      expect(vm.historyError, contains('could not be loaded'));
    });
  });

  test('uploads carry the sign-in token', () async {
    String? auth;
    final vm = SentinelViewModel(
      client: SentinelClient(httpClient: MockClient((req) async {
        auth = req.headers['Authorization'];
        return http.Response(jsonEncode(videoReport), 200);
      })),
      store: MemorySecureStore(),
      tokenProvider: () async => 'token-123',
    );
    vm.selectFile(media('clip.mp4'));
    await vm.analyze();
    expect(auth, 'Bearer token-123');
  });

  test('a rejected sign-in gets a clear message', () async {
    final vm = SentinelViewModel(
      client: SentinelClient(httpClient: MockClient(
          (req) async => http.Response(jsonEncode({'detail': 'sign-in expired'}), 401))),
      store: MemorySecureStore(),
    );
    vm.selectFile(media('clip.mp4'));
    await vm.analyze();
    expect(vm.error, contains('Sign out and sign in again'));
  });

  group('automatic server address', () {
    MockClient api(Set<String> upHosts) => MockClient((req) async {
          if (!upHosts.contains(req.url.host)) throw http.ClientException('refused');
          return http.Response(jsonEncode(healthOk), 200);
        });

    test('uses the published address and follows it when it changes', () async {
      final dir = FakeDirectory('https://first.trycloudflare.com');
      final vm = SentinelViewModel(
        client: SentinelClient(httpClient: api({'first.trycloudflare.com', 'second.trycloudflare.com'})),
        store: MemorySecureStore(),
      );
      await vm.ensureLoaded();
      await vm.attachDirectory(dir);
      expect(vm.baseUrl, 'https://first.trycloudflare.com');
      expect(vm.serverReady, isTrue);
      expect(vm.automaticServer, isTrue);
    });

    test('a typed address wins until the user picks Automatic again', () async {
      final store = MemorySecureStore();
      final dir = FakeDirectory('https://pub.trycloudflare.com');
      final vm = SentinelViewModel(client: SentinelClient(httpClient: api({'192.168.1.20', 'pub.trycloudflare.com'})), store: store);
      await vm.setBaseUrl('192.168.1.20:8000');
      await vm.attachDirectory(dir);
      expect(vm.baseUrl, 'http://192.168.1.20:8000');
      expect(vm.automaticServer, isFalse);
      await vm.resetBaseUrl();
      expect(vm.baseUrl, 'https://pub.trycloudflare.com');
      expect(vm.automaticServer, isTrue);
      expect(store.values[SentinelViewModel.serverKey], isNull);
    });

    test('an offline address triggers a fresh lookup', () async {
      final dir = FakeDirectory('https://old.trycloudflare.com');
      final vm = SentinelViewModel(client: SentinelClient(httpClient: api({'new.trycloudflare.com'})), store: MemorySecureStore());
      await vm.attachDirectory(dir);
      expect(vm.serverReady, isFalse);
      dir.url = 'https://new.trycloudflare.com'; // the PC's tunnel restarted
      await Future<void>.delayed(const Duration(milliseconds: 10));
      // Lookups are throttled; a forced Automatic always looks again.
      await vm.resetBaseUrl();
      expect(vm.baseUrl, 'https://new.trycloudflare.com');
      expect(vm.serverReady, isTrue);
    });

    test('a server that marked itself offline is explained, not shown as a raw error', () async {
      final lastSeen = DateTime.now().subtract(const Duration(hours: 2));
      final dir = FakeDirectory('https://gone.trycloudflare.com', online: false, updatedAt: lastSeen);
      final vm = SentinelViewModel(
        client: SentinelClient(httpClient: MockClient((req) async => http.Response('error code: 530', 530))),
        store: MemorySecureStore(),
      );
      await vm.attachDirectory(dir);
      await vm.resetBaseUrl();
      expect(vm.serverReady, isFalse);
      expect(vm.serverPcOffline, isTrue);
      expect(vm.publishedServer, isTrue);
      expect(vm.healthError, startsWith('The BioSentinel AI server is offline right now (last online'));
      expect(vm.healthError, isNot(contains('530')));
    });

    test('a stale heartbeat counts as offline; a fresh one does not', () {
      final now = DateTime(2026, 12, 13, 20);
      expect(ServerStatus(url: 'https://x.trycloudflare.com', updatedAt: now.subtract(const Duration(minutes: 30))).isLive(now), isFalse);
      expect(ServerStatus(url: 'https://x.trycloudflare.com', updatedAt: now.subtract(const Duration(minutes: 4))).isLive(now), isTrue);
      expect(ServerStatus(url: 'https://x.trycloudflare.com', online: false, updatedAt: now).isLive(now), isFalse);
    });

    test('offline message names the time, and the day when it was not today', () {
      final now = DateTime(2026, 12, 13, 20);
      expect(SentinelViewModel.offlineMessage(DateTime(2026, 12, 13, 18, 57), now), contains('(last online 18:57)'));
      expect(SentinelViewModel.offlineMessage(DateTime(2026, 12, 11, 9, 5), now), contains('(last online 11 Dec, 09:05)'));
      expect(SentinelViewModel.offlineMessage(null, now), 'The BioSentinel AI server is offline right now. Scans work again as soon as it is back.');
    });
  });

  group('always-on cloud copy', () {
    const pc = 'https://pc.trycloudflare.com';
    const cloudCopy = 'https://owner-biosentinel-ai.hf.space';
    late Set<String> up;
    MockClient api() => MockClient((req) async {
          if (!up.contains(req.url.host)) return http.Response('error code: 530', 530);
          return http.Response(jsonEncode(healthOk), 200);
        });
    SentinelViewModel model() =>
        SentinelViewModel(client: SentinelClient(httpClient: api()), store: MemorySecureStore(), lookupEvery: Duration.zero);

    test('is used while the PC is offline', () async {
      up = {Uri.parse(cloudCopy).host};
      final vm = model();
      await vm.attachDirectory(FakeDirectory(pc, online: false, fallbackUrl: cloudCopy));
      expect(vm.baseUrl, cloudCopy);
      expect(vm.serverReady, isTrue);
      expect(vm.onFallback, isTrue);
    });

    test('takes over when the PC stops answering, and hands back when it returns', () async {
      up = {Uri.parse(pc).host, Uri.parse(cloudCopy).host};
      final dir = FakeDirectory(pc, fallbackUrl: cloudCopy);
      final vm = model();
      await vm.attachDirectory(dir);
      expect(vm.baseUrl, pc);
      expect(vm.onFallback, isFalse);

      up.remove(Uri.parse(pc).host); // PC lost its connection; its status still says online
      await vm.checkHealth();
      expect(vm.baseUrl, cloudCopy);
      expect(vm.serverReady, isTrue);

      up.add(Uri.parse(pc).host); // PC back
      dir.updatedAt = DateTime.now();
      await vm.checkHealth();
      expect(vm.baseUrl, pc);
      expect(vm.onFallback, isFalse);
      expect(vm.serverReady, isTrue);
    });

    test('a waking cloud copy is explained', () async {
      up = {};
      final vm = model();
      await vm.attachDirectory(FakeDirectory(pc, online: false, fallbackUrl: cloudCopy));
      expect(vm.serverReady, isFalse);
      expect(vm.onFallback, isTrue);
      expect(vm.healthError, contains('waking its always-on cloud copy'));
    });

    test('a typed address is never replaced by the cloud copy', () async {
      up = {Uri.parse(cloudCopy).host};
      final vm = model();
      await vm.setBaseUrl('192.168.1.20:8000');
      await vm.attachDirectory(FakeDirectory(pc, online: false, fallbackUrl: cloudCopy));
      await vm.checkHealth();
      expect(vm.baseUrl, 'http://192.168.1.20:8000');
      expect(vm.onFallback, isFalse);
    });
  });

  group('tunnel errors', () {
    test('Cloudflare 530 counts as unreachable with a plain message', () async {
      final client = SentinelClient(httpClient: MockClient((req) async => http.Response('error code: 530', 530)));
      await expectLater(
        client.health('https://gone.trycloudflare.com'),
        throwsA(isA<SentinelException>()
            .having((e) => e.unreachable, 'unreachable', isTrue)
            .having((e) => e.message, 'message', contains('not reachable right now (error 530)'))),
      );
    });

    test('a public address does not get the Wi-Fi and firewall hint', () async {
      final client = SentinelClient(httpClient: MockClient((req) async => throw http.ClientException('no route')));
      await expectLater(
        client.health('https://x.trycloudflare.com'),
        throwsA(isA<SentinelException>().having((e) => e.message, 'message', contains('connected to the internet'))),
      );
      await expectLater(
        client.health('http://192.168.1.20:8000'),
        throwsA(isA<SentinelException>().having((e) => e.message, 'message', contains('same Wi-Fi'))),
      );
    });
  });
}

class _BrokenStore extends FakeScanStore {
  @override
  Future<List<StoredScan>> load({int limit = 50}) async => throw Exception('offline');
}
