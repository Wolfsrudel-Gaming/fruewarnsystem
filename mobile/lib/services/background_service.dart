import 'dart:async';
import 'dart:convert';
import 'dart:ui';

import 'package:flutter/foundation.dart' show visibleForTesting;

import 'package:flutter_background_service/flutter_background_service.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import 'notification_service.dart';
import 'zugang.dart';

/// Hintergrund-Dienst: hält auch bei geschlossener App eine Verbindung
/// zum Frühwarnsystem (WebSocket + Polling-Fallback) und schlägt bei
/// neuen Alarmen Alarm — kritische (Score >= 80) als Vollbild-Weckruf.
class BackgroundAlarmService {
  static const _prefEnabled = 'bg_service_enabled';
  static const _prefSeenIds = 'bg_seen_alert_ids';

  static Future<bool> isEnabled() async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getBool(_prefEnabled) ?? true;
  }

  /// Nach Kopplung, Entkopplung oder Serverwechsel: Der Dienst liest
  /// Adresse und Token neu und verbindet sich neu.
  static void zugangGeaendert() => benachrichtigeDienst();

  /// Austauschbar für Tests — dort gibt es keinen Hintergrunddienst.
  @visibleForTesting
  static void Function() benachrichtigeDienst =
      () => FlutterBackgroundService().invoke('zugang_neu');

  static Future<void> setEnabled(bool enabled) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(_prefEnabled, enabled);
    final service = FlutterBackgroundService();
    if (enabled) {
      await service.startService();
    } else {
      service.invoke('stop');
    }
  }

  static Future<void> initialize() async {
    final service = FlutterBackgroundService();
    final enabled = await isEnabled();

    await service.configure(
      androidConfiguration: AndroidConfiguration(
        onStart: onStart,
        isForegroundMode: true,
        autoStart: enabled,
        autoStartOnBoot: enabled,
        notificationChannelId: NotificationService.serviceChannelId,
        initialNotificationTitle: 'DRK Frühwarnsystem',
        initialNotificationContent: 'Überwachung aktiv',
        foregroundServiceNotificationId: 888,
        foregroundServiceTypes: [AndroidForegroundType.dataSync],
      ),
      iosConfiguration: IosConfiguration(),
    );
  }
}

