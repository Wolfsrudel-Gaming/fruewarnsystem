"""Tests des Stromausfall-Collectors (Stoerungsauskunft der Netzbetreiber).

Diese Quelle liefert das, was SMARD nicht kann: konkrete Ausfaelle in der
Region. Kritisch sind drei Stellen — das Parsen der beiden unterschiedlichen
Koordinatenformate, das Buendeln der Buergermeldungen und das US-Datumsformat.
"""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.collectors.power.outage_collector import (
    CLUSTER_RADIUS_KM, MIN_CLUSTER_REPORTS, _haversine_km, cluster_reports,
    parse_api_date, parse_coordinates,
)

TROISDORF = (50.8159, 7.1533)


def test_confirmed_outage_coordinates_use_comma():
    """Bestaetigte Stoerungen liefern "laenge,breite"."""
    lat, lon = parse_coordinates("9.274755549999654,48.59601963848791")
    assert round(lat, 3) == 48.596
    assert round(lon, 3) == 9.275


def test_user_report_coordinates_use_semicolon():
    """Buergermeldungen liefern "laenge;breite" — anderes Trennzeichen."""
    lat, lon = parse_coordinates("6.863827;51.412495")
    assert round(lat, 3) == 51.412
    assert round(lon, 3) == 6.864


def test_coordinates_are_lon_lat_not_lat_lon():
    """Verwechslung wuerde Entfernungen voellig verfaelschen."""
    lat, lon = parse_coordinates("7.1533,50.8159")  # Troisdorf
    assert 50 < lat < 51, "Breite muss der zweite Wert sein"
    assert 7 < lon < 8


def test_implausible_coordinates_rejected():
    assert parse_coordinates("0,0") == (None, None)
    assert parse_coordinates("200,900") == (None, None)
    assert parse_coordinates("") == (None, None)
    assert parse_coordinates(None) == (None, None)
    assert parse_coordinates("kaputt") == (None, None)


def test_api_date_is_us_format():
    """08/12/2026 ist der 12. August, nicht der 8. Dezember."""
    dt = parse_api_date("08/12/2026 12:30:05")
    assert dt == datetime(2026, 8, 12, 12, 30, 5)


def test_bad_date_returns_none():
    assert parse_api_date("") is None
    assert parse_api_date(None) is None
    assert parse_api_date("12.08.2026") is None


def test_haversine_matches_known_distance():
    # Troisdorf -> Koeln sind rund 20 km Luftlinie
    d = _haversine_km(*TROISDORF, 50.9367, 6.9631)
    assert 15 < d < 25


def _report(lat, lon, dist, rid=1):
    return {"lat": lat, "lon": lon, "distance_km": dist, "row": {"id": rid}}


def test_nearby_reports_form_one_cluster():
    """Mehrere Meldungen aus einem Ort sind ein Ereignis, nicht viele."""
    reports = [
        _report(50.816, 7.153, 0.1, 1),
        _report(50.818, 7.155, 0.4, 2),
        _report(50.820, 7.150, 0.6, 3),
    ]
    clusters = cluster_reports(reports)
    assert len(clusters) == 1
    assert len(clusters[0]["members"]) == 3


def test_distant_reports_stay_separate():
    reports = [
        _report(50.816, 7.153, 0.1, 1),
        _report(51.412, 6.864, 70.0, 2),  # Muelheim, weit weg
    ]
    clusters = cluster_reports(reports)
    assert len(clusters) == 2


def test_cluster_keeps_nearest_distance():
    """Die Entfernung des Clusters ist die der naechstgelegenen Meldung."""
    reports = [
        _report(50.816, 7.153, 5.0, 1),
        _report(50.818, 7.155, 2.0, 2),
    ]
    clusters = cluster_reports(reports)
    assert clusters[0]["distance_km"] == 2.0


def test_single_report_is_below_cluster_threshold():
    """Eine einzelne Meldung kann eine Haussicherung sein — kein Signal."""
    clusters = cluster_reports([_report(50.816, 7.153, 0.1, 1)])
    assert len(clusters[0]["members"]) < MIN_CLUSTER_REPORTS


def test_cluster_radius_is_local():
    assert 0 < CLUSTER_RADIUS_KM <= 5, "Cluster duerfen nicht ganze Kreise umfassen"





