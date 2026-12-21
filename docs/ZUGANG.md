# Zugang: Anmeldung, Geräte, Rollen

Stand: Audit vom 21.12.2026, Teil C. Code: `backend/app/api/zugang.py`.

## Kurzfassung

- Jeder Endpunkt außer `GET /api/system/health` prüft den Zugang, Lesezugriffe
  und WebSocket eingeschlossen.
- Handys und Tablets bekommen **eigene Geräte-Tokens** (256 Bit, Präfix `fws_`).
  Der Server speichert nur den SHA-256-Hash. Jedes Gerät lässt sich einzeln widerrufen.
- Drei Rollen: **lesen** < **einsatz** < **admin**.
- Wie streng das gerade durchgesetzt wird, steuert `FWS_AUTH_MODUS`.

## Zugangsmodus (`FWS_AUTH_MODUS`)

| Modus       | ohne Token erlaubt              | Zweck                                         |
|-------------|----------------------------------|-----------------------------------------------|
| `offen`     | alles außer Geräteverwaltung und Webhook-Eingang | Standard beim ersten Deploy, damit die heutige App nicht ausfällt |
| `uebergang` | Rollen lesen und einsatz         | App-Update ist verteilt, Admin-Funktionen sind schon zu |
| `pflicht`   | nichts (nur `/health`)           | **Zielzustand**                               |

Ein vertippter Modus gilt als `pflicht` (also lieber zu als offen).
Geräteverwaltung (`/api/auth/kopplung`, `/api/auth/geraete…`, `/api/auth/protokoll`)
und ausgehende Webhooks verlangen **in jedem Modus** einen Admin.

Der Wechsel des Modus ist eine Betriebsentscheidung: `.env` ändern, dann
`docker compose up -d --force-recreate backend`.

## Rollen

| Rolle    | darf                                                                |
|----------|---------------------------------------------------------------------|
| lesen    | alle GET-Abfragen, Live-Verbindung                                   |
| einsatz  | zusätzlich: Alarme quittieren, Rückmeldung geben, Einsätze anlegen/beenden |
| admin    | alles, u. a. Schwellwerte, Logs, Geräteverwaltung                    |

Die Tabelle steht in `ROLLEN` in `zugang.py`. Was dort fehlt, ist **fail-closed**:
ein neuer GET braucht `lesen`, jede neue schreibende Route braucht `admin`.
Ein Test (`test_jede_route_ist_zugeordnet_und_nur_die_erwarteten_sind_offen`)
schlägt an, sobald eine Route ohne Prüfung oder zusätzlich offen ist.

## Gerät koppeln

1. Admin erzeugt einen Einmal-Code, entweder auf dem Server:

   ```sh
   docker exec fws-backend python -m app.werkzeuge.kopplung --rolle einsatz --name "Handy Wachleiter"
   ```

   oder per API: `POST /api/auth/kopplung` mit `{"rolle": "einsatz", "name": "…"}`
   (Admin-Token nötig). Der Code hat das Format `XXXX-XXXX` und ist 10 Minuten gültig
   (`FWS_KOPPLUNG_GUELTIG_MINUTEN`). Er gilt genau einmal. Die Antwort enthält auch
   `qr_inhalt` (`fws-koppeln:<server>#<code>`) für einen QR-Code.
2. Das Gerät tauscht den Code ein:

   ```http
   POST /api/auth/geraet
   {"code": "ABCD-EFGH", "name": "Pixel 8 Wache"}
   → {"token": "fws_…", "rolle": "einsatz", "geraet_id": 7, "name": "…"}
   ```

   Groß-/Kleinschreibung, Leerzeichen und Bindestrich sind egal. Das Token wird
   **nur hier einmal** ausgeliefert. Die App legt es in `flutter_secure_storage` ab.
3. Ab dann schickt das Gerät bei jeder Anfrage `Authorization: Bearer fws_…`.

Falsche Codes werden gebremst wie Fehlanmeldungen (siehe unten).

**Widerrufen:** `GET /api/auth/geraete` listet die Geräte (ohne Token).
`DELETE /api/auth/geraete/{id}` sperrt eins sofort und trennt auch seine offene
Live-Verbindung. Danach antwortet der Server diesem Gerät mit 401, und die App muss
neu gekoppelt werden.

