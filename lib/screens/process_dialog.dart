import 'dart:async';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../models/document_result.dart';
import '../services/api_client.dart';
import '../utils/format.dart';

/// Uploads a file to the local service and shows progress with stage names
/// and a Cancel button. Returns the document id, or null on failure.
Future<String?> runProcessing(BuildContext context, ApiClient api, String filename, Uint8List bytes) async {
  final String docId, jobId;
  try {
    (docId, jobId) = await api.upload(filename, bytes);
  } on ApiException catch (e) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
    return null;
  }
  if (!context.mounted) return null;
  return watchJobDialog(context, api, docId, jobId, title: filename);
}

Future<String?> watchJobDialog(BuildContext context, ApiClient api, String docId, String jobId,
    {required String title}) {
  return showDialog<String>(
    context: context,
    barrierDismissible: false,
    builder: (_) => _ProgressDialog(api: api, docId: docId, jobId: jobId, title: title),
  );
}

class _ProgressDialog extends StatefulWidget {
  const _ProgressDialog({required this.api, required this.docId, required this.jobId, required this.title});
  final ApiClient api;
  final String docId, jobId, title;

  @override
  State<_ProgressDialog> createState() => _ProgressDialogState();
}

class _ProgressDialogState extends State<_ProgressDialog> {
  Job? _job;
  String? _error;
  StreamSubscription<Job>? _sub;

  @override
  void initState() {
    super.initState();
    _sub = widget.api.watchJob(widget.jobId).listen((j) {
      setState(() => _job = j);
      if (j.finished && mounted) Navigator.of(context).pop(widget.docId);
    }, onError: (Object e) => setState(() => _error = e.toString()));
  }

  @override
  void dispose() {
    _sub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final j = _job;
    return AlertDialog(
      title: Text('Analysing ${widget.title}'),
      content: SizedBox(
        width: 420,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          LinearProgressIndicator(value: j == null ? null : j.progress / 100),
          const SizedBox(height: 12),
          Text(_error ?? (j == null ? 'Starting...' : '${stageNames[j.stage] ?? j.stage} (${j.progress.toStringAsFixed(0)}%)')),
          if (j?.stage == 'recognition')
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text('Reading text can take a while on a computer without a graphics card.'),
            ),
        ]),
      ),
      actions: [
        if (_error != null)
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Close'))
        else
          TextButton(
            onPressed: () async {
              await widget.api.cancel(widget.jobId);
            },
            child: const Text('Cancel'),
          ),
      ],
    );
  }
}
