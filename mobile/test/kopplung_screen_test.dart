// Der Kopplungsbildschirm im Ganzen: Eingabe, Tausch gegen das Token,
// Speichern, Neuverbinden — gegen einen kleinen Ersatz-Server.
//
// Mit FWS_SCREENSHOT=<datei.png> legt der Test zusätzlich ein Bild des
// Bildschirms ab (echte Schrift aus dem Flutter-SDK).
import 'dart:convert';
import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:fruewarnsystem/screens/kopplung_screen.dart';
import 'package:fruewarnsystem/services/api_service.dart';
import 'package:fruewarnsystem/services/app_state.dart';
import 'package:fruewarnsystem/services/background_service.dart';
import 'package:fruewarnsystem/services/zugang.dart';
import 'package:fruewarnsystem/theme/app_theme.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

class _Server {
  late HttpServer server;
  int geraetStatus = 200;
  final eingeloest = <Map<String, dynamic>>[];
  String get url => 'http://127.0.0.1:${server.port}';

  Future<void> start() async {
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((r) async {
      final body = await utf8.decoder.bind(r).join();
      r.response.headers.contentType = ContentType.json;
      if (r.uri.path == '/api/auth/geraet') {
        eingeloest.add(jsonDecode(body) as Map<String, dynamic>);
        r.response.statusCode = geraetStatus;
        r.response.write(jsonEncode(geraetStatus == 200
            ? {'token': 'fws_neu', 'rolle': 'einsatz', 'name': 'Handy Wache', 'geraet_id': 9}
            : {'detail': 'nein'}));
      } else if (r.uri.path == '/api/auth/ich') {
        final hatToken = r.headers.value('authorization') == 'Bearer fws_neu';
        r.response.write(jsonEncode(hatToken
            ? {'angemeldet': true, 'rolle': 'einsatz', 'modus': 'pflicht'}
            : {'angemeldet': false, 'modus': 'offen'}));
      } else {
        // Alles andere gibt es hier nicht — die App kommt damit zurecht.
        r.response.statusCode = 404;
        r.response.write('{}');
      }
      await r.response.close();
    });
  }
}

Future<void> _schriftenLaden() async {
  final sdk = Platform.environment['FLUTTER_ROOT'];
  if (sdk == null) return;
  final ordner = '$sdk/bin/cache/artifacts/material_fonts';
  Future<void> laden(String familie, List<String> dateien) async {
    final loader = FontLoader(familie);
    for (final d in dateien) {
      final f = File('$ordner/$d');
      if (f.existsSync()) {
        loader.addFont(Future.value(ByteData.view(f.readAsBytesSync().buffer)));
      }
    }
    await loader.load();
  }

  await laden('Roboto', ['Roboto-Regular.ttf', 'Roboto-Medium.ttf', 'Roboto-Bold.ttf']);
  await laden('MaterialIcons', ['MaterialIcons-Regular.otf']);
}

