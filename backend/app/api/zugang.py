"""Zugang — wer darf was.

AUSGANGSLAGE (Audit vom 21.12.2026, Abschnitt C)
15 von 18 aendernden Endpunkten liessen sich ohne Anmeldung aus dem Internet
aufrufen. Wer die Adresse kannte, konnte Schwellen hochsetzen und damit Alarme
unterdruecken, die Wissensbasis loeschen, Einsaetze anlegen oder entfernen. Die
einzige Anmeldung war ein gemeinsames Admin-Passwort, dessen Standardwert
"CHANGE_ME" im Code stand.

GRUNDREGEL
Eine zentrale Tabelle (ROLLEN) bestimmt, welche Rolle ein Endpunkt braucht.
Was NICHT eingetragen ist, faellt auf die Grundregel:

    lesend (GET)       -> LESEN
    alles andere       -> ADMIN

Das heisst: Wer einen neuen schreibenden Endpunkt anlegt und vergisst, ihn
einzutragen, bekommt Admin-Schutz — nicht offenen Zugang. Vergessen ist hier
sicher, nicht gefaehrlich. Ein Test prueft, dass jede Route einer Rolle
zugeordnet ist.

ROLLEN
    lesen    Lage, Alarme, Karten, WebSocket
    einsatz  zusaetzlich quittieren, Rueckmeldung, Einsaetze anlegen/schliessen
    admin    Schwellen, Kalibrierung, Wissensbasis, Wartung, Berichte,
             Geraeteverwaltung

GERAETE STATT GEMEINSAMEM PASSWORT
Jedes Geraet bekommt bei der Kopplung ein eigenes Token mit 256 Bit Zufall.
Gespeichert wird nur dessen SHA-256-Hash. Einzeln widerrufbar.

UEBERGANG
App und Dashboard schickten bis zum 21.12. keine Anmeldung. Wuerde der Schutz
sofort greifen, zoege fws-autoupdate ihn binnen einer Minute auf den Server,
und jedes Handy waere blind — der naechste Ausfall. Deshalb der Schalter
FWS_AUTH_MODUS (offen -> uebergang -> pflicht).

Der Schalter lockert aber NUR die bisherigen Endpunkte. Geraeteverwaltung,
Kopplung und Protokoll verlangen in JEDEM Modus einen echten Admin. Sonst
koennte sich im offenen Modus jeder ein Admin-Geraet koppeln, und das Token
bliebe nach dem Umschalten auf "pflicht" gueltig: eine Hintertuer, die das
Umschalten ueberlebt.
"""

import hashlib
import hmac
import ipaddress
import logging
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from fastapi import HTTPException, Request, status

from app.config import settings

logger = logging.getLogger(__name__)

# --- Rollen ------------------------------------------------------------------

LESEN = "lesen"
EINSATZ = "einsatz"
ADMIN = "admin"
RANG = {LESEN: 1, EINSATZ: 2, ADMIN: 3}
ROLLEN_GUELTIG = tuple(RANG)

# Sonderfaelle, die keine Rolle im Sinne von RANG sind
OFFEN = "offen"              # ohne jede Anmeldung, in jedem Modus
ADMIN_IMMER = "admin_immer"  # Admin in JEDEM Modus, auch "offen"
SIGNATUR = "signatur"        # eigenes Verfahren (HMAC), kein Token

MODI = ("offen", "uebergang", "pflicht")

# Ausnahmen von der Grundregel. Pfade so, wie FastAPI sie fuehrt (mit
# Platzhaltern), damit die Zuordnung nicht an konkreten IDs haengt.
ROLLEN = {
    # Ohne Anmeldung: Gesundheitspruefung, Anmeldung selbst, Kopplung.
    ("GET", "/api/system/health"): OFFEN,
    ("POST", "/api/auth/token"): OFFEN,
    ("POST", "/api/auth/geraet"): OFFEN,

    # Eingehende Webhooks pruefen eine HMAC-Signatur statt eines Tokens.
    ("POST", "/api/webhooks/incoming"): SIGNATUR,

    # Einsatzaktionen
    ("POST", "/api/dashboard/alerts/{alert_id}/acknowledge"): EINSATZ,
    ("POST", "/api/dashboard/alerts/{alert_id}/feedback"): EINSATZ,
    ("POST", "/api/dashboard/deployments"): EINSATZ,
    ("DELETE", "/api/dashboard/deployments/{deployment_id}"): EINSATZ,

    # Lesend, aber nur fuer Admins: Systemprotokolle koennen Interna
    # enthalten.
    ("GET", "/api/system/logs"): ADMIN,

    # In JEDEM Modus nur Admin
    ("POST", "/api/auth/kopplung"): ADMIN_IMMER,
    ("GET", "/api/auth/geraete"): ADMIN_IMMER,
    ("DELETE", "/api/auth/geraete/{geraet_id}"): ADMIN_IMMER,
    ("GET", "/api/auth/protokoll"): ADMIN_IMMER,
    # Ausgehende Webhooks: Wer einen eintragen kann, laesst sich Lagemeldungen
    # an eine beliebige Adresse schicken.
    ("GET", "/api/webhooks/outgoing"): ADMIN_IMMER,
    ("POST", "/api/webhooks/outgoing"): ADMIN_IMMER,
    ("DELETE", "/api/webhooks/outgoing/{webhook_id}"): ADMIN_IMMER,
}


