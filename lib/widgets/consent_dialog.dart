import 'package:material_ui/material_ui.dart';

import '../models/document_result.dart';

/// Shown before any document part can leave the computer. Returns true only
/// when the user ticks the box and presses "Send".
Future<bool> confirmCloudUpload(BuildContext context, ProviderInfo p) async {
  var agreed = false;
  final ok = await showDialog<bool>(
    context: context,
    builder: (context) => StatefulBuilder(builder: (context, setState) {
      return AlertDialog(
        icon: const Icon(Icons.cloud_upload_outlined),
        title: const Text('Send unclear parts to the cloud?'),
        content: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 480),
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            _row('Service', p.name),
            _row('Destination', p.destination),
            _row('What is sent', 'Only image crops of the parts the local reader was unsure about.'),
            _row('Data handling', p.retention),
            const SizedBox(height: 12),
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              value: agreed,
              onChanged: (v) => setState(() => agreed = v ?? false),
              title: const Text('I understand and want to send this document\'s unclear parts.'),
            ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Keep on this computer')),
          FilledButton(onPressed: agreed ? () => Navigator.pop(context, true) : null, child: const Text('Send')),
        ],
      );
    }),
  );
  return ok == true;
}

Widget _row(String k, String v) => Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        SizedBox(width: 110, child: Text(k, style: const TextStyle(fontWeight: FontWeight.w600))),
        Expanded(child: Text(v)),
      ]),
    );
