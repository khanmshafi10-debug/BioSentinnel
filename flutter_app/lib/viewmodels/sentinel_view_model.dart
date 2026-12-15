import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../data/auth/secure_store.dart';
import '../data/sentinel/cloud_store.dart';
import '../data/sentinel/history_entry.dart';
import '../data/sentinel/sentinel_client.dart';
import '../data/sentinel/sentinel_report.dart';

export '../data/sentinel/history_entry.dart';

/// A file chosen for analysis, independent of the picker plugin.
class PickedMedia {
  PickedMedia({required this.name, required this.length, required this.openRead, this.previewBytes});

  final String name;
  final int length;

  /// Opens a fresh byte stream each time (a retry re-reads the file).
  final Stream<List<int>> Function() openRead;

  /// Small images only, for the on-screen preview.
  final Uint8List? previewBytes;

  String get kind => SentinelFormats.kindOf(name);
  String get extension => SentinelFormats.extensionOf(name);
}

enum AnalysisPhase { idle, uploading, analyzing, done, failed }

/// Drives the Deepfake Scanner screen: server address and health, the picked
/// file, the upload / analysis lifecycle and the last report.
class SentinelViewModel extends ChangeNotifier {
  SentinelViewModel({
    SentinelClient? client,
    SecureStore? store,
    this.tokenProvider,
    this.lookupEvery = const Duration(seconds: 15),
  })  : _client = client ?? SentinelClient(),
        _store = store ?? DeviceSecureStore();

  /// Minimum time between two reads of the published server status.
  final Duration lookupEvery;

  /// Supplies the signed-in user's token, which the AI server checks.
  Future<String?> Function()? tokenProvider;

  static const String serverKey = 'biosentinel.sentinel.server.v1';
  static const String historyKey = 'biosentinel.sentinel.history.v1';
  static const int historyLimit = 20;
  static const int cloudHistoryLimit = 50;
  static const Duration offlineRetry = Duration(seconds: 4);
  static const Duration onlineRecheck = Duration(seconds: 20);

  final SentinelClient _client;
  final SecureStore _store;

  String _baseUrl = SentinelClient.defaultBaseUrl;
  bool _loaded = false;
  bool _checkingHealth = false;
  int _healthGen = 0;
  int _watchers = 0;
  Timer? _poll;
  bool _disposed = false;
  SentinelHealth? _health;
  String? _healthError;

  PickedMedia? _file;
  AnalysisPhase _phase = AnalysisPhase.idle;
  double _uploadProgress = 0;
  SentinelReport? _report;
  String? _reportFile;
  String? _error;
  int _run = 0;
  final Stopwatch _elapsed = Stopwatch();

  List<HistoryEntry> _history = const [];

  /// True when the user typed a server address; false means "automatic".
  bool _manualServer = false;
  ServerDirectory? _directory;
  ServerStatus? _serverStatus;
  DateTime? _lastLookup;
  ScanStore? _cloud;
  String? _historyError;
  int _reportSerial = 0;
  final Map<String, StoredScan> _stored = {};
  final Map<String, SentinelReport> _liveReports = {};

  String get baseUrl => _baseUrl;
  bool get checkingHealth => _checkingHealth;
  SentinelHealth? get health => _health;
  String? get healthError => _healthError;
  bool get serverReady => _health?.ok == true;

  PickedMedia? get file => _file;
  AnalysisPhase get phase => _phase;
  bool get busy => _phase == AnalysisPhase.uploading || _phase == AnalysisPhase.analyzing;
  double get uploadProgress => _uploadProgress;
  SentinelReport? get report => _report;

  /// Name of the file the current [report] belongs to.
  String? get reportFile => _reportFile;
  String? get error => _error;
  Duration get elapsed => _elapsed.elapsed;
  List<HistoryEntry> get history => _history;

  /// True when the address comes from the BioSentinel server directory.
  bool get automaticServer => !_manualServer;

  /// True when the address is looked up from the published server status
  /// (signed in, no typed address).
  bool get publishedServer => !_manualServer && _directory != null;

  /// True when the published status says the server PC is offline (it marked
  /// itself offline, or its heartbeat stopped). The screen then explains that
  /// instead of showing a raw connection error.
  bool get serverPcOffline =>
      !_manualServer && !serverReady && _serverStatus != null && !_serverStatus!.isLive(DateTime.now());

  /// True while scans go to the always-on cloud copy (the main server is offline).
  bool get onFallback {
    final f = _fallbackUrl;
    return publishedServer && f != null && f == _baseUrl;
  }

  String? get _primaryUrl => _usable(_serverStatus?.url);
  String? get _fallbackUrl => _usable(_serverStatus?.fallbackUrl);

