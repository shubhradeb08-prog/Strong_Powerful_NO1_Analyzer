import 'dart:io';

/// Windows actions on files in other programs' folders. None of them write into those folders.

/// Opens the file in the program Windows uses for it (often the program it belongs to).
Future<bool> openWithDefault(String path) async {
  try {
    if (Platform.isWindows) {
      await Process.start('explorer.exe', [path]);
    } else if (Platform.isMacOS) {
      await Process.start('open', [path]);
    } else {
      await Process.start('xdg-open', [path]);
    }
    return true;
  } catch (_) {
    return false;
  }
}

/// Opens Explorer with the file selected.
Future<bool> showInFolder(String path) async {
  try {
    if (!Platform.isWindows) return await openWithDefault(File(path).parent.path);
    await Process.start('explorer.exe', ['/select,', path]);
    return true;
  } catch (_) {
    return false;
  }
}

/// Starts a program (for example Loan Suite or My Vault) so a file is changed there, under its own rules.
Future<bool> launchProgram(String exe) async {
  try {
    await Process.start(exe, const [], mode: ProcessStartMode.detached);
    return true;
  } catch (_) {
    return false;
  }
}

/// Puts the file itself on the clipboard, so Ctrl+V attaches it in WhatsApp, Gmail, Outlook or a folder.
Future<bool> copyFileToClipboard(String path) async {
  if (!Platform.isWindows) return false;
  try {
    final p = path.replaceAll("'", "''");
    final r = await Process.run('powershell', ['-NoProfile', '-STA', '-Command', "Set-Clipboard -LiteralPath '$p'"]);
    return r.exitCode == 0;
  } catch (_) {
    return false;
  }
}
