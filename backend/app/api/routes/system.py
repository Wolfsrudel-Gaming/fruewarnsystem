from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.database import get_db
from app.models.schemas import SystemLog
from app.config import settings

router = APIRouter(prefix="/api/system", tags=["system"])


@router.get("/app-connect")
async def get_app_connect():
    """Verbindungsdaten für die Mobile App (Sync-Link)."""
    base = settings.public_url.rstrip("/")
    return {
        "name": "DRK Troisdorf Frühwarnsystem",
        "sync_url": base,
        "api_url": f"{base}/api",
        "ws_url": base.replace("https://", "wss://").replace("http://", "ws://") + "/ws",
        "hint": "Diese URL in der App unter Einstellungen → Server-Verbindung eintragen.",
    }



@router.get("/status")
async def system_status():
    return {
        "app_name": settings.app_name,
        "version": settings.app_version,
        "uptime": datetime.utcnow().isoformat(),
        "config": {
            "center": {"lat": settings.center_lat, "lon": settings.center_lon},
            "radius_km": settings.default_radius_km,
            "city": settings.city_name,
            "region": settings.region,
        },
    }


@router.get("/health")
async def health_check():
    checks = {}

    try:
        from app.models.database import engine
        async with engine.connect() as conn:
            await conn.execute(select(1))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = f"error: {e}"

    try:
        import redis.asyncio as aioredis
        r = aioredis.from_url(settings.redis_url)
        await r.ping()
        await r.aclose()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {e}"

    all_ok = all(v == "ok" for v in checks.values())
    return {"status": "healthy" if all_ok else "degraded", "checks": checks}


# /updates/check, /updates/apply, /updates/history und /updates/toggle sind am
# 21.12.2026 entfernt worden.
#
# apply und toggle liessen sich OHNE ANMELDUNG aus dem Internet aufrufen — am
# 21.12. getestet: apply antwortete mit 200. Wer die Adresse kannte, konnte
# ein Update ausloesen oder das automatische Update an- und abschalten, und
# das Backend fuehrte dafuer git und einen Neustart per subprocess aus.
#
# Gebraucht wurde das nie: Deployt wird ausschliesslich ueber den Container
# fws-autoupdate, und FWS_AUTO_UPDATE_ENABLED stand auf dem Server ohnehin auf
# false. Im Code war es aber standardmaessig AN — jede Neuinstallation haette
# sich selbst aktualisiert. Ein Backend, das seinen eigenen Code austauschen
# kann, ist eine Hintertuer, auch wenn sie gerade abgeschlossen ist.


@router.get("/logs")
async def get_system_logs(
    limit: int = 100,
    level: str = None,
    db: AsyncSession = Depends(get_db),
):
    stmt = select(SystemLog).order_by(desc(SystemLog.created_at)).limit(limit)
    if level:
        stmt = stmt.where(SystemLog.level == level.upper())

    result = await db.execute(stmt)
    logs = result.scalars().all()

    return {
        "logs": [
            {
                "id": l.id,
                "component": l.component,
                "level": l.level,
                "message": l.message,
                "details": l.details,
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ]
    }
