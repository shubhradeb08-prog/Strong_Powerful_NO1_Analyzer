import 'dart:async';
import 'dart:typed_data';

import 'package:material_ui/material_ui.dart';

import '../services/api_client.dart';

/// One slider of the Adjust panel. [key] is the setting name the service expects.
class AdjustSetting {
  const AdjustSetting(this.key, this.label, this.min, this.max, this.neutral, {this.help, this.whole = false});
  final String key, label;
  final double min, max, neutral;
  final String? help;
  final bool whole;
}

const adjustSettings = [
  AdjustSetting('brightness', 'Brightness', -100, 100, 0),
  AdjustSetting('contrast', 'Contrast', -100, 100, 0),
  AdjustSetting('gamma', 'Mid-tones (gamma)', 0.2, 3, 1, help: 'Above 1 lightens dark ink areas'),
  AdjustSetting('black_level', 'Black point', 0, 254, 0, whole: true, help: 'Greys darker than this become black'),
  AdjustSetting('white_level', 'White point', 1, 255, 255, whole: true, help: 'Greys lighter than this become white'),
  AdjustSetting('saturation', 'Saturation', -100, 100, 0),
  AdjustSetting('hue', 'Hue', -180, 180, 0),
  AdjustSetting('sharpen', 'Sharpness', 0, 100, 0),
  AdjustSetting('denoise', 'Noise removal', 0, 100, 0),
  AdjustSetting('upscale', 'Resolution for reading', 1, 3, 1, help: 'Enlarges the page before reading (not shown in the preview)'),
];

/// Ready-made starting points. They only set sliders; the user sees the result before applying.
const adjustPresets = <String, Map<String, dynamic>>{
  'Faded photocopy': {'black_level': 60, 'white_level': 200, 'contrast': 20, 'sharpen': 30, 'grayscale': true},
  'Blurry photo': {'sharpen': 60, 'denoise': 20, 'upscale': 2.0},
  'Dark photo': {'brightness': 25, 'gamma': 1.5},
  'Black and white': {'threshold': 150},
};

/// Full-screen editor: live preview of the page with the chosen settings.
/// Returns the settings when the user presses "Apply and re-read", else null.
Future<Map<String, dynamic>?> showAdjustPanel(BuildContext context, ApiClient api, String docId, int page) {
  return showDialog<Map<String, dynamic>>(
    context: context,
    builder: (_) => Dialog.fullscreen(child: AdjustPanel(api: api, docId: docId, page: page)),
  );
}

class AdjustPanel extends StatefulWidget {
  const AdjustPanel({super.key, required this.api, required this.docId, required this.page});
  final ApiClient api;
  final String docId;
  final int page;

  @override
  State<AdjustPanel> createState() => AdjustPanelState();
}

class AdjustPanelState extends State<AdjustPanel> {
  final Map<String, double> values = {for (final s in adjustSettings) s.key: s.neutral};
  bool grayscale = false, auto = false, blackWhite = false;
  double threshold = 150;
  Uint8List? _preview;
  String? _error;
  bool _busy = false;
  Timer? _debounce;
  int _seq = 0;
  bool _showOriginal = false;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  @override
  void dispose() {
    _debounce?.cancel();
    super.dispose();
  }

  /// Only the settings that differ from neutral, in the form the service expects.
  Map<String, dynamic> get settings => {
        for (final s in adjustSettings)
          if (values[s.key] != s.neutral) s.key: s.whole ? values[s.key]!.round() : _round(values[s.key]!),
        if (grayscale) 'grayscale': true,
        if (auto) 'auto': true,
        if (blackWhite) 'threshold': threshold.round(),
      };

  static double _round(double v) => (v * 100).roundToDouble() / 100;

  bool get isNeutral => settings.isEmpty;

  void _changed() {
    setState(() {});
    _debounce?.cancel();
    _debounce = Timer(const Duration(milliseconds: 250), _refresh);
  }

  Future<void> _refresh() async {
    final seq = ++_seq;
    setState(() => _busy = true);
    try {
      final png = await widget.api.previewPage(widget.docId, widget.page, _showOriginal ? {} : settings);
      if (!mounted || seq != _seq) return;
      setState(() {
        _preview = png;
        _error = null;
      });
    } on ApiException catch (e) {
      if (mounted && seq == _seq) setState(() => _error = e.message);
    } finally {
      if (mounted && seq == _seq) setState(() => _busy = false);
    }
  }

  void reset() {
    for (final s in adjustSettings) {
      values[s.key] = s.neutral;
    }
    grayscale = auto = blackWhite = false;
    threshold = 150;
    _changed();
  }

