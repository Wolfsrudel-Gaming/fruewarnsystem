"""Tests der Datenvolumen-Massnahmen.

Die App laeuft auf Mobilfunk. Sie fragt im Vordergrund jede Minute elf
Endpunkte ab, der Hintergrunddienst zusaetzlich alle drei Minuten — rund
16.000 Anfragen am Tag, uebertragen als unkomprimiertes JSON. Gemessen am
21.12.2026 an einer Antwort in der Groessenordnung von /overview: 14.242 Byte
roh, 383 Byte gezippt. Hochgerechnet rund 6 GB im Monat, davon der
allergroesste Teil ohne Gegenwert — eine Lage aendert sich nicht im
Minutentakt.

Zwei Hebel, beide hier geprueft: komprimieren, und Unveraendertes gar nicht
erst schicken.
"""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.api.sparsam import ETAG_AB_BYTES, ETagMiddleware


class FakeAnfrage:
    def __init__(self, method="GET", headers=None):
        self.method = method
        self.headers = headers or {}


class FakeAntwort:
    """Bildet eine Starlette-Antwort mit body_iterator nach."""

    def __init__(self, koerper: bytes, status=200, media_type="application/json"):
        self._koerper = koerper
        self.status_code = status
        self.media_type = media_type
        self.headers = {"content-type": media_type,
                        "content-length": str(len(koerper))}

    @property
    def body_iterator(self):
        async def erzeuge():
            yield self._koerper
        return erzeuge()


def _durchlauf(koerper, anfrage_kopf=None, method="GET", status=200):
    mw = ETagMiddleware(app=None)
    anfrage = FakeAnfrage(method, anfrage_kopf)

    async def weiter(_):
        return FakeAntwort(koerper, status=status)

    return asyncio.run(mw.dispatch(anfrage, weiter))


GROSS = json.dumps({"risk_scores": [
    {"category": f"kat{i}", "score": 42.5,
     "components": {"detail": "Stromausfall Siegburg, 76 Meldungen",
                    "weight": 0.9}} for i in range(15)]}).encode()


# --- Kennung und 304 ---

def test_antwort_bekommt_eine_kennung():
    a = _durchlauf(GROSS)
    assert a.status_code == 200
    assert a.headers.get("etag")


def test_unveraenderte_antwort_kommt_ohne_inhalt():
    """Der eigentliche Gewinn: Bei ruhiger Lage — dem Normalfall — kostet ein
    Abruf nur noch die Kopfzeilen."""
    erste = _durchlauf(GROSS)
    kennung = erste.headers["etag"]
    zweite = _durchlauf(GROSS, {"if-none-match": kennung})
    assert zweite.status_code == 304
    assert zweite.body == b""


def test_geaenderte_antwort_kommt_vollstaendig():
    """Sonst wuerde eine neue Lage nicht ankommen — der teuerste denkbare
    Fehler an dieser Stelle."""
    erste = _durchlauf(GROSS)
    anders = GROSS.replace(b"42.5", b"91.0")
    zweite = _durchlauf(anders, {"if-none-match": erste.headers["etag"]})
    assert zweite.status_code == 200
    assert zweite.body == anders


def test_gleicher_inhalt_ergibt_gleiche_kennung():
    assert (_durchlauf(GROSS).headers["etag"]
            == _durchlauf(GROSS).headers["etag"])


def test_anderer_inhalt_ergibt_andere_kennung():
    a = _durchlauf(GROSS).headers["etag"]
    b = _durchlauf(GROSS.replace(b"42.5", b"43.5")).headers["etag"]
    assert a != b


def test_kleine_antworten_bekommen_keine_kennung():
    """Unterhalb der Schwelle kostet der Vergleich mehr als er spart."""
    klein = b'{"ok":true}'
    assert len(klein) < ETAG_AB_BYTES
    a = _durchlauf(klein)
    assert a.status_code == 200
    assert "etag" not in {k.lower() for k in a.headers}


def test_fremde_kennung_liefert_den_inhalt():
    """Eine Kennung von einem anderen Server oder aus einer alten App-Version
    darf nicht zu einem leeren 304 fuehren."""
    a = _durchlauf(GROSS, {"if-none-match": '"voellig-andere-kennung"'})
    assert a.status_code == 200
    assert a.body == GROSS


# --- Was NICHT angefasst wird ---

def test_schreibende_anfragen_bleiben_unberuehrt():
    """Bei POST waere eine Kennung sinnlos oder irrefuehrend."""
    a = _durchlauf(GROSS, method="POST")
    assert a.status_code == 200
    assert "etag" not in {k.lower() for k in a.headers}


def test_fehlerantworten_bekommen_keine_kennung():
    """Sonst wuerde ein Fehler zwischengespeichert und mit 304 bestaetigt."""
    a = _durchlauf(GROSS, status=500)
    assert "etag" not in {k.lower() for k in a.headers}


# --- Zwischenspeicher-Regeln ---

def test_app_muss_immer_rueckfragen():
    """must-revalidate: Ein Warnsystem darf nichts aus dem Zwischenspeicher
    zeigen, ohne beim Server zu pruefen. Der 304 ist die Bestaetigung, dass
    der letzte Stand noch gilt — kein blindes Weiterverwenden."""
    a = _durchlauf(GROSS)
    steuerung = a.headers.get("cache-control", "")
    assert "no-cache" in steuerung
    assert "must-revalidate" in steuerung


def _main_quelltext() -> str:
    """main.py als Text lesen statt zu importieren.

    Der Import zieht Scheduler, Datenbank und Auth nach sich — das soll ein
    Test der Mittelschicht nicht brauchen.
    """
    return (Path(__file__).resolve().parents[1]
            / "app" / "main.py").read_text(encoding="utf-8")


def test_kompression_ist_eingeschaltet():
    """Der groesste Einzelposten: 14.242 Byte roh gegen 383 Byte gezippt."""
    assert "GZipMiddleware" in _main_quelltext()


def test_kennung_liegt_unter_der_kompression():
    """Die Kennung wird auf dem UNKOMPRIMIERTEN Inhalt gebildet und bleibt
    dadurch stabil, egal ob der Abrufer Kompression beherrscht. Zuletzt
    hinzugefuegte Middleware liegt aussen — GZip muss also NACH ETag
    eingehaengt werden."""
    quelle = _main_quelltext()
    assert quelle.index("add_middleware(ETagMiddleware)") < \
        quelle.index("add_middleware(GZipMiddleware")


def test_news_schleppt_keine_ki_analyse_mehr_mit():
    """Bei bis zu 200 Meldungen je Abruf war ai_analysis der groesste
    Einzelposten in dieser Antwort — und enthaelt seit dem Ausbau der lokalen
    KI nur noch Altbestand, den keine Ansicht auswertet."""
    quelle = (Path(__file__).resolve().parents[1]
              / "app/api/routes/dashboard.py").read_text(encoding="utf-8")
    assert '"ai_analysis": n.ai_analysis' not in quelle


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
