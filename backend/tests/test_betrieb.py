"""Tests der Betriebssicherheit — Start, Konfiguration, Rechte.

Am 21.12.2026 lag das Backend rund zwoelf Stunden lang still, 698 Neustarts.
Ursache: Nach dem Ausbau der lokalen KI kannte Settings keine Ollama-Felder
mehr, auf dem Server standen FWS_OLLAMA_URL und FWS_OLLAMA_MODEL aber noch in
der .env. pydantic-settings lehnt unbekannte Felder standardmaessig ab, und
weil settings beim Import gebaut wird, startete das Backend gar nicht erst.

Ein liegengebliebener Konfigurationseintrag hat ein Warnsystem abgeschaltet.
Diese Tests halten fest, dass das nicht noch einmal passiert — und dass die
Rechte, die die Container haben, nicht wieder anwachsen.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[2]
BACKEND = WURZEL / "backend"
sys.path.insert(0, str(BACKEND))


def _starte_settings_mit(env_inhalt: str, umgebung=None):
    """Settings in einem frischen Prozess mit gegebener .env bauen.

    Ein eigener Prozess, weil settings beim Import entsteht — genau dort
    lag der Absturz.
    """
    with tempfile.TemporaryDirectory() as ordner:
        Path(ordner, ".env").write_text(env_inhalt, encoding="utf-8")
        env = dict(os.environ, PYTHONPATH=str(BACKEND), **(umgebung or {}))
        return subprocess.run(
            [sys.executable, "-c",
             "from app.config import Settings, pruefe_unbekannte_einstellungen;"
             "Settings(); print('START_OK');"
             "print('UNBEKANNT=' + ','.join(pruefe_unbekannte_einstellungen()))"],
            cwd=ordner, env=env, capture_output=True, text=True, timeout=60)


# --- A1: Ein veralteter Eintrag darf den Start nicht verhindern ---

def test_veraltete_ollama_eintraege_verhindern_den_start_nicht():
    """Genau die beiden Zeilen, die am 21.12. auf dem Server standen."""
    r = _starte_settings_mit(
        "FWS_OLLAMA_URL=http://ollama:11434\nFWS_OLLAMA_MODEL=llama3.2:3b\n")
    assert "START_OK" in r.stdout, r.stderr[-500:]


def test_veraltete_eintraege_werden_gemeldet():
    """Ignorieren, aber laut — sonst wird ein Tippfehler im Namen zum neuen
    stillen Fehler."""
    r = _starte_settings_mit("FWS_OLLAMA_URL=x\nFWS_CENTRE_LAT=50.8\n")
    zeile = next(z for z in r.stdout.splitlines() if z.startswith("UNBEKANNT="))
    gemeldet = set(zeile.split("=", 1)[1].split(","))
    assert {"FWS_OLLAMA_URL", "FWS_CENTRE_LAT"} <= gemeldet


def test_bekannte_eintraege_werden_nicht_gemeldet():
    r = _starte_settings_mit("FWS_CENTER_LAT=50.8\nFWS_CITY_NAME=Troisdorf\n")
    zeile = next(z for z in r.stdout.splitlines() if z.startswith("UNBEKANNT="))
    assert zeile == "UNBEKANNT="


def test_kommentare_und_leerzeilen_in_der_env_stoeren_nicht():
    r = _starte_settings_mit(
        "# FWS_OLLAMA_URL=auskommentiert\n\n   \nexport FWS_CITY_NAME=Troisdorf\n")
    assert "START_OK" in r.stdout, r.stderr[-500:]
    zeile = next(z for z in r.stdout.splitlines() if z.startswith("UNBEKANNT="))
    assert zeile == "UNBEKANNT="


def test_keine_ollama_reste_in_compose_und_beispielkonfiguration():
    for datei in ("docker-compose.yml", ".env.example"):
        text = (WURZEL / datei).read_text(encoding="utf-8").lower()
        assert "ollama" not in text, f"Ollama-Rest in {datei}"


# --- A2: ntfy darf nicht von sich aus nach aussen senden ---

def _mit_ntfy(server, topic, token=""):
    from app.config import settings
    alt = (settings.ntfy_server, settings.ntfy_topic, settings.ntfy_token)
    settings.ntfy_server, settings.ntfy_topic, settings.ntfy_token = \
        server, topic, token
    try:
        from app.services.notification.notifier import ntfy_eingerichtet
        return ntfy_eingerichtet()
    finally:
        settings.ntfy_server, settings.ntfy_topic, settings.ntfy_token = alt


def test_ntfy_ist_ohne_konfiguration_aus():
    """Frueher: ntfy.sh und "drk-troisdorf-fws" als Standard. Ohne jede
    Konfiguration gingen Lagemeldungen an einen oeffentlichen Dienst unter
    einem erratbaren Namen."""
    from app.config import Settings
    leer = Settings.model_fields
    assert leer["ntfy_server"].default == ""
    assert leer["ntfy_topic"].default == ""


def test_ntfy_braucht_server_und_topic():
    assert not _mit_ntfy("", "geheim")
    assert not _mit_ntfy("https://ntfy.example.org", "")
    assert _mit_ntfy("https://ntfy.example.org", "a1b2c3d4", "tk")


def test_an_oeffentliche_instanz_wird_nie_gesendet():
    """Auch wenn jemand Server und Topic setzt: Auf ntfy.sh liest jeder mit,
    der den Namen kennt."""
    assert not _mit_ntfy("https://ntfy.sh", "drk-troisdorf-fws")
    assert not _mit_ntfy("https://ntfy.sh/", "a1b2c3d4", "tk")
    assert not _mit_ntfy("https://eu.ntfy.sh", "a1b2c3d4", "tk")


def test_compose_laesst_ntfy_abschalten():
    """${VAR:-wert} ersetzt auch einen LEEREN Wert — ntfy liess sich so gar
    nicht abschalten. Kein Standardwert mehr."""
    text = (WURZEL / "docker-compose.yml").read_text(encoding="utf-8")
    assert "drk-troisdorf-fws" not in text
    assert "https://ntfy.sh" not in text
    assert "NTFY_TOPIC=${FWS_NTFY_TOPIC:-}" in text


def test_updater_sendet_nicht_an_ntfy_sh():
    text = (WURZEL / "docker" / "autoupdate" / "update.sh").read_text(
        encoding="utf-8")
    assert 'NTFY_SERVER="${NTFY_SERVER:-}"' in text
    # Der Topic-Name ist das Geheimnis und gehoert nicht ins Protokoll.
    assert 'log "Notifications: ${NTFY_TOPIC' not in text


def test_beispielkonfiguration_enthaelt_keinen_topic_namen():
    text = (WURZEL / ".env.example").read_text(encoding="utf-8")
    assert "drk-troisdorf-fws" not in text
    assert "FWS_NTFY_TOPIC=\n" in text


if __name__ == "__main__":
    import traceback
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"  PASS  {t.__name__}")
        except Exception:
            failed += 1
            print(f"  FAIL  {t.__name__}")
            traceback.print_exc()
    print(f"\n{len(tests) - failed}/{len(tests)} Tests bestanden")
    sys.exit(1 if failed else 0)
