/// AI bridge: prompt, pasted answers and the field-by-field comparison from the service.
class AiSite {
  AiSite(this.id, this.name, this.url);
  final String id, name, url;
}

class AiAnswer {
  AiAnswer(this.id, this.ai, this.aiName, this.fields);
  final String id, ai, aiName;
  final Map<String, String?> fields;
}

class AiOption {
  AiOption(this.value, this.sources, this.score);
  final String value;
  final List<String> sources;
  final double score;
}

class AiRow {
  AiRow({required this.key, required this.label, this.appReading, this.chosen, required this.status,
      required this.why, required this.answers, required this.options, this.humanVerified = false});
  final String key, label, status, why;
  final String? appReading, chosen;
  final Map<String, String?> answers; // answer id -> value
  final List<AiOption> options;
  final bool humanVerified;
}

class AiBridge {
  AiBridge({required this.prompt, required this.idCard, required this.sites, required this.rows,
      required this.answers, required this.advice});
  final String prompt, advice;
  final bool idCard;
  final List<AiSite> sites;
  final List<AiRow> rows;
  final List<AiAnswer> answers;

  /// [prev] keeps the prompt and sites when only the comparison came back.
  factory AiBridge.fromJson(Map<String, dynamic> j, {AiBridge? prev}) {
    Map<String, String?> strMap(dynamic m) =>
        {for (final e in (m as Map? ?? const {}).entries) e.key.toString(): e.value?.toString()};
    return AiBridge(
      prompt: (j['prompt'] ?? prev?.prompt ?? '').toString(),
      idCard: (j['id_card'] ?? prev?.idCard ?? false) == true,
      sites: j['sites'] == null
          ? (prev?.sites ?? const [])
          : [for (final s in j['sites'] as List) AiSite(s['id'].toString(), s['name'].toString(), s['url'].toString())],
      rows: [
        for (final r in (j['rows'] as List? ?? const []))
          AiRow(
            key: r['key'].toString(),
            label: (r['label'] ?? r['key']).toString(),
            appReading: r['app_reading'] as String?,
            chosen: r['chosen'] as String?,
            status: (r['status'] ?? 'missing').toString(),
            why: (r['why'] ?? '').toString(),
            answers: strMap(r['answers']),
            humanVerified: r['human_verified'] == true,
            options: [
              for (final o in (r['options'] as List? ?? const []))
                AiOption(o['value'].toString(), [for (final s in (o['sources'] as List? ?? const [])) s.toString()],
                    (o['score'] as num?)?.toDouble() ?? 0),
            ],
          ),
      ],
      answers: [
        for (final a in (j['answers'] as List? ?? const []))
          AiAnswer(a['id'].toString(), a['ai'].toString(), (a['ai_name'] ?? a['ai']).toString(), strMap(a['fields'])),
      ],
      advice: (j['advice'] ?? '').toString(),
    );
  }
}