def noetige_rolle(methode: str, pfad: str) -> str:
    """Welche Rolle braucht dieser Endpunkt? Reine Funktion."""
    methode = methode.upper()
    eintrag = ROLLEN.get((methode, pfad))
    if eintrag is not None:
        return eintrag
    if methode in ("GET", "HEAD"):
        return LESEN
    return ADMIN


def anonym_erlaubt(noetig: str, modus: str) -> bool:
    """Darf eine Anfrage OHNE Token durch? Reine Funktion.

    Ein unbekannter Modus gilt als "pflicht" — ein Tippfehler in der
    Einstellung darf den Schutz nicht abschalten.
    """
    if noetig == OFFEN:
        return True
    if noetig in (ADMIN_IMMER, SIGNATUR):
        return False
    if modus == "offen":
        return True
    if modus == "uebergang":
        return noetig in (LESEN, EINSATZ)
    return False


def reicht(rolle: Optional[str], noetig: str) -> bool:
    """Genuegt diese Rolle? ADMIN_IMMER verlangt Admin."""
    if noetig == OFFEN:
        return True
    if noetig == ADMIN_IMMER:
        noetig = ADMIN
    if noetig not in RANG or rolle not in RANG:
        return False
    return RANG[rolle] >= RANG[noetig]


def wirksamer_modus() -> str:
    modus = (settings.auth_modus or "").strip().lower()
    if modus not in MODI:
        logger.error("Unbekannter FWS_AUTH_MODUS %r — es gilt 'pflicht'", modus)
        return "pflicht"
    return modus


# --- Wer fragt? --------------------------------------------------------------

@dataclass(frozen=True)
class Zugang:
    wer: str
    rolle: Optional[str]
    art: str                  # geraet | admin | anonym
    geraet_id: Optional[int] = None


ANONYM = Zugang(wer="anonym", rolle=None, art="anonym")

TOKEN_PRAEFIX = "fws_"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def neues_geraete_token() -> str:
    """256 Bit Zufall. Das Praefix macht das Token in Protokollen und bei
    Geheimnis-Scannern erkennbar."""
    return TOKEN_PRAEFIX + secrets.token_urlsafe(32)


class UngueltigesToken(Exception):
    """Ein Token wurde mitgeschickt, ist aber falsch, abgelaufen oder
    widerrufen. Das ist etwas anderes als gar kein Token: Ein widerrufenes
    Geraet darf nicht still als anonym weiterlaufen."""


# Zuletzt-genutzt nicht bei jeder Anfrage schreiben — die App fragt im
# Minutentakt elf Endpunkte ab.
_zuletzt_geschrieben: dict = {}
NUTZUNG_SCHREIBEN_ALLE_S = 300


async def zugang_aus_token(token: str) -> Zugang:
    """Token pruefen. Wirft UngueltigesToken."""
    if token.startswith(TOKEN_PRAEFIX):
        return await _geraet_aus_token(token)
    return _admin_aus_jwt(token)


async def _geraet_aus_token(token: str) -> Zugang:
    from sqlalchemy import select

    from app.models.database import async_session
    from app.models.schemas import Geraet

    async with async_session() as session:
        geraet = (await session.execute(
            select(Geraet).where(Geraet.token_hash == token_hash(token))
        )).scalar_one_or_none()
        if geraet is None or geraet.widerrufen_am is not None:
            raise UngueltigesToken()
        if geraet.rolle not in RANG:
            raise UngueltigesToken()

        jetzt = time.monotonic()
        if jetzt - _zuletzt_geschrieben.get(geraet.id, -1e9) > NUTZUNG_SCHREIBEN_ALLE_S:
            geraet.zuletzt_genutzt = datetime.utcnow()
            await session.commit()
            _zuletzt_geschrieben[geraet.id] = jetzt
        return Zugang(wer=geraet.name, rolle=geraet.rolle, art="geraet",
                      geraet_id=geraet.id)


