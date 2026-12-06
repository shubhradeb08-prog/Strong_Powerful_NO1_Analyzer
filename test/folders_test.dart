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
}
