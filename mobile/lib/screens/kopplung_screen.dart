import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../theme/app_theme.dart';
import '../services/app_state.dart';
import '../services/background_service.dart';
import '../services/zugang.dart';

/// Gerät mit dem Server koppeln.
///
/// Ein Admin erzeugt einen Einmal-Code (gilt 10 Minuten, genau einmal):
/// auf dem Server mit `python -m app.werkzeuge.kopplung --rolle einsatz`
/// oder im Dashboard. Die App tauscht ihn gegen ein eigenes Token, das im
/// Android-Keystore liegt. Einfügen lässt sich auch der ganze QR-Inhalt
/// (`fws-koppeln:<server>#<code>`) — dann stimmt die Server-Adresse gleich mit.
class KopplungScreen extends StatefulWidget {
  const KopplungScreen({super.key});

  @override
  State<KopplungScreen> createState() => _KopplungScreenState();
}

class _KopplungScreenState extends State<KopplungScreen> {
  final _code = TextEditingController();
  final _server = TextEditingController();
  final _name = TextEditingController();
  bool _laeuft = false;
  String? _fehler;

  @override
  void initState() {
    super.initState();
    _server.text = context.read<AppState>().api.baseUrl;
    _vorschlagName();
  }

  Future<void> _vorschlagName() async {
    final prefs = await SharedPreferences.getInstance();
    final alt = prefs.getString('geraet_name');
    if (!mounted) return;
    _name.text = (alt != null && alt.isNotEmpty) ? alt : 'Android-Gerät';
  }

  @override
  void dispose() {
    _code.dispose();
    _server.dispose();
    _name.dispose();
    super.dispose();
  }

  /// Eingefügter QR-Inhalt: Server-Adresse übernehmen, nur den Code
  /// im Feld lassen.
  void _codeGeaendert(String text) {
    final e = leseKopplung(text, erlaubeLokal: lokalesHttpErlaubt);
    if (e?.server != null) {
      _server.text = e!.server!;
      _code.text = e.code;
      _code.selection = TextSelection.collapsed(offset: e.code.length);
    }
    if (_fehler != null) setState(() => _fehler = null);
  }

  Future<void> _einfuegen() async {
    final daten = await Clipboard.getData(Clipboard.kTextPlain);
    final text = daten?.text;
    if (text == null || text.isEmpty) return;
    _code.text = text.trim();
    _codeGeaendert(_code.text);
  }

  Future<void> _koppeln() async {
    final eingabe = leseKopplung(_code.text, erlaubeLokal: lokalesHttpErlaubt);
    if (eingabe == null) {
      setState(() => _fehler =
          'Der Code hat acht Zeichen, z. B. ABCD-EFGH');
      return;
    }
    final server = eingabe.server ??
        normiereServerUrl(_server.text, erlaubeLokal: lokalesHttpErlaubt);
    if (server == null) {
      setState(() => _fehler = 'Server-Adresse ungültig (nur https)');
      return;
    }
    final name = _name.text.trim().isEmpty ? 'Android-Gerät' : _name.text.trim();

    setState(() {
      _laeuft = true;
      _fehler = null;
    });
    final state = context.read<AppState>();
    final ergebnis = await state.api.koppeln(
      server: server,
      code: eingabe.code,
      geraetName: name,
    );
    if (!mounted) return;
    if (!ergebnis.ok) {
      setState(() {
        _laeuft = false;
        _fehler = ergebnis.fehler;
      });
      return;
    }

    await ZugangsSpeicher.speichern(
      token: ergebnis.token!,
      rolle: ergebnis.rolle!,
      geraetName: ergebnis.name ?? name,
      geraetId: ergebnis.geraetId,
    );
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('server_url', server);
    state.api.baseUrl = server;
    await state.zugangGeaendert();
    BackgroundAlarmService.zugangGeaendert();
    if (!mounted) return;
    final messenger = ScaffoldMessenger.of(context);
    Navigator.of(context).pop(true);
    messenger.showSnackBar(SnackBar(
      content: Text('Gekoppelt — Rolle ${rollenName(ergebnis.rolle)}'),
      backgroundColor: AppColors.green,
    ));
  }

