import 'package:flutter/foundation.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// Zugang zum Server: Adresse, Geräte-Token, Rolle.
///
/// Seit dem Sicherheitsaudit vom 21.12.2026 (Teil C) verlangt der Server je
/// nach Modus ein Token. Jedes Gerät bekommt sein eigenes: Ein Admin erzeugt
/// einen Einmal-Code, die App tauscht ihn gegen das Token (siehe
/// docs/ZUGANG.md).
///
/// Das Token liegt im verschlüsselten Speicher von Android (Keystore), NICHT
/// in den SharedPreferences — die sind eine Klartextdatei und landen in
/// Sicherungen. Rolle und Gerätename sind keine Geheimnisse und bleiben dort.

/// Produktionsserver. Vorher stand hier die Emulator-Adresse
/// `http://10.0.2.2:8000` — eine frisch installierte App sprach damit
/// unverschlüsselt ins Leere.
const String standardServer = 'https://riegel-troisdorf.de/fruelage';

/// Präfix des Inhalts, den der Server für einen QR-Code ausgibt:
/// `fws-koppeln:<server>#<code>`.
const String kopplungsPraefix = 'fws-koppeln:';

/// Zeichen, aus denen der Server Kopplungscodes bildet. Ohne 0/O, 1/I/L —
/// die verwechselt man beim Abtippen.
const String codeZeichen = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';

/// Schließcode des Servers für „nicht angemeldet" auf der Live-Verbindung.
const int wsNichtAngemeldet = 4401;

/// Rollen in aufsteigender Reihenfolge.
const List<String> rollen = ['lesen', 'einsatz', 'admin'];

bool rolleReicht(String? hat, String braucht) {
  final a = rollen.indexOf(hat ?? '');
  return a >= 0 && a >= rollen.indexOf(braucht);
}

String rollenName(String? rolle) {
  switch (rolle) {
    case 'lesen':
      return 'Lesen';
    case 'einsatz':
      return 'Einsatz';
    case 'admin':
      return 'Admin';
  }
  return 'ohne Rolle';
}

/// Server-Adresse prüfen und vereinheitlichen.
///
/// Nur https: Über http gingen Token und Lagebild im Klartext übers Netz.
/// Eine eingetippte http-Adresse wird auf https gehoben statt abgelehnt —
/// so landen alte Einstellungen ohne Zutun auf dem verschlüsselten Weg.
///
/// Ausnahme nur mit [erlaubeLokal] (Debug-Builds): http zu einem Rechner im
/// eigenen Netz bzw. zum Emulator-Host, für die Entwicklung.
String? normiereServerUrl(String eingabe, {bool erlaubeLokal = false}) {
  final roh = eingabe.trim();
  if (roh.isEmpty) return null;
  // Schema ZUERST abtrennen: Sonst würde aus "https://" nach dem Kürzen
  // des Schrägstrichs "https:" und daraus "https://https:".
  final trenner = roh.indexOf('://');
  final schema = trenner < 0 ? 'https' : roh.substring(0, trenner).toLowerCase();
  var rest = trenner < 0 ? roh : roh.substring(trenner + 3);
  while (rest.endsWith('/')) {
    rest = rest.substring(0, rest.length - 1);
  }
  if (rest.isEmpty) return null;
  final s = '$schema://$rest';

  final uri = Uri.tryParse(s);
  if (uri == null || uri.host.isEmpty) return null;
  // Ein Hostname ohne Punkt ist ein Tippfehler, kein Server — ausser
  // localhost für die Entwicklung.
  if (!uri.host.contains('.') && uri.host != 'localhost') return null;
  if (uri.hasQuery || uri.hasFragment || uri.userInfo.isNotEmpty) return null;

  if (uri.scheme == 'http') {
    if (erlaubeLokal && _istLokal(uri.host)) return s;
    return 'https://${s.substring('http://'.length)}';
  }
  if (uri.scheme != 'https') return null;
  return s;
}

bool _istLokal(String host) {
  if (host == 'localhost' || host == '10.0.2.2') return true;
  final teile = host.split('.').map(int.tryParse).toList();
  if (teile.length != 4 || teile.any((t) => t == null)) return false;
  final a = teile[0]!, b = teile[1]!;
  return a == 127 ||
      a == 10 ||
      (a == 192 && b == 168) ||
      (a == 172 && b >= 16 && b <= 31);
}

/// Kopplungscode vereinheitlichen: Großbuchstaben, nur gültige Zeichen,
/// Bindestrich in der Mitte. `null`, wenn es keine acht Zeichen sind.
String? normiereCode(String eingabe) {
  final roh = eingabe
      .toUpperCase()
      .split('')
      .where((c) => codeZeichen.contains(c))
      .join();
  if (roh.length != 8) return null;
  return '${roh.substring(0, 4)}-${roh.substring(4)}';
}

