# Zwei Stufen: Frontend bauen, dann in das Python-Abbild legen.
FROM node:24-slim AS frontend
WORKDIR /bau
COPY apps/hoeren/frontend/package*.json ./apps/hoeren/frontend/
# `npm ci` statt `npm install`: baut genau das, was in package-lock.json steht.
RUN --mount=type=cache,target=/root/.npm,id=npm-hoeren \
    cd apps/hoeren/frontend && npm ci
COPY packages/ui ./packages/ui
# Die Kopfzeile bindet das Zeichen als Quelltext ein
# (packages/ui/Kopfleiste.svelte) - ohne assets/ bricht der Bau ab.
COPY assets ./assets
COPY apps/hoeren/frontend ./apps/hoeren/frontend
RUN cd apps/hoeren/frontend && npm run build

FROM python:3.12-slim
# ffmpeg ist die einzige Systemabhängigkeit: Browser liefern kein WAV.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/wortlaut
# Abhängigkeiten in den Fassungen aus uv.lock, in einer eigenen Schicht vor dem
# Code - wie im Dockerfile an der Wurzel.
# `asr` ist faster-whisper (siehe pyproject.toml) - für die Auswertung
# (`services/auswertung.py`).
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN --mount=from=astral/uv:0.11,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-install-project --extra asr
COPY README.md LICENSE ./
COPY packages/wortlaut ./packages/wortlaut
RUN --mount=from=astral/uv:0.11,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-editable --extra asr
COPY apps/hoeren ./apps/hoeren

COPY --from=frontend /bau/apps/hoeren/frontend/dist ./apps/hoeren/frontend/dist

EXPOSE 8000
CMD ["uvicorn", "apps.hoeren.backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
