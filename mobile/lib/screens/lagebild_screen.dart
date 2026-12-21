import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../theme/app_theme.dart';
import '../models/categories.dart';
import '../services/app_state.dart';
import '../widgets/risk_gauge.dart';
import '../widgets/category_card.dart';
import '../widgets/einsatz_karte.dart';
import 'kategorie_detail_screen.dart';
import 'warnungen_screen.dart';
import 'lernstatus_screen.dart';
import 'kopplung_screen.dart';

class LagebildScreen extends StatelessWidget {
  const LagebildScreen({super.key});

  @override
  Widget build(BuildContext context) {
    return Consumer<AppState>(
      builder: (context, state, _) {
        if (state.loading) {
          return const Center(
            child: CircularProgressIndicator(color: AppColors.drkRed),
          );
        }
        // Nur wenn es NOCH NIE einen Stand gab, ist eine Fehlerseite richtig —
        // dann ist meist die Server-URL falsch. Liegt ein Stand vor, wird er
        // weiter gezeigt, mit Alter und Hinweis (siehe _verbindungsBanner).
        if (state.kopplungNoetig && !state.hasData) {
          return _kopplungsSeite(context, state);
        }
        if (state.error != null && !state.hasData) {
          return Center(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                const Icon(Icons.cloud_off, color: AppColors.textMuted, size: 48),
                const SizedBox(height: 12),
                Text(state.error!, style: const TextStyle(color: AppColors.textSecondary)),
                const SizedBox(height: 8),
                const Padding(
                  padding: EdgeInsets.symmetric(horizontal: 40),
                  child: Text(
                    'Server-URL unter Mehr → Einstellungen prüfen',
                    style: TextStyle(color: AppColors.textMuted, fontSize: 12),
                    textAlign: TextAlign.center,
                  ),
                ),
                const SizedBox(height: 16),
                ElevatedButton(
                  onPressed: state.refreshAll,
                  style: ElevatedButton.styleFrom(backgroundColor: AppColors.drkRed),
                  child: const Text('Erneut versuchen'),
                ),
              ],
            ),
          );
        }

        final ov = state.overview;
        final activeAlerts = state.alerts.where((a) => !a.acknowledged).toList();

        return RefreshIndicator(
          onRefresh: state.refreshAll,
          color: AppColors.drkRed,
          child: ListView(
            padding: const EdgeInsets.all(16),
            children: [
              if (state.kopplungNoetig)
                _kopplungsBanner(context)
              else if (state.error != null)
                _verbindungsBanner(state),
              // Die Einsatzerwartung steht vorn: Sie beantwortet die Frage,
              // auf die es ankommt — was folgt daraus für die Bereitschaft.
              // Das Gesamtrisiko beschreibt nur die Lage an sich und kann
              // hoch sein, ohne dass Troisdorf gezogen wird.
              if (state.assessment != null) ...[
                EinsatzKarte(
                  assessment: state.assessment!,
                  prominent: true,
                  onTap: () => showModalBottomSheet(
                    context: context,
                    backgroundColor: Colors.transparent,
                    isScrollControlled: true,
                    builder: (_) => EinsatzDetailSheet(
                      assessment: state.assessment!,
                    ),
                  ),
                ),
                const SizedBox(height: 16),
              ],

              Center(
                child: RiskGauge(
                  score: ov?.overallScore ?? 0,
                  size: MediaQuery.of(context).size.width *
                      (state.assessment != null ? 0.38 : 0.55),
                ),
              ),
              const SizedBox(height: 8),
              const Center(
                child: Text(
                  'Gesamtrisiko der Lage',
                  style: TextStyle(color: AppColors.textSecondary, fontSize: 13),
                ),
              ),
              // Woher der Wert kommt — der Gesamtscore folgt dem höchsten
              // Einzelrisiko, nicht einem Durchschnitt.
              if (ov?.driverLabel != null) ...[
                const SizedBox(height: 4),
                Center(
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 24),
                    child: Text(
                      ov!.concurrentLabels.isEmpty
                          ? 'bestimmt durch ${ov.driverLabel}'
                          : 'bestimmt durch ${ov.driverLabel}, verschärft durch '
                              '${ov.concurrentLabels.take(3).join(", ")}',
                      style: const TextStyle(color: AppColors.textMuted, fontSize: 11),
                      textAlign: TextAlign.center,
                    ),
                  ),
                ),
              ],
              const SizedBox(height: 16),

              if (activeAlerts.isNotEmpty) ...[
                _banner(
                  icon: Icons.warning_amber_rounded,
                  text: '${activeAlerts.length} aktive${activeAlerts.length == 1 ? 'r Alarm' : ' Alarme'}',
                  color: AppColors.drkRedLight,
                ),
                const SizedBox(height: 10),
              ],
              if (state.officialWarnings.isNotEmpty) ...[
                GestureDetector(
                  onTap: () => Navigator.push(context, MaterialPageRoute(
                    builder: (_) => const WarnungenScreen(),
                  )),
                  child: _banner(
                    icon: Icons.campaign,
                    text: '${state.officialWarnings.length} behördliche Warnung${state.officialWarnings.length == 1 ? '' : 'en'} (NINA)',
                    color: AppColors.orange,
                  ),
                ),
                const SizedBox(height: 10),
              ],
              if (state.pendingFeedback.isNotEmpty) ...[
                GestureDetector(
                  onTap: () => Navigator.push(context, MaterialPageRoute(
                    builder: (_) => const LernstatusScreen(),
                  )),
                  child: _banner(
                    icon: Icons.help_outline,
                    text: '${state.pendingFeedback.length} Alarm'
                        '${state.pendingFeedback.length == 1 ? '' : 'e'} ohne Rückmeldung',
                    color: AppColors.purpleLight,
                  ),
                ),
                const SizedBox(height: 10),
              ],
              const SizedBox(height: 6),

              _sectionTitle('Kategorien'),
              const SizedBox(height: 8),
              _buildCategoryGrid(context, state),
              const SizedBox(height: 20),

              if (state.waterStations.isNotEmpty) ...[
                _sectionTitle('Pegelstände'),
                const SizedBox(height: 8),
                _buildWaterTable(state),
                const SizedBox(height: 20),
              ],

              _buildSystemStatus(state),
              const SizedBox(height: 24),
            ],
          ),
        );
      },
    );
  }

  Widget _sectionTitle(String text) {
    return Text(
      text,
      style: const TextStyle(
        color: AppColors.textPrimary,
        fontSize: 16,
        fontWeight: FontWeight.w600,
      ),
    );
  }

  Widget _banner({required IconData icon, required String text, required Color color}) {
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: color.withValues(alpha: 0.3)),
      ),
      child: Row(
        children: [
          Icon(icon, color: color, size: 20),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              text,
              style: TextStyle(color: color, fontSize: 13, fontWeight: FontWeight.w500),
            ),
          ),
          Icon(Icons.chevron_right, color: color, size: 18),
        ],
      ),
    );
  }

  Widget _buildCategoryGrid(BuildContext context, AppState state) {
    final ov = state.overview;

    // Nach Score sortieren — die brisantesten Kategorien zuerst
    final sorted = List<RiskCategory>.from(kRiskCategories);
    double scoreOf(RiskCategory c) => ov?.riskScores[c.key]?.score ?? 0;
    sorted.sort((a, b) => scoreOf(b).compareTo(scoreOf(a)));

    return GridView.count(
      crossAxisCount: 2,
      shrinkWrap: true,
      physics: const NeverScrollableScrollPhysics(),
      mainAxisSpacing: 10,
      crossAxisSpacing: 10,
      childAspectRatio: 1.5,
      children: sorted.map((cat) {
        final cs = ov?.riskScores[cat.key];
        final score = cs?.score ?? 0;
        final detail = (cs?.components?['detail'] as String?) ?? scoreLabel(score.round());
        return CategoryCard(
          icon: cat.icon,
          label: cat.label,
          score: score,
          subtitle: detail,
          onTap: () {
            Navigator.of(context).push(MaterialPageRoute(
              builder: (_) => KategorieDetailScreen(category: cat.key, label: cat.label),
            ));
          },
        );
      }).toList(),
    );
  }

  Widget _buildWaterTable(AppState state) {
    return Container(
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Column(
        children: [
          const Padding(
            padding: EdgeInsets.symmetric(horizontal: 14, vertical: 10),
            child: Row(
              children: [
                Expanded(flex: 3, child: Text('Station', style: TextStyle(color: AppColors.textMuted, fontSize: 11))),
                Expanded(flex: 2, child: Text('Pegel', style: TextStyle(color: AppColors.textMuted, fontSize: 11))),
                Expanded(flex: 2, child: Text('Trend', style: TextStyle(color: AppColors.textMuted, fontSize: 11))),
              ],
            ),
          ),
          const Divider(color: AppColors.border, height: 1),
          ...state.waterStations.take(6).map((st) => Padding(
            padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 8),
            child: Row(
              children: [
                Expanded(
                  flex: 3,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(st.stationName, style: const TextStyle(color: AppColors.textPrimary, fontSize: 13),
                          maxLines: 1, overflow: TextOverflow.ellipsis),
                      Text(st.river, style: const TextStyle(color: AppColors.textMuted, fontSize: 10)),
                    ],
                  ),
                ),
                Expanded(
                  flex: 2,
                  child: Text(
                    st.currentLevel != null ? '${st.currentLevel!.toStringAsFixed(0)} cm' : '–',
                    style: TextStyle(
                      color: waterLevelColor(st.warningLevel),
                      fontSize: 13,
                      fontWeight: FontWeight.w500,
                    ),
                  ),
                ),
                Expanded(
                  flex: 2,
                  child: Row(
                    children: [
                      Icon(
                        st.trend == 'rising' ? Icons.trending_up
                            : st.trend == 'falling' ? Icons.trending_down
                            : Icons.trending_flat,
                        size: 16,
                        color: st.trend == 'rising' ? AppColors.orange
                            : st.trend == 'falling' ? AppColors.green
                            : AppColors.textMuted,
                      ),
                      const SizedBox(width: 4),
                      Text(
                        st.trend == 'rising' ? 'Steigend'
                            : st.trend == 'falling' ? 'Fallend'
                            : 'Stabil',
                        style: const TextStyle(color: AppColors.textSecondary, fontSize: 11),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          )),
        ],
      ),
    );
  }

  Widget _buildSystemStatus(AppState state) {
    final ov = state.overview;
    return Container(
      padding: const EdgeInsets.all(14),
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(14),
        border: Border.all(color: AppColors.border),
      ),
      child: Row(
        children: [
          Container(
            width: 8, height: 8,
            decoration: BoxDecoration(
              color: ov != null ? AppColors.green : AppColors.red,
              shape: BoxShape.circle,
            ),
          ),
          const SizedBox(width: 8),
          Text(
            ov != null
                ? (state.wsConnected ? 'System aktiv · Live' : 'System aktiv · Polling')
                : 'Offline',
            style: TextStyle(
              color: ov != null ? AppColors.green : AppColors.red,
              fontSize: 12,
            ),
          ),
          const Spacer(),
          if (ov?.lastUpdated != null && ov!.lastUpdated.isNotEmpty)
            Text(
              'Aktualisiert: ${_formatTime(ov.lastUpdated)}',
              style: const TextStyle(color: AppColors.textMuted, fontSize: 11),
            ),
        ],
      ),
    );
  }

  String _formatTime(String iso) {
    final dt = DateTime.tryParse(iso)?.toLocal();
    if (dt == null) return iso;
    return '${dt.hour.toString().padLeft(2, '0')}:${dt.minute.toString().padLeft(2, '0')}';
  }
}

/// Farbzuordnung fuer die Server-Warnstufen der Pegel
/// (normal/below_normal/low/extreme_low/high/very_high/extreme_high).
Color waterLevelColor(String level) {
  switch (level) {
    case 'normal': return AppColors.green;
    case 'below_normal': return AppColors.yellowLight;
    case 'low': return AppColors.yellow;
    case 'extreme_low': return AppColors.orange;
    case 'high': return AppColors.orange;
    case 'very_high': return AppColors.red;
    case 'extreme_high': return AppColors.purple;
    default: return AppColors.textSecondary;
  }
}

/// Hinweis, dass der angezeigte Stand nicht mehr frisch ist.
///
/// Die Lage bleibt sichtbar. Eine leere Fehlerseite waere fuer ein
/// Warnsystem die schlechtere Antwort als ein alter Stand mit Altersangabe —
/// wer im Einsatz aufs Handy schaut, braucht die letzte bekannte Lage, nicht
/// die Nachricht, dass gerade keine Verbindung besteht.
void _zurKopplung(BuildContext context) {
  Navigator.of(context)
      .push(MaterialPageRoute(builder: (_) => const KopplungScreen()));
}

/// Der Server weist das Gerät ab. Das ist KEIN Netzproblem — „Erneut
/// versuchen" hilft hier nie, nur eine neue Kopplung.
Widget _kopplungsSeite(BuildContext context, AppState state) {
  return Center(
    child: Padding(
      padding: const EdgeInsets.symmetric(horizontal: 32),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(Icons.gpp_bad, color: AppColors.drkRedAccent, size: 48),
          const SizedBox(height: 12),
          Text(
            state.gekoppelt
                ? 'Dieses Gerät wird vom Server nicht mehr angenommen'
                : 'Dieses Gerät ist nicht gekoppelt',
            textAlign: TextAlign.center,
            style: const TextStyle(
                color: AppColors.textPrimary,
                fontSize: 16,
                fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 8),
          const Text(
            'Ohne Kopplung zeigt die App keine Lage und meldet keine Alarme. '
            'Einen Kopplungscode bekommst du von einem Admin.',
            textAlign: TextAlign.center,
            style: TextStyle(color: AppColors.textMuted, fontSize: 12.5, height: 1.4),
          ),
          const SizedBox(height: 18),
          ElevatedButton.icon(
            onPressed: () => _zurKopplung(context),
            style: ElevatedButton.styleFrom(backgroundColor: AppColors.drkRed),
            icon: const Icon(Icons.link),
            label: const Text('Gerät koppeln'),
          ),
        ],
      ),
    ),
  );
}

