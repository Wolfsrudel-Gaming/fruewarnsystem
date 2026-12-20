#!/usr/bin/env python3
"""Grafische Lagemeldung: Stromausfälle als Heatmap auf OpenStreetMap.

Zieht die aktuellen Meldungen aus der Störungsauskunft, stuft sie mit
derselben Logik ein wie das Frühwarnsystem selbst (damit Karte und App nie
auseinanderlaufen) und schreibt eine HTML-Seite, die ohne Server auskommt.

    python3 scripts/lagekarte.py [-o releases/lagekarte.html]

Die Karte lädt Kartenkacheln von OpenStreetMap und braucht dafür eine
Internetverbindung; die Meldungen selbst stecken fest in der Datei.
"""

import argparse
import asyncio
import base64
import collections
import json
import sys
from datetime import date
from pathlib import Path

WURZEL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WURZEL / "backend"))

import httpx  # noqa: E402

from app.collectors.power.outage_collector import (  # noqa: E402
    CLUSTER_RADIUS_KM, MIN_CLUSTER_REPORTS, NACHBARSCHAFT_MIN_REPORTS,
    GROSSLAGE_MIN_REPORTS, ZONE_KERN, ZONE_NACHBARSCHAFT, ZONE_RHEIN_SIEG,
    _cities_of, _locate, cluster_by_radius, is_confirmed_record,
)
from app.config import settings  # noqa: E402
from app.services.alert.alert_engine import (  # noqa: E402
    _ausmass_text, aggregate_overall_score, unbestaetigter_ausfall_punkte,
)
from app.services.knowledge.assessment import assess_deployment  # noqa: E402

API = "https://api-public.stoerungsauskunft.de/api/v1/public"
KOPF = {
    "Authorization": "Basic " + base64.b64encode(b"frontend:frontend").decode(),
    "Accept": "application/json",
    "User-Agent": "DRK-Troisdorf-Fruehwarnsystem/1.0 (Katastrophenschutz)",
}
SCHWELLE = {ZONE_KERN: MIN_CLUSTER_REPORTS,
            ZONE_NACHBARSCHAFT: NACHBARSCHAFT_MIN_REPORTS,
            ZONE_RHEIN_SIEG: GROSSLAGE_MIN_REPORTS}
ZONENNAME = {ZONE_KERN: "Kerngebiet", ZONE_NACHBARSCHAFT: "Nachbarschaft",
             ZONE_RHEIN_SIEG: "Rhein-Sieg-Kreis"}


async def hole_meldungen():
    async with httpx.AsyncClient(follow_redirects=True, timeout=60) as c:
        bestaetigt, gemeldet = await asyncio.gather(
            c.get(f"{API}/outages?SectorType=1", headers=KOPF),
            c.get(f"{API}/usernotification?CountryCode=DE&SectorType=1",
                  headers=KOPF),
        )
    roh = _locate(bestaetigt.json()) + _locate(gemeldet.json())
    return [e for e in roh
            if not e["row"].get("isFixed") and not e["row"].get("disabled")]


def baue(meldungen, stand):
    nah = [e for e in meldungen if e["zone"] in SCHWELLE]
    if not nah:
        return None

    # Die groesste Buendelung bestimmt die Lage.
    beste = None
    for zone in (ZONE_KERN, ZONE_NACHBARSCHAFT, ZONE_RHEIN_SIEG):
        in_zone = [e for e in nah if e["zone"] == zone
                   and not is_confirmed_record(e["row"])]
        for cl in cluster_by_radius(in_zone, CLUSTER_RADIUS_KM):
            n = len(cl["members"])
            if n < SCHWELLE[zone]:
                continue
            if beste is None or n > len(beste[1]["members"]):
                beste = (zone, cl)
    if beste is None:
        return None

    zone, cl = beste
    punkte_zahl = unbestaetigter_ausfall_punkte(len(cl["members"]))
    risiko = aggregate_overall_score({"power": {"score": punkte_zahl,
                                                "weight": 0.9}})["score"]
    erwartung = assess_deployment({"power": {
        "score": punkte_zahl, "weight": 0.9,
        "area_scope": "troisdorf", "covers_us": True}})

    punkte = [{"lat": e["lat"], "lon": e["lon"],
               "ort": e["row"].get("city"), "strasse": e["row"].get("street"),
               "plz": e["row"].get("postalCode"),
               "km": round(e["distance_km"], 2),
               "betreiber": e["row"].get("operatorName")}
              for e in cl["members"]]
    strassen = collections.Counter(
        p["strasse"] for p in punkte if p["strasse"]).most_common()
    hoechste = strassen[0][1] if strassen else 1
    zeilen = "".join(
        f'<tr><td>{n}<span class="bar" style="width:'
        f'{round(100 * c / hoechste)}%"></span></td><td>{c}</td></tr>'
        for n, c in strassen)
    orte = _cities_of(cl)

    vorlage = (Path(__file__).parent / "lagekarte_vorlage.html").read_text(
        encoding="utf-8")
    ersetzungen = {
        "__DATA__": json.dumps(punkte, ensure_ascii=False),
        "__MITTE__": json.dumps([round(cl["lat"], 5), round(cl["lon"], 5)]),
        "__TD__": json.dumps([settings.center_lat, settings.center_lon]),
        "__ROWS__": zeilen or '<tr><td colspan="2">keine Straßenangaben</td></tr>',
        "__N__": str(len(punkte)),
        "__STR__": str(len(strassen)),
        "__KM__": str(round(min(p["km"] for p in punkte), 1)),
        "__RISIKO__": str(round(risiko)),
        "__STAND__": stand.strftime("%d.%m.%Y"),
        "__ORT__": ", ".join(orte) if orte else "Umkreis",
        "__AUSMASS__": _ausmass_text(len(cl["members"])),
        "__PUNKTE__": str(punkte_zahl),
        "__ZONE__": ZONENNAME[zone],
        "__SCHWELLE__": str(SCHWELLE[zone]),
        "__STUFE__": erwartung["label"],
    }
    for platzhalter, wert in ersetzungen.items():
        vorlage = vorlage.replace(platzhalter, wert)
    return vorlage, punkte, orte


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("-o", "--out", default=None,
                    help="Zieldatei (Standard: releases/lagekarte-<Datum>.html)")
    args = ap.parse_args()

    stand = date.today()
    meldungen = asyncio.run(hole_meldungen())
    print(f"{len(meldungen)} offene Meldungen abgerufen")

    ergebnis = baue(meldungen, stand)
    if ergebnis is None:
        print("Keine Buendelung oberhalb der Schwellen — keine Karte erzeugt.")
        print("Das ist der Normalfall und kein Fehler.")
        return 0

    html, punkte, orte = ergebnis
    ziel = Path(args.out) if args.out else (
        WURZEL / "releases" / f"lagekarte-{stand:%Y%m%d}.html")
    ziel.parent.mkdir(parents=True, exist_ok=True)
    ziel.write_text(html, encoding="utf-8")
    print(f"{len(punkte)} Meldungen in {', '.join(orte) or 'dem Umkreis'} "
          f"-> {ziel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