# --- Admin-Sitzung (Passwort -> kurzlebiges JWT) ------------------------------

ALGORITHMUS = "HS256"
# Bekannte Werte gelten als "nicht gesetzt" — wer sie kennt, kommt hinein.
# Dazu gehoeren die Platzhalter aus .env.example: Die Datei liegt oeffentlich im
# Repo, und wer sie unbearbeitet kopiert, haette ein Passwort, das jeder lesen
# kann.
UNSICHERE_SCHLUESSEL = {"", "CHANGE_ME_IN_PRODUCTION", "change_me", "secret",
                        "changeme", "HIER_SICHEREN_KEY_GENERIEREN"}
UNSICHERE_PASSWOERTER = {"", "CHANGE_ME", "change_me", "changeme", "admin",
                         "password", "passwort", "SICHERES_PASSWORT_HIER"}

_fluechtiger_schluessel: Optional[str] = None


def signierschluessel() -> str:
    """Schluessel fuer Admin-Sitzungen.

    Fehlt er oder ist es der alte Standardwert, wird EINMAL pro Prozess ein
    zufaelliger erzeugt. Das Audit schlug vor, den Start in dem Fall zu
    verweigern. Nach dem 21.12. — zwoelf Stunden Ausfall wegen einer
    Konfigurationszeile — stirbt dieses Warnsystem nicht mehr an einer
    Einstellung. Ein fluechtiger Schluessel ist genauso sicher; Folge ist nur,
    dass Admin-Sitzungen nach einem Neustart neu angemeldet werden muessen.
    Geraete-Tokens haengen nicht daran.
    """
    global _fluechtiger_schluessel
    schluessel = settings.secret_key or ""
    if schluessel not in UNSICHERE_SCHLUESSEL:
        if len(schluessel) < 32:
            logger.warning("FWS_SECRET_KEY ist kuerzer als 32 Zeichen")
        return schluessel
    if _fluechtiger_schluessel is None:
        _fluechtiger_schluessel = secrets.token_urlsafe(48)
        logger.warning(
            "FWS_SECRET_KEY fehlt oder ist der alte Standardwert — es gilt ein "
            "zufaelliger Schluessel bis zum naechsten Neustart. Admin-Sitzungen "
            "enden damit bei jedem Neustart. Dauerhaft setzen mit: "
            "python3 -c \"import secrets; print(secrets.token_urlsafe(48))\"")
    return _fluechtiger_schluessel


def admin_sitzung(benutzer: str) -> str:
    from jose import jwt

    jetzt = datetime.utcnow()
    return jwt.encode({
        "sub": benutzer, "rolle": ADMIN, "typ": "admin-sitzung",
        "iat": jetzt,
        "exp": jetzt + timedelta(minutes=settings.access_token_expire_minutes),
    }, signierschluessel(), algorithm=ALGORITHMUS)


def _admin_aus_jwt(token: str) -> Zugang:
    from jose import JWTError, jwt

    try:
        daten = jwt.decode(token, signierschluessel(), algorithms=[ALGORITHMUS])
    except JWTError:
        raise UngueltigesToken()
    # Nur Sitzungen, die dieses Modul ausgestellt hat. Alte JWTs (ohne typ)
    # wurden mit dem bekannten Standardschluessel signiert und gelten nicht.
    if daten.get("typ") != "admin-sitzung" or daten.get("rolle") != ADMIN:
        raise UngueltigesToken()
    return Zugang(wer=str(daten.get("sub") or "admin"), rolle=ADMIN, art="admin")


def admin_anmeldung_moeglich() -> bool:
    return bool(settings.admin_password_hash) or (
        settings.admin_password not in UNSICHERE_PASSWOERTER)


def pruefe_admin(benutzer: str, passwort: str) -> bool:
    """Benutzername und Passwort pruefen, in gleichbleibender Zeit."""
    import bcrypt

    name_passt = hmac.compare_digest(
        (benutzer or "").encode(), (settings.admin_username or "").encode())

    if settings.admin_password_hash:
        try:
            passt = bcrypt.checkpw((passwort or "").encode()[:72],
                                   settings.admin_password_hash.encode())
        except ValueError:
            logger.error("FWS_ADMIN_PASSWORD_HASH ist kein gueltiger bcrypt-Hash")
            passt = False
        return name_passt and passt

    if settings.admin_password in UNSICHERE_PASSWOERTER:
        # Keine Anmeldung moeglich. Trotzdem rechnen, damit die Antwortzeit
        # nicht verraet, dass es so ist.
        bcrypt.checkpw(b"x", _ATTRAPPE)
        return False

    bcrypt.checkpw(b"x", _ATTRAPPE)
    passt = hmac.compare_digest((passwort or "").encode(),
                                settings.admin_password.encode())
    return name_passt and passt