# --- Drei Relevanzzonen ----------------------------------------------------
# Kerngebiet: alles | Nachbarschaft: spuerbare Lagen |
# Rhein-Sieg-Kreis: nur Grosslagen | ausserhalb: Extremlagen

def test_troisdorf_postal_codes_are_own_zone():
    from app.collectors.power.outage_collector import ZONE_KERN, zone_of
    for plz in ("53840", "53842", "53844"):
        assert zone_of(plz, 0.5) == ZONE_KERN


def test_siegburg_gehoert_ins_kerngebiet():
    """Der am 20.12.2026 gemeldete Fehler.

    Bei einem flaechigen Stromausfall in Siegburg sagte die App "nichts los".
    Live nachgeprueft: 76 Buergermeldungen, fast alle aus Siegburg, rund 4 km
    entfernt — aber in der Kreiszone eingeordnet, und deren Schwelle sind 100
    Meldungen. 76 von 100, also offiziell Ruhe.

    Die Einsatzwirklichkeit: Bei JEDER Lage in Siegburg rueckt Troisdorf
    sofort mit aus. Siegburg ist damit Kerngebiet, keine Kreisgemeinde.

    Dieser Test stand vorher mit umgekehrter Behauptung hier
    ("Siegburg & Co. sind Kreis, nicht Troisdorf") — die falsche Annahme war
    also nicht nur im Code, sondern auch festgeschrieben.
    """
    from app.collectors.power.outage_collector import ZONE_KERN, zone_of
    assert zone_of("53721", 4.0) == ZONE_KERN


def test_angrenzende_kommunen_sind_nachbarschaft():
    """Zwischen 3 Meldungen (Kerngebiet) und 100 (Kreis) klaffte nichts.
    Sankt Augustin liegt 5 km entfernt und haette denselben Fehler ausgeloest
    wie Siegburg, nur naechste Woche."""
    from app.collectors.power.outage_collector import (
        ZONE_NACHBARSCHAFT, zone_of,
    )
    for plz in ("53757", "53859", "53797", "53773"):
        assert zone_of(plz, 8) == ZONE_NACHBARSCHAFT, plz


def test_entfernte_kreisgemeinden_bleiben_kreis():
    """Windeck und Bad Honnef sind echte Kreisgemeinden — dort zaehlen
    weiterhin nur Grosslagen."""
    from app.collectors.power.outage_collector import ZONE_RHEIN_SIEG, zone_of
    for plz in ("53604", "51570", "53340", "53359"):
        assert zone_of(plz, 25) == ZONE_RHEIN_SIEG, plz


def test_ortsmodell_stimmt_mit_geo_ueberein():
    """ZWEI Ortsmodelle im selben System waren die eigentliche Ursache.

    geo.py fuehrt Siegburg seit jeher in KERNGEBIET, dieser Collector hatte
    seine eigene Zuordnung ueber Postleitzahlen — und die liefen auseinander.
    Dieser Test haelt sie zusammen: Jeder Ort, den geo.py als Kerngebiet oder
    Nachbarschaft kennt, muss hier in derselben Zone liegen.
    """
    from app.collectors.power.outage_collector import (
        KERN_PLZ, NACHBARSCHAFT_PLZ, PLZ_ORTE, ZONE_KERN, ZONE_NACHBARSCHAFT,
        zone_of,
    )
    from app.services.knowledge.geo import KERNGEBIET, NACHBARSCHAFT

    for plz in KERN_PLZ:
        ort = PLZ_ORTE[plz].lower()
        assert any(k in ort or ort in k for k in KERNGEBIET), \
            f"{ort} ({plz}) ist hier Kerngebiet, in geo.py aber nicht"
        assert zone_of(plz, 99) == ZONE_KERN

    for plz in NACHBARSCHAFT_PLZ:
        ort = PLZ_ORTE[plz].lower()
        assert any(n in ort or ort in n for n in NACHBARSCHAFT), \
            f"{ort} ({plz}) ist hier Nachbarschaft, in geo.py aber nicht"
        assert zone_of(plz, 99) == ZONE_NACHBARSCHAFT


