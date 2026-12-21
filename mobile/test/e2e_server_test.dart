// Ende-zu-Ende gegen einen echten Server. Läuft nur, wenn er angegeben ist:
//
//   docker exec fws-backend python -m app.werkzeuge.kopplung --rolle einsatz
//   FWS_E2E_SERVER=http://127.0.0.1:8010 FWS_E2E_CODE=ABCD-EFGH flutter test test/e2e_server_test.dart
//
// Der Server sollte im Modus "pflicht" laufen — dann prüft der Test auch,
// dass ohne Token nichts durchkommt.
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:fruewarnsystem/services/api_service.dart';
import 'package:fruewarnsystem/services/websocket_service.dart';

void main() {
  final server = Platform.environment['FWS_E2E_SERVER'];
  final code = Platform.environment['FWS_E2E_CODE'];
  final aus = server == null || code == null
      ? 'FWS_E2E_SERVER und FWS_E2E_CODE nicht gesetzt'
      : null;

  late String token;

  test('Kopplung, Rolle, Lesen, Rechte, Live-Verbindung', () async {
    // Ohne Token: Im Modus pflicht kommt keine Lage.
    final anonym = ApiService(baseUrl: server!);
    final zAnonym = await anonym.fetchZugang();
    final modus = zAnonym?['modus'];
    if (modus == 'pflicht') {
      var abgewiesen = false;
      anonym.beiAbweisung = () => abgewiesen = true;
      expect(await anonym.fetchOverview(), isNull);
      expect(abgewiesen, isTrue);
    }

    // Kopplung mit dem Einmal-Code
    final e = await anonym.koppeln(server: server, code: code!, geraetName: 'E2E-Test');
    expect(e.fehler, isNull);
    token = e.token!;
    expect(token.startsWith('fws_'), isTrue);

    // Zweites Einlösen desselben Codes scheitert
    final nochmal = await anonym.koppeln(server: server, code: code, geraetName: 'x');
    expect(nochmal.ok, isFalse);

    // Mit Token: Lage kommt, Rolle stimmt
    final api = ApiService(baseUrl: server, token: token);
    final z = await api.fetchZugang();
    expect(z!['angemeldet'], isTrue);
    expect(z['rolle'], e.rolle);
    expect(await api.fetchOverview(), isNotNull);
    expect((await api.fetchAlerts()), isA<List>());

    // Admin-Funktion mit Rolle einsatz: verständliche Absage
    if (e.rolle == 'einsatz') {
      expect(await api.recomputeCalibration(), isFalse);
      expect(api.letzterStatus, 403);
      expect(api.fehlerText('x'), contains('Keine Berechtigung'));
    }

    // Live-Verbindung mit Token: angenommen
    final ws = WebSocketService(baseUrl: server, token: token);
    var abgewiesen = false;
    ws.beiAbweisung = () => abgewiesen = true;
    ws.connect();
    await Future.delayed(const Duration(seconds: 3));
    expect(abgewiesen, isFalse);
    ws.dispose();

    // ... mit falschem Token: 4401
    final falsch = WebSocketService(baseUrl: server, token: 'fws_falsch');
    var falschAbgewiesen = false;
    falsch.beiAbweisung = () => falschAbgewiesen = true;
    falsch.connect();
    final ende = DateTime.now().add(const Duration(seconds: 8));
    while (!falschAbgewiesen && DateTime.now().isBefore(ende)) {
      await Future.delayed(const Duration(milliseconds: 100));
    }
    expect(falschAbgewiesen, isTrue);
    falsch.dispose();

    // Rohe Gegenprobe: Was schickt der Server nach der Anmeldung?
    final roh = await WebSocket.connect('${server.replaceFirst('http', 'ws')}/ws');
    roh.add(jsonEncode({'typ': 'anmeldung', 'token': token}));
    final antwort = jsonDecode(await roh.first as String) as Map<String, dynamic>;
    expect(antwort['typ'], 'angemeldet');
    await roh.close();
  }, skip: aus, timeout: const Timeout(Duration(seconds: 60)));
}
