"""Datenvolumen sparen — die App laeuft auf Mobilfunk.

AUSGANGSLAGE
Die App fragt im Vordergrund jede Minute elf Endpunkte ab, der
Hintergrunddienst zusaetzlich alle drei Minuten. Das sind rund 16.000
Anfragen am Tag. Uebertragen wurde dabei unkomprimiertes JSON, und ein
grosser Teil davon war bei jedem Durchlauf derselbe Inhalt: Eine Lage
aendert sich nicht im Minutentakt.

ZWEI HEBEL

1. KOMPRIMIEREN. Dieses JSON ist sehr redundant — immer dieselben
   Feldnamen. Gemessen am 21.12.2026 an zwei echten Antworten dieser Art:
   339 KB roh, 23 KB gezippt, also 93 Prozent weniger. Das macht
   GZipMiddleware von Starlette, eine Zeile.

2. NICHT NOCHMAL SCHICKEN, WAS SCHON DA IST. Jede Antwort bekommt eine
   Kennung aus ihrem Inhalt (ETag). Schickt die App diese Kennung beim
   naechsten Mal mit und hat sich nichts geaendert, antwortet der Server mit
   304 und OHNE Inhalt. Bei einer ruhigen Lage — dem Normalfall — kostet ein
   Abruf dann nur noch die Kopfzeilen.

   Der Server rechnet die Antwort trotzdem aus; gespart wird die Uebertragung,
   nicht die Rechenzeit. Genau darum geht es hier.
"""

import hashlib
import logging

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

logger = logging.getLogger(__name__)

# Unterhalb dieser Groesse lohnt die Kennung nicht — der Vergleich kostet mehr
# als er spart.
ETAG_AB_BYTES = 200


class ETagMiddleware(BaseHTTPMiddleware):
    """Unveraenderte Antworten mit 304 beantworten, ohne Inhalt."""

    async def dispatch(self, request, call_next):
        antwort = await call_next(request)

        # Nur lesende Abrufe, nur Erfolg. Bei allem anderen waere eine
        # Kennung sinnlos oder irrefuehrend.
        if request.method not in ("GET", "HEAD") or antwort.status_code != 200:
            return antwort

        # Streaming-Antworten (etwa Metriken) nicht anfassen.
        if not hasattr(antwort, "body_iterator"):
            return antwort

        teile = [teil async for teil in antwort.body_iterator]
        koerper = b"".join(teile)

        if len(koerper) < ETAG_AB_BYTES:
            return Response(content=koerper, status_code=200,
                            headers=dict(antwort.headers),
                            media_type=antwort.media_type)

        kennung = '"' + hashlib.sha256(koerper).hexdigest()[:32] + '"'
        kopf = dict(antwort.headers)
        kopf["ETag"] = kennung
        # Die App darf den letzten Stand kurz wiederverwenden, muss ihn aber
        # beim Server rueckfragen. Ein Warnsystem darf nichts aus dem
        # Zwischenspeicher zeigen, ohne zu pruefen.
        # "private": Antworten haengen jetzt am Zugang. Kein gemeinsamer
        # Zwischenspeicher (Proxy, CDN) darf sie fuer andere aufheben.
        kopf["Cache-Control"] = "private, no-cache, must-revalidate"
        kopf["Vary"] = "Authorization, Accept-Encoding"

        if request.headers.get("if-none-match") == kennung:
            kopf.pop("content-length", None)
            return Response(status_code=304, headers=kopf)

        kopf["content-length"] = str(len(koerper))
        return Response(content=koerper, status_code=200, headers=kopf,
                        media_type=antwort.media_type)
