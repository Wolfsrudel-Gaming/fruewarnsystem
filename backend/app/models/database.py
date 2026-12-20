from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

engine = create_async_engine(settings.database_url, echo=settings.debug)
async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncSession:
    async with async_session() as session:
        yield session


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


# --- Schutz gegen ein stilles Collector-Sterben -----------------------------
#
# Am 25.11.2026 kam im Pegel-Collector ein Hilfsfeld "kennwerte" in das Dict,
# das an WaterLevel(**data) geht. Es ist keine Spalte — also brach
# collect_water_levels bei JEDEM Lauf mit TypeError ab. Gemerkt hat das
# niemand: Der Fehler lag nicht beim Abrufen, sondern beim Schreiben, und
# source_health misst nur den Abruf. Fast einen Monat lang wurden keine
# Pegelstaende gespeichert.
#
# Zwanzig Collectors bauen ihre Eintraege nach demselben Muster
# Modell(**data). Ein einziges zusaetzliches Feld legt jeden davon still.
# Deshalb hier ein Filter: Unbekannte Felder werden verworfen, aber laut.
#
# Verworfen statt abgebrochen, weil ein Warnsystem mit einer Protokollwarnung
# weiterlaufen soll statt auszufallen. LAUT, damit ein Tippfehler im
# Spaltennamen nicht unbemerkt bleibt — genau das waere sonst der neue stille
# Fehler.

def nur_spalten(modell, daten: dict) -> dict:
    """Nur die Felder behalten, die das Modell als Spalten kennt."""
    import logging

    spalten = {c.name for c in modell.__table__.columns}
    fremd = set(daten) - spalten
    if fremd:
        logging.getLogger(__name__).warning(
            "%s: unbekannte Felder verworfen: %s — gehoeren sie in raw_data "
            "oder fehlt eine Spalte?",
            modell.__name__, ", ".join(sorted(fremd)),
        )
    return {k: v for k, v in daten.items() if k in spalten}
