import 'dart:convert';
import 'dart:io';

import 'package:doc_analyzer/providers/app_state.dart';
import 'package:doc_analyzer/screens/folders_page.dart';
import 'package:doc_analyzer/services/api_client.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  testWidgets('Folders page lists the papers of a linked folder and leaves it unchanged', (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final home = Platform.environment['LOCALAPPDATA'] ?? Platform.environment['HOME']!;
    final prefs = File('$home/DocAnalyzer/app_folders.json');
    final had = prefs.existsSync() ? prefs.readAsStringSync() : null;
    late Directory linked;
    late Set<String> before;
    await tester.runAsync(() async {
      linked = await Directory.systemTemp.createTemp('LoanSuite');
      await File('${linked.path}/sanction letter.pdf').writeAsBytes([1, 2]);
      await File('${linked.path}/ledger.xlsx').writeAsBytes([3]);
      before = linked.listSync(recursive: true).map((e) => e.path).toSet();
      await prefs.parent.create(recursive: true);
      await prefs.writeAsString(jsonEncode({'drive_folder': null, 'linked': [linked.path]}));
    });
    addTearDown(() {
      had == null ? prefs.deleteSync() : prefs.writeAsStringSync(had);
      linked.deleteSync(recursive: true);
    });
    final api = ApiClient('http://svc', client: MockClient((_) async => http.Response('{}', 200)));
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: FoldersPage(state: AppState(api), onImport: (_) async {}))));
    for (var i = 0; i < 10 && find.text('ledger.xlsx').evaluate().isEmpty; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
      await tester.pump();
    }
    expect(find.text('sanction letter.pdf'), findsOneWidget);
    expect(find.text('ledger.xlsx'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('folderSearch')), 'ledger');
    await tester.pump();
    expect(find.text('sanction letter.pdf'), findsNothing);
    expect(linked.listSync(recursive: true).map((e) => e.path).toSet(), before);
  });

  testWidgets('Folders page shows what My Vault shared, with its titles, and sends copies only to to-vault',
      (tester) async {
    tester.view.physicalSize = const Size(1400, 1000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.reset);
    final home = Platform.environment['LOCALAPPDATA'] ?? Platform.environment['HOME']!;
    final prefs = File('$home/DocAnalyzer/app_folders.json');
    final had = prefs.existsSync() ? prefs.readAsStringSync() : null;
    late Directory hub;
    late Set<String> before;
    await tester.runAsync(() async {
      hub = await Directory.systemTemp.createTemp('VaultHub');
      final from = Directory('${hub.path}/from-vault');
      await from.create();
      await File('${from.path}/RB circular 12.pdf').writeAsBytes([1, 2]);
      await File('${from.path}/manifest.json').writeAsString(jsonEncode([
        {'file': 'RB circular 12.pdf', 'title': 'Rupali Bank Circular 12', 'refNo': 'RB/12', 'refDate': '2026-11-05'}
      ]));
      before = from.listSync(recursive: true).map((e) => e.path).toSet();
      await prefs.parent.create(recursive: true);
      await prefs.writeAsString(jsonEncode({'drive_folder': null, 'linked': <String>[], 'vault_hub': hub.path}));
    });
    addTearDown(() {
      had == null ? prefs.deleteSync() : prefs.writeAsStringSync(had);
      hub.deleteSync(recursive: true);
    });
    final api = ApiClient('http://svc', client: MockClient((_) async => http.Response('{}', 200)));
    await tester.pumpWidget(MaterialApp(
        home: Scaffold(body: FoldersPage(state: AppState(api), onImport: (_) async {}))));
    for (var i = 0; i < 10 && find.text('Rupali Bank Circular 12').evaluate().isEmpty; i++) {
      await tester.runAsync(() => Future<void>.delayed(const Duration(milliseconds: 100)));
      await tester.pump();
    }
    expect(find.text('From My Vault'), findsOneWidget);
    expect(find.text('Rupali Bank Circular 12'), findsOneWidget);
    expect(find.textContaining('Ref RB/12'), findsOneWidget);
    expect(find.text('manifest.json'), findsNothing);
    await tester.enterText(find.byKey(const Key('folderSearch')), 'rb/12');
    await tester.pump();
    expect(find.text('Rupali Bank Circular 12'), findsOneWidget);
    expect(Directory('${hub.path}/from-vault').listSync(recursive: true).map((e) => e.path).toSet(), before);
  });
}