  InputDecoration _feld(String hint) => InputDecoration(
        hintText: hint,
        hintStyle: const TextStyle(color: AppColors.textDim),
        filled: true,
        fillColor: AppColors.background,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(10),
          borderSide: const BorderSide(color: AppColors.border),
        ),
        contentPadding:
            const EdgeInsets.symmetric(horizontal: 12, vertical: 12),
      );

  Widget _label(String text) => Padding(
        padding: const EdgeInsets.only(bottom: 6, top: 14),
        child: Text(text,
            style: const TextStyle(color: AppColors.textMuted, fontSize: 12)),
      );

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppColors.background,
      appBar: AppBar(
          title: const Text('Gerät koppeln'),
          backgroundColor: AppColors.surface),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Container(
            padding: const EdgeInsets.all(14),
            decoration: BoxDecoration(
              color: AppColors.surface,
              borderRadius: BorderRadius.circular(14),
              border: Border.all(color: AppColors.border),
            ),
            child: const Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.key, size: 20, color: AppColors.drkRedAccent),
                SizedBox(width: 12),
                Expanded(
                  child: Text(
                    'Den Kopplungscode bekommst du von einem Admin. Er gilt '
                    '10 Minuten und nur ein einziges Mal. Danach hat dieses '
                    'Gerät einen eigenen Zugang, der sich einzeln sperren lässt.',
                    style: TextStyle(
                        color: AppColors.textSecondary,
                        fontSize: 13,
                        height: 1.4),
                  ),
                ),
              ],
            ),
          ),
          _label('Kopplungscode'),
          Row(
            children: [
              Expanded(
                child: TextField(
                  controller: _code,
                  autofocus: true,
                  textCapitalization: TextCapitalization.characters,
                  autocorrect: false,
                  enableSuggestions: false,
                  onChanged: _codeGeaendert,
                  onSubmitted: (_) => _laeuft ? null : _koppeln(),
                  style: const TextStyle(
                      color: AppColors.textPrimary,
                      fontSize: 20,
                      letterSpacing: 2,
                      fontFeatures: [FontFeature.tabularFigures()]),
                  decoration: _feld('ABCD-EFGH'),
                ),
              ),
              const SizedBox(width: 8),
              IconButton(
                tooltip: 'Aus Zwischenablage einfügen',
                onPressed: _einfuegen,
                icon: const Icon(Icons.content_paste,
                    color: AppColors.textMuted),
              ),
            ],
          ),
          _label('Name dieses Geräts (sieht der Admin in der Geräteliste)'),
          TextField(
            controller: _name,
            style: const TextStyle(color: AppColors.textPrimary, fontSize: 14),
            decoration: _feld('z. B. Handy Wachleiter'),
          ),
          _label('Server'),
          TextField(
            controller: _server,
            keyboardType: TextInputType.url,
            autocorrect: false,
            style: const TextStyle(color: AppColors.textPrimary, fontSize: 14),
            decoration: _feld(standardServer),
          ),
          if (_fehler != null) ...[
            const SizedBox(height: 14),
            Row(
              children: [
                const Icon(Icons.error_outline, size: 16, color: AppColors.red),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(_fehler!,
                      style:
                          const TextStyle(color: AppColors.red, fontSize: 13)),
                ),
              ],
            ),
          ],
          const SizedBox(height: 20),
          SizedBox(
            height: 48,
            child: ElevatedButton.icon(
              onPressed: _laeuft ? null : _koppeln,
              style: ElevatedButton.styleFrom(
                  backgroundColor: AppColors.drkRed),
              icon: _laeuft
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(
                          strokeWidth: 2, color: Colors.white))
                  : const Icon(Icons.link),
              label: Text(_laeuft ? 'Kopple…' : 'Koppeln'),
            ),
          ),
        ],
      ),
    );
  }
}
