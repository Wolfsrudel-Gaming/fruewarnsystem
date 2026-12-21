import 'dart:async';
import 'package:flutter/material.dart';
import '../models/api_models.dart';
import 'api_service.dart';
import 'websocket_service.dart';
import 'alarm_policy.dart';
import 'notification_service.dart';
import 'zugang.dart';

class AppState extends ChangeNotifier {
  final ApiService api;
  late final WebSocketService _ws;
  Timer? _pollTimer;

  OverviewData? overview;
  List<AlertData> alerts = [];
  List<WaterStation> waterStations = [];
  List<WeatherWarning> weatherWarnings = [];
  List<FireRiskData> fireRisks = [];
  List<TrafficEventData> trafficEvents = [];
  List<OfficialWarningData> officialWarnings = [];
  List<AirQualityReading> airQuality = [];
  List<Map<String, dynamic>> thresholds = [];
  Map<String, dynamic>? liveScoring;

  /// Quittierte Alarme, zu denen noch eine Einsatz-Rückmeldung fehlt.
  /// Diese Rückmeldungen sind die Lernquelle des Systems.
  List<AlertData> pendingFeedback = [];

  /// Was die aktuelle Lage für die Bereitschaft Troisdorf bedeutet
  DeploymentAssessment? assessment;

  /// Zuletzt gemeldete Stufe — Grundlage für die Erkennung von Wechseln.
  /// Ohne diesen Merker würde bei jedem Abruf erneut alarmiert.
  String? _gemeldeteStufe;

  /// Ruhezeiten des Nutzers
  RuhezeitEinstellung ruhezeit = const RuhezeitEinstellung();

  /// Fortlaufende ID für Stufenwechsel-Meldungen, damit sich aufeinander
  /// folgende Meldungen nicht gegenseitig überschreiben.
  int _meldungsId = 9000;

  bool loading = true;
  String? error;
  bool wsConnected = false;

  // --- Zugang (Audit 21.12.2026, Teil C) ---

  /// Der Server hat dieses Gerät abgewiesen: kein Token, falsches Token oder
  /// gesperrt. Die Oberfläche bietet dann die Kopplung an — statt nur
  /// „Verbindung fehlgeschlagen" zu zeigen, was hier in die Irre führt.
  bool kopplungNoetig = false;

  /// Rolle, die der Server diesem Gerät zuschreibt (lesen/einsatz/admin),
  /// `null` = anonym.
  String? rolle;

  /// Zugangsmodus des Servers (offen/uebergang/pflicht), soweit bekannt.
  String? serverModus;

  /// Ist das Gerät gekoppelt (Token vorhanden)?
  bool get gekoppelt => api.token != null && api.token!.isNotEmpty;

  /// Darf dieses Gerät Einsatzaktionen auslösen? Im offenen Modus ohne
  /// Token lässt der Server noch alles zu.
  bool get darfEinsatz =>
      rolleReicht(rolle, 'einsatz') || (!gekoppelt && serverModus == 'offen');

  void _abgewiesen() {
    if (kopplungNoetig) return;
    kopplungNoetig = true;
    ZugangsSpeicher.abgewiesenMerken(true);
    notifyListeners();
  }

  /// Beim Server nachfragen, mit welchem Zugang wir sprechen.
  Future<void> pruefeZugang() async {
    final z = await api.fetchZugang();
    if (z == null) return; // Netzfehler — Stand behalten
    serverModus = z['modus'] as String? ?? serverModus;
    final angemeldet = z['angemeldet'] == true;
    rolle = angemeldet ? z['rolle'] as String? : null;
    if (angemeldet) {
      kopplungNoetig = false;
      await ZugangsSpeicher.rolleMerken(rolle);
      await ZugangsSpeicher.abgewiesenMerken(false);
    } else if (z['abgewiesen'] == true || serverModus == 'pflicht') {
      kopplungNoetig = true;
    }
    notifyListeners();
  }

