/// Documents vault: categories with guidance, entries and filing suggestions.
library;

List<String> _strings(Object? v) => [for (final x in (v as List? ?? const [])) x.toString()];

class VaultSubcategory {
  final String id, name, nameBn, how, when;
  final List<String> topics;
  final bool builtin;
  final int count;
  const VaultSubcategory(this.id, this.name, this.nameBn, this.topics, this.how, this.when, this.builtin, this.count);
  factory VaultSubcategory.fromJson(Map<String, dynamic> j) => VaultSubcategory(
        j['id'].toString(),
        j['name'].toString(),
        (j['name_bn'] ?? '').toString(),
        _strings(j['topics']),
        (j['how'] ?? '').toString(),
        (j['when'] ?? '').toString(),
        j['builtin'] != false,
        (j['count'] as num?)?.toInt() ?? 0,
      );
}

class VaultCategory {
  final String id, name, nameBn;
  final bool builtin;
  final int count;
  final List<VaultSubcategory> subcategories;
  const VaultCategory(this.id, this.name, this.nameBn, this.builtin, this.count, this.subcategories);
  factory VaultCategory.fromJson(Map<String, dynamic> j) => VaultCategory(
        j['id'].toString(),
        j['name'].toString(),
        (j['name_bn'] ?? '').toString(),
        j['builtin'] != false,
        (j['count'] as num?)?.toInt() ?? 0,
        [for (final s in (j['subcategories'] as List? ?? const [])) VaultSubcategory.fromJson(s as Map<String, dynamic>)],
      );
}

class VaultOverview {
  final List<VaultCategory> categories;
  final int entries, expired, dueSoon, unfiled;
  const VaultOverview(this.categories, this.entries, this.expired, this.dueSoon, this.unfiled);
  factory VaultOverview.fromJson(Map<String, dynamic> j) => VaultOverview(
        [for (final c in (j['categories'] as List? ?? const [])) VaultCategory.fromJson(c as Map<String, dynamic>)],
        (j['entries'] as num?)?.toInt() ?? 0,
        (j['expired'] as num?)?.toInt() ?? 0,
        (j['due_soon'] as num?)?.toInt() ?? 0,
        (j['unfiled_documents'] as num?)?.toInt() ?? 0,
      );

  VaultCategory? category(String id) => categories.where((c) => c.id == id).firstOrNull;
  VaultSubcategory? sub(String cat, String sub) => category(cat)?.subcategories.where((s) => s.id == sub).firstOrNull;
  String label(String cat, String sub) {
    final c = category(cat);
    final s = this.sub(cat, sub);
    return '${c?.name ?? cat} › ${s?.name ?? sub}';
  }
}

/// One paper (or note) in the vault. [due] is "expired", "due_soon" or null.
class VaultEntry {
  final String? id;
  String title, category, subcategory, howToUse, whenToUse, notes;
  String? documentId;
  List<String> topics, tags;
  DateTime? validUntil;
  final String? documentFilename, due, matchIn, updatedAt;
  final bool documentMissing;
  final int version;

  /// Files kept with the entry (filled formats, loan check workbooks, letters).
  final List<VaultFile> files;

  VaultEntry({
    this.id,
    required this.title,
    required this.category,
    required this.subcategory,
    this.documentId,
    this.topics = const [],
    this.howToUse = '',
    this.whenToUse = '',
    this.notes = '',
    this.tags = const [],
    this.validUntil,
    this.documentFilename,
    this.documentMissing = false,
    this.due,
    this.matchIn,
    this.updatedAt,
    this.version = 0,
    this.files = const [],
  });

  factory VaultEntry.fromJson(Map<String, dynamic> j) => VaultEntry(
        id: j['id'] as String?,
        title: (j['title'] ?? '').toString(),
        category: j['category'].toString(),
        subcategory: j['subcategory'].toString(),
        documentId: j['document_id'] as String?,
        topics: _strings(j['topics']),
        howToUse: (j['how_to_use'] ?? '').toString(),
        whenToUse: (j['when_to_use'] ?? '').toString(),
        notes: (j['notes'] ?? '').toString(),
        tags: _strings(j['tags']),
        validUntil: j['valid_until'] == null ? null : DateTime.tryParse(j['valid_until'].toString()),
        documentFilename: j['document_filename'] as String?,
        documentMissing: j['document_missing'] == true,
        due: j['due'] as String?,
        matchIn: j['match_in'] as String?,
        updatedAt: j['updated_at'] as String?,
        version: (j['version'] as num?)?.toInt() ?? 0,
        files: [for (final f in (j['files'] as List? ?? const [])) VaultFile.fromJson(f as Map<String, dynamic>)],
      );

  Map<String, dynamic> toJson() => {
        'title': title,
        'category': category,
        'subcategory': subcategory,
        'document_id': documentId,
        'topics': topics,
        'how_to_use': howToUse,
        'when_to_use': whenToUse,
        'notes': notes,
        'tags': tags,
        'valid_until': validUntil == null
            ? null
            : '${validUntil!.year.toString().padLeft(4, '0')}-${validUntil!.month.toString().padLeft(2, '0')}-'
                '${validUntil!.day.toString().padLeft(2, '0')}',
      };
}

/// Where a document probably belongs, why, and a ready-to-edit entry.
class VaultSuggestion {
  final String documentId, filename;
  final String? categoryName, subcategoryName, strength;
  final List<String> matchedWords;
  final VaultEntry draft;
  const VaultSuggestion(this.documentId, this.filename, this.categoryName, this.subcategoryName, this.strength,
      this.matchedWords, this.draft);
  factory VaultSuggestion.fromJson(Map<String, dynamic> j) {
    final b = j['best'] as Map<String, dynamic>?;
    return VaultSuggestion(
      j['document_id'].toString(),
      j['filename'].toString(),
      b?['category_name'] as String?,
      b?['subcategory_name'] as String?,
      b?['strength'] as String?,
      _strings(b?['matched_words']),
      VaultEntry.fromJson(j['draft'] as Map<String, dynamic>),
    );
  }
}

class VaultFile {
  VaultFile(this.name, this.sizeBytes, this.savedAt);
  final String name;
  final int sizeBytes;
  final String savedAt;
  factory VaultFile.fromJson(Map<String, dynamic> j) =>
      VaultFile(j['name'].toString(), (j['size_bytes'] as num?)?.toInt() ?? 0, (j['saved_at'] ?? '').toString());
}