@pragma('vm:entry-point')
void onStart(ServiceInstance service) async {
  DartPluginRegistrant.ensureInitialized();
  await NotificationService.initialize();

  WebSocketChannel? channel;
  Timer? reconnectTimer;
  Timer? pollTimer;
  var stopped = false;

  Future<String> baseUrl() => gespeicherterServer();

  Map<String, String> kopf(String? token) => {
        'Accept': 'application/json',
        if (token != null && token.isNotEmpty) 'Authorization': 'Bearer $token',
      };

  /// Der Server weist uns ab. Einmal deutlich warnen, nicht bei jedem
  /// Versuch — der Merker steht in den Prefs, damit auch ein Neustart des
  /// Dienstes nicht erneut meldet.
  Future<void> abgewiesen() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    if (prefs.getBool(ZugangsSpeicher.prefAbgewiesen) == true &&
        prefs.getBool('bg_abweisung_gemeldet') == true) {
      return;
    }
    await prefs.setBool(ZugangsSpeicher.prefAbgewiesen, true);
    await prefs.setBool('bg_abweisung_gemeldet', true);
    await NotificationService.showZugangVerloren();
  }

  Future<void> angenommen() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    if (prefs.getBool('bg_abweisung_gemeldet') == true) {
      await prefs.setBool('bg_abweisung_gemeldet', false);
      await prefs.setBool(ZugangsSpeicher.prefAbgewiesen, false);
      await NotificationService.clearZugangVerloren();
    }
  }

  Future<void> handleAlert(Map<String, dynamic> alert) async {
    final id = alert['id'] as int? ?? 0;
    final score = (alert['score'] as num?)?.toDouble() ?? 0;
    final level = alert['escalation_level'] as int? ?? 0;
    final acknowledged = alert['acknowledged'] as bool? ?? false;
    if (acknowledged) return;

    // Der Server schreibt einen anhaltenden Alarm fort, statt ihn zu
    // wiederholen — die ID bleibt also gleich. Die Eskalationsstufe gehoert
    // deshalb in den Schluessel: verschaerft sich die Lage, wird erneut
    // geweckt, unveraenderte Wiederholungen bleiben still.
    final key = '$id:$level';

    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    final seen = prefs.getStringList(BackgroundAlarmService._prefSeenIds) ?? [];
    if (seen.contains(key)) return;
    seen.add(key);
    // Liste begrenzen, damit die Prefs nicht unbegrenzt wachsen
    while (seen.length > 200) {
      seen.removeAt(0);
    }
    await prefs.setStringList(BackgroundAlarmService._prefSeenIds, seen);

    final critical = score >= 80;
    final escalated = alert['_escalation'] as bool? ?? false;
    await NotificationService.showAlert(
      id: id,
      title: critical
          ? '🔴 KRITISCHER ALARM (Score ${score.round()})'
          : escalated
              ? '⚠️ Lage verschärft: Score ${score.round()}'
              : '⚠️ Alarm: Score ${score.round()}',
      body: '${alert['title'] ?? ''}\n${alert['description'] ?? ''}',
      critical: critical,
    );
  }

  Future<void> pollAlerts() async {
    try {
      final url = await baseUrl();
      final token = await ZugangsSpeicher.token();
      final resp = await http
          .get(Uri.parse('$url/api/dashboard/alerts?active_only=true'),
              headers: kopf(token))
          .timeout(const Duration(seconds: 20));
      if (resp.statusCode == 401) {
        await abgewiesen();
        return;
      }
      if (resp.statusCode != 200) return;
      await angenommen();
      final data = jsonDecode(resp.body) as Map<String, dynamic>;
      for (final a in (data['alerts'] as List? ?? [])) {
        await handleAlert(a as Map<String, dynamic>);
      }
    } catch (_) {}
  }

  // connect und scheduleReconnect rufen sich gegenseitig auf
  late final Future<void> Function() connect;

  void scheduleReconnect(WebSocketChannel? von) {
    // Rückruf einer schon ersetzten Verbindung ignorieren.
    if (von != null && !identical(von, channel)) return;
    if (stopped) return;
    var warten = const Duration(seconds: 30);
    if (von?.closeCode == wsNichtAngemeldet) {
      abgewiesen();
      // Ohne neues Token wird es nicht besser; nach einer Kopplung weckt
      // uns 'zugang_neu' ohnehin sofort.
      warten = const Duration(minutes: 5);
    }
    reconnectTimer?.cancel();
    reconnectTimer = Timer(warten, connect);
  }

  connect = () async {
    if (stopped) return;
    try {
      final url = await baseUrl();
      final token = await ZugangsSpeicher.token();
      final wsUrl = url.replaceFirst('http', 'ws');
      final ch = WebSocketChannel.connect(Uri.parse('$wsUrl/ws'));
      channel = ch;
      // Fehler beim Aufbau kommen auch über den Strom (onError) — hier nur
      // verhindern, dass `ready` sie zusätzlich unbehandelt wirft.
      ch.ready.catchError((_) {});
      // Token als erste Nachricht, nicht in der URL (die steht in Logs).
      if (token != null && token.isNotEmpty) {
        ch.sink.add(jsonEncode({'typ': 'anmeldung', 'token': token}));
      }
      ch.stream.listen(
        (data) {
          try {
            final msg = jsonDecode(data as String) as Map<String, dynamic>;
            if (msg['typ'] == 'angemeldet') {
              angenommen();
            } else if (msg['type'] == 'alert' && msg['alert'] is Map<String, dynamic>) {
              // Der Eskalations-Marker steht auf Nachrichtenebene
              handleAlert({
                ...msg['alert'] as Map<String, dynamic>,
                '_escalation': msg['escalation'] ?? false,
              });
            } else if (msg['type'] == 'update' || msg['type'] == 'score_update') {
              // Scores haben sich geaendert — koennte ein neuer Alarm sein,
              // den wir per WS nicht direkt gesehen haben.
              pollAlerts();
            }
          } catch (_) {}
        },
        onError: (_) => scheduleReconnect(ch),
        onDone: () => scheduleReconnect(ch),
      );
    } catch (_) {
      scheduleReconnect(null);
    }
  };

  service.on('zugang_neu').listen((_) async {
    reconnectTimer?.cancel();
    final alt = channel;
    channel = null;
    await alt?.sink.close();
    await connect();
    await pollAlerts();
  });

  service.on('stop').listen((_) async {
    stopped = true;
    reconnectTimer?.cancel();
    pollTimer?.cancel();
    channel?.sink.close();
    await service.stopSelf();
  });

  await connect();
  // Polling-Fallback: fängt Alarme ab, die während WS-Ausfällen entstanden sind
  pollTimer = Timer.periodic(const Duration(minutes: 3), (_) => pollAlerts());
  await pollAlerts();
}
