import 'dart:async';
import 'dart:io';

import 'api_client.dart';

/// Starts the bundled analysis service when the app was installed with it.
///
/// The installer puts the service in a `service` folder next to the app's
/// executable. When the app opens and nothing answers on the service address,
/// the launcher starts it, waits until it answers, and stops it when the app
/// closes. A service that is already running (for example run_service.bat
/// during development) is used as it is and never stopped by the app.
class ServiceLauncher {
  ServiceLauncher({String? executable}) : _executable = executable ?? _findBundled();

  static const serviceFolder = 'service';
  static String get serviceExeName =>
      Platform.isWindows ? 'doc_analyzer_service.exe' : 'doc_analyzer_service';

  final String? _executable;
  Process? _process;
  Future<bool>? _starting;

  /// For problem reports: exit code of the last service run that stopped, and start time.
  int? lastExitCode;
  DateTime? lastStartAt;
  String? lastError;
  String? get executable => _executable;

  /// True when a bundled service exists that this app can start.
  bool get available => _executable != null;
  bool get running => _process != null;

  static String? _findBundled() {
    try {
      if (!(Platform.isWindows || Platform.isLinux || Platform.isMacOS)) return null;
      final dir = File(Platform.resolvedExecutable).parent.path;
      final f = File('$dir${Platform.pathSeparator}$serviceFolder${Platform.pathSeparator}$serviceExeName');
      return f.existsSync() ? f.path : null;
    } catch (_) {
      return null;
    }
  }

  /// Starts the service (once) and waits until /health answers or [timeout] passes.
  Future<bool> start(ApiClient api, {Duration timeout = const Duration(minutes: 5)}) {
    return _starting ??= _start(api, timeout).whenComplete(() => _starting = null);
  }

  Future<bool> _start(ApiClient api, Duration timeout) async {
    final exe = _executable;
    if (exe == null) return false;
    if (await api.health()) return true;
    if (_process == null) {
      final port = Uri.tryParse(api.baseUrl)?.port ?? 8765;
      try {
        final p = await Process.start(
          exe,
          ['--port', '$port', '--parent-pid', '$pid'],
          workingDirectory: File(exe).parent.path,
        );
        _process = p;
        lastStartAt = DateTime.now();
        lastExitCode = null;
        lastError = null;
        // Output goes to the service's own log file; drain the pipes so they never fill up.
        p.stdout.drain<void>();
        p.stderr.drain<void>();
        p.exitCode.then((code) {
          lastExitCode = code;
          if (identical(_process, p)) _process = null;
        });
      } on ProcessException catch (e) {
        lastError = e.message;
        return false;
      }
    }
    final deadline = DateTime.now().add(timeout);
    while (DateTime.now().isBefore(deadline)) {
      if (_process == null) return false; // it stopped (see the service log)
      if (await api.health()) return true;
      await Future<void>.delayed(const Duration(seconds: 1));
    }
    return false;
  }

  /// Stops the service if this app started it.
  void stop() {
    _process?.kill();
    _process = null;
  }
}
