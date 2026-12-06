import 'dart:io';
import 'dart:typed_data';

/// Puts a picture on the Windows clipboard, so it can be pasted (Ctrl+V) into an AI chat.
/// Uses the PowerShell that comes with Windows; returns false elsewhere or when it fails.
Future<bool> copyImageToClipboard(Uint8List png) async {
  if (!Platform.isWindows) return false;
  try {
    final dir = await Directory.systemTemp.createTemp('docanalyzer_');
    final f = File('${dir.path}${Platform.pathSeparator}page.png');
    await f.writeAsBytes(png, flush: true);
    final path = f.path.replaceAll("'", "''");
    final r = await Process.run('powershell', [
      '-NoProfile', '-STA', '-Command',
      'Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; '
          "\$img = [System.Drawing.Image]::FromFile('$path'); [System.Windows.Forms.Clipboard]::SetImage(\$img); "
          '\$img.Dispose()',
    ]);
    try {
      await dir.delete(recursive: true);
    } catch (_) {}
    return r.exitCode == 0;
  } catch (_) {
    return false;
  }
}