## In der App

*Mehr → Einstellungen → Zugang → Gerät koppeln.* Dort den Code eintippen oder
den ganzen QR-Inhalt (`fws-koppeln:…#CODE`) einfügen. Mit dem QR-Inhalt kommt die
Server-Adresse gleich mit.

- Das Token liegt im Android-Keystore (`flutter_secure_storage`), nicht in den
  SharedPreferences. Rolle und Gerätename sind keine Geheimnisse und liegen dort.
  `allowBackup=false`: Eine Sicherung soll nicht auf einem anderen Handy als
  dieses Gerät gelten.
- Nur https: `usesCleartextTraffic=false`. Eine eingetippte oder alte
  gespeicherte `http://`-Adresse wird auf https gehoben. Die alte Emulator-Adresse
  `10.0.2.2` wird durch den Produktionsserver ersetzt. Nur Debug-Builds dürfen
  http, und auch das nur ins lokale Netz.
- Weist der Server das Gerät ab (HTTP 401 oder WebSocket 4401), zeigt die App
  „Gerät nicht gekoppelt“ mit einem Koppeln-Knopf statt „Verbindung
  fehlgeschlagen“. Der Hintergrunddienst meldet einmal deutlich: **„Keine Alarme
  mehr – Gerät nicht gekoppelt“**. Ein Handy, das still keine Alarme mehr bekommt,
  sähe sonst aus wie eine ruhige Lage.
- Fehlt die Rolle (HTTP 403), sagt die App das, z. B. beim Quittieren mit der
  Rolle *lesen*. Vorher schlug das Quittieren still fehl.
- Ende-zu-Ende-Test gegen einen echten Server:
  `FWS_E2E_SERVER=http://127.0.0.1:8010 FWS_E2E_CODE=ABCD-EFGH flutter test test/e2e_server_test.dart`

## Im Dashboard

Rechts oben steht **Anmelden**. Im Modus `pflicht` erscheint die Anmeldung statt
des Dashboards. Es gibt zwei Wege:

- **Admin:** Benutzername und Passwort. Die Sitzung liegt im `sessionStorage`, gilt
  höchstens 8 Stunden und endet mit dem Schließen des Browsers.
- **Display koppeln:** für den Bildschirm an der Wand. Der Einmal-Code wird gegen
  ein Geräte-Token getauscht, das im `localStorage` liegt. Das Display bleibt
  angemeldet, bis ein Admin es sperrt.

Als Admin öffnet **🔑 Zugänge** die Verwaltung:
- Kopplungscode für Handy oder Display mit gewählter Rolle erzeugen, mit Ablaufanzeige.
- Geräteliste mit „zuletzt aktiv“ und **Sperren**. Das gesperrte Gerät fällt sofort
  auf die Anmeldung zurück, seine Live-Verbindung wird getrennt.
- Protokoll der schreibenden Zugriffe.

Die Kommandozeile (`app.werkzeuge.kopplung`) braucht man damit nur noch für das
erste Admin-Gerät, wenn noch kein Passwort gesetzt ist.

Die Live-Adresse leitet die Seite aus ihrer eigenen Adresse ab (`https` → `wss`,
gleicher Host). Vorher stand `wss://riegel-troisdorf.de/fruelage/ws` fest im
Image, und jede andere Instanz hätte ihre Tokens an den Produktivserver geschickt.

Browser-Test: `frontend/e2e/anmeldung.e2e.js` (Anleitung im Kopf der Datei, **nie
gegen den Produktivserver**).

## Live-Verbindung (WebSocket `/ws`)

Das Token steht **nicht** in der URL, weil URLs in Proxy- und Server-Logs landen.
Stattdessen ist es die erste Nachricht nach dem Verbindungsaufbau:

```json
→ {"typ": "anmeldung", "token": "fws_…"}
← {"typ": "angemeldet", "rolle": "einsatz"}
```

