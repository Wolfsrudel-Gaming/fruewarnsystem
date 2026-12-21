"""Zugriffsprotokoll — jede aendernde Aktion (Audit 21.12.2026, C.9).

Festgehalten wird, WER (Geraet, Admin oder anonym), WANN, WAS (Methode und
Pfad) und mit welchem ERGEBNIS. Lesende Abrufe nicht: Die App fragt im
Minutentakt elf Endpunkte ab, und abgewiesene Altgeraete wuerden im
Pflichtmodus das Protokoll fluten.

Ein Fehler beim Schreiben des Protokolls darf die eigentliche Aktion nie
verhindern — er wird gemeldet, nicht weitergereicht.
"""

import logging

from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

PROTOKOLLIERT = ("POST", "PUT", "PATCH", "DELETE")


class ZugriffsprotokollMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        antwort = await call_next(request)
        if request.method in PROTOKOLLIERT:
            await _schreibe(request, antwort.status_code)
        return antwort


async def _schreibe(request, status_code: int):
    from app.api.zugang import ANONYM, client_adresse
    from app.models.database import async_session
    from app.models.schemas import Zugriffsprotokoll

    # Die Zugangspruefung legt ihr Ergebnis im Anfragezustand ab; der ist
    # ueber den gemeinsamen scope auch hier sichtbar.
    zugang = (request.scope.get("state") or {}).get("zugang") or ANONYM
    route = request.scope.get("route")
    pfad = getattr(route, "path", None) or request.url.path
    try:
        async with async_session() as session:
            session.add(Zugriffsprotokoll(
                wer=str(zugang.wer)[:120], rolle=zugang.rolle,
                geraet_id=zugang.geraet_id, methode=request.method,
                pfad=str(pfad)[:300], status=status_code,
                ip=client_adresse(request)[:64]))
            await session.commit()
    except Exception as e:
        logger.error("Zugriffsprotokoll nicht geschrieben (%s %s): %s",
                     request.method, pfad, e)