def test_keine_plz_liegt_in_zwei_zonen():
    from app.collectors.power.outage_collector import (
        KERN_PLZ, NACHBARSCHAFT_PLZ, RHEIN_SIEG_PLZ,
    )
    assert not (KERN_PLZ & NACHBARSCHAFT_PLZ)
    assert not (KERN_PLZ & RHEIN_SIEG_PLZ)
    assert not (NACHBARSCHAFT_PLZ & RHEIN_SIEG_PLZ)


def test_cities_outside_district_are_outer_zone():
    """Koeln, Bonn und Rhein-Erft liegen ausserhalb — nur Extremlagen."""
    from app.collectors.power.outage_collector import ZONE_OUTSIDE, zone_of
    for plz in ("50769", "53111", "50259", "50126"):
        assert zone_of(plz, 8) == ZONE_OUTSIDE


def test_missing_postal_code_falls_back_to_distance():
    from app.collectors.power.outage_collector import (
        KREIS_FALLBACK_RADIUS_KM, TROISDORF_FALLBACK_RADIUS_KM,
        ZONE_OUTSIDE, ZONE_RHEIN_SIEG, ZONE_TROISDORF, zone_of,
    )
    assert zone_of(None, TROISDORF_FALLBACK_RADIUS_KM - 1) == ZONE_TROISDORF
    assert zone_of(None, KREIS_FALLBACK_RADIUS_KM - 1) == ZONE_RHEIN_SIEG
    # Siegburg liegt rund 4 km entfernt und faellt damit auch ohne PLZ ins
    # Kerngebiet.
    assert zone_of(None, 4.0) == ZONE_TROISDORF
    assert zone_of(None, KREIS_FALLBACK_RADIUS_KM + 1) == ZONE_OUTSIDE
    assert zone_of(None, None) == ZONE_OUTSIDE


def test_thresholds_rise_with_distance():
    """Je weiter weg, desto groesser muss das Ereignis sein."""
    from app.collectors.power.outage_collector import (
        EXTREMLAGE_MIN_REPORTS, GROSSLAGE_MIN_REPORTS, MIN_CLUSTER_REPORTS,
    )
    from app.collectors.power.outage_collector import NACHBARSCHAFT_MIN_REPORTS
    assert (MIN_CLUSTER_REPORTS < NACHBARSCHAFT_MIN_REPORTS
            < GROSSLAGE_MIN_REPORTS < EXTREMLAGE_MIN_REPORTS)
    assert GROSSLAGE_MIN_REPORTS == 100
    assert EXTREMLAGE_MIN_REPORTS == 500


def test_der_sprung_zwischen_den_zonen_bleibt_massvoll():
    """Von 3 auf 100 war der Sprung, in den Siegburg gefallen ist. Keine Zone
    darf mehr als das Zehnfache der naechstnaeheren verlangen."""
    from app.collectors.power.outage_collector import (
        EXTREMLAGE_MIN_REPORTS, GROSSLAGE_MIN_REPORTS, MIN_CLUSTER_REPORTS,
        NACHBARSCHAFT_MIN_REPORTS,
    )
    stufen = [MIN_CLUSTER_REPORTS, NACHBARSCHAFT_MIN_REPORTS,
              GROSSLAGE_MIN_REPORTS, EXTREMLAGE_MIN_REPORTS]
    for a, b in zip(stufen, stufen[1:]):
        assert b <= a * 10, f"Sprung von {a} auf {b} ist zu gross"


# --- Ausmass eines unbestaetigten Ausfalls ---

def test_flaechiger_ausfall_wiegt_schwerer_als_ein_strassenzug():
    """Die alte Formel 0,4 + 0,1 * Anzahl war bei sechs Meldungen am Anschlag:
    Ein Strassenzug und ein Ausfall ueber die halbe Stadt bekamen denselben
    Wert. "Grossflaechig" liess sich damit gar nicht ausdruecken."""
    from app.services.alert.alert_engine import unbestaetigter_ausfall_punkte
    assert (unbestaetigter_ausfall_punkte(3)
            < unbestaetigter_ausfall_punkte(15)
            < unbestaetigter_ausfall_punkte(76))


def test_unbestaetigt_bleibt_unter_bestaetigt():
    """Egal wie viele Buergermeldungen: Ein vom Netzbetreiber bestaetigter
    Ausfall (85 bis 95) wiegt mehr. Unbestaetigt bleibt unbestaetigt."""
    from app.services.alert.alert_engine import unbestaetigter_ausfall_punkte
    assert unbestaetigter_ausfall_punkte(10000) < 85


