"""Tests der Quellengesundheit.

Am 14.09.2026 kam beim Nachgehen eines Verpflegungs-Voralarms heraus: Acht
von sechzehn Nachrichtenquellen lieferten seit unbekannter Zeit nichts mehr.
Zwei Verlage hatten ihre Feeds abgeschaltet (HTTP 410), drei kommunale
Adressen waren umgezogen (404), eine antwortete mit HTTP 200 und einer leeren
Seite, eine war ueber TLS nicht erreichbar.

Zu sehen war davon nichts. Der Sammler uebersprang jede Quelle, die nicht mit
200 antwortete, und schrieb bestenfalls eine Protokollzeile. Nach aussen sah
das aus wie: keine Meldungen, also Ruhe.

Der Grundsatz, den diese Tests festhalten: EINE AUSGEFALLENE QUELLE IST KEINE
RUHE. Beide liefern nichts, aber das eine heisst "es ist nichts passiert" und
das andere "wir wuerden es nicht merken". Jeder Test unten bildet einen der
acht real aufgetretenen Ausfaelle ab.
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collectors.news.news_collector import AUSGEMUSTERT, RSS_FEEDS
from app.services.knowledge.quellen import (
    AUSGEFALLEN_AB_FEHLVERSUCHEN, AUSGEFALLEN_AB_STUNDEN, GEWICHT,
    STATUS_FEHLER, STATUS_OK, STATUS_STUMM, STATUS_UNBEKANNT,
    STATUS_UNERREICHBAR, STUFE_AUSGEFALLEN, STUFE_OK, STUFE_WACKELT,
    bewerte_abruf, bewerte_quelle, gesamtbild, ist_erfolg,
)

JETZT = datetime(2026, 9, 14, 17, 0)


def _quelle(name, stufe, bereich="kreis", gewicht=None):
    return {"name": name, "stufe": stufe, "bereich": bereich,
            "gewicht": gewicht if gewicht is not None else GEWICHT[bereich]}


# --- Der einzelne Abruf: die acht realen Faelle ---

def test_abruf_mit_eintraegen_ist_erfolg():
    assert bewerte_abruf(200, 20) == STATUS_OK
    assert ist_erfolg(STATUS_OK)


def test_zweihundert_ohne_eintraege_ist_kein_erfolg():
    """Der GEFAEHRLICHSTE Fall — real: GA Region Sieg und Rhein.

    Antwortete mit HTTP 200 und 830 Byte ohne einen einzigen Eintrag. Fuer
    jede Pruefung, die nur auf den Statuscode schaut, war diese Quelle
    kerngesund. Sie lieferte nur nie wieder etwas.
    """
    assert bewerte_abruf(200, 0) == STATUS_STUMM
    assert not ist_erfolg(STATUS_STUMM)


def test_abgeschalteter_feed_ist_fehler():
    """Real: Koelner Stadt-Anzeiger und Koelnische Rundschau, HTTP 410."""
    assert bewerte_abruf(410, 0) == STATUS_FEHLER


def test_umgezogene_adresse_ist_fehler():
    """Real: Stadt Troisdorf und Stadt Bonn, HTTP 404.

    Beide lieferten dabei eine grosse HTML-Fehlerseite — 642 KB im Fall
    Troisdorf. Wer auf die Antwortgroesse schaut statt auf die Eintraege,
    haelt das fuer eine besonders ergiebige Quelle.
    """
    assert bewerte_abruf(404, 0) == STATUS_FEHLER


def test_nicht_erreichbar_ist_eigener_status():
    """Real: Polizei Bonn ueber polizei.nrw — Verbindungsfehler, gar keine
    Antwort. Das ist etwas anderes als eine Fehlerantwort und muss
    unterscheidbar bleiben: Es kann auch am eigenen Netz liegen."""
    assert bewerte_abruf(fehler=RuntimeError("TLS")) == STATUS_UNERREICHBAR


def test_fehler_schlaegt_statuscode():
    """Wirft der Abruf eine Ausnahme, zaehlt das — auch wenn zufaellig noch
    ein alter Statuscode herumliegt."""
    assert bewerte_abruf(200, 20, fehler=RuntimeError("abgebrochen")) == \
        STATUS_UNERREICHBAR


def test_ohne_abruf_ist_unbekannt():
    assert bewerte_abruf(None, 0) == STATUS_UNBEKANNT


# --- Bewertung ueber die Zeit ---

def test_ein_einzelner_aussetzer_ist_noch_kein_ausfall():
    """Ein Netzwackler oder eine Wartung darf nicht sofort Alarm ausloesen —
    sonst ist die Meldung nach einer Woche nur noch Rauschen."""
    b = bewerte_quelle(STATUS_FEHLER, fehlversuche_in_folge=1,
                       letzter_erfolg=JETZT - timedelta(minutes=20),
                       jetzt=JETZT)
    assert b["stufe"] == STUFE_WACKELT


def test_mehrere_fehlversuche_in_folge_sind_ein_ausfall():
    b = bewerte_quelle(STATUS_FEHLER,
                       fehlversuche_in_folge=AUSGEFALLEN_AB_FEHLVERSUCHEN,
                       letzter_erfolg=JETZT - timedelta(hours=1), jetzt=JETZT)
    assert b["stufe"] == STUFE_AUSGEFALLEN


def test_lange_ohne_erfolg_ist_ausfall_auch_ohne_gezaehlte_fehlversuche():
    """Nach einem Neustart steht der Zaehler auf null. Eine Quelle, die seit
    einem Tag nichts geliefert hat, ist trotzdem tot."""
    b = bewerte_quelle(STATUS_FEHLER, fehlversuche_in_folge=0,
                       letzter_erfolg=JETZT - timedelta(
                           hours=AUSGEFALLEN_AB_STUNDEN + 1),
                       jetzt=JETZT)
    assert b["stufe"] == STUFE_AUSGEFALLEN


def test_noch_nie_geliefert_ist_sofort_ausfall():
    """Eine Quelle, die von Anfang an nichts bringt, ist falsch eingetragen.
    Das ist kein voruebergehender Aussetzer und darf nicht als solcher
    durchgehen."""
    b = bewerte_quelle(STATUS_FEHLER, fehlversuche_in_folge=1,
                       letzter_erfolg=None, jetzt=JETZT)
    assert b["stufe"] == STUFE_AUSGEFALLEN


def test_erfolg_setzt_die_stufe_zurueck():
    b = bewerte_quelle(STATUS_OK, fehlversuche_in_folge=0,
                       letzter_erfolg=JETZT, jetzt=JETZT)
    assert b["stufe"] == STUFE_OK


def test_hinweis_zur_stummen_quelle_warnt_ausdruecklich():
    """Der Text muss aussprechen, worin die Gefahr liegt — sonst liest
    jemand 'stumm' und denkt an Ruhe."""
    b = bewerte_quelle(STATUS_STUMM, fehlversuche_in_folge=5,
                       letzter_erfolg=JETZT - timedelta(hours=30), jetzt=JETZT)
    hinweis = b["hinweis"].lower()
    assert "ruhe" in hinweis and "blind" in hinweis


def test_hinweis_nennt_die_dauer():
    b = bewerte_quelle(STATUS_FEHLER, fehlversuche_in_folge=5,
                       letzter_erfolg=JETZT - timedelta(hours=30), jetzt=JETZT)
    assert "30" in b["hinweis"]


# --- Gewichtung: nicht jede Quelle wiegt gleich ---

def test_kerngebiet_wiegt_schwerer_als_bundesweit():
    """Eine tote Lokalquelle kostet Vorlaufzeit genau dort, wo das System sie
    liefern soll. Ein toter bundesweiter Ticker ist ersetzbar."""
    assert GEWICHT["kern"] > GEWICHT["kreis"] > GEWICHT["bundesweit"]


def test_ausfall_im_kerngebiet_ist_immer_kritisch():
    """Auch wenn sonst alles laeuft: Faellt die oertliche Quelle aus, ist
    genau der Bereich blind, auf den es ankommt."""
    quellen = [_quelle("GA Troisdorf", STUFE_AUSGEFALLEN, "kern")] + \
              [_quelle(f"bund{i}", STUFE_OK, "bundesweit") for i in range(10)]
    assert gesamtbild(quellen, JETZT)["stufe"] == "kritisch"


def test_einzelner_bundesweiter_ausfall_ist_nicht_kritisch():
    quellen = [_quelle("Presseportal", STUFE_AUSGEFALLEN, "bundesweit")] + \
              [_quelle(f"k{i}", STUFE_OK, "kern") for i in range(4)]
    assert gesamtbild(quellen, JETZT)["stufe"] == "beeintraechtigt"


def test_halbe_beobachtung_tot_ist_kritisch():
    """Der reale Stand am 14.09.2026: acht von sechzehn Quellen tot."""
    quellen = [_quelle(f"tot{i}", STUFE_AUSGEFALLEN, "kreis") for i in range(8)] + \
              [_quelle(f"ok{i}", STUFE_OK, "kreis") for i in range(8)]
    bild = gesamtbild(quellen, JETZT)
    assert bild["stufe"] == "kritisch"
    assert bild["ausgefallen"] == 8


def test_alles_gesund_meldet_ok():
    quellen = [_quelle(f"ok{i}", STUFE_OK, "kern") for i in range(5)]
    bild = gesamtbild(quellen, JETZT)
    assert bild["stufe"] == STUFE_OK and bild["blindanteil"] == 0.0


def test_gesamtbild_nennt_die_ausgefallenen_beim_namen():
    """Eine Zahl allein hilft niemandem beim Reparieren."""
    quellen = [_quelle("GA Siegburg", STUFE_AUSGEFALLEN, "kern"),
               _quelle("WDR", STUFE_OK, "kreis")]
    assert gesamtbild(quellen, JETZT)["namen_ausgefallen"] == ["GA Siegburg"]


def test_leere_quellenliste_bricht_nicht():
    bild = gesamtbild([], JETZT)
    assert bild["gesamt"] == 0 and bild["blindanteil"] == 0.0


# --- Die reparierte Quellenliste ---

def test_keine_ausgemusterte_quelle_steht_wieder_in_der_liste():
    """Die toten Quellen sind namentlich vermerkt, damit sie nicht
    versehentlich zurueckwandern."""
    aktiv = {f["name"] for f in RSS_FEEDS}
    assert not (aktiv & set(AUSGEMUSTERT)), \
        f"ausgemusterte Quelle wieder aktiv: {aktiv & set(AUSGEMUSTERT)}"


def test_jede_quelle_hat_einen_bereich():
    """Ohne Bereich laesst sich nicht gewichten, wie schwer ihr Ausfall
    wiegt."""
    for f in RSS_FEEDS:
        assert f.get("bereich") in GEWICHT, f"{f['name']}: {f.get('bereich')}"


def test_das_kerngebiet_ist_mehrfach_gedeckt():
    """Eine einzige Ortsquelle waere ein Einzelfehlerpunkt — genau das ist am
    14.09. passiert, als die Stadtquellen wegfielen."""
    kern = [f for f in RSS_FEEDS if f.get("bereich") == "kern"]
    assert len(kern) >= 3, f"nur {len(kern)} Quellen im Kerngebiet"


def test_ausgemusterte_quellen_nennen_den_grund():
    for name, grund in AUSGEMUSTERT.items():
        assert grund and len(grund) > 8, name


# --- Schutz gegen ein stilles Collector-Sterben ---

def test_unbekannte_felder_werden_verworfen():
    """Der Fehler vom 25.11.2026: Ein Hilfsfeld "kennwerte" kam in das Dict,
    das an WaterLevel(**data) geht. Es ist keine Spalte — also brach
    collect_water_levels bei JEDEM Lauf mit TypeError ab, fast einen Monat
    lang unbemerkt. Der Fehler lag nicht beim Abrufen, sondern beim
    Schreiben, und source_health misst nur den Abruf.
    """
    from app.models.database import nur_spalten
    from app.models.schemas import WaterLevel

    daten = {"station_id": "KOELN", "level_cm": 324.0,
             "kennwerte": {"GlW": 139.0}}
    sauber = nur_spalten(WaterLevel, daten)
    assert "kennwerte" not in sauber
    assert sauber["station_id"] == "KOELN"
    WaterLevel(**sauber)          # darf nicht werfen


def test_bekannte_felder_bleiben_unangetastet():
    from app.models.database import nur_spalten
    from app.models.schemas import WaterLevel

    daten = {"station_id": "BONN", "level_cm": 315.0, "river": "Rhein"}
    assert nur_spalten(WaterLevel, daten) == daten


def test_verworfene_felder_werden_protokolliert(capsys=None):
    """Verworfen, aber LAUT. Ein Tippfehler im Spaltennamen darf nicht der
    neue stille Fehler werden."""
    import logging
    from app.models.database import nur_spalten
    from app.models.schemas import WaterLevel

    protokoll = []

    class Mitschrift(logging.Handler):
        def emit(self, record):
            protokoll.append(record.getMessage())

    logger = logging.getLogger("app.models.database")
    h = Mitschrift()
    logger.addHandler(h)
    alte_stufe = logger.level
    logger.setLevel(logging.WARNING)
    try:
        nur_spalten(WaterLevel, {"station_id": "X", "tippfehlr": 1})
    finally:
        logger.removeHandler(h)
        logger.setLevel(alte_stufe)

    assert any("tippfehlr" in m for m in protokoll), protokoll


def test_jeder_collector_filtert_vor_dem_schreiben():
    """Zwanzig Collectors bauen ihre Eintraege nach dem Muster
    Modell(**data). Ein einziges zusaetzliches Feld legt jeden davon still.
    Dieser Test haelt fest, dass keiner mehr ungefiltert schreibt.
    """
    import re
    from pathlib import Path

    wurzel = Path(__file__).resolve().parents[1] / "app" / "collectors"
    ungefiltert = []
    muster = re.compile(r"\b[A-Z][A-Za-z]+\(\*\*(data|entry|row)\)")
    for datei in wurzel.rglob("*.py"):
        for nr, zeile in enumerate(
                datei.read_text(encoding="utf-8").splitlines(), 1):
            if muster.search(zeile):
                ungefiltert.append(f"{datei.name}:{nr}")
    assert not ungefiltert, (
        "ungefiltertes Modell(**data) gefunden: " + ", ".join(ungefiltert))


# --- Die lokale KI bleibt draussen ---

def test_keine_spur_der_lokalen_ki_mehr():
    """Am 21.12.2026 entfernt: acht Gigabyte Arbeitsspeicher, wiederholte
    Abstuerze, und ein Urteil, das die Stichwort- und Ortsbewertung inzwischen
    selbst faellt. Schlimmer als der Verbrauch war die Unberechenbarkeit —
    faellt das Modell aus, aendert sich die Relevanzberechnung schlagartig,
    und dieselbe Meldung wird einmal so und einmal anders bewertet.
    """
    from pathlib import Path

    import ast
    import io
    import tokenize

    def ohne_erlaeuterung(quelle: str) -> str:
        """Kommentare und Docstrings entfernen.

        Der Ausbau ist im Code ausfuehrlich begruendet, und dabei kommen die
        Begriffe naturgemaess vor. Geprueft wird deshalb nur, was
        AUSGEFUEHRT wird.
        """
        ohne_kommentar = []
        for tok in tokenize.generate_tokens(io.StringIO(quelle).readline):
            if tok.type != tokenize.COMMENT:
                ohne_kommentar.append(tok)
        text = tokenize.untokenize(ohne_kommentar)
        baum = ast.parse(text)
        docstrings = set()
        for knoten in ast.walk(baum):
            if isinstance(knoten, (ast.Module, ast.ClassDef,
                                   ast.FunctionDef, ast.AsyncFunctionDef)):
                doc = ast.get_docstring(knoten, clean=False)
                if doc:
                    docstrings.add(doc)
        for doc in docstrings:
            text = text.replace(doc, "")
        return text.lower()

    wurzel = Path(__file__).resolve().parents[1] / "app"
    treffer = []
    for datei in wurzel.rglob("*.py"):
        try:
            text = ohne_erlaeuterung(datei.read_text(encoding="utf-8"))
        except (SyntaxError, tokenize.TokenError):
            continue
        for begriff in ("ollama", "llm_analyzer", "analyze_article",
                        "analyze_batch", "check_availability"):
            if begriff in text:
                treffer.append(f"{datei.name}: {begriff}")
    assert not treffer, f"KI-Reste im ausgefuehrten Code: {', '.join(treffer)}"


def test_relevanz_kommt_allein_aus_stichwort_und_ort():
    """Vorher ging das Urteil des Sprachmodells mit 70 Prozent in die
    Relevanz ein, das Stichwortergebnis nur mit 30. Jetzt ist
    _calculate_relevance der einzige Weg — nachvollziehbar und ohne
    Fremdleistung."""
    import inspect

    from app.collectors.news import news_collector

    quelle = inspect.getsource(news_collector)
    assert "_run_llm_analysis" not in quelle
    assert "_apply_analysis" not in quelle
    assert "analyze_news_backlog" not in quelle
    assert "_calculate_relevance" in quelle


def test_lagebericht_braucht_kein_sprachmodell():
    """Der Bericht war vorher mal formuliert, mal regelbasiert — je nachdem ob
    das Modell lief. Ein Lagebericht, der immer gleich aufgebaut ist, laesst
    sich im Einsatz schneller lesen als einer, der gut klingt."""
    from app.services.analysis.report_service import baue_lagebericht

    bericht = baue_lagebericht({
        "risk_scores": {"power": {"score": 80, "detail": "Stromausfall"}},
        "deployment": {"label": "Bereitstellung wahrscheinlich",
                       "description": "Kraefte bereithalten",
                       "reasons": ["power steht bei 80/100"],
                       "components": ["Verpflegung"]},
        "active_alerts": [], "relevant_news": [], "knowledge": [],
    })
    assert "Lagebericht" in bericht
    assert "Bereitstellung wahrscheinlich" in bericht
    assert "80/100" in bericht


def test_lagebericht_bricht_bei_leerer_lage_nicht():
    from app.services.analysis.report_service import baue_lagebericht
    assert baue_lagebericht({}) 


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
