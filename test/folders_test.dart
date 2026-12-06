import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:doc_analyzer/services/folders.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('saving into the Drive folder never replaces a file', () async {
    final root = await Directory.systemTemp.createTemp('drive_');
    addTearDown(() => root.delete(recursive: true));
    final a = await saveIntoFolder(root.path, 'loan: file.xlsx', Uint8List.fromList([1]), sub: 'Loan files');
    final b = await saveIntoFolder(root.path, 'loan: file.xlsx', Uint8List.fromList([2]), sub: 'Loan files');
    expect(a.endsWith('${Platform.pathSeparator}loan- file.xlsx'), isTrue);
    expect(b.endsWith('loan- file (2).xlsx'), isTrue);
    expect(await File(a).readAsBytes(), [1]);
    expect(a.contains('$appFolderName${Platform.pathSeparator}Loan files'), isTrue);
  });

  test('linked folders are listed, never changed', () async {
    final root = await Directory.systemTemp.createTemp('linked_');
    addTearDown(() => root.delete(recursive: true));
    await File('${root.path}/nid.jpg').writeAsBytes([1, 2, 3]);
    await Directory('${root.path}/2026').create();
    await File('${root.path}/2026/sanction.pdf').writeAsBytes([4]);
    await File('${root.path}/notes.exe').writeAsBytes([5]);
    await File('${root.path}/~\$lock.docx').writeAsBytes([6]);
    final before = root.listSync(recursive: true).map((e) => e.path).toSet();
    final found = listImportable(root.path);
    expect(found.map((f) => f.name).toSet(), {'nid.jpg', 'sanction.pdf'});
    expect(root.listSync(recursive: true).map((e) => e.path).toSet(), before);
  });

  test('the Folders work space shows papers of all kinds but not program caches', () async {
    final root = await Directory.systemTemp.createTemp('vaultapp_');
    addTearDown(() => root.delete(recursive: true));
    await File('${root.path}/ledger.xlsx').writeAsBytes([1]);
    await File('${root.path}/nid.jpg').writeAsBytes([1]);
    await Directory('${root.path}/Cache').create();
    await File('${root.path}/Cache/junk.png').writeAsBytes([1]);
    await File('${root.path}/app.db').writeAsBytes([1]);
    expect(listImportable(root.path, allTypes: true).map((f) => f.name).toSet(), {'ledger.xlsx', 'nid.jpg'});
    expect(listImportable(root.path).map((f) => f.name).toSet(), {'nid.jpg'});
  });

  group('My Vault shared folder', () {
    test('My Vault\'s manifest gives titles and references; a damaged one gives none', () async {
      final hub = await Directory.systemTemp.createTemp('hub_');
      addTearDown(() => hub.delete(recursive: true));
      await Directory(vaultHubFromVault(hub.path)).create();
      await File('${vaultHubFromVault(hub.path)}/manifest.json').writeAsString(jsonEncode([
        {
          'file': 'Rupali Bank Circular 12.pdf',
          'title': 'Rupali Bank Circular 12 (05.11.2026)',
          'refNo': 'RB/12',
          'refDate': '2026-11-05',
          'issuer': 'Rupali Bank',
          'category': 'Bank circulars',
          'sent': '2026-12-06T10:00:00Z',
        },
        {'title': 'no file name, skipped'},
        'not a row',
      ]));
      final m = readVaultManifest(hub.path);
      expect(m.keys, ['Rupali Bank Circular 12.pdf']);
      expect(m.values.first.title, 'Rupali Bank Circular 12 (05.11.2026)');
      expect(m.values.first.summary, 'Ref RB/12 · 2026-11-05 · Rupali Bank');

      await File('${vaultHubFromVault(hub.path)}/manifest.json').writeAsString('{broken');
      expect(readVaultManifest(hub.path), isEmpty);
      expect(readVaultManifest('${hub.path}/missing'), isEmpty);
    });

    test('sending to My Vault only adds new files to to-vault', () async {
      final hub = await Directory.systemTemp.createTemp('hub_');
      addTearDown(() => hub.delete(recursive: true));
      await Directory(vaultHubFromVault(hub.path)).create();
      await File('${vaultHubFromVault(hub.path)}/shared.pdf').writeAsBytes([9]);
      final a = await sendToMyVault(hub.path, 'loan check: Karim.xlsx', Uint8List.fromList([1]));
      final withSep = '${hub.path}${Platform.pathSeparator}';
      final b = await sendToMyVault(withSep, 'loan check: Karim.xlsx', Uint8List.fromList([2]));
      expect(File(a).parent.path, vaultHubToVault(hub.path));
      expect(a.endsWith('loan check- Karim.xlsx'), isTrue);
      expect(b.endsWith('loan check- Karim (2).xlsx'), isTrue);
      expect(await File(a).readAsBytes(), [1]);
      expect(await File(b).readAsBytes(), [2]);
      expect(await File('${vaultHubFromVault(hub.path)}/shared.pdf').readAsBytes(), [9]);
    });

    test('sending fails when the shared folder is gone, and makes nothing', () async {
      final hub = await Directory.systemTemp.createTemp('hub_');
      final gone = hub.path;
      await hub.delete();
      await expectLater(sendToMyVault(gone, 'a.pdf', Uint8List.fromList([1])), throwsA(isA<FileSystemException>()));
      expect(Directory(gone).existsSync(), isFalse);
    });
  });
}
