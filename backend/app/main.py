import asyncio
import json
import logging
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import Depends, FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.config import settings
from app.models.database import init_db
from app.api.sparsam import ETagMiddleware
from app.api.protokoll import ZugriffsprotokollMiddleware
from app.api.zugang import (
    ANONYM, cors_herkuenfte, melde_anmeldestand, websocket_zugang,
    wirksamer_modus, zugangspruefung,
)
from app.api.routes import dashboard, system, auth, webhooks, analysis
from app.api.websocket.manager import ws_manager
from app.collectors.water.pegel_collector import collect_water_levels
from app.collectors.water.hochwasser_collector import collect_flood_warnings
from app.collectors.water.drought_collector import collect_drought_data
from app.collectors.weather.dwd_collector import collect_dwd_warnings, collect_dwd_forecast, collect_radar_data
from app.collectors.weather.lightning_collector import collect_lightning
from app.collectors.weather.openmeteo_collector import collect_openmeteo
from app.collectors.fire.fire_collector import collect_fire_risk
from app.collectors.news.news_collector import collect_news
from app.collectors.social.social_collector import collect_social
from app.collectors.warnings.nina_collector import collect_official_warnings
from app.collectors.warnings.feuerwehr_bonn_collector import collect_feuerwehr_bonn
from app.collectors.warnings.gdacs_collector import collect_gdacs_alerts
from app.collectors.traffic.traffic_collector import collect_traffic
from app.collectors.traffic.nrw_traffic_collector import collect_nrw_traffic
from app.collectors.seismic.earthquake_collector import collect_earthquakes
from app.collectors.radiation.bfs_collector import collect_radiation
from app.collectors.health.divi_collector import collect_icu_capacity
from app.collectors.power.grid_collector import collect_grid_status
from app.collectors.power.outage_collector import collect_power_outages
from app.collectors.events.event_collector import collect_events
from app.collectors.shipping.rhine_collector import collect_shipping_warnings
from app.collectors.transit.vrs_collector import collect_transit_disruptions
from app.collectors.fuel.tankerkoenig_collector import collect_fuel_prices
from app.services.alert.alert_engine import calculate_risk_scores, check_thresholds_and_alert, seed_default_thresholds
from app.services.notification.notifier import send_daily_report

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()


async def run_collector(name: str, func):
    try:
        logger.info(f"Running collector: {name}")
        result = await func()
        scores = await calculate_risk_scores()
        await check_thresholds_and_alert(scores)
        await ws_manager.broadcast({"type": "score_update", "source": name, "scores": _serialize_scores(scores)})
    except Exception as e:
        logger.error(f"Collector {name} failed: {e}", exc_info=True)


async def send_daily():
    try:
        scores = await calculate_risk_scores()
        await send_daily_report(scores)
    except Exception as e:
        logger.error(f"Daily report failed: {e}")


async def refresh_situation_report():
    """KI-Lagebericht im Hintergrund erzeugen.

    Laeuft bewusst getrennt vom HTTP-Request: Das lokale LLM braucht bis zu
    drei Minuten, laenger als jeder sinnvolle Client-Timeout.
    """
    try:
        from app.services.analysis.report_service import generate_and_store
        await generate_and_store()
    except Exception as e:
        logger.error(f"Lagebericht fehlgeschlagen: {e}", exc_info=True)


# Regelabstaende der Kollektoren, die bei erhoehter Wachsamkeit verkuerzt
# werden. Nach dem Ende einer Grosslage wird auf diese Werte zurueckgestellt.
_REGELABSTAND = {}