def test_ausmass_bricht_bei_muell_nicht():
    from app.services.alert.alert_engine import unbestaetigter_ausfall_punkte
    for muell in (None, 0, -5, "viele", ""):
        assert 0 <= unbestaetigter_ausfall_punkte(muell) <= 80


def _entry(lat, lon, dist, confirmed=False):
    row = {"id": 1, "city": "Testort"}
    if not confirmed:
        row["sectorType"] = 1  # Kennzeichen einer Buergermeldung
    return {"row": row, "lat": lat, "lon": lon, "distance_km": dist}


def test_confirmed_record_weighs_more_than_single_report():
    """Ein Betreiber-Datensatz steht fuer einen Strassenzug, nicht fuer ein Haus."""
    from app.collectors.power.outage_collector import (
        CONFIRMED_RECORD_WEIGHT, report_weight,
    )
    assert report_weight([_entry(50.9, 7.0, 10, confirmed=True)]) == CONFIRMED_RECORD_WEIGHT
    assert report_weight([_entry(50.9, 7.0, 10)]) == 1


def test_cluster_radius_grows_with_zone():
    from app.collectors.power.outage_collector import (
        CLUSTER_RADIUS_KM, KREIS_CLUSTER_RADIUS_KM, WIDE_CLUSTER_RADIUS_KM,
    )
    assert CLUSTER_RADIUS_KM < KREIS_CLUSTER_RADIUS_KM < WIDE_CLUSTER_RADIUS_KM


def test_cluster_by_radius_merges_and_separates():
    from app.collectors.power.outage_collector import cluster_by_radius
    near = [_entry(50.94, 6.96, 25), _entry(50.95, 6.98, 26), _entry(50.93, 6.94, 24)]
    assert len(cluster_by_radius(near, 25.0)) == 1
    far = [_entry(50.94, 6.96, 25), _entry(50.11, 8.68, 120)]  # Koeln vs. Frankfurt
    assert len(cluster_by_radius(far, 25.0)) == 2


def test_real_frankfurt_cluster_is_no_extremlage():
    """Live gemessen: 173 Meldungen um Frankfurt reichen nicht fuer eine Extremlage."""
    from app.collectors.power.outage_collector import EXTREMLAGE_MIN_REPORTS
    assert 173 < EXTREMLAGE_MIN_REPORTS


def test_real_pulheim_cluster_is_no_extremlage():
    """Der urspruengliche Stoerfall: 37 Meldungen um Pulheim -> verworfen."""
    from app.collectors.power.outage_collector import EXTREMLAGE_MIN_REPORTS
    assert 37 < EXTREMLAGE_MIN_REPORTS


# --- Wann eine Lage abgeklungen ist ---
#
# Gemeldet am 20.12.2026: Nach der Wiederversorgung in Siegburg um 17:20 fuhr
# die Lage nicht zurueck. Nachgeprueft um 20:52: Die 77 Buergermeldungen
# standen immer noch in der API — disabled=false, isFixed=null, dateEnd=null,
# alle drei bis vier Stunden alt. Buergermeldungen werden nie zurueckgezogen.

from datetime import datetime, timedelta  # noqa: E402

JETZT = datetime(2026, 12, 20, 20, 52)


def _meldung(vor_stunden):
    zeit = JETZT - timedelta(hours=vor_stunden)
    return {"row": {"dateStart": zeit.strftime("%m/%d/%Y %H:%M:%S")}}


def test_alte_meldung_zaehlt_nicht_mehr():
    from app.collectors.power.outage_collector import (
        MELDUNG_MAX_ALTER_H, meldung_ist_frisch,
    )
    frisch = (JETZT - timedelta(hours=1)).strftime("%m/%d/%Y %H:%M:%S")
    alt = (JETZT - timedelta(hours=MELDUNG_MAX_ALTER_H + 1)).strftime(
        "%m/%d/%Y %H:%M:%S")
    assert meldung_ist_frisch(frisch, JETZT)
    assert not meldung_ist_frisch(alt, JETZT)


