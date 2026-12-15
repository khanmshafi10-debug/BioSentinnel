import 'dart:async';

import 'package:file_picker/file_picker.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../core/theme/app_colors.dart';
import '../../core/theme/app_text_styles.dart';
import '../../data/sentinel/sentinel_client.dart';
import '../../viewmodels/app_scope.dart';
import '../../viewmodels/sentinel_view_model.dart';
import '../common/cs_button.dart';
import 'report_view.dart';
import 'sentinel_style.dart';

/// Opens the scanner screen.
Future<void> openSentinelScanner(BuildContext context) =>
    Navigator.of(context).push(
      MaterialPageRoute<void>(
        settings: const RouteSettings(name: '/scanner'),
        builder: (_) => const SentinelPage(),
      ),
    );

/// "Deepfake Scanner": upload a video, image or voice file to the
/// DeepFake-Sentinel AI and read its forensic report.
class SentinelPage extends StatefulWidget {
  const SentinelPage({super.key});

  @override
  State<SentinelPage> createState() => _SentinelPageState();
}

class _SentinelPageState extends State<SentinelPage> {
  final ScrollController _scroll = ScrollController();
  final GlobalKey _reportKey = GlobalKey();
  AnalysisPhase? _lastPhase;
  int _lastSerial = 0;
  Timer? _ticker;

  SentinelViewModel? _watched;