def _attrappe() -> bytes:
    import bcrypt
    return bcrypt.hashpw(b"attrappe", bcrypt.gensalt(rounds=10))


try:
    _ATTRAPPE = _attrappe()
except Exception:  # pragma: no cover - bcrypt fehlt nur in Teilumgebungen
    _ATTRAPPE = b"$2b$10$" + b"." * 53


def melde_anmeldestand():
    """Beim Start: Wie steht es um Schluessel und Passwort?"""
    signierschluessel()
    if settings.admin_password_hash:
        return
    if settings.admin_password in UNSICHERE_PASSWOERTER:
        logger.warning(
            "Admin-Anmeldung ist ABGESCHALTET: kein FWS_ADMIN_PASSWORD_HASH "
            "gesetzt und das Passwort fehlt oder ist ein bekannter Standard. "
            "Hash erzeugen: docker exec -it fws-backend python -m "
            "app.werkzeuge.passwort")
    else:
        logger.warning(
            "Admin-Passwort steht im KLARTEXT in der Konfiguration. Besser "
            "FWS_ADMIN_PASSWORD_HASH setzen (docker exec -it fws-backend "
            "python -m app.werkzeuge.passwort) und FWS_ADMIN_PASSWORD "
            "entfernen.")


# --- Bremse gegen Durchprobieren ---------------------------------------------

class Bremse:
    """Begrenzt Fehlversuche je Schluessel (etwa je Adresse).

    Reine Logik mit einstellbarer Uhr, damit pruefbar.
    """

    def __init__(self, max_fehler: int, fenster_s: float, sperre_s: float,
                 uhr=time.monotonic):
        self.max_fehler = max_fehler
        self.fenster_s = fenster_s
        self.sperre_s = sperre_s
        self.uhr = uhr
        self._fehler: dict = {}
        self._gesperrt_bis: dict = {}

    def gesperrt(self, schluessel: str) -> float:
        """Restliche Sperrzeit in Sekunden, 0 wenn frei."""
        rest = self._gesperrt_bis.get(schluessel, 0) - self.uhr()
        if rest <= 0:
            self._gesperrt_bis.pop(schluessel, None)
            return 0.0
        return rest

    def fehler(self, schluessel: str):
        jetzt = self.uhr()
        liste = [t for t in self._fehler.get(schluessel, [])
                 if jetzt - t < self.fenster_s]
        liste.append(jetzt)
        self._fehler[schluessel] = liste
        if len(liste) >= self.max_fehler:
            self._gesperrt_bis[schluessel] = jetzt + self.sperre_s
            self._fehler[schluessel] = []
            logger.warning("Zu viele Fehlversuche (%s) — gesperrt fuer %.0f s",
                           schluessel, self.sperre_s)

    def erfolg(self, schluessel: str):
        self._fehler.pop(schluessel, None)


# Je Adresse: 5 Fehlversuche in 15 Minuten -> 15 Minuten Sperre.
# Insgesamt: 30 Fehlversuche in 15 Minuten -> 15 Minuten Sperre fuer alle.
# Die zweite Grenze faengt ab, dass jemand Adressen faelscht oder wechselt.
anmelde_bremse_adresse = Bremse(5, 900, 900)
anmelde_bremse_gesamt = Bremse(30, 900, 900)
kopplung_bremse_adresse = Bremse(5, 900, 900)
kopplung_bremse_gesamt = Bremse(30, 900, 900)


def client_adresse(request) -> str:
    """Absenderadresse, hinter dem Host-Nginx.

    Weitergeleitete Kopfzeilen werden nur geglaubt, wenn die Anfrage
    unmittelbar von einer internen Adresse kommt — sonst koennte jeder seine
    Adresse selbst angeben und die Bremse umgehen.
    """
    direkt = (request.client.host if request.client else "") or ""
    try:
        intern = ipaddress.ip_address(direkt).is_private or \
            ipaddress.ip_address(direkt).is_loopback
    except ValueError:
        intern = False
    if intern:
        real = request.headers.get("x-real-ip", "").strip()
        if real:
            return real
        weiter = request.headers.get("x-forwarded-for", "")
        if weiter:
            return weiter.split(",")[-1].strip()
    return direkt or "unbekannt"


# --- Die Pruefung selbst -----------------------------------------------------

