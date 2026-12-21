import 'dart:convert';
import 'package:http/http.dart' as http;
import '../models/api_models.dart';

class ApiService {
  String baseUrl;

  /// EIN Client für alle Abrufe.
  ///
  /// Vorher öffnete jeder Aufruf über `http.get` eine eigene Verbindung. Ein
  /// Durchlauf fragt elf Endpunkte ab — das waren elf neue Verbindungen alle
  /// paar Sekunden, und auf Mobilfunk reißt davon regelmäßig eine ab. Ein
  /// wiederverwendeter Client hält die Verbindung offen.
  final http.Client _client = http.Client();

  ApiService({this.baseUrl = 'http://10.0.2.2:8000'});

  void dispose() {
    _client.close();
    verwerfeZwischenspeicher();
  }

  /// Ein kurzer Aussetzer darf keinen Fehler erzeugen.
  ///
  /// Vorher galt ein einziger misslungener Abruf sofort als "Verbindung
  /// fehlgeschlagen". Bei einem Warnsystem, das im Minutentakt abfragt, ist
  /// ein einzelner Aussetzer aber der Normalfall — erst mehrere hintereinander
  /// sind ein echtes Problem.
  static const int _versuche = 2;
  static const Duration _wartenVorWiederholung = Duration(milliseconds: 600);

  /// Kennung und letzter Inhalt je Endpunkt.
  ///
  /// Der Server schickt zu jeder Antwort eine Kennung (ETag) aus ihrem
  /// Inhalt. Schicken wir sie beim nächsten Mal mit und hat sich nichts
  /// geändert, antwortet er mit 304 und OHNE Inhalt — bei einer ruhigen Lage,
  /// also dem Normalfall, kostet ein Abruf dann nur noch die Kopfzeilen.
  ///
  /// Die App läuft auf Mobilfunk: Elf Endpunkte im Minutentakt waren
  /// unkomprimiert rund 6 GB im Monat. Mit Kompression und diesem Verfahren
  /// bleiben davon etwa 160 MB.
  final Map<String, String> _etags = {};
  final Map<String, Map<String, dynamic>> _letzterStand = {};

  /// Zwischenspeicher leeren — nach einem Serverwechsel ist er wertlos.
  void verwerfeZwischenspeicher() {
    _etags.clear();
    _letzterStand.clear();
  }

  Future<Map<String, dynamic>?> _getJson(String path) async {
    for (var versuch = 1; versuch <= _versuche; versuch++) {
      try {
        final kennung = _etags[path];
        final resp = await _client.get(
          Uri.parse('$baseUrl$path'),
          headers: {
            'Accept': 'application/json',
            'Accept-Encoding': 'gzip',
            if (kennung != null) 'If-None-Match': kennung,
          },
        ).timeout(const Duration(seconds: 15));

        // Unverändert: Der Server hat nichts geschickt, wir nehmen den
        // letzten Stand. Das ist KEIN veralteter Wert aus einem blinden
        // Zwischenspeicher — der Server hat gerade bestätigt, dass er
        // weiterhin gilt.
        if (resp.statusCode == 304) {
          final stand = _letzterStand[path];
          if (stand != null) return stand;
          // Kennung ohne Inhalt: einmal ohne Kennung nachfordern.
          _etags.remove(path);
          continue;
        }

        if (resp.statusCode == 200) {
          final daten = jsonDecode(resp.body) as Map<String, dynamic>;
          final neueKennung = resp.headers['etag'];
          if (neueKennung != null) {
            _etags[path] = neueKennung;
            _letzterStand[path] = daten;
          }
          return daten;
        }
        // Serverseitige Fehler (5xx) sind oft vorübergehend, 4xx nicht —
        // einen Tippfehler im Pfad wiederholt zu senden bringt nichts.
        if (resp.statusCode < 500) return null;
      } catch (_) {
        // Zeitüberschreitung oder Verbindungsabbruch: noch einmal versuchen.
      }
      if (versuch < _versuche) await Future.delayed(_wartenVorWiederholung);
    }
    return null;
  }

  Future<OverviewData?> fetchOverview() async {
    final data = await _getJson('/api/dashboard/overview');
    return data != null ? OverviewData.fromJson(data) : null;
  }

  Future<List<WaterStation>> fetchWaterStations() async {
    final data = await _getJson('/api/dashboard/water');
    if (data == null) return [];
    return (data['stations'] as List? ?? [])
        .map((s) => WaterStation.fromJson(s as Map<String, dynamic>))
        .toList();
  }

  Future<List<WeatherWarning>> fetchWeatherWarnings() async {
    final data = await _getJson('/api/dashboard/weather');
    if (data == null) return [];
    return (data['warnings'] as List? ?? [])
        .map((w) => WeatherWarning.fromJson(w as Map<String, dynamic>))
        .toList();
  }