  SentinelViewModel get _vm => AppScope.of(context).sentinel;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final vm = _vm;
    vm.ensureLoaded();
    if (!identical(vm, _watched)) {
      _watched?.stopAutoReconnect();
      _watched = vm..startAutoReconnect();
    }
  }

  @override
  void dispose() {
    _watched?.stopAutoReconnect();
    _ticker?.cancel();
    _scroll.dispose();
    super.dispose();
  }

  void _onPhase(AnalysisPhase phase) {
    if (phase == _lastPhase) return;
    _lastPhase = phase;
    _ticker?.cancel();
    if (phase == AnalysisPhase.uploading || phase == AnalysisPhase.analyzing) {
      // Refreshes the elapsed-time counter while the models run.
      _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
        if (mounted) setState(() {});
      });
    }
    if (phase == AnalysisPhase.done) HapticFeedback.mediumImpact();
  }

  /// Scrolls to the report whenever a new one is shown: a finished scan or
  /// one reopened from the history list.
  void _onReport(int serial) {
    if (serial == _lastSerial) return;
    _lastSerial = serial;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final ctx = _reportKey.currentContext;
      if (ctx != null && ctx.mounted) {
        Scrollable.ensureVisible(
          ctx,
          duration: const Duration(milliseconds: 500),
          curve: Curves.easeOutCubic,
        );
      }
    });
  }

  Future<void> _pick() async {
    final vm = _vm;
    final List<PlatformFile> files;
    try {
      files = await FilePicker.pickFiles(
        dialogTitle: 'Choose a video, image, voice recording or document',
        type: FileType.custom,
        allowedExtensions: SentinelFormats.all,
      );
    } on PlatformException catch (e) {
      _toast('Could not open the file picker: ${e.message ?? e.code}');
      return;
    }
    if (files.isEmpty || !mounted) return;
    final f = files.first;
    final length = await f.length() ?? 0;
    final kind = SentinelFormats.kindOf(f.name);
    Uint8List? preview;
    if (kind == 'image' && length > 0 && length <= 15 * 1024 * 1024) {
      try {
        preview = await f.readAsBytes();
      } catch (_) {}
    }
    final error = vm.selectFile(
      PickedMedia(
        name: f.name,
        length: length,
        openRead: f.readAsByteStream,
        previewBytes: preview,
      ),
    );
    if (error != null) _toast(error);
  }

  void _toast(String msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(msg)));
  }

  @override
  Widget build(BuildContext context) {
    final vm = _vm;
    return AnnotatedRegion<SystemUiOverlayStyle>(
      value: SystemUiOverlayStyle.light.copyWith(
        statusBarColor: Colors.transparent,
      ),
      child: Scaffold(
        backgroundColor: SentinelStyle.bg,
        appBar: AppBar(
          backgroundColor: SentinelStyle.bg,
          foregroundColor: SentinelStyle.text,
          surfaceTintColor: Colors.transparent,
          elevation: 0,
          leading: IconButton(
            tooltip: 'Back',
            icon: const Icon(Icons.arrow_back_rounded),
            onPressed: () => Navigator.of(context).maybePop(),
          ),
          titleSpacing: 0,
          title: const Text('Deepfake Scanner', style: SentinelStyle.title),
        ),
        body: ListenableBuilder(
          listenable: vm,
          builder: (context, _) {
            _onPhase(vm.phase);
            _onReport(vm.reportSerial);
            return RefreshIndicator(
              color: AppColors.red,
              backgroundColor: SentinelStyle.card,
              onRefresh: vm.checkHealth,
              child: ListView(
                controller: _scroll,
                physics: const AlwaysScrollableScrollPhysics(),
                padding: EdgeInsets.fromLTRB(
                  16,
                  4,
                  16,
                  32 + MediaQuery.paddingOf(context).bottom,
                ),
                children: [
                  Center(
                    child: ConstrainedBox(
                      constraints: const BoxConstraints(maxWidth: 720),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          const _Intro(),
                          const SizedBox(height: 16),
                          _ServerStatus(vm: vm),
                          const SizedBox(height: 12),
                          _UploadCard(vm: vm, onPick: _pick),
                          const SizedBox(height: 12),
                          _AnalyzeArea(vm: vm),
                          if (vm.report != null &&
                              vm.phase != AnalysisPhase.uploading &&
                              vm.phase != AnalysisPhase.analyzing) ...[
                            const SizedBox(height: 20),
                            KeyedSubtree(
                              key: _reportKey,
                              child: SentinelReportView(
                                report: vm.report!,
                                fileName: vm.reportFile ?? 'file',
                                onNewScan: vm.newScan,
                              ),
                            ),
                          ],
                          const SizedBox(height: 20),
                          _History(vm: vm),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            );
          },
        ),
      ),
    );
  }
}

class _Intro extends StatelessWidget {
  const _Intro();

  @override
  Widget build(BuildContext context) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ShaderMask(
          shaderCallback: (r) =>
              const LinearGradient(colors: [AppColors.red, SentinelStyle.blue])
                  .createShader(r),
          child: const Text(
            'Is it real or AI?',
            style: TextStyle(
              fontFamily: AppText.display,
              fontSize: 28,
              fontWeight: FontWeight.w700,
              height: 1.2,
              color: Colors.white,
            ),
          ),
        ),
        const SizedBox(height: 8),
        const Text(
          'Upload a photo, a short video, a voice recording or a document. BioSentinel looks for hidden AI '
          'labels, scans the pixels, face, heartbeat and voice, or the writing itself, and gives you one clear '
          'answer.',
          style: SentinelStyle.muted,
        ),
      ],
    );
  }
}

class _ServerStatus extends StatelessWidget {
  const _ServerStatus({required this.vm});

  final SentinelViewModel vm;