async def wachsamkeit_anpassen():
    """Abtastrhythmus an laufende Grosslagen anpassen.

    Waehrend einer Grossveranstaltung in erreichbarer Naehe fragt das System
    haeufiger ab. Nicht, um lauter zu alarmieren — die Veranstaltung selbst
    ist Normalbetrieb. Sondern um eine Abweichung frueher zu bemerken: Bei
    einer Million Menschen auf engem Raum entscheidet die Vorlaufzeit.

    Verkuerzt werden nur die Quellen, die bei einer ploetzlichen Lage als
    Erste etwas zeigen. Strompreise und Pegelstaende aendern sich durch eine
    Kirmes nicht.
    """
    try:
        from app.services.knowledge.grosslagen import wachsamkeitsstufe

        stufe = wachsamkeitsstufe()
        gewuenscht = stufe.get("abtastung") or {}
        geaendert = []

        for job_id, sekunden in gewuenscht.items():
            job = scheduler.get_job(job_id)
            if job is None:
                continue
            _REGELABSTAND.setdefault(job_id, job.trigger.interval.total_seconds())
            if job.trigger.interval.total_seconds() != sekunden:
                job.reschedule(trigger="interval", seconds=sekunden)
                geaendert.append(f"{job_id}={sekunden}s")

        # Zurueckstellen, was nicht mehr verkuerzt sein soll
        for job_id, regel in list(_REGELABSTAND.items()):
            if job_id in gewuenscht:
                continue
            job = scheduler.get_job(job_id)
            if job is None:
                continue
            if job.trigger.interval.total_seconds() != regel:
                job.reschedule(trigger="interval", seconds=int(regel))
                geaendert.append(f"{job_id}={int(regel)}s (zurueck)")

        if geaendert:
            logger.info(
                "Wachsamkeit %s — Abtastung angepasst: %s",
                stufe["stufe"], ", ".join(geaendert),
            )
    except Exception as e:
        logger.error(f"Wachsamkeit konnte nicht angepasst werden: {e}",
                     exc_info=True)


async def recompute_learning():
    """Kalibrierung aus den Einsatz-Rueckmeldungen fortschreiben."""
    try:
        from app.services.learning.calibration import recompute_calibration
        results = await recompute_calibration()
        if results:
            logger.info(f"Kalibrierung aktualisiert: {len(results)} Kategorien")
    except Exception as e:
        logger.error(f"Kalibrierung fehlgeschlagen: {e}", exc_info=True)


