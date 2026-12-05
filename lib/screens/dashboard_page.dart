import 'package:material_ui/material_ui.dart';

import '../providers/app_state.dart';
import '../theme/app_theme.dart';
import '../widgets/dashboard_widgets.dart';
import '../widgets/doc_row.dart';

/// The start page: greeting, service status, key numbers, activity, quality,
/// recent documents and quick actions.
class DashboardPage extends StatelessWidget {
  const DashboardPage({
    super.key,
    required this.state,
    required this.onAnalyse,
    required this.onOpenDoc,
    required this.onGoto,
    required this.onRetryService,
    required this.onProblemReport,
  });
  final AppState state;
  final VoidCallback onAnalyse, onRetryService, onProblemReport;
  final void Function(String docId) onOpenDoc;
  final void Function(int tab) onGoto;

  @override
  Widget build(BuildContext context) {
    final s = state.stats;
    final online = state.serviceOnline == true;
    return LayoutBuilder(builder: (context, c) {
      final wide = c.maxWidth >= 1000;
      final kpiCols = c.maxWidth >= 1200 ? 4 : (c.maxWidth >= 640 ? 2 : 1);
      final kpis = [
        StatCard(
          icon: Icons.folder_copy_rounded,
          color: Brand.blue,
          value: compactNumber(s.documents),
          label: 'Documents',
          hint: '${s.thisWeek} this week',
          onTap: () => onGoto(1),
        ),
        StatCard(
          icon: Icons.auto_stories_rounded,
          color: Brand.violet,
          value: compactNumber(s.pages),
          label: 'Pages read',
          hint: '${compactNumber(s.words)} words found',
        ),
        StatCard(
          icon: Icons.rate_review_rounded,
          color: Brand.amber,
          value: compactNumber(s.needsReview),
          label: 'Parts to check',
          hint: s.documentsToReview == 0
              ? 'All checked'
              : 'in ${s.documentsToReview} document${s.documentsToReview == 1 ? '' : 's'}',
          onTap: () => onGoto(2),
        ),
        StatCard(
          icon: Icons.verified_rounded,
          color: Brand.green,
          value: s.avgConfidence == null ? '—' : '${(s.avgConfidence! * 100).round()}%',
          label: 'Reading quality',
          hint: '${compactNumber(s.verified)} checked by you',
        ),
      ];
      final activity = SectionCard(
        title: 'Activity',
        icon: Icons.insights_rounded,
        trailing: Text('Last 14 days', style: Theme.of(context).textTheme.bodySmall),
        child: ActivityChart(timeline: s.timeline),
      );
      final quality = SectionCard(
        title: 'Reading quality',
        icon: Icons.donut_large_rounded,
        child: QualityBreakdown(tiers: s.tiers),
      );
      final recent = SectionCard(
        title: 'Recent documents',
        icon: Icons.history_rounded,
        trailing: state.documents.isEmpty ? null : TextButton(onPressed: () => onGoto(1), child: const Text('View all')),
        child: state.documents.isEmpty
            ? _EmptyRecent(onAnalyse: online ? onAnalyse : null)
            : Column(children: [
                for (final (i, d) in state.documents.take(6).indexed) ...[
                  if (i > 0) const Divider(),
                  DocRow(doc: d, dense: true, onOpen: () => onOpenDoc(d.documentId)),
                ],
              ]),
      );
      final actions = SectionCard(
        title: 'Quick actions',
        icon: Icons.bolt_rounded,
        child: Column(children: [
          _Action(icon: Icons.upload_file_rounded, color: Brand.blue, title: 'Analyse documents',
              subtitle: 'PDF, Word or photos. Pick several at once.', onTap: online ? onAnalyse : null),
          _Action(icon: Icons.search_rounded, color: Brand.violet, title: 'Search all documents',
              subtitle: 'Find any word, in Bengali or English', onTap: () => onGoto(1)),
          _Action(icon: Icons.rate_review_rounded, color: Brand.amber, title: 'Check unclear text',
              subtitle: '${s.needsReview} part${s.needsReview == 1 ? '' : 's'} waiting', onTap: () => onGoto(2)),
          _Action(
            icon: state.cloudReady.isEmpty ? Icons.cloud_off_rounded : Icons.cloud_done_rounded,
            color: Brand.teal,
            title: state.cloudReady.isEmpty ? 'Add Gemini second opinion' : 'Gemini second opinion is on',
            subtitle: state.cloudReady.isEmpty ? 'Free key, set up in Settings' : 'Use "Cloud check" on a document',
            onTap: () => onGoto(5),
          ),
          _Action(icon: Icons.account_balance_rounded, color: Brand.navy, title: 'Loan tools',
              subtitle: 'Check a loan file, amount in words, fill bank formats', onTap: () => onGoto(3)),
          _Action(icon: Icons.inventory_2_rounded, color: Brand.gold, title: 'Documents vault',
              subtitle: 'File papers by category, with how and when to use them', onTap: () => onGoto(4)),
        ]),
      );

      Widget pair(Widget a, Widget b, {int fa = 3, int fb = 2}) => wide
          ? Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(flex: fa, child: a),
              const SizedBox(width: 16),
              Expanded(flex: fb, child: b),
            ])
          : Column(children: [a, const SizedBox(height: 16), b]);

      return ListView(padding: const EdgeInsets.fromLTRB(24, 8, 24, 32), children: [
        _Hero(state: state, onAnalyse: onAnalyse, onRetry: onRetryService, onProblemReport: onProblemReport),
        const SizedBox(height: 20),
        GridView(
          shrinkWrap: true,
          physics: const NeverScrollableScrollPhysics(),
          gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: kpiCols,
            mainAxisSpacing: 16,
            crossAxisSpacing: 16,
            mainAxisExtent: 124,
          ),
          children: kpis,
        ),
        const SizedBox(height: 16),
        pair(activity, quality),
        const SizedBox(height: 16),
        pair(recent, actions),
      ]);
    });
  }
}