  @override
  Widget build(BuildContext context) {
    final h = vm.health;
    final Color color;
    final String title;
    if (vm.checkingHealth && h == null) {
      color = SentinelStyle.textDim;
      title = 'Connecting to the AI engine…';
    } else if (vm.serverReady) {
      color = SentinelStyle.green;
      title = 'AI engine online';
    } else if (h != null) {
      color = SentinelStyle.amber;
      title = 'AI engine is starting up';
    } else {
      color = SentinelStyle.red;
      title = vm.onFallback
          ? 'Cloud AI server starting'
          : vm.serverPcOffline
          ? 'AI server offline'
          : 'AI engine offline';
    }
    final branches = h?.branches ?? const {};
    // Server settings are for developers only: long-press the status card.
    return GestureDetector(
      onLongPress: () => showServerSettings(context, vm),
      child: SentinelCard(
        padding: const EdgeInsets.fromLTRB(14, 12, 6, 12),
        borderColor: color.withValues(alpha: 0.45),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                _PulseDot(
                  color: color,
                  animate: vm.checkingHealth || vm.serverReady,
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        title,
                        key: const ValueKey('sentinel-status'),
                        style: SentinelStyle.body.copyWith(
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                      Text(
                        vm.serverReady
                            ? (vm.onFallback
                                  ? 'Ready to scan · backup server, a little slower'
                                  : 'Ready to scan')
                            : 'BioSentinel AI server',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: SentinelStyle.muted.copyWith(fontSize: 12),
                      ),
                    ],
                  ),
                ),
                if (vm.checkingHealth)
                  const Padding(
                    padding: EdgeInsets.all(12),
                    child: SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(
                        strokeWidth: 2,
                        color: SentinelStyle.textDim,
                      ),
                    ),
                  )
                else
                  IconButton(
                    tooltip: 'Check again',
                    color: SentinelStyle.textDim,
                    icon: const Icon(Icons.refresh_rounded),
                    onPressed: vm.checkHealth,
                  ),
              ],
            ),
            if (vm.serverReady) ...[
              const SizedBox(height: 10),
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [
                    // What people can scan, not how the server works.
                    for (final (k, label, icon) in const [
                      ('visual', 'Videos', Icons.videocam_rounded),
                      ('photo', 'Photos', Icons.image_rounded),
                      ('audio', 'Voice', Icons.mic_rounded),
                      ('document', 'Documents', Icons.description_rounded),
                    ])
                      if (k == 'photo' || branches.containsKey(k))
                        SentinelChip(
                          label,
                          icon: k == 'photo' || branches[k]!
                              ? icon
                              : Icons.close_rounded,
                          color: k == 'photo' || branches[k]!
                              ? SentinelStyle.green
                              : SentinelStyle.textDim,
                        ),
                  ],
                ),
              ),
            ] else if (vm.healthError != null) ...[
              const SizedBox(height: 8),
              Padding(
                padding: const EdgeInsets.only(right: 8),
                child: Text(
                  h != null
                      ? 'The AI models are still loading. This usually takes under a minute.'
                      : "We can't reach the AI server right now. Check your internet connection.",
                  key: const ValueKey('sentinel-health-message'),
                  style: SentinelStyle.muted.copyWith(fontSize: 12.5),
                ),
              ),
              if (vm.autoReconnecting) ...[
                const SizedBox(height: 6),
                Text(
                  'Checking again every ${SentinelViewModel.offlineRetry.inSeconds} s. This turns green by itself '
                  'as soon as the server answers.',
                  key: const ValueKey('sentinel-reconnecting'),
                  style: SentinelStyle.muted.copyWith(
                    fontSize: 12,
                    color: SentinelStyle.cyan,
                  ),
                ),
              ],
            ],
          ],
        ),
      ),
    );
  }
}

class _PulseDot extends StatefulWidget {
  const _PulseDot({required this.color, required this.animate});

  final Color color;
  final bool animate;

  @override
  State<_PulseDot> createState() => _PulseDotState();
}