  static String? _usable(String? url) {
    if (url == null) return null;
    final clean = SentinelClient.normalizeBaseUrl(url);
    return SentinelClient.isValidBaseUrl(clean) ? clean : null;
  }

  /// True when scans are saved to the signed-in user's account.
  bool get cloudHistory => _cloud != null;
  String? get historyError => _historyError;

  /// Changes every time a report is shown (new scan or reopened from history).
  int get reportSerial => _reportSerial;

  /// Loads the saved server address and history once, then checks health.
  Future<void> ensureLoaded() async {
    if (_loaded) return;
    _loaded = true;
    try {
      final saved = await _store.read(serverKey);
      if (saved != null && SentinelClient.isValidBaseUrl(saved)) {
        _baseUrl = saved;
        _manualServer = true;
      }
      final h = _cloud == null ? await _store.read(historyKey) : null;
      if (h != null) {
        final list = jsonDecode(h);
        if (list is List) {
          _history = list.whereType<Map>().map((e) => HistoryEntry.fromJson(e.cast<String, dynamic>())).toList();
        }
      }
    } catch (_) {
      // Unreadable storage is not fatal: fall back to defaults.
    }
    notifyListeners();
    await checkHealth();
  }

  Future<void> setBaseUrl(String value) async {
    final url = SentinelClient.normalizeBaseUrl(value);
    if (!SentinelClient.isValidBaseUrl(url)) return;
    _baseUrl = url;
    _manualServer = true;
    _health = null;
    _healthError = null;
    notifyListeners();
    try {
      await _store.write(serverKey, url);
    } catch (_) {}
    await checkHealth();
    _schedulePoll();
  }

  /// Forget a typed address: use the published BioSentinel server, or the
  /// build default when no directory is available.
  Future<void> resetBaseUrl() async {
    _manualServer = false;
    try {
      await _store.delete(serverKey);
    } catch (_) {}
    _baseUrl = SentinelClient.defaultBaseUrl;
    _lastLookup = null;
    await _refreshFromDirectory();
    _health = null;
    _healthError = null;
    notifyListeners();
    await checkHealth();
    _schedulePoll();
  }

  /// Connects the published-address lookup (after sign-in).
  Future<void> attachDirectory(ServerDirectory? directory) async {
    _directory = directory;
    _serverStatus = null;
    _lastLookup = null;
    if (directory != null && !_manualServer && await _refreshFromDirectory()) await checkHealth();
  }

  /// Reads the published server status (the main server's address changes
  /// when the PC's tunnel restarts) and moves to the preferred address: the
  /// main server while it reports itself online, otherwise the always-on
  /// cloud copy. At most every [lookupEvery]. Returns true when the address
  /// changed.
  Future<bool> _refreshFromDirectory() async {
    if (!await _readStatus()) return false;
    final live = _serverStatus!.isLive(DateTime.now());
    final preferred = live ? (_primaryUrl ?? _fallbackUrl) : (_fallbackUrl ?? _primaryUrl);
    if (preferred == null || preferred == _baseUrl) return false;
    _baseUrl = preferred;
    notifyListeners();
    return true;
  }

  Future<bool> _readStatus() async {
    final dir = _directory;
    if (dir == null || _manualServer || _disposed) return false;
    final now = DateTime.now();
    if (_lastLookup != null && now.difference(_lastLookup!) < lookupEvery) return false;
    _lastLookup = now;
    ServerStatus? status;
    try {
      status = await dir.status();
    } catch (_) {
      return false;
    }
    if (status == null || _manualServer || _disposed) return false;
    _serverStatus = status;
    return true;
  }

  /// Re-checks the server in the background while a screen shows its status:
  /// every [offlineRetry] while it is unreachable, every [onlineRecheck] while
  /// it is up. The status turns green on its own as soon as the API starts.
  void startAutoReconnect() {
    _watchers++;
    _schedulePoll();
  }

  void stopAutoReconnect() {
    if (_watchers > 0) _watchers--;
    if (_watchers == 0) {
      _poll?.cancel();
      _poll = null;
    }
  }

  bool get autoReconnecting => _watchers > 0 && !serverReady;

  void _schedulePoll() {
    _poll?.cancel();
    _poll = null;
    if (_watchers == 0 || _disposed) return;
    _poll = Timer(serverReady ? onlineRecheck : offlineRetry, () async {
      if (_disposed) return;
      if (!busy) await checkHealth(silent: true);
      _schedulePoll();
    });
  }