Widget _kopplungsBanner(BuildContext context) {
  return Container(
    margin: const EdgeInsets.only(bottom: 12),
    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
    decoration: BoxDecoration(
      color: AppColors.drkRed.withValues(alpha: 0.12),
      border: const Border(left: BorderSide(color: AppColors.drkRed, width: 3)),
      borderRadius: const BorderRadius.only(
          topRight: Radius.circular(8), bottomRight: Radius.circular(8)),
    ),
    child: Row(
      children: [
        const Icon(Icons.gpp_bad, size: 18, color: AppColors.drkRedAccent),
        const SizedBox(width: 10),
        const Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Gerät nicht angenommen',
                  style: TextStyle(
                      color: AppColors.drkRedAccent,
                      fontSize: 13.5,
                      fontWeight: FontWeight.w600)),
              Text('Alter Stand — neue Alarme kommen erst nach der Kopplung',
                  style: TextStyle(color: AppColors.textMuted, fontSize: 12)),
            ],
          ),
        ),
        TextButton(
          onPressed: () => _zurKopplung(context),
          child: const Text('Koppeln', style: TextStyle(fontSize: 12.5)),
        ),
      ],
    ),
  );
}

Widget _verbindungsBanner(AppState state) {
  final alter = state.dataAge;
  String altText;
  if (alter == null) {
    altText = 'Stand unbekannt';
  } else if (alter.inMinutes < 1) {
    altText = 'Stand von gerade eben';
  } else if (alter.inMinutes < 60) {
    altText = 'Stand von vor ${alter.inMinutes} min';
  } else {
    final h = alter.inHours;
    altText = 'Stand von vor $h ${h == 1 ? 'Stunde' : 'Stunden'}';
  }

  // Je laenger die Verbindung fehlt, desto deutlicher der Hinweis.
  final ernst = (alter?.inMinutes ?? 0) >= 15 || state.failedAttempts >= 3;
  final farbe = ernst ? AppColors.drkRed : AppColors.textMuted;

  return Container(
    margin: const EdgeInsets.only(bottom: 12),
    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 11),
    decoration: BoxDecoration(
      color: farbe.withValues(alpha: 0.10),
      border: Border(left: BorderSide(color: farbe, width: 3)),
      borderRadius: const BorderRadius.only(
        topRight: Radius.circular(8), bottomRight: Radius.circular(8)),
    ),
    child: Row(
      children: [
        Icon(Icons.cloud_off, size: 18, color: farbe),
        const SizedBox(width: 10),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('Keine Verbindung zum Server',
                  style: TextStyle(color: farbe, fontSize: 13.5,
                      fontWeight: FontWeight.w600)),
              Text('$altText — die Lage kann sich geaendert haben',
                  style: const TextStyle(
                      color: AppColors.textMuted, fontSize: 12)),
            ],
          ),
        ),
        TextButton(
          onPressed: state.refreshAll,
          child: const Text('Neu laden', style: TextStyle(fontSize: 12.5)),
        ),
      ],
    ),
  );
}
