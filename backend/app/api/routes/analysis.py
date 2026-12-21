from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select, desc, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.database import get_db
from app.models.schemas import NewsItem, Alert, RiskScore
from app.api.routes.auth import get_current_user

router = APIRouter(prefix="/api/analysis", tags=["analysis"])


class AnalyzeRequest(BaseModel):
    title: str
    summary: str = ""
    source: str = "manual"


# /status, /article und /reanalyze sind am 21.12.2026 entfallen. Alle drei
# riefen unmittelbar das lokale Sprachmodell auf und haben ohne es keinen
# Zweck. Was die App braucht, liefert /report — jetzt regelbasiert.


@router.get("/report")
async def lagebericht(user=Depends(get_current_user)):
    """Lagebericht — regelbasiert aus der erfassten Lage.

    Baute den Bericht frueher selbst zusammen und rief dafuer das lokale
    Sprachmodell auf. Jetzt kommt er aus dem Berichtsdienst, der ihn im
    Hintergrund erzeugt und ablegt: Der Endpunkt antwortet dadurch sofort
    statt den Anfragenden warten zu lassen.
    """
    from app.services.analysis import report_service

    return await report_service.get_latest()


@router.get("/news/analyzed")
async def get_analyzed_news(
    hours: int = Query(24, ge=1, le=720),
    escalation: str = Query(None, description="Filter: none, low, medium, high, critical"),
    category: str = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    cutoff = datetime.utcnow() - timedelta(hours=hours)
    stmt = (
        select(NewsItem)
        .where(and_(
            NewsItem.created_at > cutoff,
            NewsItem.ai_analysis.isnot(None),
        ))
        .order_by(desc(NewsItem.relevance_score))
        .limit(limit)
    )

    result = await db.execute(stmt)
    items = result.scalars().all()

    filtered = []
    for n in items:
        ai = n.ai_analysis or {}
        if escalation and ai.get("escalation_potential") != escalation:
            continue
        if category and ai.get("category") != category:
            continue

        filtered.append({
            "id": n.id,
            "title": n.title,
            "summary": n.summary[:300] if n.summary else None,
            "url": n.url,
            "source": n.source,
            "published_at": n.published_at.isoformat() if n.published_at else None,
            "keyword_category": n.category,
            "combined_score": n.relevance_score,
            "analysis": {
                "relevance_score": ai.get("relevance_score"),
                "category": ai.get("category"),
                "escalation_potential": ai.get("escalation_potential"),
                "drk_relevance": ai.get("drk_relevance"),
                "expected_actions": ai.get("expected_actions", []),
                "affected_area": ai.get("affected_area"),
                "time_sensitivity": ai.get("time_sensitivity"),
                "confidence": ai.get("confidence"),
            },
        })

    return {"items": filtered, "total": len(filtered)}


@router.get("/stats")
async def analysis_stats(
    hours: int = Query(24, ge=1, le=720),
    db: AsyncSession = Depends(get_db),
):
    cutoff = datetime.utcnow() - timedelta(hours=hours)

    all_stmt = select(NewsItem).where(NewsItem.created_at > cutoff)
    all_result = await db.execute(all_stmt)
    all_items = all_result.scalars().all()

    total = len(all_items)
    analyzed = sum(1 for i in all_items if i.ai_analysis is not None)
    relevant = sum(1 for i in all_items if i.is_relevant)

    category_counts = {}
    escalation_counts = {"none": 0, "low": 0, "medium": 0, "high": 0, "critical": 0}
    high_confidence = []

    for item in all_items:
        if item.ai_analysis:
            cat = item.ai_analysis.get("category", "sonstiges")
            category_counts[cat] = category_counts.get(cat, 0) + 1

            esc = item.ai_analysis.get("escalation_potential", "none")
            if esc in escalation_counts:
                escalation_counts[esc] += 1

            if (item.ai_analysis.get("escalation_potential") in ("high", "critical")
                    and item.ai_analysis.get("confidence", 0) >= 0.7):
                high_confidence.append({
                    "title": item.title,
                    "source": item.source,
                    "escalation": item.ai_analysis["escalation_potential"],
                    "confidence": item.ai_analysis["confidence"],
                    "drk_relevance": item.ai_analysis.get("drk_relevance", ""),
                })

    return {
        "period_hours": hours,
        "total_articles": total,
        "analyzed": analyzed,
        "relevant": relevant,
        "analysis_rate": f"{analyzed/total*100:.1f}%" if total > 0 else "0%",
        "by_category": category_counts,
        "by_escalation": escalation_counts,
        "high_priority": high_confidence,
    }


def _keyword_fallback(title: str, summary: str) -> dict:
    from app.collectors.news.news_collector import _calculate_relevance, _detect_category
    score = _calculate_relevance(title, summary)
    category = _detect_category(title, summary)
    return {
        "relevance_score": score,
        "is_relevant": score > 0.3,
        "category": category,
        "escalation_potential": "high" if score > 0.7 else "medium" if score > 0.4 else "low" if score > 0.2 else "none",
        "method": "keyword_fallback",
    }
