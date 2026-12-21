"""Anmeldung, Geraetekopplung, Geraeteverwaltung, Protokoll.

Welche Rolle welcher Endpunkt braucht, steht nicht hier, sondern zentral in
app/api/zugang.py (ROLLEN). Diese Datei setzt nur um.
"""

from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import desc, select

from app.api.zugang import (
    ADMIN, ROLLEN_GUELTIG, admin_anmeldung_moeglich, admin_sitzung,
    anmelde_bremse_adresse, anmelde_bremse_gesamt, client_adresse,
    kopplung_bremse_adresse, kopplung_bremse_gesamt, neuer_kopplungscode,
    neues_geraete_token, normiere_code, pruefe_admin, token_hash,
)
from app.config import settings
from app.models.database import async_session
from app.models.schemas import Geraet, Kopplungscode, Zugriffsprotokoll

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Token(BaseModel):
    access_token: str
    token_type: str
    rolle: str = ADMIN
    gueltig_minuten: int


def _gesperrt(*bremsen_und_schluessel) -> float:
    return max(b.gesperrt(s) for b, s in bremsen_und_schluessel)


@router.post("/token", response_model=Token)
async def login(request: Request,
                form_data: OAuth2PasswordRequestForm = Depends()):
    """Admin-Anmeldung mit Passwort -> kurzlebige Sitzung.

    Gebremst: 5 Fehlversuche je Adresse oder 30 insgesamt binnen 15 Minuten
    sperren die Anmeldung fuer 15 Minuten.
    """
    adresse = client_adresse(request)
    rest = _gesperrt((anmelde_bremse_adresse, adresse),
                     (anmelde_bremse_gesamt, "*"))
    if rest:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Zu viele Fehlversuche — bitte spaeter erneut",
            headers={"Retry-After": str(int(rest) + 1)})

    if not admin_anmeldung_moeglich() or \
            not pruefe_admin(form_data.username, form_data.password):
        anmelde_bremse_adresse.fehler(adresse)
        anmelde_bremse_gesamt.fehler("*")
        raise HTTPException(status_code=401,
                            detail="Ungültiger Benutzername oder Passwort")

    anmelde_bremse_adresse.erfolg(adresse)
    return Token(access_token=admin_sitzung(form_data.username),
                 token_type="bearer",
                 gueltig_minuten=settings.access_token_expire_minutes)


@router.get("/me")
@router.get("/ich")
async def wer_bin_ich(request: Request):
    """Mit welchem Zugang fragt dieses Geraet? Die App prueft damit ihr Token."""
    zugang = getattr(request.state, "zugang", None)
    if zugang is None or zugang.art == "anonym":
        return {"angemeldet": False, "modus": settings.auth_modus}
    return {"angemeldet": True, "wer": zugang.wer, "rolle": zugang.rolle,
            "art": zugang.art, "geraet_id": zugang.geraet_id,
            "username": zugang.wer, "modus": settings.auth_modus}


# --- Kopplung ---------------------------------------------------------------

class KopplungAnfrage(BaseModel):
    rolle: str = Field(default="einsatz")
    name: Optional[str] = Field(default=None, max_length=120)


async def erzeuge_kopplungscode(rolle: str, name: Optional[str],
                                erstellt_von: str) -> dict:
    """Auch vom Kommandozeilenwerkzeug genutzt (app/werkzeuge/kopplung.py)."""
    if rolle not in ROLLEN_GUELTIG:
        raise ValueError(f"Unbekannte Rolle: {rolle}")
    code = neuer_kopplungscode()
    gueltig_bis = datetime.utcnow() + timedelta(
        minutes=settings.kopplung_gueltig_minuten)
    async with async_session() as session:
        session.add(Kopplungscode(
            code_hash=token_hash(normiere_code(code)), rolle=rolle,
            name_vorschlag=name, gueltig_bis=gueltig_bis,
            erstellt_von=erstellt_von))
        await session.commit()
    server = settings.public_url.rstrip("/")
    return {
        "code": code,
        "rolle": rolle,
        "gueltig_bis": gueltig_bis.isoformat() + "Z",
        "gueltig_minuten": settings.kopplung_gueltig_minuten,
        "server": server,
        # Inhalt fuer einen QR-Code. Enthaelt KEIN Token, nur den einmaligen,
        # kurz gueltigen Code.
        "qr_inhalt": f"fws-koppeln:{server}#{code}",
    }