class _PulseDotState extends State<_PulseDot>
    with SingleTickerProviderStateMixin {
  late final AnimationController _c = AnimationController(
    vsync: this,
    duration: const Duration(milliseconds: 1400),
  );

  @override
  void initState() {
    super.initState();
    _sync();
  }

  @override
  void didUpdateWidget(covariant _PulseDot oldWidget) {
    super.didUpdateWidget(oldWidget);
    _sync();
  }

  void _sync() {
    final reduce = WidgetsBinding
        .instance
        .platformDispatcher
        .accessibilityFeatures
        .disableAnimations;
    if (widget.animate && !reduce) {
      if (!_c.isAnimating) _c.repeat();
    } else {
      _c.stop();
      _c.value = 0;
    }
  }

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 22,
      height: 22,
      child: AnimatedBuilder(
        animation: _c,
        builder: (context, _) => Stack(
          alignment: Alignment.center,
          children: [
            Container(
              width: 10 + 12 * _c.value,
              height: 10 + 12 * _c.value,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: widget.color.withValues(alpha: 0.35 * (1 - _c.value)),
              ),
            ),
            Container(
              width: 10,
              height: 10,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: widget.color,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _UploadCard extends StatelessWidget {
  const _UploadCard({required this.vm, required this.onPick});

  final SentinelViewModel vm;
  final VoidCallback onPick;

  @override
  Widget build(BuildContext context) {
    final f = vm.file;
    return Semantics(
      button: f == null,
      label: f == null ? 'Choose a file to analyse' : null,
      child: InkWell(
        onTap: vm.busy ? null : onPick,
        borderRadius: BorderRadius.circular(14),
        child: CustomPaint(
          painter: f == null ? _DashedBorder() : null,
          child: Container(
            padding: const EdgeInsets.all(16),
            decoration: f == null ? null : SentinelStyle.cardDecoration(),
            child: f == null
                ? const _EmptyUpload()
                : _PickedFile(vm: vm, file: f, onPick: onPick),
          ),
        ),
      ),
    );
  }
}

class _EmptyUpload extends StatelessWidget {
  const _EmptyUpload();

  @override
  Widget build(BuildContext context) {
    return Column(
      children: [
        const SizedBox(height: 8),
        Container(
          width: 64,
          height: 64,
          decoration: const BoxDecoration(
            shape: BoxShape.circle,
            gradient: LinearGradient(
              colors: [AppColors.red, SentinelStyle.blue],
            ),
          ),
          child: const Icon(
            Icons.upload_file_rounded,
            color: Colors.white,
            size: 30,
          ),
        ),
        const SizedBox(height: 14),
        const Text('Tap to choose a file', style: SentinelStyle.sectionTitle),
        const SizedBox(height: 4),
        Text(
          'Up to 100 MB',
          style: SentinelStyle.muted.copyWith(fontSize: 12.5),
        ),
        const SizedBox(height: 14),
        const Wrap(
          alignment: WrapAlignment.center,
          spacing: 8,
          runSpacing: 8,
          children: [
            SentinelChip(
              'Video · MP4 WebM',
              icon: Icons.videocam_rounded,
              color: SentinelStyle.red,
            ),
            SentinelChip(
              'Image · JPG PNG WEBP',
              icon: Icons.image_rounded,
              color: SentinelStyle.cyan,
            ),
            SentinelChip(
              'Voice · WAV MP3 M4A FLAC OGG',
              icon: Icons.mic_rounded,
              color: SentinelStyle.blue,
            ),
            SentinelChip(
              'Document · PDF DOCX TXT MD',
              icon: Icons.description_rounded,
              color: SentinelStyle.amber,
            ),
          ],
        ),
        const SizedBox(height: 8),
      ],
    );
  }
}

class _PickedFile extends StatelessWidget {
  const _PickedFile({
    required this.vm,
    required this.file,
    required this.onPick,
  });

  final SentinelViewModel vm;
  final PickedMedia file;
  final VoidCallback onPick;

  @override
  Widget build(BuildContext context) {
    final (icon, color, label) = switch (file.kind) {
      'image' => (Icons.image_rounded, SentinelStyle.cyan, 'Image'),
      'audio' => (Icons.mic_rounded, SentinelStyle.blue, 'Voice recording'),
      'document' => (
        Icons.description_rounded,
        SentinelStyle.amber,
        'Document',
      ),
      _ => (Icons.videocam_rounded, SentinelStyle.red, 'Video'),
    };
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (file.previewBytes != null) ...[
          ClipRRect(
            borderRadius: BorderRadius.circular(10),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxHeight: 220),
              child: Image.memory(
                file.previewBytes!,
                fit: BoxFit.contain,
                gaplessPlayback: true,
              ),
            ),
          ),
          const SizedBox(height: 12),
        ],
        Row(
          children: [
            Container(
              width: 46,
              height: 46,
              decoration: BoxDecoration(
                color: color.withValues(alpha: 0.15),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Icon(icon, color: color),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    file.name,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: SentinelStyle.body.copyWith(
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  Text(
                    '$label · ${formatBytes(file.length)}',
                    style: SentinelStyle.muted.copyWith(fontSize: 12.5),
                  ),
                ],
              ),
            ),
            if (!vm.busy) ...[
              IconButton(
                tooltip: 'Choose another file',
                color: SentinelStyle.textDim,
                onPressed: onPick,
                icon: const Icon(Icons.swap_horiz_rounded),
              ),
              IconButton(
                tooltip: 'Remove file',
                color: SentinelStyle.textDim,
                onPressed: vm.clearFile,
                icon: const Icon(Icons.close_rounded),
              ),
            ],
          ],
        ),
        if (file.kind == 'video') ...[
          const SizedBox(height: 10),
          Text(
            'Best results: 3–30 s with one clearly visible face.',
            style: SentinelStyle.muted.copyWith(fontSize: 12),
          ),
        ],
      ],
    );
  }
}