  /// [silent] checks (background polling) do not show the spinner.
  Future<void> checkHealth({bool silent = false}) async {
    await _checkHealthOnce(silent: silent);
    if (_disposed || !publishedServer) return;
    if (serverReady) {
      if (onFallback) await _returnToMainServer();
      return;
    }
    // The main server's address changes when its tunnel restarts, and the PC
    // can go offline: look up the status, then try the main server and the
    // always-on cloud copy.
    await _readStatus();
    // A main server that reported itself offline is not tried until it is back.
    final mainLive = _serverStatus?.isLive(DateTime.now()) ?? false;
    for (final url in [if (mainLive || _fallbackUrl == null) _primaryUrl, _fallbackUrl]) {
      if (url == null || url == _baseUrl || _disposed || !publishedServer) continue;
      _baseUrl = url;
      notifyListeners();
      await _checkHealthOnce(silent: silent);
      if (serverReady) return;
    }
    if (_health != null || _disposed) return; // up, but models not loaded: keep that message
    if (onFallback) {
      _healthError = 'The main AI server is offline, so BioSentinel is waking its always-on cloud copy. '
          'That takes 2–3 minutes after it has been idle.';
      notifyListeners();
    } else if (serverPcOffline) {
      _healthError = offlineMessage(_serverStatus!.updatedAt, DateTime.now());
      notifyListeners();
    }
  }

  /// While on the slower cloud copy: switch back to the main server as soon
  /// as it reports itself online and answers.
  Future<void> _returnToMainServer() async {
    await _readStatus();
    final primary = _primaryUrl;
    final status = _serverStatus;
    if (primary == null || primary == _baseUrl || status == null || !status.isLive(DateTime.now())) return;
    try {
      final h = await _client.health(primary);
      if (!h.ok || _disposed || !onFallback || busy) return;
    } on SentinelException {
      return;
    }
    _baseUrl = primary;
    notifyListeners();
    await _checkHealthOnce(silent: true);
  }

  /// "The AI server is offline right now (last online 18:57). ..."
  static String offlineMessage(DateTime? lastSeen, DateTime now) {
    var when = '';
    if (lastSeen != null) {
      final t = lastSeen.toLocal();
      String two(int n) => n.toString().padLeft(2, '0');
      final clock = '${two(t.hour)}:${two(t.minute)}';
      final today = t.year == now.year && t.month == now.month && t.day == now.day;
      const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
      when = today ? ' (last online $clock)' : ' (last online ${t.day} ${months[t.month - 1]}, $clock)';
    }
    return 'The BioSentinel AI server is offline right now$when. Scans work again as soon as it is back.';
  }

  Future<void> _checkHealthOnce({bool silent = false}) async {
    final gen = ++_healthGen;
    final url = _baseUrl;
    if (!silent) {
      _checkingHealth = true;
      notifyListeners();
    }
    try {
      final h = await _client.health(url);
      if (gen != _healthGen || _disposed) return;
      _health = h;
      _healthError = h.ok ? null : 'The server is up but the models are not loaded: ${h.detail ?? 'unknown reason'}';
    } on SentinelException catch (e) {
      if (gen != _healthGen || _disposed) return;
      _health = null;
      _healthError = e.message;
    } finally {
      if (gen == _healthGen && !_disposed) {
        _checkingHealth = false;
        notifyListeners();
      }
    }
  }

  /// Returns an error message when the file cannot be sent.
  String? selectFile(PickedMedia media) {
    if (busy) return 'Wait for the current analysis to finish.';
    if (!SentinelFormats.all.contains(media.extension)) {
      return 'Unsupported file type .${media.extension}. Use ${SentinelFormats.all.map((e) => '.$e').join(', ')}.';
    }
    if (media.length > SentinelFormats.maxBytes) return 'The file is larger than 100 MB.';
    if (media.length == 0) return 'The file is empty.';
    _file = media;
    _error = null;
    if (_phase == AnalysisPhase.failed) _phase = AnalysisPhase.idle;
    notifyListeners();
    return null;
  }

  void clearFile() {
    if (busy) return;
    _file = null;
    _error = null;
    if (_phase != AnalysisPhase.done) _phase = AnalysisPhase.idle;
    notifyListeners();
  }