def test_meldung_ohne_datum_wird_behalten():
    """Ein fehlendes Feld ist eine Luecke und kein Beweis dafuer, dass es
    vorbei ist. Eine Meldung wegzuwerfen, weil die Quelle das Datum nicht
    mitliefert, waere der teurere Fehler."""
    from app.collectors.power.outage_collector import meldung_ist_frisch
    assert meldung_ist_frisch(None, JETZT)
    assert meldung_ist_frisch("", JETZT)
    assert meldung_ist_frisch("kein Datum", JETZT)


def test_stille_zaehlt_ab_der_juengsten_meldung():
    """Massgeblich ist nicht das Alter der AELTESTEN Meldung, sondern die
    Stille seit der juengsten: Ein laufender Ausfall erzeugt laufend neue
    Meldungen."""
    from app.collectors.power.outage_collector import stille_minuten
    lage = [_meldung(5), _meldung(4), _meldung(0.5)]
    assert abs(stille_minuten(lage, JETZT) - 30) < 1


def test_siegburger_lage_gilt_als_abgeklungen():
    """Die echte Lage: aelteste Meldung 16:07, juengste 17:29, Pruefzeit
    20:52. Die juengste kam neun Minuten nach der Wiederversorgung — der
    uebliche Nachlauf. Seitdem Stille."""
    from app.collectors.power.outage_collector import ist_abgeklungen
    siegburg = [_meldung(4.75), _meldung(3.38)]
    assert ist_abgeklungen(siegburg, JETZT)


def test_laufender_ausfall_gilt_nicht_als_abgeklungen():
    from app.collectors.power.outage_collector import ist_abgeklungen
    laufend = [_meldung(2), _meldung(1), _meldung(0.2)]
    assert not ist_abgeklungen(laufend, JETZT)


def test_ohne_jedes_datum_wird_nicht_abgeschaltet():
    """Laesst sich nichts sagen, wird nichts abgeblasen."""
    from app.collectors.power.outage_collector import (
        ist_abgeklungen, stille_minuten,
    )
    ohne = [{"row": {}}, {"row": {"dateStart": None}}]
    assert stille_minuten(ohne, JETZT) is None
    assert not ist_abgeklungen(ohne, JETZT)


def test_leere_buendelung_bricht_nicht():
    from app.collectors.power.outage_collector import (
        ist_abgeklungen, stille_minuten,
    )
    assert stille_minuten([], JETZT) is None
    assert not ist_abgeklungen([], JETZT)


def test_meldung_aus_der_zukunft_gilt_als_frisch():
    """Zeitzonenversatz der Quelle darf keine Meldung verwerfen."""
    from app.collectors.power.outage_collector import meldung_ist_frisch
    zukunft = (JETZT + timedelta(hours=2)).strftime("%m/%d/%Y %H:%M:%S")
    assert meldung_ist_frisch(zukunft, JETZT)


def test_abklingfristen_sind_grosszuegig():
    """Lieber eine Stunde zu lang aufmerksam bleiben als eine Lage zu frueh
    abblasen. Die Stille muss laenger sein als eine uebliche Meldeluecke."""
    from app.collectors.power.outage_collector import (
        MELDE_STILLE_MINUTEN, MELDUNG_MAX_ALTER_H,
    )
    assert MELDE_STILLE_MINUTEN >= 60
    assert MELDUNG_MAX_ALTER_H >= 4
    # Das Hoechstalter muss ueber der Stillefrist liegen, sonst faellt eine
    # Meldung schon raus, bevor die Stille ueberhaupt messbar wird.
    assert MELDUNG_MAX_ALTER_H * 60 > MELDE_STILLE_MINUTEN


def test_bestaetigte_ausfaelle_brauchen_keine_abklingfrist():
    """Ein Betreiber-Datensatz traegt ein Ende (dateEnd, isFixed) und
    verschwindet ordentlich aus der Quelle. Nur Buergermeldungen bleiben
    stehen — deshalb greift die Frist dort."""
    from app.collectors.power.outage_collector import is_confirmed_record
    bestaetigt = {"type": 1, "operatorId": 402, "dateEnd": "12/20/2026 19:05:27"}
    buerger = {"sectorType": 1, "comment": "kein Strom"}
    assert is_confirmed_record(bestaetigt)
    assert not is_confirmed_record(buerger)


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