String formatBytes(int b) {
  if (b < 1024) return '$b B';
  if (b < 1024 * 1024) return '${(b / 1024).toStringAsFixed(0)} KB';
  return '${(b / (1024 * 1024)).toStringAsFixed(1)} MB';
}

class _DashedBorder extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final rrect = RRect.fromRectAndRadius(
      Offset.zero & size,
      const Radius.circular(14),
    );
    canvas.drawRRect(rrect, Paint()..color = SentinelStyle.card);
    final paint = Paint()
      ..color = SentinelStyle.border
      ..style = PaintingStyle.stroke
      ..strokeWidth = 1.5;
    final path = Path()..addRRect(rrect.deflate(0.75));
    for (final metric in path.computeMetrics()) {
      for (var d = 0.0; d < metric.length; d += 12) {
        canvas.drawPath(metric.extractPath(d, d + 6), paint);
      }
    }
  }

  @override
  bool shouldRepaint(covariant _DashedBorder oldDelegate) => false;
}

class _AnalyzeArea extends StatelessWidget {
  const _AnalyzeArea({required this.vm});

  final SentinelViewModel vm;

  @override
  Widget build(BuildContext context) {
    if (vm.busy) return _Progress(vm: vm);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        if (vm.phase == AnalysisPhase.failed && vm.error != null)
          SentinelNotice(
            text: vm.error!,
            color: SentinelStyle.red,
            icon: Icons.error_outline_rounded,
          ),
        CsButton(
          key: const ValueKey('sentinel-analyze'),
          label: vm.phase == AnalysisPhase.failed
              ? 'Try again'
              : (vm.file == null
                    ? 'Choose a file to analyze'
                    : 'Analyze with BioSentinel AI'),
          variant: CsButtonVariant.gradient,
          expand: true,
          fontSize: 16,
          radius: 12,
          padding: const EdgeInsets.symmetric(vertical: 15),
          onPressed: vm.file == null ? null : vm.analyze,
        ),
        if (vm.file != null && !vm.serverReady && !vm.checkingHealth)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              'The AI engine is not reachable yet — start the API on your PC or fix the server address.',
              textAlign: TextAlign.center,
              style: SentinelStyle.muted.copyWith(
                fontSize: 12,
                color: SentinelStyle.amber,
              ),
            ),
          ),
      ],
    );
  }
}

class _Progress extends StatelessWidget {
  const _Progress({required this.vm});

  final SentinelViewModel vm;

