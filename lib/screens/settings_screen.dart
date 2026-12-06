import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import 'package:flutter/services.dart';

import '../services/api_client.dart';
import '../services/problem_report.dart';
import '../services/updates.dart';
import 'home_screen.dart' show downloadUpdate;
import '../widgets/folder_import.dart';
import '../widgets/gemini_key_card.dart';

class SettingsScreen extends StatefulWidget {
  const SettingsScreen({super.key, required this.state, this.embedded = false});
  final AppState state;

  /// True when shown as a tab of the main window (no back arrow).
  final bool embedded;

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  late final _url = TextEditingController(text: widget.state.api.baseUrl);

  @override
  void dispose() {
    _url.dispose();
    super.dispose();
  }

  Future<void> _deleteAll() async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Delete all stored documents?'),
        content: const Text('This removes every original, page image and result kept by the analysis service. '
            'Files you exported are not touched. This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Delete all')),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      final n = await widget.state.api.deleteAll();
      await widget.state.refresh();
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('Deleted $n document(s).')));
    } on ApiException catch (e) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = widget.state;
    return Scaffold(
      appBar: AppBar(title: const Text('Settings'), automaticallyImplyLeading: !widget.embedded),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        Text('Analysis service address', style: Theme.of(context).textTheme.titleSmall),
        const SizedBox(height: 8),
        Row(children: [
          Expanded(child: TextField(controller: _url, decoration: const InputDecoration(border: OutlineInputBorder()))),
          const SizedBox(width: 8),
          FilledButton(
            onPressed: () async {
              await s.setServiceUrl(_url.text);
              if (mounted) setState(() {});
            },
            child: const Text('Connect'),
          ),
        ]),
        const Padding(
          padding: EdgeInsets.only(top: 6),
          child: Text('Normally http://127.0.0.1:8765 (the service on this computer).'),
        ),
        const Divider(height: 32),
        Text('Text readers', style: Theme.of(context).textTheme.titleSmall),
        for (final p in s.providers)
          ListTile(
            leading: Icon(p.isCloud ? Icons.cloud_outlined : Icons.computer),
            title: Text(p.name),
            subtitle: Text('${p.configured ? 'Ready' : 'Not set up'} · ${p.message}\n${p.retention}'),
            isThreeLine: true,
          ),
        const SizedBox(height: 12),
        if (s.serviceOnline == true) GeminiKeyCard(state: s),
        if (s.serviceOnline == true) ...[const Divider(height: 32), _DateFormatTile(api: s.api)],
        const Divider(height: 32),
        const FoldersCard(),
        const Divider(height: 32),
        _VersionTile(state: s),
        ListTile(
          leading: const Icon(Icons.bug_report_outlined),
          title: const Text('Copy problem report'),
          subtitle: const Text('Copies versions, reader status and the service log (no document text, no keys) '
              'so you can paste it into a message.'),
          onTap: () => copyProblemReport(context, s),
        ),
        ListTile(
          leading: const Icon(Icons.delete_forever_outlined),
          title: const Text('Delete all stored documents'),
          subtitle: const Text('Removes originals, page images and results from the service storage.'),
          onTap: _deleteAll,
        ),
      ]),
    );
  }
}

/// How dates are written in fields, exports, bank forms, Excel and file names.
class _DateFormatTile extends StatefulWidget {
  const _DateFormatTile({required this.api});
  final ApiClient api;
  @override
  State<_DateFormatTile> createState() => _DateFormatTileState();
}

class _DateFormatTileState extends State<_DateFormatTile> {
  String? _f;
  List<String> _choices = const [];

  @override
  void initState() {
    super.initState();
    widget.api.dateFormat().then((v) {
      if (mounted) {
        setState(() {
          _f = v.$1;
          _choices = v.$2;
        });
      }
    }).catchError((_) {});
  }

  static String _example(String f) => f
      .replaceAll('dd', '31')
      .replaceAll('mm', '12')
      .replaceAll('yyyy', '2026');

  @override
  Widget build(BuildContext context) {
    if (_f == null) return const SizedBox.shrink();
    return ListTile(
      key: const Key('dateFormatTile'),
      contentPadding: EdgeInsets.zero,
      leading: const Icon(Icons.event_rounded),
      title: const Text('Date format'),
      subtitle: const Text('Used for dates in fields, exports, filled bank forms, Excel and file names '
          '(file names use "-" instead of "/"). Dates on documents are read day first, in any style.'),
      isThreeLine: true,
      trailing: DropdownButton<String>(
        value: _f,
        items: [
          for (final c in _choices)
            DropdownMenuItem(value: c, child: Text('${c.toUpperCase()}  (${_example(c)})')),
        ],
        onChanged: (v) async {
          if (v == null) return;
          try {
            await widget.api.setDateFormat(v);
            setState(() => _f = v);
          } on ApiException catch (e) {
            if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.message)));
          }
        },
      ),
    );
  }
}

class _VersionTile extends StatefulWidget {
  const _VersionTile({required this.state});
  final AppState state;
  @override
  State<_VersionTile> createState() => _VersionTileState();
}

class _VersionTileState extends State<_VersionTile> {
  bool _checking = false;

  Future<void> _check() async {
    setState(() => _checking = true);
    final u = await widget.state.checkUpdates();
    if (!mounted) return;
    setState(() => _checking = false);
    final m = ScaffoldMessenger.of(context);
    if (u == null) {
      m.showSnackBar(const SnackBar(content: Text('Could not reach GitHub to check. Is the internet on?')));
    } else if (!u.isNewer) {
      m.showSnackBar(SnackBar(content: Text('You have the newest version ($appVersion).')));
    }
  }

  @override
  Widget build(BuildContext context) {
    final u = widget.state.update;
    final svc = widget.state.api.serviceVersion;
    return ListTile(
      key: const Key('versionTile'),
      leading: const Icon(Icons.verified_outlined),
      title: Text('Version $appVersion'),
      subtitle: Text([
        'Analysis service: ${svc ?? 'not connected'}.',
        if (u != null) u.isNewer ? 'Newer version ${u.latest} is ready.' : 'This is the newest version.',
      ].join(' ')),
      trailing: Wrap(spacing: 8, children: [
        if (u?.isNewer == true)
          FilledButton.icon(
              onPressed: () => downloadUpdate(context, u),
              icon: const Icon(Icons.download_rounded),
              label: Text('Download ${u!.latest}')),
        OutlinedButton(
            onPressed: _checking ? null : _check, child: Text(_checking ? 'Checking...' : 'Check for updates')),
      ]),
    );
  }
}

/// Builds the problem report, copies it, and confirms.
Future<void> copyProblemReport(BuildContext context, AppState s) async {
  final messenger = ScaffoldMessenger.of(context);
  final text = await buildProblemReport(s.api, s.launcher);
  await Clipboard.setData(ClipboardData(text: text));
  messenger.showSnackBar(const SnackBar(content: Text('Problem report copied. Paste it into your message.')));
}
