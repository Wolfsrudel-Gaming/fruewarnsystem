from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):
    app_name: str = "DRK Troisdorf Frühwarnsystem"
    app_version: str = "1.0.0"
    debug: bool = False

    # Location
    center_lat: float = 50.8159
    center_lon: float = 7.1533
    default_radius_km: float = 30.0
    city_name: str = "Troisdorf"
    region: str = "Rhein-Sieg-Kreis"

    # Database
    database_url: str = "postgresql+asyncpg://fws:fws_secret@db:5432/fruewarnsystem"
    database_url_sync: str = "postgresql://fws:fws_secret@db:5432/fruewarnsystem"

    # Redis
    redis_url: str = "redis://redis:6379/0"

    # --- Zugang (Audit 21.12.2026, Abschnitt C; Einzelheiten in app/api/zugang.py)

    # offen     — ohne Anmeldung alles erlaubt, wie bis zum 21.12. Nur fuer den
    #             Uebergang, bis App und Dashboard Tokens schicken.
    # uebergang — ohne Anmeldung nur lesen und Einsatzaktionen (quittieren,
    #             Rueckmeldung, Einsaetze). Schwellen, Kalibrierung, Wissen,
    #             Wartung, Berichte brauchen ein Token.
    # pflicht   — ohne gueltiges Token nichts ausser /health, Anmeldung und
    #             Kopplung. Das Ziel.
    # Unabhaengig vom Modus brauchen Geraeteverwaltung, Kopplung und Protokoll
    # IMMER einen echten Admin — sonst koennte sich im offenen Modus jeder ein
    # Admin-Geraet koppeln, das das Umschalten auf "pflicht" ueberlebt.
    auth_modus: str = "offen"

    # Signierschluessel fuer Admin-Sitzungen (JWT). KEIN Standardwert: Der
    # fruehere Standard "CHANGE_ME_IN_PRODUCTION" stand im Code, und wer ihn
    # kennt, faelscht damit Admin-Sitzungen. Fehlt er, wird pro Prozess ein
    # zufaelliger erzeugt (siehe zugang.signierschluessel). Erzeugen:
    #   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
    secret_key: str = ""
    # Admin-Sitzungen gelten eine Schicht lang, nicht einen ganzen Tag.
    access_token_expire_minutes: int = 480
    admin_username: str = "admin"
    # Bevorzugt: bcrypt-Hash. Erzeugen mit
    #   docker exec fws-backend python -m app.werkzeuge.passwort
    admin_password_hash: str = ""
    # Klartext wird noch angenommen, aber laut bemaengelt. KEIN Standardwert:
    # Frueher stand hier "CHANGE_ME" — fehlte die Einstellung, konnte sich jeder
    # mit admin/CHANGE_ME anmelden.
    admin_password: str = ""

    # Erlaubte Herkunft fuer Browser-Anfragen (CORS), kommagetrennt. Frueher
    # "*" zusammen mit allow_credentials — jede Webseite haette im Namen eines
    # angemeldeten Browsers Anfragen stellen koennen. Leer = aus public_url.
    cors_origins: str = ""

    # Eingehende Webhooks: Geheimnis je Absender, "absender=geheimnis",
    # kommagetrennt. Ohne Eintrag wird JEDER eingehende Webhook abgelehnt.
    webhook_geheimnisse: str = ""

    # Wie lange ein Kopplungscode gilt.
    kopplung_gueltig_minuten: int = 10

    # Telegram
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_group_id: Optional[str] = None

    # Firebase (FCM)
    firebase_credentials_path: Optional[str] = None

    # ntfy — STANDARDMAESSIG AUS.
    #
    # Frueher war hier der oeffentliche Dienst ntfy.sh mit einem festen,
    # erratbaren Topic-Namen voreingestellt. Ohne jede Konfiguration gingen
    # Lagemeldungen damit nach aussen: Wer den Namen kennt oder rät, liest mit. Ein
    # Warnsystem fuer Bevoelkerungsschutz darf nicht von sich aus nach aussen
    # senden.
    #
    # Wird ntfy wieder gebraucht: nur ein eigener Server, ein zufaelliger
    # Topic-Name (etwa `openssl rand -hex 16`) und ein Zugriffstoken.
    ntfy_server: str = ""
    ntfy_topic: str = ""
    ntfy_token: str = ""

    # SMS (Twilio)
    twilio_account_sid: Optional[str] = None
    twilio_auth_token: Optional[str] = None
    twilio_from_number: Optional[str] = None
    alert_phone_number: Optional[str] = None

    # E-Mail
    smtp_host: Optional[str] = None
    smtp_port: int = 587
    smtp_user: Optional[str] = None
    smtp_password: Optional[str] = None
    alert_email: Optional[str] = None

    # Die lokale KI (Ollama) ist am 21.12.2026 entfernt worden: acht Gigabyte
    # Arbeitsspeicher, wiederholte Abstuerze, und ein Urteil, das die
    # Stichwort- und Ortsbewertung inzwischen selbst faellt. Lagebericht und
    # Nachrichtenrelevanz arbeiten regelbasiert.

    # MQTT / Home Assistant
    mqtt_broker: Optional[str] = None
    mqtt_port: int = 1883
    mqtt_username: Optional[str] = None
    mqtt_password: Optional[str] = None
    ha_discovery_prefix: str = "homeassistant"

    # DWD
    dwd_station_id: str = "10513"  # MOSMIX-Station Köln/Bonn Flughafen

    # Öffentliche Basis-URL (für App-Anbindung / Sync-Link)
    public_url: str = "https://riegel-troisdorf.de/fruelage"

    # Pegel
    pegel_stations: str = "KOELN,BONN,TROISDORF,SIEGBURG"


    # Tankerkönig
    tankerkoenig_api_key: Optional[str] = None

    # Collector intervals (seconds)
    interval_weather: int = 300
    interval_water_normal: int = 3600
    interval_water_elevated: int = 300
    interval_fire: int = 1800
    interval_news: int = 600
    interval_traffic: int = 600
    interval_events: int = 3600
    interval_warnings: int = 120
    interval_air_quality: int = 1800
    interval_earthquake: int = 300
    interval_radiation: int = 1800
    interval_icu: int = 3600
    interval_grid: int = 900
    # Stoerungsauskunft empfiehlt mind. 5 Minuten Abstand
    interval_power_outage: int = 300
    interval_shipping: int = 1800
    interval_transit: int = 600
    interval_fuel: int = 1800
    interval_drought: int = 21600
    interval_gdacs: int = 600
    interval_flood_warnings: int = 600
    interval_lightning: int = 300
    interval_feuerwehr_bonn: int = 120
    # Soziale Netze: frueheste Quelle, deshalb haeufiger als die Presse.
    # Waehrend einer Grosslage weiter verkuerzt (siehe grosslagen.py).
    interval_social: int = 300

    # ------------------------------------------------------------------
    # Zugaenge zu den sozialen Netzen
    #
    # Mastodon und Telegram laufen ohne alles. Alle anderen Netze haben ihre
    # offenen Schnittstellen geschlossen und verlangen Geld, ein
    # Geschaeftskonto oder eine Pruefung. Die Abrufe sind fertig gebaut und
    # schalten sich selbst zu, sobald die Zugangsdaten hier stehen — ohne sie
    # bleibt die Plattform still. Einzelheiten: collectors/social/plattformen.py
    # ------------------------------------------------------------------

    # Bluesky: App-Passwort verwenden, nie das Kontopasswort.
    bluesky_handle: str = ""
    bluesky_app_password: str = ""

    # Telegram: oeffentliche Kanaele, kommagetrennt, ohne @. Es gibt keine
    # Suche — Kanaele muessen namentlich bekannt sein. Deutsche Behoerden
    # nutzen Telegram kaum; voreingestellt ist deshalb nur die tagesschau,
    # die bei einer ueberoertlichen Lage frueh berichtet.
    telegram_kanaele: str = "tagesschau"

    # X (Twitter): App-only Bearer Token aus dem Entwicklerportal.
    # ACHTUNG: X rechnet je gelesenem Beitrag ab. Kein Token = keine Kosten.
    x_bearer_token: str = ""

    # Meta (Facebook und Instagram teilen sich einen Zugang):
    # langlebiges Zugriffstoken der App.
    meta_access_token: str = ""
    # Facebook-Seiten, kommagetrennt (Kennung oder Name in der Adresse).
    # Fremde Seiten setzen die Freigabe "Page Public Content Access" voraus.
    facebook_seiten: str = ""
    # Instagram: Kennung des Geschaeftskontos, ueber das gesucht wird.
    instagram_business_id: str = ""

    # TikTok Research API: Zugangsdaten aus dem bewilligten Forschungsantrag.
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""

    # extra="ignore": Ein unbekannter Eintrag in .env darf das System NICHT
    # stoppen.
    #
    # Am 21.12.2026 standen nach dem Ausbau der lokalen KI noch
    # FWS_OLLAMA_URL und FWS_OLLAMA_MODEL in der .env auf dem Server.
    # pydantic-settings lehnt unbekannte Felder standardmaessig ab
    # (extra_forbidden), und weil settings unten beim Import gebaut wird,
    # startete das Backend gar nicht erst — rund zwoelf Stunden Ausfall,
    # 698 Neustarts. Ein liegengebliebener Konfigurationseintrag hat ein
    # Warnsystem abgeschaltet.
    #
    # Unbekannte Eintraege werden deshalb verworfen, aber LAUT gemeldet
    # (siehe pruefe_unbekannte_einstellungen) — damit ein Tippfehler im
    # Namen nicht still ignoriert wird.
    model_config = {"env_file": ".env", "env_prefix": "FWS_",
                    "extra": "ignore"}