def _bearer(request) -> Optional[str]:
    kopf = request.headers.get("authorization", "")
    if not kopf:
        return None
    art, _, wert = kopf.partition(" ")
    if art.lower() != "bearer" or not wert.strip():
        raise UngueltigesToken()
    return wert.strip()


async def zugangspruefung(request: Request) -> Zugang:
    """Router-weite Abhaengigkeit: jede Anfrage einmal pruefen."""
    route = request.scope.get("route")
    pfad = getattr(route, "path", request.url.path)
    noetig = noetige_rolle(request.method, pfad)

    if noetig in (OFFEN, SIGNATUR):
        request.state.zugang = ANONYM
        return ANONYM

    try:
        token = _bearer(request)
        zugang = await zugang_aus_token(token) if token else None
    except UngueltigesToken:
        request.state.zugang = Zugang(wer="ungueltiges-token", rolle=None,
                                      art="anonym")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token ungueltig oder widerrufen — Geraet neu koppeln",
            headers={"WWW-Authenticate": "Bearer"})

    if zugang is None:
        if anonym_erlaubt(noetig, wirksamer_modus()):
            request.state.zugang = ANONYM
            return ANONYM
        request.state.zugang = ANONYM
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Anmeldung erforderlich",
            headers={"WWW-Authenticate": "Bearer"})

    request.state.zugang = zugang
    if not reicht(zugang.rolle, noetig):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Rolle '{zugang.rolle}' reicht nicht")
    return zugang


async def websocket_zugang(nachricht: Optional[dict]) -> Optional[Zugang]:
    """Anmeldung am WebSocket per erster Nachricht.

    Das Token steht bewusst NICHT in der Adresse: Adressen landen in den
    Protokollen von Nginx und Proxys.

    Rueckgabe: Zugang, ANONYM (keine Anmeldung, im Modus erlaubt) oder None
    (abweisen).
    """
    token = None
    if isinstance(nachricht, dict) and \
            (nachricht.get("typ") == "anmeldung" or nachricht.get("type") == "auth"):
        token = str(nachricht.get("token") or "")
    if token:
        try:
            zugang = await zugang_aus_token(token)
        except UngueltigesToken:
            return None
        return zugang if reicht(zugang.rolle, LESEN) else None
    return ANONYM if anonym_erlaubt(LESEN, wirksamer_modus()) else None


# --- Kopplungscodes ----------------------------------------------------------

# Ohne 0/O und 1/I/L — die Codes werden abgetippt.
CODE_ZEICHEN = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LAENGE = 8


def neuer_kopplungscode() -> str:
    roh = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(CODE_LAENGE))
    return f"{roh[:4]}-{roh[4:]}"


def normiere_code(code: str) -> str:
    return "".join(c for c in (code or "").upper() if c in CODE_ZEICHEN)


# --- Eingehende Webhooks -----------------------------------------------------

def webhook_geheimnisse() -> dict:
    ergebnis = {}
    for teil in (settings.webhook_geheimnisse or "").split(","):
        absender, _, geheimnis = teil.partition("=")
        if absender.strip() and geheimnis.strip():
            ergebnis[absender.strip()] = geheimnis.strip()
    return ergebnis


def pruefe_signatur(absender: str, koerper: bytes, signatur: str) -> bool:
    """HMAC-SHA256 ueber den Rohinhalt, Kopfzeile "X-Signature: sha256=<hex>".

    Ohne eingetragenes Geheimnis fuer diesen Absender: abgelehnt. Frueher
    leitete dieser Endpunkt BELIEBIGE Daten ungeprueft an jeden verbundenen
    Client weiter — jeder im Internet konnte damit Nachrichten an alle Handys
    und das Dashboard schieben.
    """
    geheimnis = webhook_geheimnisse().get(absender or "")
    if not geheimnis or not signatur:
        return False
    erwartet = "sha256=" + hmac.new(geheimnis.encode(), koerper,
                                    hashlib.sha256).hexdigest()
    return hmac.compare_digest(erwartet, signatur.strip())


# --- CORS --------------------------------------------------------------------

def cors_herkuenfte() -> list:
    """Erlaubte Herkuenfte. Nie "*"."""
    from urllib.parse import urlparse

    eintraege = [h.strip().rstrip("/") for h in
                 (settings.cors_origins or "").split(",") if h.strip()]
    eintraege = [h for h in eintraege if h != "*"]
    if eintraege:
        return eintraege
    teile = urlparse(settings.public_url or "")
    if teile.scheme and teile.netloc:
        return [f"{teile.scheme}://{teile.netloc}"]
    return []