  @override
  Widget build(BuildContext context) {
    final uploading = vm.phase == AnalysisPhase.uploading;
    final secs = vm.elapsed.inSeconds;
    final kind = vm.file?.kind ?? 'video';
    final checks = switch (kind) {
      'image' => const [
        'Looking for built-in AI labels',
        'Scanning the pixels for AI generation',
        'Checking image quality',
      ],
      'audio' => const [
        'Looking for built-in AI labels',
        'Checking the recording quality',
        'Listening for a synthetic voice',
      ],
      'document' => const [
        'Reading the text',
        'Looking for AI-tool labels',
        'Looking for chatbot leftovers',
        'Checking the writing style, passage by passage',
      ],
      _ => const [
        'Looking for built-in AI labels',
        'Tracking the face and its movement',
        'Reading the heartbeat from skin colour',
        'Listening to the voice',
        'Combining everything into one result',
      ],
    };
    return SentinelCard(
      key: const ValueKey('sentinel-progress'),
      borderColor: SentinelStyle.blue.withValues(alpha: 0.5),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const SizedBox(
                width: 22,
                height: 22,
                child: CircularProgressIndicator(
                  strokeWidth: 2.5,
                  color: SentinelStyle.blue,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  uploading
                      ? 'Uploading ${(vm.uploadProgress * 100).round()}%'
                      : 'AI models are analysing…',
                  style: SentinelStyle.sectionTitle,
                ),
              ),
              Text('${secs}s', style: SentinelStyle.muted),
            ],
          ),
          const SizedBox(height: 14),
          ClipRRect(
            borderRadius: BorderRadius.circular(4),
            child: LinearProgressIndicator(
              minHeight: 6,
              value: uploading ? vm.uploadProgress : null,
              backgroundColor: SentinelStyle.border,
              color: SentinelStyle.blue,
            ),
          ),
          const SizedBox(height: 14),
          Text('WHAT WE ARE CHECKING', style: SentinelStyle.label),
          const SizedBox(height: 8),
          for (final c in checks)
            Padding(
              padding: const EdgeInsets.only(bottom: 6),
              child: Row(
                children: [
                  const Icon(
                    Icons.radio_button_checked_rounded,
                    size: 14,
                    color: SentinelStyle.blue,
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      c,
                      style: SentinelStyle.body.copyWith(fontSize: 13.5),
                    ),
                  ),
                ],
              ),
            ),
          const SizedBox(height: 6),
          Text(switch (kind) {
            'video' => 'A short clip usually takes 10–30 seconds.',
            'document' => 'Usually a few seconds.',
            _ => 'Usually a few seconds.',
          }, style: SentinelStyle.muted.copyWith(fontSize: 12)),
          Align(
            alignment: Alignment.centerRight,
            child: TextButton(
              onPressed: vm.cancel,
              style: TextButton.styleFrom(
                foregroundColor: SentinelStyle.textDim,
              ),
              child: const Text('Cancel'),
            ),
          ),
        ],
      ),
    );
  }
}

class _History extends StatelessWidget {
  const _History({required this.vm});

  final SentinelViewModel vm;