def pruefe_unbekannte_einstellungen(env_datei: str = ".env") -> list:
    """FWS_-Eintraege finden, die kein Feld der Einstellungen sind.

    Gibt die Namen zurueck und protokolliert sie als Warnung. Bricht nie ab.
    """
    import logging
    import os
    from pathlib import Path

    bekannt = {f"FWS_{name}".upper() for name in Settings.model_fields}
    gefunden = set()

    for name in os.environ:
        if name.upper().startswith("FWS_"):
            gefunden.add(name.upper())

    pfad = Path(env_datei)
    if pfad.is_file():
        try:
            for zeile in pfad.read_text(encoding="utf-8").splitlines():
                zeile = zeile.strip()
                if not zeile or zeile.startswith("#") or "=" not in zeile:
                    continue
                name = zeile.split("=", 1)[0].strip()
                if name.lower().startswith("export "):
                    name = name[7:].strip()
                if name.upper().startswith("FWS_"):
                    gefunden.add(name.upper())
        except OSError:
            pass

    unbekannt = sorted(gefunden - bekannt)
    if unbekannt:
        logging.getLogger(__name__).warning(
            "Unbekannte Einstellungen werden ignoriert: %s — veraltet oder "
            "vertippt?", ", ".join(unbekannt))
    return unbekannt


settings = Settings()
