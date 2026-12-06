import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../services/api_client.dart';

const aiStudioKeyUrl = 'https://aistudio.google.com/apikey';

/// Settings card to add, test or remove the optional Gemini key without editing files.
class GeminiKeyCard extends StatefulWidget {
  const GeminiKeyCard({super.key, required this.state});
  final AppState state;

  @override
  State<GeminiKeyCard> createState() => _GeminiKeyCardState();
}

class _GeminiKeyCardState extends State<GeminiKeyCard> {
  final _key = TextEditingController();
  CloudSettings? _cloud;
  bool _busy = false, _show = false;
  String? _note;
  bool _noteOk = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _key.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final c = await widget.state.api.cloudSettings();
      if (mounted) setState(() => _cloud = c);
    } on ApiException catch (e) {
      if (mounted) setState(() => _note = e.message);
    }
  }

  Future<void> _run(Future<void> Function() f) async {
    setState(() {
      _busy = true;
      _note = null;
    });
    try {
      await f();
    } on ApiException catch (e) {
      _note = e.message;
      _noteOk = false;
    }
    await widget.state.refresh();
    await _load();
    if (mounted) setState(() => _busy = false);
  }

  Future<void> _save() => _run(() async {
        final (verified, message) = await widget.state.api.setGeminiKey(_key.text);
        _key.clear();
        _noteOk = verified;
        _note = verified
            ? 'Saved. Google accepted the key. A "Cloud check" button now appears on documents.'
            : 'Saved, but Google did not confirm the key yet ($message). Check that you copied the whole key '
                'and that this computer is online.';
      });

  Future<void> _remove() => _run(() async {
        await widget.state.api.removeGeminiKey();
        _noteOk = true;
        _note = 'Key removed. Nothing will be sent to Gemini.';
      });

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final c = _cloud;
    final isSet = c?.geminiKeySet == true;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            const Icon(Icons.cloud_outlined),
            const SizedBox(width: 8),
            Expanded(child: Text('Gemini cloud second opinion (optional, free)', style: t.textTheme.titleMedium)),
            Chip(label: Text(isSet ? 'On' : 'Off')),
          ]),
          const SizedBox(height: 8),
          const Text('Gemini can re-read unclear parts of a page. It is used only when you press "Cloud check" '
              'on a document and agree. Without a key, everything stays on this computer.'),
          const SizedBox(height: 12),
          Text('How to get a free key (no card needed):', style: t.textTheme.titleSmall),
          const SizedBox(height: 4),
          Row(children: [
            const Expanded(child: Text('1. Open $aiStudioKeyUrl in your browser and sign in with Google.')),
            TextButton.icon(
              onPressed: () {
                Clipboard.setData(const ClipboardData(text: aiStudioKeyUrl));
                ScaffoldMessenger.of(context)
                    .showSnackBar(const SnackBar(content: Text('Link copied. Paste it in your browser.')));
              },
              icon: const Icon(Icons.copy, size: 18),
              label: const Text('Copy link'),
            ),
          ]),
          const Text('2. Click "Create API key", then copy the key (it starts with AIza).'),
          const Text('3. Paste it below and press Save.'),
          const SizedBox(height: 12),
          if (c != null && !c.editable)
            const Text('This service was started from the source code: put GEMINI_API_KEY in its .env file '
                'and restart run_service.bat.')
          else
            Row(children: [
              Expanded(
                child: TextField(
                  controller: _key,
                  obscureText: !_show,
                  enabled: !_busy,
                  decoration: InputDecoration(
                    border: const OutlineInputBorder(),
                    labelText: isSet ? 'Replace key (a key is saved)' : 'Paste your Gemini API key',
                    suffixIcon: IconButton(
                      tooltip: _show ? 'Hide' : 'Show',
                      icon: Icon(_show ? Icons.visibility_off : Icons.visibility),
                      onPressed: () => setState(() => _show = !_show),
                    ),
                  ),
                  onSubmitted: (_) => _save(),
                ),
              ),
              const SizedBox(width: 8),
              FilledButton(onPressed: _busy ? null : _save, child: const Text('Save')),
              if (isSet) ...[
                const SizedBox(width: 8),
                OutlinedButton(onPressed: _busy ? null : _remove, child: const Text('Remove')),
              ],
            ]),
          if (_busy) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
          if (_note != null)
            Padding(
              padding: const EdgeInsets.only(top: 8),
              child: Text(_note!, style: TextStyle(color: _noteOk ? const Color(0xFF2E7D32) : t.colorScheme.error)),
            ),
          const SizedBox(height: 8),
          Text('The key is saved only on this computer${c?.settingsFile != null ? ' (${c!.settingsFile})' : ''}. '
              'On the free tier Google may use what you send to improve its products, so do not use '
              'Cloud check for confidential customer documents.',
              style: t.textTheme.bodySmall),
        ]),
      ),
    );
  }
}
