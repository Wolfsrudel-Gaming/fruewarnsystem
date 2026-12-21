"""Kopplungscode erzeugen — der Weg zum ERSTEN Geraet.

Einen Code ueber die Schnittstelle anzulegen, verlangt einen Admin. Ganz am
Anfang gibt es aber noch kein Admin-Geraet, und die Passwort-Anmeldung ist
abgeschaltet, solange kein Passwort-Hash gesetzt ist. Dieses Werkzeug laeuft
deshalb direkt auf dem Server: Wer es aufrufen kann, hat ohnehin Zugriff auf
die Container.

    docker exec fws-backend python -m app.werkzeuge.kopplung --rolle admin --name "Laptop Malte"
    docker exec fws-backend python -m app.werkzeuge.kopplung --rolle einsatz --name "Handy Malte"

Der Code gilt einmal und nur wenige Minuten (FWS_KOPPLUNG_GUELTIG_MINUTEN).
"""

import argparse
import asyncio
import sys


async def _main(rolle: str, name: str) -> int:
    from app.api.routes.auth import erzeuge_kopplungscode
    from app.models.database import init_db

    await init_db()
    ergebnis = await erzeuge_kopplungscode(rolle, name, "kommandozeile")
    print()
    print(f"  Kopplungscode:  {ergebnis['code']}")
    print(f"  Rolle:          {ergebnis['rolle']}")
    print(f"  Gueltig:        {ergebnis['gueltig_minuten']} Minuten "
          f"(bis {ergebnis['gueltig_bis']})")
    print(f"  Server:         {ergebnis['server']}")
    print()
    print("  In der App unter Einstellungen -> Geraet koppeln eingeben.")
    print("  Der Code gilt genau einmal.")
    print()
    return 0


def main(argv=None) -> int:
    from app.api.zugang import ROLLEN_GUELTIG

    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rolle", default="einsatz", choices=ROLLEN_GUELTIG)
    ap.add_argument("--name", default=None, help="Vorschlag fuer den Geraetenamen")
    args = ap.parse_args(argv)
    return asyncio.run(_main(args.rolle, args.name))


if __name__ == "__main__":
    sys.exit(main())
