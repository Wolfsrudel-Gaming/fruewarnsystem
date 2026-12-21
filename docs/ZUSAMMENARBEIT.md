# Zusammenarbeit & Workflow

Dieses Dokument beschreibt, wie an diesem Projekt gearbeitet wird: wer welchen Bereich
verantwortet, wie Deployment funktioniert und welche Regeln beim Committen gelten.

## Arbeitsteilung

| Bereich | Verzeichnisse | Verantwortlich |
|---|---|---|
| **Webseite & Server** (Backend, Frontend, Deployment, Collectors, Risiko-Engine) | `backend/`, `frontend/`, `docker/`, `docker-compose.yml`, `scripts/` | **Cursor** (arbeitet direkt auf dem Server) |
| **Mobile App** (Flutter) | `mobile/` | **Claude Code** |
| Doku & Design-Referenzen | `docs/` | beide |

Regeln:

- Jeder bleibt in seinem Bereich. Änderungen am jeweils anderen Bereich nur, wenn nötig
  (z. B. neuer Backend-Endpunkt für die App) — dann im Commit klar benennen.
- Die App spricht das Backend **ausschließlich über die dokumentierte API** an,
  siehe [`docs/API.md`](API.md). Neue Endpunkt-Wünsche dort ergänzen bzw. anfragen.
- Backend-Endpunkte, die die App bereits nutzt, dürfen nicht inkompatibel geändert werden
  (Felder nur hinzufügen, nicht umbenennen/entfernen).

## Branch & Deployment

- Arbeitsbranch: **`claude/drk-troisdorf-early-warning-h4bdz3`** — alle committen direkt hierauf.
- Produktion: `https://riegel-troisdorf.de/fruelage` (Server-Checkout: `/opt/fruewarnsystem`).
- **Auto-Deploy**: Ein dedizierter Updater-Container prüft **alle 60 Sekunden** auf neue
  Commits auf dem Branch. Bei Änderungen: Pull → Rebuild → Ersetzen nur der
  betroffenen Services → Health-Check (→ ntfy, falls eingerichtet; standardmäßig aus).
  - Änderungen in `backend/` → Image wird neu gebaut, Container **ersetzt**. Der Code
    steckt im Image; ein bloßer Neustart würde den alten Code weiterlaufen lassen.
  - Änderungen in `frontend/` → Frontend wird neu gebaut und ersetzt.
  - Änderungen in `mobile/` oder `docs/` → **kein** Neustart (kein Server-Deployment nötig).
- **Keine Rücksynchronisation mehr.** Früher schob der Updater Commits vom Server
  nach GitHub zurück. Das setzt einen schreibenden Deploy-Schlüssel voraus und macht
  aus einer Lücke auf dem Server eine Lücke im Repo. Der Server zieht nur noch.
  **Alles, was auf dem Server geändert wird, muss ins Repo** — bei einem
  fehlgeschlagenen Pull setzt `update.sh` per `git reset --hard` zurück, lokale
  Änderungen gehen dabei verloren.
- **Wer auf diesen Branch pushen kann, kann Code auf dem Server ausführen.** Deshalb:
  Branch-Schutz und 2FA im GitHub-Konto, Deploy-Schlüssel nur lesend.

## Commit-Regeln

- Deutsche, aussagekräftige Commit-Messages: erste Zeile = Was/Warum, danach Details
  als Aufzählung (siehe `git log` für den etablierten Stil).
- Ein Commit pro Thema; App- und Webseiten-Änderungen nicht mischen.
- Nie force-pushen — der Server-Updater erkennt Non-Fast-Forward nicht und
  Produktions-Commits könnten verloren gehen.
- Keine Secrets committen: `.env` ist gitignored, Konfig-Vorlagen gehören in `.env.example`.

## Wichtige Konfiguration (Server)

- `.env` auf dem Server (nicht im Repo), relevante Werte:
  - `FWS_PUBLIC_URL=https://riegel-troisdorf.de/fruelage` — öffentliche Basis-URL,
    wird u. a. für den App-Sync-Link verwendet.
  - Der frühere interne Backend-Updater ist entfernt (Audit 21.12.2026, B2); der
    Container `fws-autoupdate` ist die einzige Deployment-Instanz. Ein noch
    vorhandenes `FWS_AUTO_UPDATE_ENABLED` in der `.env` ist wirkungslos und wird
    beim Start als unbekannt gemeldet.
- Sicherheitsgrundsätze der Container stehen oben in `docker-compose.yml`. Für die
  Entwicklung mit Live-Code: `docker compose -f docker-compose.yml -f docker-compose.dev.yml up`
  — **nie auf dem Server**.
- Anmeldung, Geräte-Kopplung, Rollen und Zugangsmodus: [`docs/ZUGANG.md`](ZUGANG.md).
- Alle Ports sind localhost-only gebunden; öffentlich erreichbar ist nur der
  Host-Nginx unter `/fruelage` (Frontend, `/fruelage/api` Backend, `/fruelage/ws` WebSocket).

## App ⇄ Webseite

- Die Webseite zeigt unten die Karte **„Mobile App verbinden"** mit dem Sync-Link
  (`FWS_PUBLIC_URL`). Dieser Link wird in der App unter
  *Einstellungen → Server-Verbindung* eingetragen.
- Maschinenlesbar liefert `GET /api/system/app-connect` dieselben Verbindungsdaten
  (API-URL, WebSocket-URL) — nützlich z. B. für einen späteren QR-Code-/Deeplink-Flow.
- Details zu allen Endpunkten und Datenformaten: [`docs/API.md`](API.md).