  void applyPreset(Map<String, dynamic> p) {
    reset();
    p.forEach((k, v) {
      if (k == 'grayscale') {
        grayscale = v == true;
      } else if (k == 'threshold') {
        blackWhite = true;
        threshold = (v as num).toDouble();
      } else if (values.containsKey(k)) {
        values[k] = (v as num).toDouble();
      }
    });
    _changed();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final controls = ListView(padding: const EdgeInsets.fromLTRB(16, 8, 16, 16), children: [
      Text('Automatic cleaning already runs on every page. Use these controls when a line is still read wrongly, '
          'check the preview, then re-read.', style: theme.textTheme.bodySmall),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final e in adjustPresets.entries)
          ActionChip(label: Text(e.key), onPressed: () => applyPreset(e.value)),
      ]),
      const SizedBox(height: 8),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('Auto: even out light and levels first'),
        value: auto,
        onChanged: (v) {
          auto = v;
          _changed();
        },
      ),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('Greyscale'),
        value: grayscale,
        onChanged: (v) {
          grayscale = v;
          _changed();
        },
      ),
      SwitchListTile(
        contentPadding: EdgeInsets.zero,
        title: const Text('Pure black and white'),
        value: blackWhite,
        onChanged: (v) {
          blackWhite = v;
          _changed();
        },
      ),
      if (blackWhite) _slider('Black/white cut-off', threshold, 0, 255, (v) => threshold = v, whole: true),
      const Divider(),
      for (final s in adjustSettings)
        _slider(s.label, values[s.key]!, s.min, s.max, (v) => values[s.key] = v, whole: s.whole, help: s.help),
    ]);
    final preview = Container(
      color: theme.colorScheme.surfaceContainerHighest,
      padding: const EdgeInsets.all(12),
      child: Stack(children: [
        Positioned.fill(
          child: _preview == null
              ? Center(child: _error != null ? Text(_error!) : const CircularProgressIndicator())
              : InteractiveViewer(maxScale: 6, child: Center(child: Image.memory(_preview!, gaplessPlayback: true))),
        ),
        if (_busy && _preview != null) const Positioned(top: 0, left: 0, right: 0, child: LinearProgressIndicator()),
        if (_error != null && _preview != null)
          Positioned(bottom: 8, left: 8, child: Chip(label: Text(_error!))),
      ]),
    );
    return Scaffold(
      appBar: AppBar(
        leading: IconButton(icon: const Icon(Icons.close), tooltip: 'Close', onPressed: () => Navigator.pop(context)),
        title: Text('Adjust page ${widget.page + 1}'),
        actions: [
          Listener(
            onPointerDown: (_) {
              _showOriginal = true;
              _refresh();
            },
            onPointerUp: (_) {
              _showOriginal = false;
              _refresh();
            },
            child: TextButton.icon(onPressed: () {}, icon: const Icon(Icons.compare), label: const Text('Hold to compare')),
          ),
          TextButton(onPressed: isNeutral ? null : reset, child: const Text('Reset')),
          const SizedBox(width: 8),
          FilledButton.icon(
            key: const Key('applyAdjust'),
            onPressed: isNeutral ? null : () => Navigator.pop(context, settings),
            icon: const Icon(Icons.auto_fix_high),
            label: const Text('Apply and re-read'),
          ),
          const SizedBox(width: 12),
        ],
      ),
      body: LayoutBuilder(builder: (context, c) {
        if (c.maxWidth >= 860) {
          return Row(children: [
            Expanded(child: preview),
            const VerticalDivider(width: 1),
            SizedBox(width: 380, child: controls),
          ]);
        }
        return Column(children: [
          Expanded(flex: 3, child: preview),
          const Divider(height: 1),
          Expanded(flex: 2, child: controls),
        ]);
      }),
    );
  }

  Widget _slider(String label, double value, double min, double max, ValueChanged<double> set,
      {bool whole = false, String? help}) {
    final shown = whole ? value.round().toString() : value.toStringAsFixed(max <= 3 ? 2 : 0);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Row(children: [
        Expanded(child: Text(label)),
        Text(shown, style: const TextStyle(fontFeatures: [FontFeature.tabularFigures()])),
      ]),
      if (help != null) Text(help, style: Theme.of(context).textTheme.bodySmall),
      Slider(
        value: value.clamp(min, max),
        min: min,
        max: max,
        divisions: whole ? (max - min).round() : (max <= 3 ? ((max - min) * 20).round() : (max - min).round()),
        label: shown,
        onChanged: (v) {
          set(v);
          _changed();
        },
      ),
    ]);
  }
}
