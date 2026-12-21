import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:fruewarnsystem/services/api_service.dart';
import 'package:fruewarnsystem/services/websocket_service.dart';
import 'package:fruewarnsystem/services/zugang.dart';

/// Kleiner Ersatz-Server: zeichnet Anfragen auf und antwortet nach Vorgabe.
class FakeServer {
  late HttpServer _server;
  final anfragen = <HttpRequest>[];
  final kopfzeilen = <Map<String, String>>[];
  final wsNachrichten = <String>[];
  final wsPfade = <String>[];
  int Function(HttpRequest r) status = (_) => 200;
  Object Function(HttpRequest r) antwort = (_) => {'ok': true};

  /// Verhalten der Live-Verbindung: true = annehmen, false = mit 4401 schließen.
  bool Function(String? ersteNachricht) wsAnnehmen = (_) => true;

  String get url => 'http://127.0.0.1:${_server.port}';

  Future<void> start() async {
    _server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    _server.listen((r) async {
      if (r.uri.path == '/ws') {
        wsPfade.add(r.uri.toString());
        final ws = await WebSocketTransformer.upgrade(r);
        String? erste;
        ws.listen((m) {
          wsNachrichten.add(m as String);
          if (erste == null) {
            erste = m;
            if (wsAnnehmen(erste)) {
              ws.add(jsonEncode({'typ': 'angemeldet', 'rolle': 'einsatz'}));
            } else {
              ws.close(4401, 'nicht angemeldet');
            }
          }
        });
        return;
      }
      anfragen.add(r);
      final k = <String, String>{};
      r.headers.forEach((n, v) => k[n.toLowerCase()] = v.join(','));
      kopfzeilen.add(k);
      await utf8.decoder.bind(r).join();
      r.response.statusCode = status(r);
      r.response.headers.contentType = ContentType.json;
      r.response.write(jsonEncode(antwort(r)));
      await r.response.close();
    });
  }

  Future<void> stop() => _server.close(force: true);
}