def _serialize_scores(scores: dict) -> dict:
    result = {}
    for key, val in scores.items():
        if isinstance(val, dict):
            result[key] = {k: v for k, v in val.items() if k != "raw_data"}
        else:
            result[key] = val
    return result


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")

    # Veraltete oder vertippte FWS_-Eintraege melden. Sie werden ignoriert —
    # seit dem 21.12.2026 hat ein liegengebliebenes FWS_OLLAMA_URL das
    # Backend zwoelf Stunden lang am Start gehindert.
    from app.config import pruefe_unbekannte_einstellungen
    pruefe_unbekannte_einstellungen()
    melde_anmeldestand()
    logger.info("Zugangsmodus: %s", wirksamer_modus())

    await init_db()
    await seed_default_thresholds()

    # Altbestaende aus zwei behobenen Fehlern zusammenfassen (mehrfach
    # angelegte DWD-Warnungen, wiederholt ausgeloeste Alarme). Idempotent —
    # nach dem ersten Lauf ist nichts mehr zu tun.
    from app.services.maintenance import run_startup_maintenance
    await run_startup_maintenance()

    # Recherchierten Grundbestand der DRK-Wissensdatenbank einspielen.
    # Idempotent — eigene, selbst eingepflegte Eintraege bleiben unberuehrt.
    try:
        from app.services.knowledge.knowledge_base import seed_knowledge_base
        await seed_knowledge_base()
    except Exception as e:
        logger.error(f"Wissensdatenbank konnte nicht eingespielt werden: {e}",
                     exc_info=True)

    scheduler.add_job(run_collector, "interval", seconds=settings.interval_warnings,
                      args=["warnings", collect_official_warnings], id="warnings", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_weather,
                      args=["weather", collect_dwd_warnings], id="weather_warnings", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_weather,
                      args=["forecast", collect_dwd_forecast], id="weather_forecast", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_weather,
                      args=["radar", collect_radar_data], id="radar", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_weather,
                      args=["openmeteo", collect_openmeteo], id="openmeteo", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_water_normal,
                      args=["water", collect_water_levels], id="water", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_fire,
                      args=["fire", collect_fire_risk], id="fire", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_news,
                      args=["news", collect_news], id="news", replace_existing=True)
    # KI-Nachanalyse für Meldungen ohne ai_analysis (kleine Batches, CPU-schonend)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_social,
                      args=["social", collect_social], id="social", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_traffic,
                      args=["traffic", collect_traffic], id="traffic", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_traffic,
                      args=["nrw_traffic", collect_nrw_traffic], id="nrw_traffic", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_earthquake,
                      args=["earthquakes", collect_earthquakes], id="earthquakes", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_radiation,
                      args=["radiation", collect_radiation], id="radiation", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_icu,
                      args=["icu", collect_icu_capacity], id="icu", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_grid,
                      args=["grid", collect_grid_status], id="grid", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_power_outage,
                      args=["power_outage", collect_power_outages], id="power_outage",
                      replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_events,
                      args=["events", collect_events], id="events", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_shipping,
                      args=["shipping", collect_shipping_warnings], id="shipping", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_transit,
                      args=["transit", collect_transit_disruptions], id="transit", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_fuel,
                      args=["fuel", collect_fuel_prices], id="fuel", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_flood_warnings,
                      args=["flood_warnings", collect_flood_warnings], id="flood_warnings", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_drought,
                      args=["drought", collect_drought_data], id="drought", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_lightning,
                      args=["lightning", collect_lightning], id="lightning", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_gdacs,
                      args=["gdacs", collect_gdacs_alerts], id="gdacs", replace_existing=True)
    scheduler.add_job(run_collector, "interval", seconds=settings.interval_feuerwehr_bonn,
                      args=["feuerwehr_bonn", collect_feuerwehr_bonn], id="feuerwehr_bonn", replace_existing=True)

    scheduler.add_job(send_daily, "cron", hour=6, minute=0, id="daily_report", replace_existing=True)
    scheduler.add_job(recompute_learning, "cron", hour=3, minute=30,
                      id="calibration", replace_existing=True)
    scheduler.add_job(refresh_situation_report, "interval", minutes=20,
                      id="situation_report", replace_existing=True)
    # Wachsamkeit viertelstuendlich pruefen. Eine Grosslage beginnt und endet
    # zu festen Zeiten — feiner muss die Pruefung nicht sein.
    scheduler.add_job(wachsamkeit_anpassen, "interval", minutes=15,
                      id="wachsamkeit", replace_existing=True)

    scheduler.start()
    logger.info("Scheduler started with all collectors")

    # Beim Start sofort pruefen, statt eine Viertelstunde zu warten
    asyncio.create_task(wachsamkeit_anpassen())

    asyncio.create_task(run_collector("initial_warnings", collect_official_warnings))
    asyncio.create_task(run_collector("initial_weather", collect_dwd_warnings))
    asyncio.create_task(run_collector("initial_water", collect_water_levels))
    asyncio.create_task(run_collector("initial_outages", collect_power_outages))

    yield

    scheduler.shutdown()
    logger.info("Scheduler stopped")


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    lifespan=lifespan,
)

# CORS: nur die eigene Herkunft. Frueher allow_origins=["*"] zusammen mit
# allow_credentials=True — jede beliebige Webseite haette im Browser eines
# angemeldeten Nutzers Anfragen an dieses Backend stellen und die Antworten
# lesen koennen. Angemeldet wird per Bearer-Kopfzeile, Cookies braucht es
# nicht, also auch keine "credentials".
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_herkuenfte(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "If-None-Match",
                   "X-Webhook-Absender", "X-Signature"],
    expose_headers=["ETag"],
)

# Jede aendernde Aktion protokollieren (Audit C.9). Innen, damit der
# tatsaechliche Status der Antwort mitgeschrieben wird.
app.add_middleware(ZugriffsprotokollMiddleware)

