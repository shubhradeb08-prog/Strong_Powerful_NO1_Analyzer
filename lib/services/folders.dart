import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

/// Folders on this computer the app works with:
/// - the Google Drive folder (Google Drive for desktop, signed in with the person's own Google account):
///   outputs are saved into "Document Analyzer" inside it and Drive uploads them; files there can be imported;
/// - linked folders (for example the folders of other programs): read only. Files are copied from there into
///   the app; nothing in a linked folder is ever written, moved or deleted.
class FolderSettings {
  FolderSettings({this.driveFolder, List<String>? linked}) : linked = linked ?? [];
  String? driveFolder;
  final List<String> linked;

  static File? _file() {
    final base = Platform.environment['LOCALAPPDATA'] ?? Platform.environment['HOME'];
    if (base == null) return null;
    return File('$base${Platform.pathSeparator}DocAnalyzer${Platform.pathSeparator}app_folders.json');
  }

  static Future<FolderSettings> load() async {
    try {
      final f = _file();
      if (f != null && await f.exists()) {
        final j = jsonDecode(await f.readAsString()) as Map<String, dynamic>;
        return FolderSettings(
          driveFolder: j['drive_folder'] as String?,
          linked: [for (final x in (j['linked'] as List? ?? const [])) x.toString()],
        );
      }
    } catch (_) {}
    return FolderSettings();
  }

  Future<void> save() async {
    final f = _file();
    if (f == null) return;
    await f.parent.create(recursive: true);
    final tmp = File('${f.path}.tmp');
    await tmp.writeAsString(jsonEncode({'drive_folder': driveFolder, 'linked': linked}));
    await tmp.rename(f.path);
  }

  /// The Drive folder chosen in Settings, else the one Google Drive for desktop made, if any.
  String? get drive => driveFolder ?? detectDriveFolder();
}

/// Finds the "My Drive" folder of Google Drive for desktop (a drive letter such as G:, or a folder in the
/// user's profile). Returns null when Google Drive for desktop is not installed or not signed in.
String? detectDriveFolder() {
  final cands = <String>[];
  if (Platform.isWindows) {
    for (final l in 'GHIJKLMNOPQRSTUVWXYZDEF'.split('')) {
      cands
        ..add('$l:\\My Drive')
        ..add('$l:\\আমার ড্রাইভ');
    }
    final home = Platform.environment['USERPROFILE'];
    if (home != null) {
      cands
        ..add('$home\\My Drive')
        ..add('$home\\Google Drive\\My Drive')
        ..add('$home\\Google Drive');
    }
  } else {
    final home = Platform.environment['HOME'];
    if (home != null) cands.addAll(['$home/Google Drive/My Drive', '$home/My Drive']);
  }
  for (final c in cands) {
    try {
      if (Directory(c).existsSync()) return c;
    } catch (_) {}
  }
  return null;
}

const appFolderName = 'Document Analyzer';