void main() {
  late FakeServer s;

  setUp(() async {
    s = FakeServer();
    await s.start();
  });
  tearDown(() => s.stop());

  group('ApiService', () {
    test('schickt das Token bei Lese- und Schreibzugriffen mit', () async {
      final api = ApiService(baseUrl: s.url, token: 'fws_geheim');
      await api.fetchLiveScoring();
      await api.acknowledgeAlert(7);
      await api.deleteDeployment(3);
      expect(s.kopfzeilen.length, 3);
      for (final k in s.kopfzeilen) {
        expect(k['authorization'], 'Bearer fws_geheim');
      }
      // Das Token steht nie in der URL.
      for (final r in s.anfragen) {
        expect(r.uri.toString().contains('fws_geheim'), isFalse);
      }
    });

    test('ohne Token kein Authorization-Kopf', () async {
      final api = ApiService(baseUrl: s.url);
      await api.fetchLiveScoring();
      expect(s.kopfzeilen.single.containsKey('authorization'), isFalse);
    });

    test('401 meldet die Abweisung, auch beim Lesen', () async {
      s.status = (_) => 401;
      final api = ApiService(baseUrl: s.url, token: 'fws_gesperrt');
      var gemeldet = 0;
      api.beiAbweisung = () => gemeldet++;
      expect(await api.fetchOverview(), isNull);
      expect(gemeldet, greaterThan(0));
      expect(api.fehlerText('x'), contains('koppeln'));
    });

    test('403 heißt „keine Berechtigung", nicht „fehlgeschlagen"', () async {
      s.status = (_) => 403;
      final api = ApiService(baseUrl: s.url, token: 'fws_lesen');
      expect(await api.acknowledgeAlert(1), isFalse);
      expect(api.letzterStatus, 403);
      expect(api.fehlerText('Quittieren fehlgeschlagen'),
          contains('Keine Berechtigung'));
    });

    test('Netzfehler bleibt ein Netzfehler', () async {
      final api = ApiService(baseUrl: 'http://127.0.0.1:1', token: 't');
      expect(await api.acknowledgeAlert(1), isFalse);
      expect(api.fehlerText('Quittieren fehlgeschlagen'),
          'Quittieren fehlgeschlagen');
    });

    test('Koppeln tauscht den Code gegen ein Token', () async {
      s.antwort = (_) => {
            'token': 'fws_neu',
            'rolle': 'einsatz',
            'name': 'Handy',
            'geraet_id': 5,
          };
      final api = ApiService(baseUrl: 'https://anderer.example');
      final e = await api.koppeln(server: s.url, code: 'ABCD-EFGH', geraetName: 'Handy');
      expect(e.ok, isTrue);
      expect(e.token, 'fws_neu');
      expect(e.rolle, 'einsatz');
      expect(e.geraetId, 5);
      expect(s.anfragen.single.uri.path, '/api/auth/geraet');
      // Beim Koppeln gibt es noch kein Token — keins mitschicken.
      expect(s.kopfzeilen.single.containsKey('authorization'), isFalse);
    });

    test('Koppeln: verständliche Fehler', () async {
      final api = ApiService();
      s.status = (_) => 401;
      expect((await api.koppeln(server: s.url, code: 'X', geraetName: 'h')).fehler,
          contains('ungültig'));
      s.status = (_) => 429;
      expect((await api.koppeln(server: s.url, code: 'X', geraetName: 'h')).fehler,
          contains('Fehlversuche'));
      expect(
          (await api.koppeln(server: 'http://127.0.0.1:1', code: 'X', geraetName: 'h'))
              .fehler,
          contains('nicht erreichbar'));
    });

    test('fetchZugang erkennt die Abweisung', () async {
      s.status = (_) => 401;
      final api = ApiService(baseUrl: s.url, token: 'fws_alt');
      final z = await api.fetchZugang();
      expect(z!['abgewiesen'], isTrue);
    });
  });

  group('WebSocketService', () {
    test('Token geht als erste Nachricht, nicht in die URL', () async {
      final ws = WebSocketService(baseUrl: s.url, token: 'fws_geheim');
      ws.connect();
      await _warteBis(() => s.wsNachrichten.isNotEmpty);
      final erste = jsonDecode(s.wsNachrichten.first) as Map<String, dynamic>;
      expect(erste['typ'], 'anmeldung');
      expect(erste['token'], 'fws_geheim');
      expect(s.wsPfade.single.contains('fws_geheim'), isFalse);
      ws.dispose();
    });

    test('Anmeldebestätigung geht nicht als Lagenachricht durch', () async {
      final ws = WebSocketService(baseUrl: s.url, token: 'fws_geheim');
      final empfangen = <Map<String, dynamic>>[];
      final sub = ws.stream.listen(empfangen.add);
      ws.connect();
      await _warteBis(() => s.wsNachrichten.isNotEmpty);
      await Future.delayed(const Duration(milliseconds: 200));
      expect(empfangen, isEmpty);
      await sub.cancel();
      ws.dispose();
    });

    test('Schließcode 4401 meldet die Abweisung', () async {
      s.wsAnnehmen = (_) => false;
      final ws = WebSocketService(baseUrl: s.url, token: 'fws_gesperrt');
      var gemeldet = 0;
      ws.beiAbweisung = () => gemeldet++;
      ws.connect();
      await _warteBis(() => gemeldet > 0);
      expect(gemeldet, 1);
      ws.dispose();
    });

    test('Konstante passt zum Server', () {
      expect(wsNichtAngemeldet, 4401);
    });
  });
}

Future<void> _warteBis(bool Function() bedingung,
    {Duration max = const Duration(seconds: 5)}) async {
  final ende = DateTime.now().add(max);
  while (!bedingung()) {
    if (DateTime.now().isAfter(ende)) {
      fail('Bedingung nicht eingetreten');
    }
    await Future.delayed(const Duration(milliseconds: 20));
  }
}