# Datenvolumen sparen — die App laeuft auf Mobilfunk und fragt jede Minute elf
# Endpunkte ab. Einzelheiten in app/api/sparsam.py.
#
# Reihenfolge: Zuletzt hinzugefuegt heisst aussen. GZip muss aussen liegen,
# damit es die fertige Antwort komprimiert; die Kennung wird darunter auf dem
# UNKOMPRIMIERTEN Inhalt gebildet und bleibt dadurch stabil, egal ob der
# Abrufer Kompression beherrscht.
app.add_middleware(ETagMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=500, compresslevel=6)

# /metrics entfernt: Abnehmer war allein der Prometheus-Dienst fuer das leere
# fws-grafana, und beide sind weg. Das genutzte Grafana liest direkt aus der
# Datenbank. Ein Metrik-Endpunkt ohne Abnehmer ist nur Angriffsflaeche.

# Jede Route laeuft durch zugangspruefung. Welche Rolle sie braucht, steht
# zentral in app/api/zugang.py — nicht verteilt an jedem Endpunkt, wo es sich
# vergessen liesse.
_geprueft = [Depends(zugangspruefung)]
app.include_router(auth.router, dependencies=_geprueft)
app.include_router(dashboard.router, dependencies=_geprueft)
app.include_router(system.router, dependencies=_geprueft)
app.include_router(webhooks.router, dependencies=_geprueft)
app.include_router(analysis.router, dependencies=_geprueft)


# Frist fuer die Anmeldung am WebSocket im Pflichtmodus.
WS_ANMELDEFRIST_S = 10
# Schliesscode fuer "nicht angemeldet" (eigener Bereich 4000-4999).
WS_NICHT_ANGEMELDET = 4401


def _als_json(roh: str):
    try:
        wert = json.loads(roh)
    except (ValueError, TypeError):
        return None
    return wert if isinstance(wert, dict) else None


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """Lagemeldungen in Echtzeit.

    Angemeldet wird mit der ERSTEN Nachricht
        {"typ": "anmeldung", "token": "..."}
    und nicht ueber die Adresse: Adressen landen in den Protokollen von Nginx
    und Proxys, und mit ihnen das Token.

    Im Pflichtmodus kommt ein Client erst nach erfolgreicher Anmeldung in die
    Verteilerliste — vorher sieht er keine einzige Lagemeldung. In den
    Uebergangsmodi laeuft er ohne Anmeldung mit; schickt er aber ein Token,
    wird es geprueft, und ein ungueltiges trennt die Verbindung, damit die App
    merkt, dass sie neu gekoppelt werden muss.
    """
    await websocket.accept()
    zugang = ANONYM
    try:
        if wirksamer_modus() == "pflicht":
            try:
                roh = await asyncio.wait_for(websocket.receive_text(),
                                             timeout=WS_ANMELDEFRIST_S)
            except asyncio.TimeoutError:
                await websocket.close(code=WS_NICHT_ANGEMELDET)
                return
            zugang = await websocket_zugang(_als_json(roh))
            if zugang is None or zugang.art == "anonym":
                await websocket.close(code=WS_NICHT_ANGEMELDET)
                return
            await websocket.send_json({"typ": "angemeldet", "rolle": zugang.rolle})

        await ws_manager.aufnehmen(websocket, zugang)
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await ws_manager.send_personal(websocket, {"type": "pong"})
                continue
            nachricht = _als_json(data)
            if nachricht and (nachricht.get("typ") == "anmeldung"
                              or nachricht.get("type") == "auth"):
                neu = await websocket_zugang(nachricht)
                if neu is None:
                    await ws_manager.disconnect(websocket)
                    await websocket.close(code=WS_NICHT_ANGEMELDET)
                    return
                ws_manager.zugang_setzen(websocket, neu)
                await ws_manager.send_personal(
                    websocket, {"typ": "angemeldet", "rolle": neu.rolle})
    except WebSocketDisconnect:
        await ws_manager.disconnect(websocket)


STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@app.get("/")
async def root():
    index = STATIC_DIR / "index.html"
    if index.exists():
        return FileResponse(index)
    return {"name": settings.app_name, "version": settings.app_version, "status": "running"}


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