/// Saves [bytes] as a new file in `<Drive>/Document Analyzer/[sub]`. An existing file is never replaced:
/// "name (2).ext" is used instead. Returns the path written.
Future<String> saveIntoFolder(String root, String name, Uint8List bytes, {String sub = ''}) async {
  final sep = Platform.pathSeparator;
  final safe = name.replaceAll(RegExp(r'[<>:"/\\|?*\x00-\x1f]'), '-').trim();
  var dir = '$root$sep$appFolderName';
  if (sub.isNotEmpty) dir += '$sep${sub.replaceAll(RegExp(r'[<>:"/\\|?*\x00-\x1f]'), '-')}';
  await Directory(dir).create(recursive: true);
  final dot = safe.lastIndexOf('.');
  final stem = dot > 0 ? safe.substring(0, dot) : safe;
  final ext = dot > 0 ? safe.substring(dot) : '';
  for (var n = 1; n < 1000; n++) {
    final f = File('$dir$sep${n == 1 ? safe : '$stem ($n)$ext'}');
    if (await f.exists()) continue;
    try {
      await f.create(exclusive: true); // fails if the name was taken meanwhile: nothing is replaced
    } on FileSystemException {
      continue;
    }
    await f.writeAsBytes(bytes, flush: true);
    return f.path;
  }
  throw const FileSystemException('Could not find a free file name');
}

class FolderFile {
  FolderFile(this.path, this.name, this.size, this.modified, this.folder);
  final String path, name, folder;
  final int size;
  final DateTime modified;
}

/// Kinds of files shown in the Folders work space (papers, not program data).
const workExtensions = {
  'pdf', 'docx', 'doc', 'xlsx', 'xls', 'csv', 'txt', 'rtf', 'odt', 'ods', 'pptx', 'jpg', 'jpeg', 'png', 'tif',
  'tiff', 'bmp', 'webp', 'gif', 'zip',
};

/// Program cache folders (Electron and similar) that hold no papers.
const _skipDirs = {
  'cache', 'code cache', 'gpucache', 'dawncache', 'blob_storage', 'indexeddb', 'local storage', 'session storage',
  'service worker', 'crashpad', 'logs', 'node_modules', 'shared dictionary', 'webstorage', 'dawngraphitecache',
  'dawnwebgpucache', 'grshadercache', 'shadercache', 'network',
};

const importExtensions = {'pdf', 'docx', 'jpg', 'jpeg', 'png', 'tif', 'tiff', 'bmp', 'webp'};

/// Files that could be imported from [folder] (and its subfolders, four levels down). Only reads.
List<FolderFile> listImportable(String folder, {int maxFiles = 500, bool allTypes = false}) {
  final out = <FolderFile>[];
  void walk(Directory d, int depth) {
    List<FileSystemEntity> items;
    try {
      items = d.listSync(followLinks: false);
    } catch (_) {
      return;
    }
    for (final e in items) {
      if (out.length >= maxFiles) return;
      if (e is File) {
        final name = e.uri.pathSegments.isEmpty ? e.path : e.uri.pathSegments.last;
        final ext = name.contains('.') ? name.split('.').last.toLowerCase() : '';
        if ((!allTypes && !importExtensions.contains(ext)) || name.startsWith('~\$') || name.startsWith('.') ||
            (allTypes && !workExtensions.contains(ext))) {
          continue;
        }
        try {
          final st = e.statSync();
          out.add(FolderFile(e.path, Uri.decodeComponent(name), st.size, st.modified, folder));
        } catch (_) {}
      } else if (e is Directory && depth < 4 && !_skipDirs.contains(e.uri.pathSegments.where((x) => x.isNotEmpty).last.toLowerCase())) {
        walk(e, depth + 1);
      }
    }
  }

  walk(Directory(folder), 0);
  out.sort((a, b) => b.modified.compareTo(a.modified));
  return out;
}

/// Data folders of other programs on this computer that documents may be imported from
/// (for example Loan Suite and My Vault). Only folders that exist are returned.
List<String> suggestedLinkedFolders() {
  final env = Platform.environment;
  final local = env['LOCALAPPDATA'], roaming = env['APPDATA'], home = env['USERPROFILE'];
  final sep = Platform.pathSeparator;
  final cands = <String>[
    for (final base in [local, roaming, if (home != null) '$home${sep}Documents'])
      if (base != null)
        for (final name in ['LoanSuite', 'Loan Suite', 'My Vault', 'MyVault', 'my-vault']) '$base$sep$name',
  ];
  return [
    for (final c in cands)
      if (_isDir(c)) c,
  ];
}

bool _isDir(String p) {
  try {
    return Directory(p).existsSync();
  } catch (_) {
    return false;
  }
}

/// The program that owns a linked folder (for example "My Vault.exe" for the My Vault data folder),
/// looked up in the usual install places. Null when not found.
String? programFor(String folder) {
  if (!Platform.isWindows) return null;
  final env = Platform.environment;
  final sep = Platform.pathSeparator;
  final segs = folder.split(RegExp(r'[\\/]')).where((x) => x.isNotEmpty).toList();
  if (segs.isEmpty) return null;
  final name = segs.last;
  final names = {name, name.replaceAllMapped(RegExp(r'([a-z])([A-Z])'), (m) => '${m[1]} ${m[2]}'), name.replaceAll(' ', '')};
  final bases = [
    if (env['LOCALAPPDATA'] != null) '${env['LOCALAPPDATA']}${sep}Programs',
    ?env['ProgramFiles'],
    ?env['ProgramFiles(x86)'],
    ?env['LOCALAPPDATA'],
  ];
  for (final b in bases) {
    for (final n in names) {
      final d = Directory('$b$sep$n');
      if (!_isDir(d.path)) continue;
      try {
        final exes = d.listSync().whereType<File>().where((f) => f.path.toLowerCase().endsWith('.exe') &&
            !f.path.toLowerCase().contains('unins') && !f.path.toLowerCase().contains('update')).toList();
        if (exes.isEmpty) continue;
        exes.sort((a, b) => (b.lengthSync()).compareTo(a.lengthSync())); // the main program is the largest
        return exes.first.path;
      } catch (_) {}
    }
  }
  return null;
}
