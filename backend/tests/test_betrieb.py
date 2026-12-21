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
    """Geprueft wird, was KONFIGURIERT, nicht was erklaert. Die Kommentare
    nennen Ollama, um den Ausfall zu begruenden."""
    for datei in ("docker-compose.yml", ".env.example"):
        zeilen = (WURZEL / datei).read_text(encoding="utf-8").lower().splitlines()
        wirksam = [z for z in zeilen if not z.lstrip().startswith("#")]
        assert not [z for z in wirksam if "ollama" in z], \
            f"Ollama-Rest in {datei}"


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


# --- B: Docker-Zugriff und Rechte ---

def _compose(datei="docker-compose.yml"):
    try:
        import yaml
    except ImportError as e:  # pragma: no cover
        raise AssertionError("PyYAML fehlt — pip install pyyaml") from e
    return yaml.safe_load((WURZEL / datei).read_text(encoding="utf-8"))


def _mounts(dienst):
    """Quellpfade aller Mounts eines Dienstes, kurze und lange Schreibweise."""
    quellen = []
    for v in dienst.get("volumes", []) or []:
        quellen.append(v.split(":", 1)[0] if isinstance(v, str)
                       else v.get("source", ""))
    return quellen


def test_nur_der_updater_hat_den_docker_socket():
    """B1. Der Socket ist gleichbedeutend mit root auf dem GANZEN Server —
    und auf dem laufen noch andere Projekte. Nur fws-autoupdate braucht ihn,
    weil er Container baut und startet."""
    dienste = _compose()["services"]
    mit_socket = sorted(n for n, d in dienste.items()
                        if "/var/run/docker.sock" in _mounts(d))
    assert mit_socket == ["autoupdate"], mit_socket


def test_kein_dienst_bekommt_den_quellcode_eingebunden():
    """B3. Frueher lag das ganze Repo per ./:/app beschreibbar im Backend —
    samt .env und docker-compose.yml. Kette: Luecke im Backend -> schreibt in
    die Compose-Datei -> fws-autoupdate fuehrt sie mit Docker-Socket aus ->
    root auf dem Server."""
    dienste = _compose()["services"]
    for name in ("backend", "frontend", "nginx"):
        for quelle in _mounts(dienste[name]):
            assert quelle not in (".", "./", "./backend", "./frontend"), \
                f"{name} bindet Quellcode ein: {quelle}"


def test_entwicklungs_mount_liegt_nur_in_der_dev_datei():
    dev = _compose("docker-compose.dev.yml")["services"]["backend"]
    assert "./backend" in _mounts(dev)


def test_kerndienste_laufen_gehaertet():
    """B4. Schreibgeschuetztes Dateisystem, keine Capabilities, keine
    nachtraegliche Rechteausweitung."""
    dienste = _compose()["services"]
    for name in ("backend", "frontend", "nginx"):
        d = dienste[name]
        assert d.get("read_only") is True, f"{name}: nicht read_only"
        assert d.get("cap_drop") == ["ALL"], f"{name}: cap_drop fehlt"
        assert "no-new-privileges:true" in (d.get("security_opt") or []), \
            f"{name}: no-new-privileges fehlt"
        assert d.get("tmpfs"), f"{name}: kein tmpfs — wohin soll er schreiben?"


def test_backend_und_frontend_laufen_ohne_root():
    for datei in ("backend/Dockerfile", "frontend/Dockerfile"):
        zeilen = [z.strip() for z in
                  (WURZEL / datei).read_text(encoding="utf-8").splitlines()]
        user = [z for z in zeilen if z.startswith("USER ")]
        assert user and user[-1] not in ("USER root", "USER 0"), datei


def test_nginx_ist_das_unprivilegierte_image():
    bild = _compose()["services"]["nginx"]["image"]
    assert bild.startswith("nginxinc/nginx-unprivileged"), bild


def test_nginx_schreibt_nur_nach_tmp():
    """Die eigene nginx.conf ersetzt die des Images vollstaendig. Ohne diese
    Zeilen versucht nginx nach /var/run und /var/cache zu schreiben und
    scheitert am schreibgeschuetzten Dateisystem."""
    text = (WURZEL / "docker/nginx/nginx.conf").read_text(encoding="utf-8")
    assert "pid /tmp/nginx.pid;" in text
    for ablage in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"):
        assert f"{ablage}_temp_path" in text and "/tmp/" in text


def test_backend_image_traegt_keine_zugangsdaten():
    text = (WURZEL / "backend/.dockerignore").read_text(encoding="utf-8")
    assert ".env" in text.splitlines()


def test_eingebauter_auto_updater_ist_weg():
    """B2. apply und toggle liessen sich OHNE ANMELDUNG aus dem Internet
    aufrufen — am 21.12. getestet: apply antwortete mit 200."""
    assert not (BACKEND / "app/services/auto_updater.py").exists()
    routen = (BACKEND / "app/api/routes/system.py").read_text(encoding="utf-8")
    assert '@router.post("/updates' not in routen
    assert '@router.get("/updates' not in routen
    from app.config import Settings
    assert not [f for f in Settings.model_fields if f.startswith("auto_update")]


def test_updater_bindet_nur_den_eigenen_schluessel_ein():
    """B5. Frueher /root/.ssh komplett — die Deploy-Schluessel ALLER Projekte
    auf diesem Server."""
    d = _compose()["services"]["autoupdate"]
    assert "/root/.ssh" not in _mounts(d)
    schluessel = [v for v in d["volumes"] if isinstance(v, dict)
                  and v.get("source") == "/root/.ssh/fws_deploy_key"]
    assert schluessel and schluessel[0].get("read_only") is True
    # Fehlt der Schluessel, soll es laut scheitern — nicht still ein leeres
    # Verzeichnis anlegen und die Updates einstellen.
    assert schluessel[0]["bind"]["create_host_path"] is False


def test_server_pusht_nicht_zurueck():
    """B5. push_local_commits() setzte einen SCHREIBENDEN Schluessel voraus
    und machte aus einer Luecke auf dem Server eine Luecke im Repo."""
    text = (WURZEL / "docker/autoupdate/update.sh").read_text(encoding="utf-8")
    ausgefuehrt = "\n".join(z for z in text.splitlines()
                            if not z.lstrip().startswith("#"))
    assert "git push" not in ausgefuehrt
    assert "push_local_commits" not in ausgefuehrt


def test_backend_update_ersetzt_den_container():
    """Ohne Code-Mount steckt der Code im Image. Ein blosses restart liesse
    den alten Code weiterlaufen."""
    text = (WURZEL / "docker/autoupdate/update.sh").read_text(encoding="utf-8")
    ausgefuehrt = "\n".join(z for z in text.splitlines()
                            if not z.lstrip().startswith("#"))
    assert "restart backend" not in ausgefuehrt
    assert "--force-recreate backend" in ausgefuehrt
    assert "--no-recreate" not in ausgefuehrt


def test_ueberfluessige_dienste_sind_weg():
    """B6. grafana war leer, prometheus sammelte nur dafuer."""
    dienste = _compose()["services"]
    assert "grafana" not in dienste and "prometheus" not in dienste
    main = (BACKEND / "app/main.py").read_text(encoding="utf-8")
    assert "Instrumentator()" not in main


def test_alle_ports_nur_lokal():
    for name, d in _compose()["services"].items():
        for port in d.get("ports", []) or []:
            assert str(port).startswith("127.0.0.1:"), f"{name}: {port}"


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