  Future<void> _confirmClear(BuildContext context) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: SentinelStyle.card,
        title: const Text('Clear all saved scans?', style: SentinelStyle.title),
        content: Text(
          vm.cloudHistory
              ? 'This deletes your saved scans and reports from your account on every device. It cannot be undone.'
              : 'This deletes the saved scans on this device. It cannot be undone.',
          style: SentinelStyle.muted,
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.of(context).pop(true),
            style: TextButton.styleFrom(foregroundColor: SentinelStyle.red),
            child: const Text('Delete all'),
          ),
        ],
      ),
    );
    if (ok == true) await vm.clearHistory();
  }

  void _open(BuildContext context, HistoryEntry h) {
    if (vm.openFromHistory(h)) return;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(
            vm.busy ? 'Wait for the current analysis to finish.' : 'Only the verdict was saved for this older scan. Scan the file again for the full report.',
          ),
        ),
      );
  }

  @override
  Widget build(BuildContext context) {
    if (vm.history.isEmpty && vm.historyError == null) {
      return const SizedBox.shrink();
    }
    return SentinelCard(
      title: 'Recent analyses',
      icon: Icons.history_rounded,
      trailing: vm.history.isEmpty
          ? null
          : TextButton(
              onPressed: () => _confirmClear(context),
              style: TextButton.styleFrom(
                foregroundColor: SentinelStyle.textDim,
                visualDensity: VisualDensity.compact,
              ),
              child: const Text('Clear'),
            ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (vm.cloudHistory)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Text(
                'Saved to your account. Tap a scan to open its report.',
                style: SentinelStyle.muted.copyWith(fontSize: 12),
              ),
            ),
          if (vm.historyError != null)
            SentinelNotice(
              text: vm.historyError!,
              color: SentinelStyle.amber,
              icon: Icons.cloud_off_rounded,
            ),
          for (final h in vm.history.take(SentinelViewModel.historyLimit))
            InkWell(
              borderRadius: BorderRadius.circular(10),
              onTap: () => _open(context, h),
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 6),
                child: Row(
                  children: [
                    Icon(
                      switch (h.media) {
                        'audio' => Icons.mic_rounded,
                        'image' => Icons.image_rounded,
                        'document' => Icons.description_rounded,
                        _ => Icons.videocam_rounded,
                      },
                      size: 18,
                      color: SentinelStyle.textDim,
                    ),
                    const SizedBox(width: 10),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            h.file,
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: SentinelStyle.body.copyWith(fontSize: 14),
                          ),
                          Text(
                            _when(h.time),
                            style: SentinelStyle.muted.copyWith(fontSize: 11.5),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 8),
                    SentinelChip(
                      _verdictWord(h.verdict),
                      color: switch (h.verdict) {
                        'fake' => SentinelStyle.red,
                        'real' => SentinelStyle.green,
                        'uncertain' => SentinelStyle.amber,
                        _ => SentinelStyle.blue,
                      },
                    ),
                    if (vm.reportFor(h) != null)
                      const Icon(
                        Icons.chevron_right_rounded,
                        size: 20,
                        color: SentinelStyle.textDim,
                      ),
                  ],
                ),
              ),
            ),
        ],
      ),
    );
  }

  static String _verdictWord(String v) => switch (v) {
    'fake' => 'AI / fake',
    'real' => 'Real',
    'uncertain' => 'Unsure',
    _ => 'Not enough',
  };

  static String _when(DateTime t) {
    String two(int n) => n.toString().padLeft(2, '0');
    return '${t.year}-${two(t.month)}-${two(t.day)} ${two(t.hour)}:${two(t.minute)}';
  }
}

/// Bottom sheet to change the API address (emulator, this PC, or the PC's
/// Wi-Fi IP for a real phone).
Future<void> showServerSettings(BuildContext context, SentinelViewModel vm) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    backgroundColor: SentinelStyle.card,
    shape: const RoundedRectangleBorder(
      borderRadius: BorderRadius.vertical(top: Radius.circular(20)),
    ),
    builder: (context) => _ServerSheet(vm: vm),
  );
}

class _ServerSheet extends StatefulWidget {
  const _ServerSheet({required this.vm});

  final SentinelViewModel vm;

  @override
  State<_ServerSheet> createState() => _ServerSheetState();
}

class _ServerSheetState extends State<_ServerSheet> {
  late final TextEditingController _c = TextEditingController(
    text: widget.vm.baseUrl,
  );
  String? _error;

  @override
  void dispose() {
    _c.dispose();
    super.dispose();
  }

  Future<void> _save([String? value]) async {
    final v = value ?? _c.text;
    if (!SentinelClient.isValidBaseUrl(v)) {
      setState(() => _error = 'Enter an address like http://192.168.1.20:8000');
      return;
    }
    Navigator.of(context).pop();
    await widget.vm.setBaseUrl(v);
  }

