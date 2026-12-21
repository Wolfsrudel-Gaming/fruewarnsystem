import 'package:flutter_test/flutter_test.dart';
import 'package:fruewarnsystem/services/zugang.dart';

void main() {
  group('Server-Adresse', () {
    test('https bleibt, Schrägstrich am Ende fällt weg', () {
      expect(normiereServerUrl('https://riegel-troisdorf.de/fruelage/'),
          'https://riegel-troisdorf.de/fruelage');
    });

    test('ohne Schema wird https angenommen', () {
      expect(normiereServerUrl('riegel-troisdorf.de/fruelage'),
          'https://riegel-troisdorf.de/fruelage');
    });

    test('http wird auf https gehoben — nie Klartext', () {
      expect(normiereServerUrl('http://riegel-troisdorf.de/fruelage'),
          'https://riegel-troisdorf.de/fruelage');
    });

    test('lokales http nur, wenn ausdrücklich erlaubt (Debug)', () {
      expect(normiereServerUrl('http://10.0.2.2:8000'), 'https://10.0.2.2:8000');
      expect(normiereServerUrl('http://10.0.2.2:8000', erlaubeLokal: true),
          'http://10.0.2.2:8000');
      expect(normiereServerUrl('http://192.168.1.20:8000', erlaubeLokal: true),
          'http://192.168.1.20:8000');
      // Öffentliche Adressen nie über http, auch im Debug-Build nicht.
      expect(normiereServerUrl('http://example.org', erlaubeLokal: true),
          'https://example.org');
    });

    test('Unsinn und fremde Schemata werden abgelehnt', () {
      expect(normiereServerUrl(''), isNull);
      expect(normiereServerUrl('   '), isNull);
      expect(normiereServerUrl('ftp://example.org'), isNull);
      expect(normiereServerUrl('javascript:alert(1)'), isNull);
      expect(normiereServerUrl('https://'), isNull);
    });

    test('keine Zugangsdaten, Abfragen oder Anker in der Adresse', () {
      expect(normiereServerUrl('https://nutzer:pw@example.org'), isNull);
      expect(normiereServerUrl('https://example.org/?token=x'), isNull);
      expect(normiereServerUrl('https://example.org/#x'), isNull);
    });
  });

  group('Kopplungscode', () {
    test('Schreibweise ist egal', () {
      expect(normiereCode('abcd-efgh'), 'ABCD-EFGH');
      expect(normiereCode(' ab cd ef gh '), 'ABCD-EFGH');
      expect(normiereCode('ABCDEFGH'), 'ABCD-EFGH');
    });

    test('falsche Länge ergibt null', () {
      expect(normiereCode('ABC-DEF'), isNull);
      expect(normiereCode('ABCD-EFGH-J'), isNull);
    });

    test('verwechselbare Zeichen gehören nicht zum Code', () {
      // 0, O, 1, I, L kommen im Server-Alphabet nicht vor.
      expect(normiereCode('ABCD-EFG0'), isNull);
      expect(codeZeichen.contains('O'), isFalse);
      expect(codeZeichen.contains('1'), isFalse);
    });
  });

  group('QR-Inhalt', () {
    test('Server und Code werden getrennt', () {
      final e = leseKopplung(
          'fws-koppeln:https://riegel-troisdorf.de/fruelage#2CJS-UPV9');
      expect(e, isNotNull);
      expect(e!.server, 'https://riegel-troisdorf.de/fruelage');
      expect(e.code, '2CJS-UPV9');
    });

    test('nur ein Code geht auch', () {
      final e = leseKopplung('2cjs upv9');
      expect(e!.server, isNull);
      expect(e.code, '2CJS-UPV9');
    });

    test('QR mit http-Server landet trotzdem auf https', () {
      final e = leseKopplung('fws-koppeln:http://riegel-troisdorf.de/fruelage#2CJS-UPV9');
      expect(e!.server, 'https://riegel-troisdorf.de/fruelage');
    });

    test('kaputter QR-Inhalt ergibt null', () {
      expect(leseKopplung('fws-koppeln:https://x.de'), isNull);
      expect(leseKopplung('fws-koppeln:ftp://x.de#ABCD-EFGH'), isNull);
      expect(leseKopplung('fws-koppeln:https://x.de#zu-kurz'), isNull);
    });
  });

  group('Rollen', () {
    test('Rangfolge lesen < einsatz < admin', () {
      expect(rolleReicht('admin', 'einsatz'), isTrue);
      expect(rolleReicht('einsatz', 'einsatz'), isTrue);
      expect(rolleReicht('lesen', 'einsatz'), isFalse);
    });

    test('ohne oder mit unbekannter Rolle reicht nichts', () {
      expect(rolleReicht(null, 'lesen'), isFalse);
      expect(rolleReicht('chef', 'lesen'), isFalse);
    });
  });

  test('Standardserver ist https und nicht der Emulator', () {
    expect(standardServer.startsWith('https://'), isTrue);
    expect(standardServer.contains('10.0.2.2'), isFalse);
  });
}