  /// Nach Kopplung oder Entkopplung: Token neu laden und alles neu aufbauen.
  Future<void> zugangGeaendert() async {
    api.token = await ZugangsSpeicher.token();
    api.verwerfeZwischenspeicher();
    kopplungNoetig = false;
    rolle = null;
    _ws.reset(api.baseUrl, newToken: api.token);
    await pruefeZugang();
    await refreshAll();
  }

  /// Wann zuletzt ein Abruf durchging. Solange ein Stand da ist, zeigt die
  /// App ihn weiter — mit Alter und Hinweis — statt alles durch eine
  /// Fehlermeldung zu ersetzen.
  DateTime? lastSuccess;

  /// Wie oft hintereinander der Abruf misslungen ist.
  int failedAttempts = 0;

  /// Gibt es überhaupt etwas anzuzeigen?
  bool get hasData => overview != null;

  /// Alter des angezeigten Standes.
  Duration? get dataAge =>
      lastSuccess == null ? null : DateTime.now().difference(lastSuccess!);

  /// Wird gesetzt, wenn per WebSocket ein kritischer Alarm (Score >= 80)
  /// eintrifft. Die UI zeigt dann den Vollbild-Alarm und ruft
  /// [clearCriticalAlert] auf.
  AlertData? pendingCriticalAlert;

  /// Schlüssel ist "id:eskalationsstufe": Ein anhaltender Alarm behält seine
  /// ID und soll nicht erneut wecken — steigt aber die Eskalationsstufe, ist
  /// das eine neue Lage und der Vollbild-Alarm erscheint wieder.
  final Set<String> _seenCriticalKeys = {};

  void _maybeRaiseCritical(AlertData alert) {
    if (alert.score < 80 || alert.acknowledged) return;
    final key = '${alert.id}:${alert.escalationLevel}';
    if (_seenCriticalKeys.contains(key)) return;
    _seenCriticalKeys.add(key);
    pendingCriticalAlert = alert;
  }

  AppState({required this.api}) {
    _ws = WebSocketService(baseUrl: api.baseUrl, token: api.token);
    _ws.beiAbweisung = _abgewiesen;
    api.beiAbweisung = _abgewiesen;
    _init();
  }

  // --- Abstand der Abrufe, der Lage angepasst ---
  //
  // Vorher wurde starr jede Minute abgefragt, elf Endpunkte je Durchlauf, rund
  // um die Uhr. Bei ruhiger Lage — dem Normalfall — ist das Datenvolumen ohne
  // Gegenwert: Es ändert sich ja nichts.
  //
  // Wichtig: Das verzögert KEINEN Alarm. Der Server schiebt Änderungen über
  // die WebSocket-Verbindung aktiv zu und löst damit sofort einen Abruf aus
  // (siehe _connectWs). Das Abfragen im Takt ist nur das Netz darunter, falls
  // die Verbindung steht oder abgerissen ist.
  static const Duration _taktRuhe = Duration(minutes: 5);
  static const Duration _taktLage = Duration(seconds: 60);
  // Reißt die Verbindung, wird häufiger versucht — aber nicht im Sekundentakt.
  static const Duration _taktGetrennt = Duration(seconds: 30);

  Duration _takt = _taktLage;

  /// Welcher Takt passt zur aktuellen Lage?
  Duration get passenderTakt {
    if (error != null) return _taktGetrennt;
    if (alerts.any((a) => !a.acknowledged)) return _taktLage;
    final stufe = assessment?.level;
    if (stufe != null && stufe != 'ruhe') return _taktLage;
    if ((overview?.overallScore ?? 0) >= 40) return _taktLage;
    return _taktRuhe;
  }

  Future<void> _init() async {
    ruhezeit = await RuhezeitEinstellung.laden();
    await refreshAll();
    _connectWs();
    // Nicht abwarten: Die Lage soll nicht auf die Rollenabfrage warten.
    pruefeZugang();
    _starteTakt();
  }

  void _starteTakt() {
    _pollTimer?.cancel();
    _pollTimer = Timer.periodic(_takt, (_) => refreshAll());
  }

  /// Nach jedem Abruf prüfen, ob der Takt noch passt.
  void _taktAnpassen() {
    final neu = passenderTakt;
    if (neu == _takt) return;
    _takt = neu;
    _starteTakt();
  }

