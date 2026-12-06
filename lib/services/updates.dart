import 'dart:convert';
import 'dart:io' show Platform, Process;

import 'package:http/http.dart' as http;

/// Version of this app build. The installer build passes --dart-define=APP_VERSION=0.1.N.
const appVersion = String.fromEnvironment('APP_VERSION', defaultValue: 'dev');

const releasesPage = 'https://github.com/shubhradeb08-prog/Strong_Powerful_NO1_Analyzer/releases/latest';
const _latestApi = 'https://api.github.com/repos/shubhradeb08-prog/Strong_Powerful_NO1_Analyzer/releases/latest';

class UpdateInfo {
  UpdateInfo({required this.latest, required this.pageUrl, this.installerUrl});
  final String latest;
  final String pageUrl;
  final String? installerUrl;

  bool get isNewer => isNewerVersion(latest, appVersion);
}

/// True when [a] is a higher x.y.z version than [b]. A "dev" build counts as older than any release.
bool isNewerVersion(String a, String b) {
  List<int>? parse(String v) {
    final m = RegExp(r'(\d+)\.(\d+)\.(\d+)').firstMatch(v);
    return m == null ? null : [for (var i = 1; i <= 3; i++) int.parse(m.group(i)!)];
  }

  final x = parse(a), y = parse(b);
  if (x == null) return false;
  if (y == null) return true;
  for (var i = 0; i < 3; i++) {
    if (x[i] != y[i]) return x[i] > y[i];
  }
  return false;
}

/// Asks GitHub for the newest release. Sends nothing about the user or their documents.
Future<UpdateInfo?> checkForUpdate({http.Client? client}) async {
  final c = client ?? http.Client();
  try {
    final r = await c
        .get(Uri.parse(_latestApi), headers: {'Accept': 'application/vnd.github+json'})
        .timeout(const Duration(seconds: 10));
    if (r.statusCode != 200) return null;
    final j = jsonDecode(r.body) as Map<String, dynamic>;
    final tag = (j['tag_name'] ?? '').toString();
    String? exe;
    for (final a in (j['assets'] as List? ?? const [])) {
      final url = (a as Map)['browser_download_url']?.toString() ?? '';
      if (url.toLowerCase().endsWith('.exe')) exe = url;
    }
    return UpdateInfo(latest: tag.replaceFirst('v', ''), pageUrl: (j['html_url'] ?? releasesPage).toString(),
        installerUrl: exe);
  } catch (_) {
    return null; // offline or blocked: no update information
  } finally {
    if (client == null) c.close();
  }
}

/// Opens a web address in the default browser (Windows). Returns false when it could not.
Future<bool> openInBrowser(String url) async {
  try {
    if (Platform.isWindows) {
      await Process.start('rundll32', ['url.dll,FileProtocolHandler', url]);
      return true;
    }
    if (Platform.isMacOS) {
      await Process.start('open', [url]);
      return true;
    }
    if (Platform.isLinux) {
      await Process.start('xdg-open', [url]);
      return true;
    }
  } catch (_) {}
  return false;
}
