import 'package:material_ui/material_ui.dart';

import '../models/document_result.dart';

Color tierColor(Tier t) => switch (t) {
      Tier.high => const Color(0xFF2E7D32),
      Tier.medium => const Color(0xFFF9A825),
      Tier.low => const Color(0xFFC62828),
      Tier.unknown => const Color(0xFF607D8B),
    };

String tierLabel(Tier t) => switch (t) {
      Tier.high => 'High',
      Tier.medium => 'Medium',
      Tier.low => 'Low',
      Tier.unknown => 'Unknown',
    };

const stageNames = {
  'queued': 'Waiting',
  'register': 'Registering file',
  'metadata': 'Reading file details',
  'render': 'Rendering pages',
  'quality': 'Checking page quality',
  'variants': 'Preparing cleaned-up copies',
  'layout': 'Finding text blocks',
  'recognition': 'Reading text',
  'merge': 'Putting text in reading order',
  'review_ranking': 'Ranking parts to check',
  'fields_tables': 'Finding form fields',
  'save': 'Saving result',
};

String uncertaintyLabel(String u) => switch (u) {
      'visually_unreadable' => 'Cannot be read',
      'low_engine_confidence' => 'Reader unsure',
      'semantically_unusual' => 'Read, but looks unusual',
      'provider_disagreement' => 'Readers disagree',
      'not_recognised' => 'Not read yet',
      _ => 'OK',
    };

String sourceLabel(String s) => switch (s) {
      'native_pdf_text' => 'PDF text layer',
      'docx' => 'Word document',
      'local_layout' => 'Layout only (not read)',
      'provider' => 'Text reader',
      'correction' => 'Your correction',
      _ => s,
    };