  Future<List<FireRiskData>> fetchFireRisk() async {
    final data = await _getJson('/api/dashboard/fire');
    if (data == null) return [];
    return (data['risks'] as List? ?? [])
        .map((r) => FireRiskData.fromJson(r as Map<String, dynamic>))
        .toList();
  }

  Future<List<TrafficEventData>> fetchTraffic() async {
    final data = await _getJson('/api/dashboard/traffic');
    if (data == null) return [];
    return (data['events'] as List? ?? [])
        .map((e) => TrafficEventData.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  Future<List<AlertData>> fetchAlerts({bool activeOnly = true}) async {
    final data = await _getJson('/api/dashboard/alerts?active_only=$activeOnly');
    if (data == null) return [];
    return (data['alerts'] as List? ?? [])
        .map((a) => AlertData.fromJson(a as Map<String, dynamic>))
        .toList();
  }

  Future<bool> acknowledgeAlert(int alertId) async {
    try {
      final resp = await http.post(
        Uri.parse('$baseUrl/api/dashboard/alerts/$alertId/acknowledge'),
      ).timeout(const Duration(seconds: 10));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<Map<String, dynamic>?> fetchLiveScoring() async {
    return _getJson('/api/dashboard/scoring/live');
  }

  /// Server-Format: {"history": [{"category", "score", "calculated_at"}]}
  Future<List<ScoreHistoryPoint>> fetchScoreHistory({
    String? category,
    int hours = 24,
  }) async {
    var path = '/api/dashboard/history/risk-scores?hours=$hours';
    if (category != null) path += '&category=$category';
    final data = await _getJson(path);
    if (data == null) return [];
    return (data['history'] as List? ?? [])
        .map((p) => ScoreHistoryPoint.fromJson(p as Map<String, dynamic>))
        .toList();
  }

  /// Server-Format: {"thresholds": [{id, category, name, condition, ...}]}
  Future<List<Map<String, dynamic>>> fetchThresholds() async {
    final data = await _getJson('/api/dashboard/thresholds');
    if (data == null) return [];
    return (data['thresholds'] as List? ?? [])
        .map((t) => t as Map<String, dynamic>)
        .toList();
  }

  Future<List<OfficialWarningData>> fetchOfficialWarnings() async {
    final data = await _getJson('/api/dashboard/warnings');
    if (data == null) return [];
    return (data['warnings'] as List? ?? [])
        .map((w) => OfficialWarningData.fromJson(w as Map<String, dynamic>))
        .toList();
  }

  Future<List<AirQualityReading>> fetchAirQuality() async {
    final data = await _getJson('/api/dashboard/air-quality');
    if (data == null) return [];
    return (data['readings'] as List? ?? [])
        .map((r) => AirQualityReading.fromJson(r as Map<String, dynamic>))
        .toList();
  }

  Future<List<NewsItemData>> fetchNews({int limit = 30}) async {
    final data = await _getJson('/api/dashboard/news?limit=$limit');
    if (data == null) return [];
    return (data['items'] as List? ?? [])
        .map((n) => NewsItemData.fromJson(n as Map<String, dynamic>))
        .toList();
  }

  // --- Lernschleife: Rückmeldungen und Kalibrierung ---

  /// Rückmeldung zu einem Alarm: kam es zum Einsatz?
  Future<bool> submitFeedback({
    required int alertId,
    required FeedbackOutcome outcome,
    String? deploymentType,
    int? forcesCount,
    int? severityRating,
    String? notes,
    String? reportedBy,
  }) async {
    try {
      final resp = await http.post(
        Uri.parse('$baseUrl/api/dashboard/alerts/$alertId/feedback'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'outcome': outcome.apiValue,
          if (deploymentType != null) 'deployment_type': deploymentType,
          if (forcesCount != null) 'forces_count': forcesCount,
          if (severityRating != null) 'severity_rating': severityRating,
          if (notes != null) 'notes': notes,
          if (reportedBy != null) 'reported_by': reportedBy,
        }),
      ).timeout(const Duration(seconds: 15));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  /// Alarme, zu denen noch eine Rückmeldung fehlt
  Future<List<AlertData>> fetchPendingFeedback() async {
    final data = await _getJson('/api/dashboard/alerts/pending-feedback');
    if (data == null) return [];
    return (data['alerts'] as List? ?? [])
        .map((a) => AlertData.fromJson(a as Map<String, dynamic>))
        .toList();
  }

  /// Einsatz melden — auch nachträglich und ohne vorherigen Alarm
  Future<Map<String, dynamic>?> logDeployment({
    required String category,
    required String title,
    String? description,
    DateTime? occurredAt,
    int? forcesCount,
    int? severityRating,
    String? reportedBy,
  }) async {
    try {
      final resp = await http.post(
        Uri.parse('$baseUrl/api/dashboard/deployments'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'category': category,
          'title': title,
          if (description != null) 'description': description,
          if (occurredAt != null) 'occurred_at': occurredAt.toUtc().toIso8601String(),
          if (forcesCount != null) 'forces_count': forcesCount,
          if (severityRating != null) 'severity_rating': severityRating,
          if (reportedBy != null) 'reported_by': reportedBy,
        }),
      ).timeout(const Duration(seconds: 15));
      if (resp.statusCode == 200) {
        return jsonDecode(resp.body) as Map<String, dynamic>;
      }
    } catch (_) {}
    return null;
  }

  Future<List<DeploymentData>> fetchDeployments({int days = 180}) async {
    final data = await _getJson('/api/dashboard/deployments?days=$days');
    if (data == null) return [];
    return (data['deployments'] as List? ?? [])
        .map((d) => DeploymentData.fromJson(d as Map<String, dynamic>))
        .toList();
  }

  Future<bool> deleteDeployment(int id) async {
    try {
      final resp = await http
          .delete(Uri.parse('$baseUrl/api/dashboard/deployments/$id'))
          .timeout(const Duration(seconds: 10));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  /// Konkrete Stromausfälle in der Region (Störungsauskunft)
  Future<PowerOutageReport?> fetchOutages() async {
    final data = await _getJson('/api/dashboard/outages');
    return data != null ? PowerOutageReport.fromJson(data) : null;
  }

  /// Stromnetz im Detail: Erzeugungsmix, Netzlast, Preis, Prognose
  Future<PowerDetail?> fetchPowerDetail({int hours = 24}) async {
    final data = await _getJson('/api/dashboard/power?hours=$hours');
    return data != null ? PowerDetail.fromJson(data) : null;
  }

  Future<CalibrationReport?> fetchCalibration() async {
    final data = await _getJson('/api/dashboard/calibration');
    return data != null ? CalibrationReport.fromJson(data) : null;
  }

  Future<bool> recomputeCalibration() async {
    try {
      final resp = await http
          .post(Uri.parse('$baseUrl/api/dashboard/calibration/recompute'))
          .timeout(const Duration(seconds: 60));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  /// Lagebericht abrufen. Der Server liefert aus dem Zwischenspeicher und
  /// antwortet daher sofort — die Erzeugung läuft im Hintergrund.
  Future<SituationReport?> fetchReport() async {
    final data = await _getJson('/api/dashboard/report');
    return data != null ? SituationReport.fromJson(data) : null;
  }

  // --- Wissensdatenbank und Einsatzerwartung ---

  /// Was folgt aus der aktuellen Lage für die Bereitschaft Troisdorf?
  Future<DeploymentAssessment?> fetchAssessment() async {
    final data = await _getJson('/api/dashboard/assessment');
    return data != null ? DeploymentAssessment.fromJson(data) : null;
  }

  Future<List<KnowledgeEntryData>> fetchKnowledge({
    String? kind,
    String? scope,
    String? query,
  }) async {
    final params = <String>[];
    if (kind != null) params.add('kind=$kind');
    if (scope != null) params.add('scope=$scope');
    if (query != null && query.isNotEmpty) {
      params.add('query=${Uri.encodeQueryComponent(query)}');
    }
    final suffix = params.isEmpty ? '' : '?${params.join('&')}';
    final data = await _getJson('/api/dashboard/knowledge$suffix');
    if (data == null) return [];
    return (data['entries'] as List? ?? [])
        .map((e) => KnowledgeEntryData.fromJson(e as Map<String, dynamic>))
        .toList();
  }

  /// Eigenes Wissen einpflegen — AAO, interne Einsatzplanung, Erfahrungen
  Future<bool> addKnowledge({
    required String kind,
    required String scope,
    required String title,
    required String body,
    List<String>? categories,
    List<String>? tags,
    String? source,
    String? createdBy,
  }) async {
    try {
      final resp = await http.post(
        Uri.parse('$baseUrl/api/dashboard/knowledge'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'kind': kind,
          'scope': scope,
          'title': title,
          'body': body,
          if (categories != null) 'categories': categories,
          if (tags != null) 'tags': tags,
          if (source != null) 'source': source,
          if (createdBy != null) 'created_by': createdBy,
        }),
      ).timeout(const Duration(seconds: 15));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  Future<bool> deleteKnowledge(int id) async {
    try {
      final resp = await http
          .delete(Uri.parse('$baseUrl/api/dashboard/knowledge/$id'))
          .timeout(const Duration(seconds: 10));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }

  /// Neuberechnung anstoßen, ohne auf das LLM zu warten
  Future<bool> triggerReportGeneration() async {
    try {
      final resp = await http
          .post(Uri.parse('$baseUrl/api/dashboard/report/generate'))
          .timeout(const Duration(seconds: 15));
      return resp.statusCode == 200;
    } catch (_) {
      return false;
    }
  }
}
