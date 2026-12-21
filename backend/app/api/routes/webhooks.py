from datetime import datetime

import json

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from typing import Optional

from app.api.websocket.manager import ws_manager
from app.api.zugang import pruefe_signatur

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])


class IncomingWebhook(BaseModel):
    source: str
    event_type: str
    data: dict
    timestamp: Optional[str] = None


class OutgoingWebhookConfig(BaseModel):
    url: str
    events: list[str]
    secret: Optional[str] = None
    is_enabled: bool = True


_outgoing_webhooks: list[dict] = []


@router.post("/incoming")
async def receive_webhook(request: Request):
    """Eingehender Webhook — nur mit gueltiger HMAC-Signatur.

    Frueher leitete dieser Endpunkt BELIEBIGE Daten ungeprueft an jeden
    verbundenen Client weiter: Jeder im Internet konnte damit Nachrichten an
    alle Handys und das Dashboard schieben.

    Kopfzeilen:
        X-Webhook-Absender: <name, wie in FWS_WEBHOOK_GEHEIMNISSE>
        X-Signature: sha256=<HMAC-SHA256 des Rohinhalts, hex>

    Signiert wird der ROHE Inhalt, bevor er gelesen wird — sonst koennte die
    Umwandlung in JSON etwas anderes pruefen als das, was ankam.
    """
    koerper = await request.body()
    absender = request.headers.get("x-webhook-absender", "")
    if not pruefe_signatur(absender, koerper,
                           request.headers.get("x-signature", "")):
        raise HTTPException(status_code=401,
                            detail="Signatur fehlt oder ist ungueltig")
    try:
        webhook = IncomingWebhook(**json.loads(koerper))
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=422, detail=f"Ungueltiger Inhalt: {e}")
    if webhook.source != absender:
        raise HTTPException(status_code=403,
                            detail="source passt nicht zum Absender")
    await ws_manager.broadcast({
        "type": "webhook",
        "source": webhook.source,
        "event_type": webhook.event_type,
        "data": webhook.data,
        "timestamp": webhook.timestamp or datetime.utcnow().isoformat(),
    })
    return {"status": "received"}


@router.get("/outgoing")
async def list_outgoing_webhooks():
    return {"webhooks": _outgoing_webhooks}


@router.post("/outgoing")
async def add_outgoing_webhook(config: OutgoingWebhookConfig):
    webhook = config.model_dump()
    webhook["id"] = len(_outgoing_webhooks) + 1
    webhook["created_at"] = datetime.utcnow().isoformat()
    _outgoing_webhooks.append(webhook)
    return {"status": "created", "webhook": webhook}


@router.delete("/outgoing/{webhook_id}")
async def delete_outgoing_webhook(webhook_id: int):
    global _outgoing_webhooks
    _outgoing_webhooks = [w for w in _outgoing_webhooks if w.get("id") != webhook_id]
    return {"status": "deleted"}