/// Was der Nutzer eingegeben oder eingefügt hat: ein Code allein oder der
/// ganze QR-Inhalt mit Server-Adresse.
class KopplungsEingabe {
  final String? server;
  final String code;
  const KopplungsEingabe({this.server, required this.code});
}

KopplungsEingabe? leseKopplung(String eingabe, {bool erlaubeLokal = false}) {
  final s = eingabe.trim();
  if (s.toLowerCase().startsWith(kopplungsPraefix)) {
    final rest = s.substring(kopplungsPraefix.length);
    final raute = rest.lastIndexOf('#');
    if (raute < 0) return null;
    final server =
        normiereServerUrl(rest.substring(0, raute), erlaubeLokal: erlaubeLokal);
    final code = normiereCode(rest.substring(raute + 1));
    if (server == null || code == null) return null;
    return KopplungsEingabe(server: server, code: code);
  }
  final code = normiereCode(s);
  return code == null ? null : KopplungsEingabe(code: code);
}

/// Darf diese Build-Variante http im lokalen Netz?
bool get lokalesHttpErlaubt => kDebugMode;

/// Gespeicherter Zugang dieses Geräts.
class Zugangsdaten {
  final String? token;
  final String? rolle;
  final String? geraetName;
  final int? geraetId;

  const Zugangsdaten({this.token, this.rolle, this.geraetName, this.geraetId});

  bool get gekoppelt => token != null && token!.isNotEmpty;
}

class ZugangsSpeicher {
  static const _tokenSchluessel = 'geraete_token';
  static const _prefRolle = 'geraet_rolle';
  static const _prefName = 'geraet_name';
  static const _prefId = 'geraet_id';

  /// Hat der Server das gespeicherte Token abgelehnt (gesperrt, oder der
  /// Server verlangt eins und wir haben keins)? Der Hintergrunddienst liest
  /// das, um nur EINMAL zu warnen statt bei jedem Versuch.
  static const prefAbgewiesen = 'zugang_abgewiesen';

  static const FlutterSecureStorage _sicher = FlutterSecureStorage();

  static Future<String?> token() async {
    try {
      return await _sicher.read(key: _tokenSchluessel);
    } catch (_) {
      // Keystore nicht lesbar (z. B. nach Wiederherstellung auf einem
      // anderen Gerät): wie nicht gekoppelt behandeln, nicht abstürzen.
      return null;
    }
  }

  static Future<Zugangsdaten> laden() async {
    final prefs = await SharedPreferences.getInstance();
    return Zugangsdaten(
      token: await token(),
      rolle: prefs.getString(_prefRolle),
      geraetName: prefs.getString(_prefName),
      geraetId: prefs.getInt(_prefId),
    );
  }

  static Future<void> speichern({
    required String token,
    required String rolle,
    required String geraetName,
    int? geraetId,
  }) async {
    await _sicher.write(key: _tokenSchluessel, value: token);
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_prefRolle, rolle);
    await prefs.setString(_prefName, geraetName);
    if (geraetId != null) {
      await prefs.setInt(_prefId, geraetId);
    } else {
      await prefs.remove(_prefId);
    }
    await prefs.setBool(prefAbgewiesen, false);
  }

  /// Rolle nachtragen, wenn der Server sie anders meldet (z. B. geändert).
  static Future<void> rolleMerken(String? rolle) async {
    final prefs = await SharedPreferences.getInstance();
    if (rolle == null) {
      await prefs.remove(_prefRolle);
    } else {
      await prefs.setString(_prefRolle, rolle);
    }
  }

  static Future<void> vergessen() async {
    try {
      await _sicher.delete(key: _tokenSchluessel);
    } catch (_) {}
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_prefRolle);
    await prefs.remove(_prefName);
    await prefs.remove(_prefId);
    await prefs.setBool(prefAbgewiesen, false);
  }

  static Future<void> abgewiesenMerken(bool wert) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setBool(prefAbgewiesen, wert);
  }
}

/// Gespeicherte Server-Adresse lesen und dabei alte Einträge anheben.
///
/// Alte Installationen haben oft `http://…` oder die Emulator-Adresse
/// gespeichert. Ohne Klartext-Verkehr (usesCleartextTraffic=false) kämen
/// sie nie wieder durch.
Future<String> gespeicherterServer() async {
  final prefs = await SharedPreferences.getInstance();
  await prefs.reload();
  final roh = prefs.getString('server_url');
  if (roh == null || roh.isEmpty) return standardServer;
  final neu = normiereServerUrl(roh, erlaubeLokal: lokalesHttpErlaubt);
  if (neu == null || (!lokalesHttpErlaubt && roh.contains('10.0.2.2'))) {
    await prefs.setString('server_url', standardServer);
    return standardServer;
  }
  if (neu != roh) await prefs.setString('server_url', neu);
  return neu;
}
