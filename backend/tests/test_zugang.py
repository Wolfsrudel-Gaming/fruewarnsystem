"""Tests des Zugangs (Audit vom 21.12.2026, Abschnitt C).

Ausgangslage: 15 von 18 aendernden Endpunkten ohne Anmeldung aus dem Internet
erreichbar. Wer die Adresse kannte, konnte Schwellen hochsetzen und damit
Alarme unterdruecken. Das einzige Passwort hatte den Standardwert "CHANGE_ME"
im Code, der Signierschluessel "CHANGE_ME_IN_PRODUCTION".
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api import zugang as z
from app.api.zugang import (
    ADMIN, ADMIN_IMMER, EINSATZ, LESEN, OFFEN, SIGNATUR, Bremse,
    anonym_erlaubt, cors_herkuenfte, neuer_kopplungscode, neues_geraete_token,
    normiere_code, noetige_rolle, pruefe_signatur, reicht, token_hash,
)
from app.config import settings


class Einstellung:
    def __init__(self, **werte):
        self.werte, self.alt = werte, {}

    def __enter__(self):
        for k, v in self.werte.items():
            self.alt[k] = getattr(settings, k)
            setattr(settings, k, v)

    def __exit__(self, *a):
        for k, v in self.alt.items():
            setattr(settings, k, v)


# --- Grundregel: Vergessen ist sicher ---

def test_lesende_abrufe_brauchen_lesen():
    assert noetige_rolle("GET", "/api/dashboard/overview") == LESEN


def test_unbekannter_schreibender_endpunkt_braucht_admin():
    """Der Kern der Konstruktion. Wer einen neuen schreibenden Endpunkt
    anlegt und vergisst, ihn einzutragen, bekommt Admin-Schutz — nicht
    offenen Zugang."""
    for methode in ("POST", "PUT", "PATCH", "DELETE"):
        assert noetige_rolle(methode, "/api/dashboard/irgendwas-neues") == ADMIN


def test_methode_unabhaengig_von_schreibweise():
    assert noetige_rolle("post", "/api/dashboard/irgendwas") == ADMIN


def test_die_gefaehrlichsten_endpunkte_brauchen_admin():
    """Die Liste aus dem Audit. Schwellen hochsetzen heisst Alarme
    unterdruecken; Wissen loeschen und Wartung starten sind nicht
    zurueckzunehmen."""
    for methode, pfad in (
            ("PUT", "/api/dashboard/thresholds/{threshold_id}"),
            ("POST", "/api/dashboard/report/generate"),
            ("POST", "/api/dashboard/calibration/recompute"),
            ("PUT", "/api/dashboard/calibration/{category}/lock"),
            ("POST", "/api/dashboard/maintenance/cleanup"),
            ("POST", "/api/dashboard/knowledge"),
            ("DELETE", "/api/dashboard/knowledge/{entry_id}"),
            ("POST", "/api/dashboard/knowledge/reseed")):
        assert noetige_rolle(methode, pfad) == ADMIN, (methode, pfad)


def test_einsatzaktionen_brauchen_einsatz():
    for methode, pfad in (
            ("POST", "/api/dashboard/alerts/{alert_id}/acknowledge"),
            ("POST", "/api/dashboard/alerts/{alert_id}/feedback"),
            ("POST", "/api/dashboard/deployments"),
            ("DELETE", "/api/dashboard/deployments/{deployment_id}")):
        assert noetige_rolle(methode, pfad) == EINSATZ, (methode, pfad)


def test_offen_sind_nur_gesundheit_anmeldung_und_kopplung():
    offen = sorted(k for k, v in z.ROLLEN.items() if v == OFFEN)
    assert offen == [("GET", "/api/system/health"),
                     ("POST", "/api/auth/geraet"),
                     ("POST", "/api/auth/token")]


def test_webhook_eingang_braucht_signatur():
    assert noetige_rolle("POST", "/api/webhooks/incoming") == SIGNATUR


# --- Modi ---

def test_offen_laesst_ohne_token_alles_durch():
    for rolle in (LESEN, EINSATZ, ADMIN):
        assert anonym_erlaubt(rolle, "offen")


def test_uebergang_laesst_nur_lesen_und_einsatz_durch():
    assert anonym_erlaubt(LESEN, "uebergang")
    assert anonym_erlaubt(EINSATZ, "uebergang")
    assert not anonym_erlaubt(ADMIN, "uebergang")


def test_pflicht_laesst_ohne_token_nichts_durch():
    for rolle in (LESEN, EINSATZ, ADMIN):
        assert not anonym_erlaubt(rolle, "pflicht")
    assert anonym_erlaubt(OFFEN, "pflicht")


def test_geraeteverwaltung_braucht_in_jedem_modus_einen_admin():
    """Sonst koennte sich im offenen Modus jeder ein Admin-Geraet koppeln —
    und dessen Token bliebe nach dem Umschalten auf "pflicht" gueltig. Eine
    Hintertuer, die das Umschalten ueberlebt."""
    for modus in ("offen", "uebergang", "pflicht"):
        assert not anonym_erlaubt(ADMIN_IMMER, modus)
    for methode, pfad in (("POST", "/api/auth/kopplung"),
                          ("GET", "/api/auth/geraete"),
                          ("DELETE", "/api/auth/geraete/{geraet_id}"),
                          ("GET", "/api/auth/protokoll")):
        assert noetige_rolle(methode, pfad) == ADMIN_IMMER, (methode, pfad)


def test_signatur_laesst_sich_nicht_durch_den_modus_umgehen():
    for modus in ("offen", "uebergang", "pflicht"):
        assert not anonym_erlaubt(SIGNATUR, modus)


def test_unbekannter_modus_gilt_als_pflicht():
    """Ein Tippfehler in der Einstellung darf den Schutz nicht abschalten."""
    with Einstellung(auth_modus="ofen"):
        assert z.wirksamer_modus() == "pflicht"
    with Einstellung(auth_modus=" Uebergang "):
        assert z.wirksamer_modus() == "uebergang"


# --- Rollen ---

def test_rollen_sind_geordnet():
    assert reicht(ADMIN, EINSATZ) and reicht(ADMIN, LESEN)
    assert reicht(EINSATZ, LESEN) and not reicht(EINSATZ, ADMIN)
    assert not reicht(LESEN, EINSATZ)


def test_admin_immer_verlangt_admin():
    assert reicht(ADMIN, ADMIN_IMMER)
    assert not reicht(EINSATZ, ADMIN_IMMER)


def test_unbekannte_rolle_reicht_nie():
    assert not reicht("superuser", LESEN)
    assert not reicht(None, LESEN)


# --- Tokens und Codes ---

def test_geraete_token_hat_256_bit():
    t = neues_geraete_token()
    assert t.startswith("fws_")
    assert len(t) - 4 >= 43      # 32 Byte urlsafe-base64


def test_geraete_tokens_wiederholen_sich_nicht():
    assert len({neues_geraete_token() for _ in range(200)}) == 200


def test_gespeichert_wird_nur_der_hash():
    t = neues_geraete_token()
    h = token_hash(t)
    assert len(h) == 64 and t not in h


def test_kopplungscode_ist_abtippbar():
    """Ohne 0/O und 1/I/L — die Codes werden vom Bildschirm abgetippt."""
    for _ in range(100):
        code = neuer_kopplungscode()
        assert len(code) == 9 and code[4] == "-"
        assert not set(code.replace("-", "")) & set("0O1IL")


def test_kopplungscode_verzeiht_schreibweise():
    assert normiere_code("abcd-efgh") == normiere_code("ABCDEFGH")
    assert normiere_code(" ab cd ef gh ") == "ABCDEFGH"


# --- Bremse ---

class Uhr:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_bremse_sperrt_nach_zu_vielen_fehlern():
    uhr = Uhr()
    b = Bremse(3, fenster_s=60, sperre_s=120, uhr=uhr)
    for _ in range(3):
        assert not b.gesperrt("1.2.3.4")
        b.fehler("1.2.3.4")
    assert b.gesperrt("1.2.3.4") > 0


def test_bremse_gibt_nach_der_sperre_frei():
    uhr = Uhr()
    b = Bremse(2, 60, 120, uhr=uhr)
    b.fehler("x"); b.fehler("x")
    uhr.t += 121
    assert not b.gesperrt("x")


def test_alte_fehler_verfallen():
    uhr = Uhr()
    b = Bremse(3, 60, 120, uhr=uhr)
    b.fehler("x"); b.fehler("x")
    uhr.t += 61
    b.fehler("x")
    assert not b.gesperrt("x")


def test_erfolg_loescht_die_fehler():
    uhr = Uhr()
    b = Bremse(3, 60, 120, uhr=uhr)
    b.fehler("x"); b.fehler("x"); b.erfolg("x"); b.fehler("x")
    assert not b.gesperrt("x")


def test_sperre_gilt_je_schluessel():
    b = Bremse(1, 60, 120, uhr=Uhr())
    b.fehler("a")
    assert b.gesperrt("a") and not b.gesperrt("b")


# --- Absenderadresse ---

class FakeAnfrage:
    def __init__(self, direkt, kopf=None):
        self.client = type("C", (), {"host": direkt})()
        self.headers = {k.lower(): v for k, v in (kopf or {}).items()}


def test_weitergeleitete_adresse_gilt_nur_hinter_dem_eigenen_proxy():
    """Sonst koennte jeder seine Adresse selbst angeben und die Bremse
    umgehen."""
    hinten = FakeAnfrage("172.18.0.5", {"X-Real-IP": "203.0.113.7"})
    aussen = FakeAnfrage("8.8.8.8", {"X-Real-IP": "203.0.113.7"})
    assert z.client_adresse(hinten) == "203.0.113.7"
    assert z.client_adresse(aussen) == "8.8.8.8"


def test_bei_forwarded_for_zaehlt_der_letzte_eintrag():
    """Den letzten Eintrag haengt der eigene Proxy an; die davor kann der
    Absender frei erfinden."""
    a = FakeAnfrage("127.0.0.1", {"X-Forwarded-For": "1.1.1.1, 203.0.113.7"})
    assert z.client_adresse(a) == "203.0.113.7"


# --- Admin-Anmeldung ---

def test_ohne_passwort_ist_die_admin_anmeldung_aus():
    """Frueher Standard "CHANGE_ME": Fehlte die Einstellung, kam jeder mit
    admin/CHANGE_ME hinein."""
    with Einstellung(admin_password="", admin_password_hash=""):
        assert not z.admin_anmeldung_moeglich()
        assert not z.pruefe_admin("admin", "")
    with Einstellung(admin_password="CHANGE_ME", admin_password_hash=""):
        assert not z.admin_anmeldung_moeglich()
        assert not z.pruefe_admin("admin", "CHANGE_ME")


def test_kein_passwort_standard_mehr_im_code():
    from app.config import Settings
    f = Settings.model_fields
    assert f["admin_password"].default == ""
    assert f["secret_key"].default == ""


def test_passwort_hash_wird_geprueft():
    import bcrypt
    h = bcrypt.hashpw(b"ein-langes-passwort", bcrypt.gensalt(rounds=4)).decode()
    with Einstellung(admin_password_hash=h, admin_password="",
                     admin_username="admin"):
        assert z.pruefe_admin("admin", "ein-langes-passwort")
        assert not z.pruefe_admin("admin", "falsch")
        assert not z.pruefe_admin("root", "ein-langes-passwort")


def test_klartext_passwort_geht_noch():
    with Einstellung(admin_password="noch-im-klartext-1", admin_password_hash="",
                     admin_username="admin"):
        assert z.pruefe_admin("admin", "noch-im-klartext-1")
        assert not z.pruefe_admin("admin", "noch-im-klartext-2")


def test_kaputter_hash_sperrt_statt_abzustuerzen():
    with Einstellung(admin_password_hash="kein-bcrypt", admin_password=""):
        assert not z.pruefe_admin("admin", "egal")


def test_platzhalter_aus_env_example_gelten_als_nicht_gesetzt():
    """.env.example liegt oeffentlich im Repo. Wer sie unbearbeitet kopiert,
    darf damit kein Passwort und keinen Schluessel haben, den jeder lesen kann."""
    for alt in ("SICHERES_PASSWORT_HIER",):
        with Einstellung(admin_password=alt, admin_password_hash=""):
            assert not z.admin_anmeldung_moeglich()
            assert not z.pruefe_admin("admin", alt)
    assert "HIER_SICHEREN_KEY_GENERIEREN" in z.UNSICHERE_SCHLUESSEL


def test_env_example_hat_keine_zugangsdaten():
    from pathlib import Path
    datei = Path(__file__).resolve().parents[2] / ".env.example"
    if not datei.exists():          # im Image liegt nur backend/
        return
    werte = {}
    for zeile in datei.read_text(encoding="utf-8").splitlines():
        if "=" in zeile and not zeile.lstrip().startswith("#"):
            k, v = zeile.split("=", 1)
            werte[k.strip()] = v.strip()
    for k in ("FWS_SECRET_KEY", "FWS_ADMIN_PASSWORD", "FWS_ADMIN_PASSWORD_HASH",
              "FWS_WEBHOOK_GEHEIMNISSE"):
        assert werte.get(k, "") == "", f"{k} in .env.example muss leer sein"


# --- Signierschluessel ---

def test_alter_standardschluessel_wird_nie_benutzt():
    """Wer "CHANGE_ME_IN_PRODUCTION" kennt — es stand im Code —, haette damit
    Admin-Sitzungen faelschen koennen."""
    alt = z._fluechtiger_schluessel
    try:
        z._fluechtiger_schluessel = None
        with Einstellung(secret_key="CHANGE_ME_IN_PRODUCTION"):
            k = z.signierschluessel()
            assert k != "CHANGE_ME_IN_PRODUCTION" and len(k) >= 48
        with Einstellung(secret_key=""):
            assert z.signierschluessel() == k   # stabil im Prozess
    finally:
        z._fluechtiger_schluessel = alt


def test_gesetzter_schluessel_wird_benutzt():
    with Einstellung(secret_key="x" * 40):
        assert z.signierschluessel() == "x" * 40


def test_sitzung_mit_fremdem_schluessel_gilt_nicht():
    from jose import jwt
    gefaelscht = jwt.encode({"sub": "admin", "rolle": ADMIN,
                             "typ": "admin-sitzung"},
                            "CHANGE_ME_IN_PRODUCTION", algorithm="HS256")
    with Einstellung(secret_key="y" * 40):
        try:
            z._admin_aus_jwt(gefaelscht)
            assert False, "gefaelschte Sitzung angenommen"
        except z.UngueltigesToken:
            pass


def test_alte_jwts_ohne_typ_gelten_nicht():
    """Vor dem Umbau ausgestellte Sitzungen trugen keinen typ — und waren mit
    dem bekannten Standardschluessel signiert."""
    from jose import jwt
    with Einstellung(secret_key="y" * 40):
        alt = jwt.encode({"sub": "admin"}, "y" * 40, algorithm="HS256")
        try:
            z._admin_aus_jwt(alt)
            assert False
        except z.UngueltigesToken:
            pass


def test_eigene_sitzung_gilt():
    with Einstellung(secret_key="y" * 40, access_token_expire_minutes=5):
        zug = z._admin_aus_jwt(z.admin_sitzung("admin"))
        assert zug.rolle == ADMIN and zug.art == "admin"


# --- Webhooks ---

def _signiert(geheimnis, koerper):
    import hashlib
    import hmac
    return "sha256=" + hmac.new(geheimnis.encode(), koerper,
                                hashlib.sha256).hexdigest()


def test_webhook_ohne_eingetragenes_geheimnis_wird_abgelehnt():
    """Frueher leitete der Endpunkt BELIEBIGE Daten ungeprueft an jeden
    verbundenen Client weiter."""
    with Einstellung(webhook_geheimnisse=""):
        assert not pruefe_signatur("leitstelle", b"{}", _signiert("x", b"{}"))


def test_webhook_mit_richtiger_signatur_geht():
    with Einstellung(webhook_geheimnisse="leitstelle=geheim123,ha=anders"):
        assert pruefe_signatur("leitstelle", b'{"a":1}',
                               _signiert("geheim123", b'{"a":1}'))


def test_webhook_mit_falscher_signatur_oder_veraendertem_inhalt_scheitert():
    with Einstellung(webhook_geheimnisse="leitstelle=geheim123"):
        assert not pruefe_signatur("leitstelle", b'{"a":1}',
                                   _signiert("falsch", b'{"a":1}'))
        assert not pruefe_signatur("leitstelle", b'{"a":2}',
                                   _signiert("geheim123", b'{"a":1}'))
        assert not pruefe_signatur("ha", b'{"a":1}',
                                   _signiert("geheim123", b'{"a":1}'))
        assert not pruefe_signatur("leitstelle", b'{"a":1}', "")


# --- CORS ---

def test_cors_nie_stern():
    with Einstellung(cors_origins="*"):
        assert "*" not in cors_herkuenfte()


def test_cors_folgt_der_oeffentlichen_adresse():
    with Einstellung(cors_origins="",
                     public_url="https://riegel-troisdorf.de/fruelage"):
        assert cors_herkuenfte() == ["https://riegel-troisdorf.de"]


# --- Vollstaendigkeit ---

def test_jede_route_ist_zugeordnet_und_nur_die_erwarteten_sind_offen():
    """Gegen die echte App: Jede Route bekommt eine Rolle, und offen sind
    genau die drei vorgesehenen."""
    try:
        from app.main import app
    except Exception as e:   # pragma: no cover - fehlende Pakete lokal
        print(f"      (uebersprungen, App laedt nicht: {type(e).__name__})")
        return
    from fastapi.routing import APIRoute

    offen = set()
    for r in app.routes:
        if not isinstance(r, APIRoute):
            continue
        if r.path == "/":
            continue
        assert any(d.call is z.zugangspruefung for d in r.dependant.dependencies), \
            f"{r.path} laeuft nicht durch die Zugangspruefung"
        for m in r.methods - {"HEAD", "OPTIONS"}:
            if noetige_rolle(m, r.path) == OFFEN:
                offen.add((m, r.path))
    assert offen == {("GET", "/api/system/health"), ("POST", "/api/auth/token"),
                     ("POST", "/api/auth/geraet")}, offen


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