  @override
  Widget build(BuildContext context) {
    final presets = <(String, String)>[
      ('Android emulator', 'http://10.0.2.2:8000'),
      ('This computer', 'http://localhost:8000'),
      if (SentinelClient.defaultBaseUrl != 'http://10.0.2.2:8000' &&
          SentinelClient.defaultBaseUrl != 'http://localhost:8000')
        ('Build default', SentinelClient.defaultBaseUrl),
    ];
    return Padding(
      padding: EdgeInsets.fromLTRB(
        20,
        12,
        20,
        20 + MediaQuery.viewInsetsOf(context).bottom,
      ),
      child: SafeArea(
        top: false,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Center(
              child: Container(
                width: 40,
                height: 4,
                decoration: BoxDecoration(
                  color: SentinelStyle.border,
                  borderRadius: BorderRadius.circular(2),
                ),
              ),
            ),
            const SizedBox(height: 16),
            const Text('AI engine address', style: SentinelStyle.title),
            const SizedBox(height: 6),
            const Text(
              'Automatic connects to the live BioSentinel AI server for you. Type an address only to use your own '
              'server, for example your PC on the same Wi-Fi (http://192.168.1.20:8000).',
              style: SentinelStyle.muted,
            ),
            const SizedBox(height: 14),
            Container(
              padding: const EdgeInsets.fromLTRB(12, 4, 4, 4),
              decoration: BoxDecoration(
                color: SentinelStyle.bg,
                borderRadius: BorderRadius.circular(12),
                border: Border.all(
                  color: widget.vm.automaticServer
                      ? SentinelStyle.green
                      : SentinelStyle.border,
                ),
              ),
              child: Row(
                children: [
                  Icon(
                    Icons.auto_awesome_rounded,
                    size: 18,
                    color: widget.vm.automaticServer
                        ? SentinelStyle.green
                        : SentinelStyle.textDim,
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      widget.vm.automaticServer
                          ? 'Automatic (in use)'
                          : 'Automatic',
                      style: SentinelStyle.body.copyWith(
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  TextButton(
                    key: const ValueKey('server-automatic'),
                    onPressed: () {
                      Navigator.of(context).pop();
                      widget.vm.resetBaseUrl();
                    },
                    child: Text(
                      widget.vm.automaticServer ? 'Reconnect' : 'Use automatic',
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 16),
            TextField(
              controller: _c,
              autofocus: false,
              keyboardType: TextInputType.url,
              autocorrect: false,
              style: SentinelStyle.body,
              cursorColor: AppColors.red,
              onSubmitted: (_) => _save(),
              decoration: InputDecoration(
                labelText: 'Server URL',
                labelStyle: SentinelStyle.muted,
                errorText: _error,
                filled: true,
                fillColor: SentinelStyle.bg,
                prefixIcon: const Icon(
                  Icons.link_rounded,
                  color: SentinelStyle.textDim,
                ),
                enabledBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: SentinelStyle.border),
                ),
                focusedBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(
                    color: SentinelStyle.blue,
                    width: 1.5,
                  ),
                ),
                errorBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(color: SentinelStyle.red),
                ),
                focusedErrorBorder: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(12),
                  borderSide: const BorderSide(
                    color: SentinelStyle.red,
                    width: 1.5,
                  ),
                ),
              ),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final (label, url) in presets)
                  ActionChip(
                    backgroundColor: SentinelStyle.cardRaised,
                    side: const BorderSide(color: SentinelStyle.border),
                    label: Text(
                      '$label · ${url.replaceFirst('http://', '')}',
                      style: const TextStyle(
                        fontFamily: AppText.body,
                        fontSize: 12.5,
                        color: SentinelStyle.text,
                      ),
                    ),
                    onPressed: () => setState(() {
                      _c.text = url;
                      _error = null;
                    }),
                  ),
              ],
            ),
            const SizedBox(height: 20),
            CsButton(
              label: 'Save and test connection',
              variant: CsButtonVariant.gradient,
              expand: true,
              radius: 12,
              fontSize: 15,
              padding: const EdgeInsets.symmetric(vertical: 13),
              onPressed: _save,
            ),
          ],
        ),
      ),
    );
  }
}