  void _connectWs() {
    _ws.connect();
    _ws.stream.listen((msg) {
      final type = msg['type'] as String?;
      // Server nutzt je nach Stand "update" oder "score_update" — beide
      // akzeptieren, damit die App bei Server-Umbenennungen nicht taub wird.
      if (type == 'update' || type == 'score_update') {
        // Collector-Lauf abgeschlossen — Scores haben sich evtl. geaendert
        refreshAll();
      } else if (type == 'alert') {
        final alertJson = msg['alert'] as Map<String, dynamic>?;
        if (alertJson != null) {
          final alert = AlertData.fromJson(alertJson);
          _maybeRaiseCritical(alert);
        }
        refreshAll();
      }
    });
  }

  /// Meldet, wenn sich die Einsatzerwartung verändert hat.
  ///
  /// Der eigentliche Alarmfall der App: Nicht ein einzelner Messwert weckt,
  /// sondern die Frage, ob für die Bereitschaft etwas daraus folgt.
  Future<void> _meldeStufenwechsel(DeploymentAssessment neu) async {
    final alt = _gemeldeteStufe;
    if (alt == neu.level) return;

    final staerke = bewerteStufenwechsel(
      alteStufe: alt,
      neueStufe: neu.level,
      jetzt: DateTime.now(),
      ruhezeit: ruhezeit,
    );
    _gemeldeteStufe = neu.level;

    // Beim ersten Abruf nach dem Start gibt es keinen Vorzustand. Dann nur
    // wecken, wenn die Lage wirklich ernst ist — sonst schreit die App bei
    // jedem Neustart los.
    if (alt == null && staerke != AlarmStaerke.weckruf) return;

    final anlass = neu.reasons.isNotEmpty ? neu.reasons.first : null;
    final text = stufenwechselText(
      alteStufe: alt,
      neueStufe: neu.level,
      neuesLabel: neu.label,
      anlass: anlass,
    );

    _meldungsId++;
    if (stufenRang(neu.level) < stufenRang(alt)) {
      await NotificationService.showEntwarnung(
        id: _meldungsId, title: text.titel, body: text.text);
    } else {
      await NotificationService.showStufenwechsel(
        id: _meldungsId, title: text.titel, body: text.text, staerke: staerke);
    }

    // Vollbild-Weckruf in der App selbst, wenn sie gerade offen ist
    if (staerke == AlarmStaerke.weckruf) {
      pendingAssessmentAlarm = neu;
    }
  }

  /// Einsatzerwartung, die einen Vollbild-Alarm ausgelöst hat
  DeploymentAssessment? pendingAssessmentAlarm;

  void clearAssessmentAlarm() {
    pendingAssessmentAlarm = null;
    notifyListeners();
  }

  /// Ruhezeiten ändern und sofort anwenden
  Future<void> setRuhezeit(RuhezeitEinstellung neu) async {
    ruhezeit = neu;
    await neu.speichern();
    notifyListeners();
  }

  void clearCriticalAlert() {
    pendingCriticalAlert = null;
  }

  /// Nach Aenderung der Server-URL: Verbindung neu aufbauen.
  void reconnect() {
    // Die Kennungen gelten nur für den alten Server.
    api.verwerfeZwischenspeicher();
    _ws.reset(api.baseUrl, newToken: api.token);
    pruefeZugang();
    refreshAll();
  }