void main() {
  late _Server s;
  late AppState state;
  var dienstBenachrichtigt = 0;

  setUp(() async {
    // Echte Verbindungen zum Ersatz-Server zulassen.
    HttpOverrides.global = null;
    SharedPreferences.setMockInitialValues({});
    FlutterSecureStorage.setMockInitialValues({});
    dienstBenachrichtigt = 0;
    BackgroundAlarmService.benachrichtigeDienst = () => dienstBenachrichtigt++;
  });

  Future<void> aufbauen(WidgetTester tester, GlobalKey<NavigatorState> nav) async {
    // AppState im echten Zeitablauf anlegen: Er spricht übers Netz, und
    // das verträgt sich nicht mit der simulierten Uhr des Widget-Tests.
    await tester.runAsync(() async {
      s = _Server();
      await s.start();
      await _schriftenLaden();
      state = AppState(api: ApiService(baseUrl: s.url));
      await Future.delayed(const Duration(milliseconds: 500));
    });
    tester.view.physicalSize = const Size(1080, 2160);
    tester.view.devicePixelRatio = 2.7;
    await tester.pumpWidget(ChangeNotifierProvider.value(
      value: state,
      child: MaterialApp(
        navigatorKey: nav,
        theme: appTheme(),
        home: const Scaffold(body: Text('Start')),
      ),
    ));
    nav.currentState!.push(MaterialPageRoute(builder: (_) => const KopplungScreen()));
    await tester.pumpAndSettle();
  }

  Future<void> warten(WidgetTester tester, bool Function() fertig) async {
    for (var i = 0; i < 400 && !fertig(); i++) {
      await tester.runAsync(() => Future.delayed(const Duration(milliseconds: 50)));
      // Mit Dauer, damit auch Animationen (Schließen der Seite) weiterlaufen.
      await tester.pump(const Duration(milliseconds: 50));
    }
  }

  Future<void> abbauen(WidgetTester tester) async {
    await tester.pumpWidget(const SizedBox());
    await tester.runAsync(() async {
      await Future.delayed(const Duration(milliseconds: 300));
      state.dispose();
      await s.server.close(force: true);
    });
    // Restliche Wartezeiten der simulierten Uhr ablaufen lassen — darunter
    // die 15 s Leerlauf der offen gehaltenen HTTP-Verbindungen.
    await tester.pump(const Duration(seconds: 20));
    tester.view.resetPhysicalSize();
    tester.view.resetDevicePixelRatio();
  }

  testWidgets('QR-Inhalt einfügen, koppeln, Token landet im sicheren Speicher',
      (tester) async {
    final nav = GlobalKey<NavigatorState>();
    await aufbauen(tester, nav);

    final felder = find.byType(TextField);
    expect(felder, findsNWidgets(3));

    // Ganzer QR-Inhalt ins Code-Feld: Server wird übernommen, Code bleibt.
    await tester.enterText(felder.at(0), 'fws-koppeln:${s.url}#abcd efgh');
    await tester.enterText(felder.at(1), 'Handy Wache');
    await tester.pump();
    expect((tester.widget(felder.at(0)) as TextField).controller!.text, 'ABCD-EFGH');
    expect((tester.widget(felder.at(2)) as TextField).controller!.text, s.url);

    final bild = Platform.environment['FWS_SCREENSHOT'];
    if (bild != null) {
      await tester.runAsync(() async {
        final rb = tester.renderObject<RenderRepaintBoundary>(
            find.byType(RepaintBoundary).first);
        final img = await rb.toImage(pixelRatio: 2.7);
        final png = await img.toByteData(format: ui.ImageByteFormat.png);
        await File(bild).writeAsBytes(png!.buffer.asUint8List());
      });
    }

    await tester.tap(find.text('Koppeln'));
    await warten(tester, () => find.byType(KopplungScreen).evaluate().isEmpty);

    // Bildschirm hat sich geschlossen, Meldung mit Rolle steht da.
    expect(find.byType(KopplungScreen), findsNothing);
    expect(find.textContaining('Rolle Einsatz'), findsOneWidget);

    // Was beim Server ankam
    expect(s.eingeloest.single['code'], 'ABCD-EFGH');
    expect(s.eingeloest.single['name'], 'Handy Wache');

    // Token im sicheren Speicher, NICHT in den Prefs
    String? token;
    await tester.runAsync(() async => token = await ZugangsSpeicher.token());
    expect(token, 'fws_neu');
    final prefs = await SharedPreferences.getInstance();
    for (final k in prefs.getKeys()) {
      expect('${prefs.get(k)}'.contains('fws_neu'), isFalse, reason: k);
    }
    expect(prefs.getString('server_url'), s.url);
    expect(prefs.getString('geraet_rolle'), 'einsatz');

    // App und Hintergrunddienst haben den neuen Zugang
    expect(state.api.token, 'fws_neu');
    await warten(tester, () => state.rolle != null);
    expect(state.rolle, 'einsatz');
    expect(dienstBenachrichtigt, 1);

    await abbauen(tester);
  });

  testWidgets('falscher Code: verständliche Meldung, nichts gespeichert',
      (tester) async {
    final nav = GlobalKey<NavigatorState>();
    await aufbauen(tester, nav);
    s.geraetStatus = 401;

    final felder = find.byType(TextField);
    await tester.enterText(felder.at(0), 'ABCD-EFGH');
    await tester.enterText(felder.at(2), s.url);
    await tester.tap(find.text('Koppeln'));
    await warten(tester, () => find.textContaining('ungültig').evaluate().isNotEmpty);

    expect(find.textContaining('Code ungültig'), findsOneWidget);
    expect(find.byType(KopplungScreen), findsOneWidget);
    String? token;
    await tester.runAsync(() async => token = await ZugangsSpeicher.token());
    expect(token, isNull);
    expect(dienstBenachrichtigt, 0);

    await abbauen(tester);
  });

  testWidgets('Tippfehler im Code wird vor dem Senden abgefangen', (tester) async {
    final nav = GlobalKey<NavigatorState>();
    await aufbauen(tester, nav);

    await tester.enterText(find.byType(TextField).at(0), 'ABC');
    await tester.tap(find.text('Koppeln'));
    await tester.pump();
    expect(find.textContaining('acht Zeichen'), findsOneWidget);
    expect(s.eingeloest, isEmpty);

    await abbauen(tester);
  });

  test('Debug-Build erlaubt lokales http, Release nie', () {
    // Läuft im Debug-Modus — hier gilt die Ausnahme fürs lokale Netz.
    expect(lokalesHttpErlaubt, isTrue);
    expect(standardServer.startsWith('https://'), isTrue);
  });
}
