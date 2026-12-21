FROM python:3.12-slim

# Kein git mehr: Das brauchte nur der eingebaute Auto-Updater, und der ist
# entfernt (B2). curl bleibt fuer den Health-Check.
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Der Code liegt IM Image. Frueher wurde das ganze Repo per ./:/app
# beschreibbar darueber gelegt — samt .env und docker-compose.yml. Eine Luecke
# im Backend haette damit in die Compose-Datei schreiben koennen, und
# fws-autoupdate fuehrt die mit Docker-Socket aus: root auf dem Server (B3).
COPY . /app/backend

# Eigener Benutzer ohne Anmelde-Shell. Der Container laeuft zusaetzlich mit
# schreibgeschuetztem Dateisystem (siehe docker-compose.yml), deshalb
# schreibt Python auch keinen Bytecode-Zwischenspeicher.
RUN useradd --system --uid 10010 --no-create-home --shell /usr/sbin/nologin fws \
    && chown -R root:root /app && chmod -R a-w /app

ENV PYTHONPATH=/app/backend \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER fws

EXPOSE 8000

WORKDIR /app/backend
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