  Future<void> refreshAll() async {
    try {
      final results = await Future.wait([
        api.fetchOverview(),
        api.fetchAlerts(),
        api.fetchWaterStations(),
        api.fetchWeatherWarnings(),
        api.fetchFireRisk(),
        api.fetchTraffic(),
        api.fetchThresholds(),
        api.fetchOfficialWarnings(),
        api.fetchAirQuality(),
        api.fetchPendingFeedback(),
        api.fetchAssessment(),
      ]);

      // Der Lageüberblick ist der Gesundheitstest: Kommt er nicht, ist der
      // Server nicht erreichbar, und dann wird GAR NICHTS übernommen.
      //
      // Vorher stand hier schlicht `overview = results[0]` und darunter
      // `alerts = results[1] ?? []`. Ein einziger misslungener Durchlauf
      // setzte damit alles zurück, und weil der Lagebild-Bildschirm bei
      // `overview == null` die Fehlerseite zeigt, verschwand die komplette
      // Lage hinter einem "Verbindung fehlgeschlagen". Genau das war der
      // gemeldete Fehler: Die App verliert die Verbindung und zeigt nur noch
      // Error.
      //
      // Dass die Listen dabei auf `[]` fielen statt auf `null`, machte es
      // schlimmer: Ein fehlgeschlagener Abruf ist in der API-Schicht nicht
      // von "es gibt nichts" zu unterscheiden (jede fetch-Methode gibt im
      // Fehlerfall `[]` zurück). Deshalb entscheidet hier EIN Signal über
      // alle — und nicht jede Liste für sich.
      //
      // Für ein Warnsystem ist ein alter Stand mit sichtbarem Alter brauchbar;
      // eine leere Fehlerseite ist es nicht.
      final neuesOverview = results[0] as OverviewData?;
      if (neuesOverview == null) {
        failedAttempts++;
        error = api.letzterStatus == 401
            ? 'Gerät nicht gekoppelt oder gesperrt'
            : 'Verbindung fehlgeschlagen';
        wsConnected = _ws.isConnected;
        loading = false;
        _taktAnpassen();
        notifyListeners();
        return;
      }

      overview = neuesOverview;
      alerts = results[1] as List<AlertData>? ?? [];
      waterStations = results[2] as List<WaterStation>? ?? [];
      weatherWarnings = results[3] as List<WeatherWarning>? ?? [];
      fireRisks = results[4] as List<FireRiskData>? ?? [];
      trafficEvents = results[5] as List<TrafficEventData>? ?? [];
      thresholds = results[6] as List<Map<String, dynamic>>? ?? [];
      officialWarnings = results[7] as List<OfficialWarningData>? ?? [];
      airQuality = results[8] as List<AirQualityReading>? ?? [];
      pendingFeedback = results[9] as List<AlertData>? ?? [];

      // Fällt nur dieser eine Abruf aus, lieber den letzten Stand behalten
      // als die Einsatzerwartung verschwinden zu lassen.
      final neu = results[10] as DeploymentAssessment?;
      if (neu != null) {
        assessment = neu;
        await _meldeStufenwechsel(neu);
      }

      lastSuccess = DateTime.now();
      failedAttempts = 0;
      error = null;
      // Ein falsches oder gesperrtes Token beantwortet der Server in JEDEM
      // Modus mit 401 — kam die Lage durch, ist der Zugang in Ordnung.
      kopplungNoetig = false;

      // Fallback: Kritische Alarme auch ohne WS-Event erkennen (z.B. App
      // war im Hintergrund, Poll findet neuen unquittierten Alarm >= 80).
      for (final a in alerts) {
        _maybeRaiseCritical(a);
      }
    } catch (e) {
      failedAttempts++;
      error = 'Verbindung fehlgeschlagen';
    }
    wsConnected = _ws.isConnected;
    loading = false;
    _taktAnpassen();
    notifyListeners();
  }

  Future<bool> acknowledgeAlert(int alertId) async {
    final ok = await api.acknowledgeAlert(alertId);
    if (ok) await refreshAll();
    return ok;
  }

  Future<void> fetchScoring() async {
    liveScoring = await api.fetchLiveScoring();
    notifyListeners();
  }

  /// Rückmeldung abgeben — das System lernt daraus.
  Future<bool> submitFeedback({
    required int alertId,
    required FeedbackOutcome outcome,
    String? deploymentType,
    int? forcesCount,
    int? severityRating,
    String? notes,
  }) async {
    final ok = await api.submitFeedback(
      alertId: alertId,
      outcome: outcome,
      deploymentType: deploymentType,
      forcesCount: forcesCount,
      severityRating: severityRating,
      notes: notes,
    );
    if (ok) {
      pendingFeedback.removeWhere((a) => a.id == alertId);
      notifyListeners();
      await refreshAll();
    }
    return ok;
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _ws.dispose();
    super.dispose();
  }
}
