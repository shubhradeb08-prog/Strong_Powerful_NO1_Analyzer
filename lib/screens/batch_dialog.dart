import 'dart:async';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../models/document_result.dart';
import '../services/api_client.dart';
import '../theme/app_theme.dart';
import '../utils/format.dart';

typedef PendingFile = ({String name, Uint8List bytes});

/// Analyses several files one after another and shows each file's progress.
/// Returns the ids of the documents that finished.
Future<List<String>> runBatch(BuildContext context, ApiClient api, List<PendingFile> files) async {
  final done = await showDialog<List<String>>(
    context: context,
    barrierDismissible: false,
    builder: (_) => _BatchDialog(api: api, files: files),
  );
  return done ?? const [];
}

class _Item {
  _Item(this.file);
  final PendingFile file;
  String? docId, jobId, error;
  Job? job;
}

class _BatchDialog extends StatefulWidget {
  const _BatchDialog({required this.api, required this.files});
  final ApiClient api;
  final List<PendingFile> files;

  @override
  State<_BatchDialog> createState() => _BatchDialogState();
}

class _BatchDialogState extends State<_BatchDialog> {
  late final _items = [for (final f in widget.files) _Item(f)];
  bool _cancelled = false, _finished = false;
  _Item? _current;

  @override
  void initState() {
    super.initState();
    _run();
  }

  Future<void> _run() async {
    for (final it in _items) {
      if (_cancelled || !mounted) break;
      setState(() => _current = it);
      try {
        final (docId, jobId) = await widget.api.upload(it.file.name, it.file.bytes);
        it.docId = docId;
        it.jobId = jobId;
        await for (final j in widget.api.watchJob(jobId, every: const Duration(milliseconds: 800))) {
          if (!mounted) return;
          setState(() => it.job = j);
          if (j.finished) break;
        }
      } on ApiException catch (e) {
        it.error = e.message;
      }
      if (mounted) setState(() {});
    }
    if (mounted) setState(() => _finished = true);
  }

  int get _ok => _items.where((i) => i.job?.status == 'completed' || i.job?.status == 'partial').length;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final total = _items.length;
    final finishedCount = _items.where((i) => i.error != null || (i.job?.finished ?? false)).length;
    return AlertDialog(
      title: Text(_finished ? 'Finished: $_ok of $total read' : 'Analysing $total documents'),
      content: SizedBox(
        width: 560,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          LinearProgressIndicator(value: total == 0 ? 0 : finishedCount / total, minHeight: 6,
              borderRadius: BorderRadius.circular(4)),
          const SizedBox(height: 12),
          ConstrainedBox(
            constraints: const BoxConstraints(maxHeight: 380),
            child: ListView(shrinkWrap: true, children: [
              for (final it in _items)
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: _icon(it),
                  title: Text(it.file.name, maxLines: 1, overflow: TextOverflow.ellipsis),
                  subtitle: Text(_line(it), maxLines: 2, overflow: TextOverflow.ellipsis,
                      style: TextStyle(color: it.error != null ? t.colorScheme.error : null)),
                ),
            ]),
          ),
        ]),
      ),
      actions: [
        if (!_finished)
          TextButton(
            onPressed: () async {
              setState(() => _cancelled = true);
              final j = _current?.jobId;
              if (j != null) await widget.api.cancel(j);
            },
            child: Text(_cancelled ? 'Stopping...' : 'Stop'),
          ),
        if (_finished)
          FilledButton(
            onPressed: () => Navigator.pop(context, [
              for (final i in _items)
                if (i.docId != null && (i.job?.status == 'completed' || i.job?.status == 'partial')) i.docId!
            ]),
            child: const Text('Done'),
          ),
      ],
    );
  }

  Widget _icon(_Item it) {
    if (it.error != null || it.job?.status == 'failed') return const Icon(Icons.error_outline, color: Brand.red);
    if (it.job?.status == 'cancelled') return const Icon(Icons.block, color: Brand.slate);
    if (it.job?.finished ?? false) return const Icon(Icons.check_circle, color: Brand.green);
    if (identical(it, _current)) {
      return const SizedBox(width: 22, height: 22, child: CircularProgressIndicator(strokeWidth: 2.5));
    }
    return const Icon(Icons.schedule, color: Brand.slate);
  }

  String _line(_Item it) {
    if (it.error != null) return it.error!;
    final j = it.job;
    if (j == null) return identical(it, _current) ? 'Uploading...' : (_cancelled ? 'Skipped' : 'Waiting');
    if (j.finished) return j.status == 'completed' ? 'Done' : _capital(j.status);
    return '${stageNames[j.stage] ?? j.stage} · ${j.progress.toStringAsFixed(0)}%';
  }
}

String _capital(String s) => s.isEmpty ? s : s[0].toUpperCase() + s.substring(1);