class _Hero extends StatelessWidget {
  const _Hero({required this.state, required this.onAnalyse, required this.onRetry, required this.onProblemReport});
  final AppState state;
  final VoidCallback onAnalyse, onRetry, onProblemReport;

  String get _greeting {
    final h = DateTime.now().hour;
    if (h < 12) return 'Good morning';
    if (h < 17) return 'Good afternoon';
    return 'Good evening';
  }

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    final online = state.serviceOnline;
    final ocr = state.localOcr;
    final white70 = Colors.white.withValues(alpha: 0.88);
    final (statusIcon, statusText) = switch (online) {
      true => (
          Icons.check_circle_rounded,
          ocr != null
              ? 'Ready · ${ocr.name} · documents stay on this computer'
              : 'Service running · text reader not installed (scans show layout only)'
        ),
      false => (Icons.error_rounded, 'The analysis service is not running'),
      null => (
          Icons.hourglass_top_rounded,
          state.startingService
              ? 'Starting the analysis service (first start can take a minute)...'
              : 'Connecting to the analysis service...'
        ),
    };
    return Container(
      padding: const EdgeInsets.all(24),
      decoration: BoxDecoration(
        gradient: Brand.heroGradient,
        borderRadius: BorderRadius.circular(22),
        border: Border.all(color: Brand.gold.withValues(alpha: 0.45)),
        boxShadow: [BoxShadow(color: Brand.navyDeep.withValues(alpha: 0.25), blurRadius: 24, offset: const Offset(0, 10))],
      ),
      child: Wrap(
        alignment: WrapAlignment.spaceBetween,
        crossAxisAlignment: WrapCrossAlignment.center,
        runSpacing: 16,
        spacing: 16,
        children: [
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(_greeting, style: t.textTheme.headlineSmall?.copyWith(color: Colors.white)),
              const SizedBox(height: 6),
              Text('Read, check and export your documents: Bengali and English, printed or scanned.',
                  style: t.textTheme.bodyLarge?.copyWith(color: white70)),
              const SizedBox(height: 14),
              Row(mainAxisSize: MainAxisSize.min, children: [
                Icon(statusIcon, size: 18, color: online == false ? const Color(0xFFFFB4AB) : Brand.gold),
                const SizedBox(width: 8),
                Flexible(child: Text(statusText, style: TextStyle(color: white70))),
              ]),
              if (online == false) ...[
                const SizedBox(height: 6),
                Text(
                  state.launcher?.available == true
                      ? 'It did not start. Press Try again. If it still fails, send a problem report.'
                      : 'Start it with run_service.bat (see the setup guide), then press Try again.',
                  style: TextStyle(color: white70),
                ),
              ],
              if (state.error != null) ...[
                const SizedBox(height: 6),
                Text(state.error!, style: const TextStyle(color: Color(0xFFFFB4AB))),
              ],
            ]),
          ),
          Wrap(spacing: 10, runSpacing: 10, children: [
            if (online == false) ...[
              FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: Brand.gold, foregroundColor: Brand.navy),
                onPressed: onRetry,
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('Try again'),
              ),
              OutlinedButton.icon(
                style: OutlinedButton.styleFrom(foregroundColor: Colors.white,
                    side: BorderSide(color: Colors.white.withValues(alpha: 0.5))),
                onPressed: onProblemReport,
                icon: const Icon(Icons.bug_report_outlined),
                label: const Text('Copy problem report'),
              ),
            ] else
              FilledButton.icon(
                style: FilledButton.styleFrom(backgroundColor: Brand.gold, foregroundColor: Brand.navyDeep,
                    disabledBackgroundColor: Colors.white.withValues(alpha: 0.16),
                    disabledForegroundColor: Colors.white.withValues(alpha: 0.72),
                    padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 18)),
                onPressed: online == true ? onAnalyse : null,
                icon: const Icon(Icons.add_rounded),
                label: const Text('Analyse documents'),
              ),
          ]),
        ],
      ),
    );
  }
}

class _Action extends StatelessWidget {
  const _Action({required this.icon, required this.color, required this.title, required this.subtitle, this.onTap});
  final IconData icon;
  final Color color;
  final String title, subtitle;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    return ListTile(
      contentPadding: const EdgeInsets.symmetric(horizontal: 4),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
      enabled: onTap != null,
      leading: Container(
        width: 40,
        height: 40,
        decoration: BoxDecoration(color: tint(context, color), borderRadius: BorderRadius.circular(12)),
        child: Icon(icon, color: readable(context, color), size: 22),
      ),
      title: Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
      subtitle: Text(subtitle),
      trailing: const Icon(Icons.arrow_forward_ios_rounded, size: 14),
      onTap: onTap,
    );
  }
}

class _EmptyRecent extends StatelessWidget {
  const _EmptyRecent({this.onAnalyse});
  final VoidCallback? onAnalyse;

  @override
  Widget build(BuildContext context) {
    final t = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 24),
      child: Column(children: [
        Icon(Icons.cloud_upload_outlined, size: 48, color: t.colorScheme.primary.withValues(alpha: 0.6)),
        const SizedBox(height: 10),
        Text('No documents yet', style: t.textTheme.titleMedium),
        const SizedBox(height: 4),
        Text('Drag files here, or press Analyse documents.', style: t.textTheme.bodyMedium),
        const SizedBox(height: 14),
        FilledButton.icon(onPressed: onAnalyse, icon: const Icon(Icons.add_rounded), label: const Text('Analyse documents')),
      ]),
    );
  }
}
