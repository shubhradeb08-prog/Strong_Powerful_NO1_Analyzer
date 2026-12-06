import 'package:doc_analyzer/models/document_result.dart';
import 'package:doc_analyzer/screens/document_screen.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

void main() {
  test('name suggestion and renamed_from are read', () {
    final n = NameSuggestion.fromJson({
      'name': 'Loan classification - BB BRPD Circular No. 12 - 10-03-2026.pdf', 'kind': 'circular',
      'strength': 'strong', 'why': ['Circular words found: circular.'],
    });
    expect(n.kind, 'circular');
    expect(n.why.single, startsWith('Circular'));
    final d = DocumentResult.fromJson({'document_id': 'd', 'filename': 'a.pdf', 'renamed_from': 'scan.pdf'});
    expect(d.renamedFrom, 'scan.pdf');
  });

  testWidgets('rename dialog returns the edited name and the copy choice', (tester) async {
    (String, bool)? got;
    await tester.pumpWidget(MaterialApp(
      home: Builder(
        builder: (context) => TextButton(
          onPressed: () async => got = await showDialog<(String, bool)>(
              context: context,
              builder: (_) => const RenameDialog(
                  current: 'scan.pdf', suggestion: NameSuggestion('Topic - Ref 12 - 05-12-2026.pdf', 'circular', 'strong', ['why']))),
          child: const Text('open'),
        ),
      ),
    ));
    await tester.tap(find.text('open'));
    await tester.pumpAndSettle();
    expect(find.text('Topic - Ref 12 - 05-12-2026.pdf'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('renameField')), 'My name.pdf');
    await tester.tap(find.byType(Checkbox));
    await tester.pump();
    await tester.tap(find.text('Rename'));
    await tester.pumpAndSettle();
    expect(got, ('My name.pdf', true));
  });
}
