import 'dart:convert';
import 'dart:io';

import 'api_client.dart';
import 'service_launcher.dart';
import 'updates.dart';

/// Builds a short text the user can paste to get help. It holds versions, folders,
/// reader status and the end of the service log: no document text and no keys
/// (the service never logs either).
Future<String> buildProblemReport(ApiClient api, ServiceLauncher? launcher) async {
  final b = StringBuffer()
    ..writeln('Document Analyzer problem report (${DateTime.now().toIso8601String()})')
    ..writeln('App version: $appVersion, service version: ${api.serviceVersion ?? 'unknown'}')
    ..writeln('App OS: ${Platform.operatingSystem} ${Platform.operatingSystemVersion}')
    ..writeln('Service address: ${api.baseUrl}');
  if (launcher != null) {
    b
      ..writeln('Bundled service: ${launcher.executable ?? 'not found next to the app'}')
      ..writeln('Started by app: ${launcher.running}, started at: ${launcher.lastStartAt}, '
          'last exit code: ${launcher.lastExitCode}, start error: ${launcher.lastError}');
  }
  try {
    final d = await api.diagnostics();
    final tail = (d.remove('log_tail') as List?)?.cast<String>() ?? const [];
    b
      ..writeln('Service: ${const JsonEncoder.withIndent('  ').convert(d)}')
      ..writeln('--- service log (last lines) ---')
      ..writeln(tail.join('\n'));
  } on ApiException catch (e) {
    b.writeln('Service did not answer: ${e.message}');
    final log = _localLog();
    if (log != null) {
      final lines = log.readAsLinesSync();
      b
        ..writeln('--- ${log.path} (last lines) ---')
        ..writeln(lines.skip(lines.length > 60 ? lines.length - 60 : 0).join('\n'));
    } else {
      b.writeln('No service log found.');
    }
  } catch (e) {
    b.writeln('Could not collect service details: ${e.runtimeType}');
  }
  return b.toString();
}

File? _localLog() {
  try {
    final base = Platform.environment['LOCALAPPDATA'];
    final f = base != null
        ? File('$base\\DocAnalyzer\\logs\\service.log')
        : File('${Platform.environment['HOME'] ?? ''}/.docanalyzer/logs/service.log');
    return f.existsSync() ? f : null;
  } catch (_) {
    return null;
  }
}