@router.post("/kopplung")
async def kopplungscode_anlegen(anfrage: KopplungAnfrage, request: Request):
    """Admin erzeugt einen einmaligen Kopplungscode fuer ein neues Geraet."""
    if anfrage.rolle not in ROLLEN_GUELTIG:
        raise HTTPException(status_code=422,
                            detail=f"rolle muss eine von {ROLLEN_GUELTIG} sein")
    return await erzeuge_kopplungscode(anfrage.rolle, anfrage.name,
                                       request.state.zugang.wer)


class GeraetAnfrage(BaseModel):
    code: str = Field(min_length=4, max_length=20)
    name: str = Field(min_length=1, max_length=120)


@router.post("/geraet")
async def geraet_koppeln(anfrage: GeraetAnfrage, request: Request):
    """Kopplungscode gegen ein eigenes Geraete-Token tauschen.

    Das Token wird GENAU EINMAL ausgeliefert. Der Server kennt danach nur
    noch seinen Hash.
    """
    adresse = client_adresse(request)
    rest = _gesperrt((kopplung_bremse_adresse, adresse),
                     (kopplung_bremse_gesamt, "*"))
    if rest:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Zu viele Fehlversuche — bitte spaeter erneut",
            headers={"Retry-After": str(int(rest) + 1)})

    jetzt = datetime.utcnow()
    async with async_session() as session:
        kopplung = (await session.execute(
            select(Kopplungscode).where(
                Kopplungscode.code_hash == token_hash(normiere_code(anfrage.code)))
        )).scalar_one_or_none()

        if kopplung is None or kopplung.eingeloest_am is not None \
                or kopplung.gueltig_bis < jetzt:
            kopplung_bremse_adresse.fehler(adresse)
            kopplung_bremse_gesamt.fehler("*")
            raise HTTPException(status_code=401,
                                detail="Code ungueltig, abgelaufen oder benutzt")

        token = neues_geraete_token()
        geraet = Geraet(name=anfrage.name.strip(), rolle=kopplung.rolle,
                        token_hash=token_hash(token),
                        erstellt_von=kopplung.erstellt_von)
        session.add(geraet)
        await session.flush()
        kopplung.eingeloest_am = jetzt
        kopplung.geraet_id = geraet.id
        await session.commit()
        kopplung_bremse_adresse.erfolg(adresse)
        return {"token": token, "token_type": "bearer", "rolle": geraet.rolle,
                "name": geraet.name, "geraet_id": geraet.id,
                "hinweis": "Token sicher speichern — es wird nicht erneut "
                           "angezeigt."}


# --- Geraeteverwaltung ------------------------------------------------------

@router.get("/geraete")
async def geraete_auflisten():
    async with async_session() as session:
        geraete = (await session.execute(
            select(Geraet).order_by(desc(Geraet.erstellt_am))
        )).scalars().all()
    return {"geraete": [{
        "id": g.id, "name": g.name, "rolle": g.rolle,
        "erstellt_am": g.erstellt_am.isoformat() if g.erstellt_am else None,
        "erstellt_von": g.erstellt_von,
        "zuletzt_genutzt": g.zuletzt_genutzt.isoformat() if g.zuletzt_genutzt else None,
        "widerrufen": g.widerrufen_am is not None,
    } for g in geraete]}


@router.delete("/geraete/{geraet_id}")
async def geraet_widerrufen(geraet_id: int):
    async with async_session() as session:
        geraet = await session.get(Geraet, geraet_id)
        if geraet is None:
            raise HTTPException(status_code=404, detail="Unbekanntes Geraet")
        if geraet.widerrufen_am is None:
            geraet.widerrufen_am = datetime.utcnow()
            await session.commit()
    # Auch eine schon offene Live-Verbindung trennen.
    from app.api.websocket.manager import ws_manager
    getrennt = await ws_manager.trenne_geraet(geraet_id)
    return {"status": "widerrufen", "id": geraet_id,
            "verbindungen_getrennt": getrennt}


@router.get("/protokoll")
async def protokoll(limit: int = Query(200, ge=1, le=2000)):
    async with async_session() as session:
        eintraege = (await session.execute(
            select(Zugriffsprotokoll).order_by(desc(Zugriffsprotokoll.zeitpunkt))
            .limit(limit)
        )).scalars().all()
    return {"eintraege": [{
        "zeitpunkt": e.zeitpunkt.isoformat() if e.zeitpunkt else None,
        "wer": e.wer, "rolle": e.rolle, "geraet_id": e.geraet_id,
        "methode": e.methode, "pfad": e.pfad, "status": e.status, "ip": e.ip,
    } for e in eintraege]}