Im Modus `pflicht` schließt der Server nach 10 s ohne gültige Anmeldung mit
Code **4401**. Ein falsches Token führt in jedem Modus zu 4401, ein Widerruf ebenfalls.
Die App soll bei 4401 nicht endlos neu verbinden, sondern zur Kopplung führen.

## Admin-Anmeldung (Dashboard)

`POST /api/auth/token` (Formular `username`, `password`) liefert ein JWT für
8 Stunden (`FWS_ACCESS_TOKEN_EXPIRE_MINUTES`). Das Dashboard schickt es als Bearer.

- Passwort nur als bcrypt-Hash in der `.env`:

  ```sh
  docker exec -it fws-backend python -m app.werkzeuge.passwort
  ```

  Das Werkzeug gibt die Zeile gleich mit `$$` aus. **Wichtig:** In der `.env` muss
  jedes `$` als `$$` stehen, sonst macht docker compose daraus Variablen und
  verstümmelt den Hash, ohne zu warnen.
- Ist kein Hash gesetzt, ist die Admin-Anmeldung abgeschaltet. Geräte lassen sich
  trotzdem per Kommandozeile koppeln, auch mit Rolle admin.
- `FWS_SECRET_KEY` signiert die Sitzungen. Fehlt er, gilt bis zum nächsten Neustart
  ein zufälliger Schlüssel. Erzeugen mit
  `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.
- Bremse: 5 Fehlversuche je Adresse in 15 Minuten führen zu 15 Minuten Sperre
  (HTTP 429 mit `Retry-After`). Bei 30 Fehlversuchen insgesamt sperrt die Anmeldung
  für alle Adressen. Damit bricht auch ein verteilter Rateversuch ab. Gekoppelte
  Geräte sind davon nicht betroffen.
- Die Adresse kommt aus `X-Real-IP` bzw. dem letzten `X-Forwarded-For`-Eintrag,
  aber nur, wenn die Anfrage direkt von einem privaten Netz kommt (eigener Proxy).
  **Der Host-Nginx muss `proxy_set_header X-Real-IP $remote_addr;` setzen.**
  Sonst haben alle Nutzer dieselbe Adresse und sperren sich gegenseitig aus.

## Eingehende Webhooks

`POST /api/webhooks/incoming` nimmt nur signierte Nachrichten an:

```
X-Webhook-Absender: leitstelle
X-Signature: sha256=<HMAC-SHA256(geheimnis, roher Body) als hex>
```

Geheimnisse in der `.env`: `FWS_WEBHOOK_GEHEIMNISSE=leitstelle=…,pegeldienst=…`.
Das Feld `source` im Body muss zum Absender passen. Ohne eingetragenes Geheimnis
wird alles abgelehnt.

## Protokoll

Jede schreibende Anfrage (POST/PUT/PATCH/DELETE) wird mit Zeit, Wer, Rolle, Gerät,
Route, Status und Adresse in `zugriffsprotokoll` festgehalten.
Abruf: `GET /api/auth/protokoll?limit=200` (Admin).

## CORS

Nur die eigene Herkunft (aus `FWS_PUBLIC_URL`, also `https://riegel-troisdorf.de`).
Mit `FWS_CORS_ORIGINS` lassen sich weitere Herkünfte kommagetrennt setzen.
`*` wird nie gesetzt.

## Umstellung, empfohlene Reihenfolge

1. Deploy mit `FWS_AUTH_MODUS=offen` (Standard). Ändert für App und Dashboard nichts.
2. In der `.env` `FWS_SECRET_KEY` und `FWS_ADMIN_PASSWORD_HASH` setzen, den alten
   `FWS_ADMIN_PASSWORD`-Eintrag löschen und `FWS_WEBHOOK_GEHEIMNISSE` eintragen,
   falls Webhooks genutzt werden.
3. Neue App-Version (1.2.0) verteilen und die Geräte koppeln. Im Modus `offen`
   läuft die neue App auch ungekoppelt weiter. Die Einstellungen zeigen dann
   „Nicht gekoppelt“ und raten zur Kopplung.
4. Auf `uebergang`, sobald die Geräte gekoppelt sind.
5. Auf `pflicht`, wenn im Protokoll und in den Logs keine anonymen Abrufe mehr
   auftauchen.