  Future<void> analyze() async {
    final media = _file;
    if (media == null || busy) return;
    final run = ++_run;
    _phase = AnalysisPhase.uploading;
    _uploadProgress = 0;
    _error = null;
    _elapsed
      ..reset()
      ..start();
    notifyListeners();
    try {
      String? token;
      try {
        token = await tokenProvider?.call();
      } catch (_) {
        token = null; // the server answers 401 with a clear message
      }
      if (run != _run) return;
      final report = await _client.analyze(
        baseUrl: _baseUrl,
        authToken: token,
        filename: media.name,
        bytes: media.openRead(),
        length: media.length,
        onUploadProgress: (p) {
          if (run != _run) return;
          _uploadProgress = p;
          if (p >= 1 && _phase == AnalysisPhase.uploading) _phase = AnalysisPhase.analyzing;
          notifyListeners();
        },
      );
      if (run != _run) return;
      _report = report;
      _reportFile = media.name;
      _phase = AnalysisPhase.done;
      _reportSerial++;
      await _remember(media.name, report);
    } on SentinelException catch (e) {
      if (run != _run) return;
      _error = e.message;
      _phase = AnalysisPhase.failed;
      if (e.unreachable) {
        _health = null;
        _healthError = e.message;
        _schedulePoll();
      }
    } catch (e) {
      if (run != _run) return;
      _error = 'Could not read the file: $e';
      _phase = AnalysisPhase.failed;
    } finally {
      if (run == _run) {
        _elapsed.stop();
        notifyListeners();
      }
    }
  }

  /// Stops waiting for the current analysis. The server may still finish it.
  void cancel() {
    if (!busy) return;
    _run++;
    _elapsed.stop();
    _phase = _report == null ? AnalysisPhase.idle : AnalysisPhase.done;
    notifyListeners();
  }

  /// Starts over with a new file; the last report stays in history.
  void newScan() {
    if (busy) return;
    _file = null;
    _report = null;
    _reportFile = null;
    _error = null;
    _phase = AnalysisPhase.idle;
    notifyListeners();
  }

  Future<void> clearHistory() async {
    final ids = [for (final h in _history) ?h.id];
    _history = const [];
    _stored.clear();
    _liveReports.clear();
    notifyListeners();
    final cloud = _cloud;
    if (cloud != null) {
      await cloud.clear(ids);
      return;
    }
    try {
      await _store.delete(historyKey);
    } catch (_) {}
  }

  /// Switches history to the signed-in user's account (or back to nothing on
  /// sign-out). Signing out also hides the last report from the next user.
  Future<void> attachAccount(ScanStore? store) async {
    if (identical(store, _cloud)) return;
    _cloud = store;
    _stored.clear();
    _liveReports.clear();
    _history = const [];
    _historyError = null;
    if (!busy) {
      _report = null;
      _reportFile = null;
      _file = null;
      _error = null;
      _phase = AnalysisPhase.idle;
    }
    notifyListeners();
    if (store == null) return;
    try {
      final scans = await store.load(limit: cloudHistoryLimit);
      if (!identical(store, _cloud) || _disposed) return;
      for (final scan in scans) {
        if (scan.entry.id != null) _stored[scan.entry.id!] = scan;
      }
      // Keep any scan finished while the list was loading.
      final loaded = scans.map((e) => e.entry).toList();
      _history = [..._history.where((h) => !loaded.any((l) => l.id == h.id)), ...loaded];
    } catch (e) {
      if (!identical(store, _cloud) || _disposed) return;
      _historyError = 'Your saved scans could not be loaded. Check your connection and reopen the scanner.';
    }
    notifyListeners();
  }

  /// The full report for [entry], if it was kept (this session or the account).
  SentinelReport? reportFor(HistoryEntry entry) {
    final id = entry.id;
    if (id == null) return null;
    return _liveReports[id] ?? _stored[id]?.report;
  }

  /// Shows a saved report again. Returns false when none is available.
  bool openFromHistory(HistoryEntry entry) {
    if (busy) return false;
    final r = reportFor(entry);
    if (r == null) return false;
    _report = r;
    _reportFile = entry.file;
    _file = null;
    _error = null;
    _phase = AnalysisPhase.done;
    _reportSerial++;
    notifyListeners();
    return true;
  }

  Future<void> _remember(String name, SentinelReport r) async {
    var entry = HistoryEntry(
      time: DateTime.now(),
      file: name,
      media: r.media,
      verdict: r.verdict,
      source: r.verdictSource,
      pFake: r.pFake ?? r.external.pFake,
    );
    final cloud = _cloud;
    if (cloud != null) {
      try {
        entry = entry.withId(cloud.add(entry, r));
        _liveReports[entry.id!] = r;
      } catch (_) {
        _historyError = 'This scan could not be saved to your account.';
      }
      _history = [entry, ..._history].take(cloudHistoryLimit).toList();
      return;
    }
    _history = [entry, ..._history].take(historyLimit).toList();
    try {
      await _store.write(historyKey, jsonEncode(_history.map((e) => e.toJson()).toList()));
    } catch (_) {}
  }

  @override
  void dispose() {
    _disposed = true;
    _poll?.cancel();
    _run++;
    _client.close();
    super.dispose();
  }
}
