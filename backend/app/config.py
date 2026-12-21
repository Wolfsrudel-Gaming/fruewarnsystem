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

    # Auth
    secret_key: str = "CHANGE_ME_IN_PRODUCTION"
    access_token_expire_minutes: int = 1440
    admin_username: str = "admin"
    admin_password: str = "CHANGE_ME"

    # Telegram
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    telegram_group_id: Optional[str] = None

    # Firebase (FCM)
    firebase_credentials_path: Optional[str] = None

    # ntfy.sh
    ntfy_server: str = "https://ntfy.sh"
    ntfy_topic: str = "drk-troisdorf-fws"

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

    # Auto-Update
    auto_update_enabled: bool = True
    auto_update_check_interval_minutes: int = 30
    auto_update_branch: str = "main"
    auto_update_repo_url: str = ""
    auto_update_restart_delay_seconds: int = 10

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

    model_config = {"env_file": ".env", "env_prefix": "FWS_"}


settings = Settings()
