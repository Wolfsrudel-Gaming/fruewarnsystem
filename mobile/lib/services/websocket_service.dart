import 'dart:async';
import 'dart:convert';
import 'package:web_socket_channel/web_socket_channel.dart';
import 'zugang.dart';

class WebSocketService {
  String baseUrl;

  /// Geräte-Token. Es geht als ERSTE NACHRICHT an den Server, nicht in die
  /// URL: URLs landen in Proxy- und Server-Logs.
  String? token;

  /// Der Server hat die Anmeldung abgelehnt (Schließcode 4401).
  void Function()? beiAbweisung;

  WebSocketChannel? _channel;
  Timer? _reconnectTimer;
  int _retryCount = 0;
  bool _disposed = false;
  final _controller = StreamController<Map<String, dynamic>>.broadcast();

  Stream<Map<String, dynamic>> get stream => _controller.stream;
  bool get isConnected => _channel != null;

  /// Nach einer Abweisung nicht im Sekundentakt wiederholen: Ohne neues
  /// Token wird es nicht besser, und jeder Versuch kostet Akku.
  static const Duration _wartenNachAbweisung = Duration(minutes: 5);

  WebSocketService({required this.baseUrl, this.token});

  void connect() {
    if (_disposed) return;
    final wsUrl = baseUrl.replaceFirst('http', 'ws');
    try {
      final channel = WebSocketChannel.connect(Uri.parse('$wsUrl/ws'));
      _channel = channel;
      // Scheitert der Aufbau, meldet das auch der Strom unten (onError/onDone)
      // und der baut neu auf. Ohne diesen Fänger landete derselbe Fehler aus
      // `ready` zusätzlich als unbehandelte Ausnahme im Log.
      channel.ready.catchError((_) {});
      final t = token;
      if (t != null && t.isNotEmpty) {
        channel.sink.add(jsonEncode({'typ': 'anmeldung', 'token': t}));
      }
      channel.stream.listen(
        (data) {
          try {
            final json = jsonDecode(data as String) as Map<String, dynamic>;
            // Erst mit einer echten Nachricht gilt die Verbindung als stabil.
            _retryCount = 0;
            if (json['typ'] == 'angemeldet') return;
            _controller.add(json);
          } catch (_) {}
        },
        onError: (_) => _scheduleReconnect(channel),
        onDone: () => _scheduleReconnect(channel),
      );
    } catch (_) {
      _scheduleReconnect(null);
    }
  }

  void _scheduleReconnect(WebSocketChannel? channel) {
    // Ein Rückruf einer schon ersetzten Verbindung (nach reset) darf die
    // neue nicht abräumen.
    if (channel != null && !identical(channel, _channel)) return;
    _channel = null;
    if (_disposed) return;
    Duration delay;
    if (channel?.closeCode == wsNichtAngemeldet) {
      beiAbweisung?.call();
      delay = _wartenNachAbweisung;
    } else {
      delay = Duration(seconds: (2 << _retryCount).clamp(2, 60));
      if (_retryCount < 6) _retryCount++;
    }
    _reconnectTimer?.cancel();
    _reconnectTimer = Timer(delay, connect);
  }

  /// Verbindung neu aufbauen (Serverwechsel oder neues Token).
  void reset(String newBaseUrl, {String? newToken}) {
    baseUrl = newBaseUrl;
    token = newToken;
    _reconnectTimer?.cancel();
    final alt = _channel;
    _channel = null;
    alt?.sink.close();
    _retryCount = 0;
    connect();
  }

  void dispose() {
    _disposed = true;
    _reconnectTimer?.cancel();
    _channel?.sink.close();
    _controller.close();
  }
}
