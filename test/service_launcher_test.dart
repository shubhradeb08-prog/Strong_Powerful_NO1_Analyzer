@TestOn('linux || mac-os')
library;

import 'dart:io';

import 'package:doc_analyzer/services/api_client.dart';
import 'package:doc_analyzer/services/service_launcher.dart';
import 'package:flutter_test/flutter_test.dart';

/// A stand-in for the bundled service: a tiny Python server that answers /health
/// on the port it is given, like the real one.
const _fakeService = r'''#!/usr/bin/env python3
import http.server, json, sys
port = int(sys.argv[sys.argv.index("--port") + 1])
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"status": "ok", "providers_configured": 1}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json")
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
http.server.HTTPServer(("127.0.0.1", port), H).serve_forever()
''';

Future<int> _freePort() async {
  final s = await ServerSocket.bind(InternetAddress.loopbackIPv4, 0);
  final p = s.port;
  await s.close();
  return p;
}

void main() {
  test('no bundled service: launcher is unavailable and does nothing', () async {
    final l = ServiceLauncher(executable: null);
    expect(l.available, isFalse);
    expect(await l.start(ApiClient('http://127.0.0.1:1')), isFalse);
  });

  test('starts the bundled service, waits for it, and stops it', () async {
    final dir = await Directory.systemTemp.createTemp('launcher');
    final exe = File('${dir.path}/doc_analyzer_service')..writeAsStringSync(_fakeService);
    await Process.run('chmod', ['+x', exe.path]);
    final api = ApiClient('http://127.0.0.1:${await _freePort()}');
    final l = ServiceLauncher(executable: exe.path);
    try {
      expect(await api.health(), isFalse);
      expect(await l.start(api, timeout: const Duration(seconds: 20)), isTrue);
      expect(l.running, isTrue);
      expect(await api.health(), isTrue);
    } finally {
      l.stop();
    }
    expect(l.running, isFalse);
    await Future<void>.delayed(const Duration(milliseconds: 500));
    expect(await api.health(), isFalse);
    await dir.delete(recursive: true);
  });

  test('a service that exits at once is reported as not started', () async {
    final dir = await Directory.systemTemp.createTemp('launcher');
    final exe = File('${dir.path}/doc_analyzer_service')..writeAsStringSync('#!/bin/sh\nexit 3\n');
    await Process.run('chmod', ['+x', exe.path]);
    final l = ServiceLauncher(executable: exe.path);
    expect(await l.start(ApiClient('http://127.0.0.1:${await _freePort()}'), timeout: const Duration(seconds: 10)), isFalse);
    await dir.delete(recursive: true);
  });
}
