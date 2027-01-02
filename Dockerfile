# Ein Abbild für die ganze App: „hören" auf der Wurzel, „lernen" unter /lernen,
# „schreiben" unter /schreiben, alle drei hinter einem uvicorn (siehe
# apps/gesamt.py).
#
# Die Dockerfiles unter apps/ sind der Weg, die Apps getrennt zu betreiben.
# Dieses hier ist der Weg für einen einzelnen Wirt: ein Abbild, ein Port, eine
# Regel im Reverse Proxy.
#
# Was hier **nicht** drin ist: torch und alles, was ein Feintuning braucht.
# „lernen" liefert hier nur seine Oberfläche aus und legt Aufträge an;
# trainiert wird im Abbild unter apps/lernen/training/, das eine Karte verlangt.
#
# Was hier **wohl** drin ist: cuBLAS. Diktieren und Auswertung nehmen die Karte,
# wenn eine da ist (`wortlaut/rechenwerk.py`) - vier Sekunden gegen eine
# Viertelsekunde je Aufnahme. Der größte Brocken im Abbild, geladen erst beim
# ersten Erkennen.

# ── Stufe 1: die drei Frontends, jede App für sich ──────────────────────────
#
# Je App eine Stufe: Eine Änderung in einer App baut nur sie, und BuildKit
# baut die Stufen gleichzeitig. `packages/ui` und `assets` stehen in jeder -
# sie gehen in alle Bündel ein -, aber **unter** `npm ci`, damit eine
# geänderte Svelte-Datei die Installation nicht verwirft.
#
# `npm ci` statt `npm install`: baut genau das, was in package-lock.json steht.
# Der Mount ist der Paketspeicher von npm, außerhalb des Abbilds; je App ein
# eigener (`id=`), weil die Stufen gleichzeitig laufen.
FROM node:24-slim AS frontendgrund
WORKDIR /bau

FROM frontendgrund AS frontend-hoeren
COPY apps/hoeren/frontend/package*.json ./apps/hoeren/frontend/
RUN --mount=type=cache,target=/root/.npm,id=npm-hoeren \
    cd apps/hoeren/frontend && npm ci
COPY packages/ui ./packages/ui
COPY assets ./assets
COPY apps/hoeren/frontend ./apps/hoeren/frontend
RUN cd apps/hoeren/frontend && npm run build

FROM frontendgrund AS frontend-lernen
COPY apps/lernen/frontend/package*.json ./apps/lernen/frontend/
RUN --mount=type=cache,target=/root/.npm,id=npm-lernen \
    cd apps/lernen/frontend && npm ci
COPY packages/ui ./packages/ui
COPY assets ./assets
COPY apps/lernen/frontend ./apps/lernen/frontend
RUN cd apps/lernen/frontend && npm run build

FROM frontendgrund AS frontend-schreiben
COPY apps/schreiben/frontend/package*.json ./apps/schreiben/frontend/
RUN --mount=type=cache,target=/root/.npm,id=npm-schreiben \
    cd apps/schreiben/frontend && npm ci
COPY packages/ui ./packages/ui
COPY assets ./assets
COPY apps/schreiben/frontend ./apps/schreiben/frontend
RUN cd apps/schreiben/frontend && npm run build

# ── Stufe 2: Python und Auslieferung ────────────────────────────────────────
FROM python:3.12-slim

# Zwei Systemabhängigkeiten, und beide aus demselben Grund: Was der Mensch
# hereingibt, ist kein Text.
#
# `ffmpeg`, weil Browser kein WAV liefern.
#
# `tesseract-ocr`, weil eine Vorlage auch ein Foto sein darf - ein
# Zeitungsausschnitt, eine Buchseite, ein Brief (`wortlaut/text/ocr.py`). Das
# ist der Weg, der ohne Tastatur auskommt, und er läuft hier und nicht bei
# einem Dienst: Ein fotografierter Brief ist womöglich das Persönlichste, was
# diese App je zu sehen bekommt (`docs/datenschutz.md`).
#
# Die Sprachdateien einzeln, nicht `tesseract-ocr-all`: Zwei wiegen wenige
# Megabyte, alle zusammen über ein Gigabyte. Wer eine dritte Sprache führt,
# trägt sie hier nach - dieselbe Liste wie in `sprachen.UNTERSTUETZT`.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ffmpeg tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Tesseract mit **einem** Rechenfaden - und warum das schneller ist.
#
# Ein Bild wird mehrfach gelesen, je Fassung und Seitenart einmal
# (`wortlaut/text/ocr.py`). Nebeneinander gelesen ist das ohne Grenze langsamer
# als nacheinander - gemessen an vier Durchgängen 8,3 gegen 5,7 Sekunden -,
# denn jede Ausführung greift über OpenMP nach allen Kernen, und sie nehmen
# sie einander weg. Mit `OMP_THREAD_LIMIT=1` je Ausführung: **1,6 Sekunden**,
# bei Zeichen für Zeichen demselben Ergebnis.
#
# Warum ein Hüllskript und keine Umgebungsvariable des Containers: Die Grenze
# gilt für OpenMP überhaupt, und in diesem Abbild rechnet auch Whisper. Ob ihm
# das schadet, ließ sich auf einem Wirt, der nebenher trainiert, nicht sauber
# messen (14 bis 22 Sekunden für dieselbe Aufnahme). Eine Grenze, die man nicht
# freisprechen kann, gehört nicht in die Umgebung aller, sondern an den einen
# Aufruf, um den es geht.
RUN printf '#!/bin/sh\n# Siehe Dockerfile: ein Faden je Aufruf, dafür mehrere Aufrufe zugleich.\nOMP_THREAD_LIMIT=1 exec /usr/bin/tesseract "$@"\n' \
      > /usr/local/bin/tesseract-einfaedig \
    && chmod +x /usr/local/bin/tesseract-einfaedig

WORKDIR /srv/wortlaut

# Erst die Abhängigkeiten, dann der Code: Diese Schicht hängt allein an den
# beiden Dateien, in denen die Abhängigkeiten stehen. Ein geändertes Wort in
# Frontend oder `wortlaut/` holt sie nicht neu.
#
# `uv sync --locked` nimmt genau die Fassungen aus `uv.lock` - dieselben wie in
# der Entwicklung und im Trainer - und bricht ab, wenn die Datei nicht zu
# pyproject.toml passt. Ohne `--locked` bekäme jeder Bau, was gerade neu ist.
#
# Die Extras (siehe pyproject.toml): `asr` und `gpu` sind in diesem Abbild
# Pflicht, „schreiben" läuft hier mit, und die Auswertung von „hören" ebenso.
# Piper (`vorlesen`) ist es nicht - ohne liest der Browser vor -, wiegt aber
# wenige Megabyte und teilt sich onnxruntime mit faster-whisper. Die Stimmen
# liegen ohnehin außerhalb des Abbilds (`scripts/vorlesen.py`).
#
# Zwei Mounts, beide nicht Teil des Abbilds: uv selbst, das im Betrieb niemand
# braucht, und sein Radspeicher - bei einer neuen Abhängigkeit kommt alles Übrige
# von der Platte statt aus dem Netz. Er liegt auf einem anderen Dateisystem,
# deshalb `copy`. Eine `# syntax=`-Zeile brauchen sie nicht, der eingebaute
# Übersetzer von BuildKit kennt sie.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN --mount=from=astral/uv:0.11,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-install-project \
       --extra asr --extra gpu --extra vorlesen --extra ocr

# Dann die geteilte Bibliothek. Nur `packages/wortlaut` und nicht `packages/`:
# Daneben liegt `packages/ui`, und das ist Frontend - eine geänderte
# Svelte-Datei hat keinen Grund, hier eine Schicht zu verwerfen.
COPY README.md LICENSE ./
COPY packages/wortlaut ./packages/wortlaut
RUN --mount=from=astral/uv:0.11,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-default-groups --no-editable \
       --extra asr --extra gpu --extra vorlesen --extra ocr

# Wo CTranslate2 cuBLAS findet. Es kommt als Python-Rad und landet deshalb nicht
# in /usr/lib, wo der Lader von sich aus sucht - ohne diese Zeile rechnet alles
# stillschweigend auf dem Prozessor weiter.
ENV LD_LIBRARY_PATH=/opt/venv/lib/python3.12/site-packages/nvidia/cublas/lib

COPY apps/gesamt.py ./apps/gesamt.py
COPY apps/hoeren ./apps/hoeren
COPY apps/lernen ./apps/lernen
COPY apps/schreiben ./apps/schreiben
COPY scripts ./scripts

COPY --from=frontend-hoeren /bau/apps/hoeren/frontend/dist ./apps/hoeren/frontend/dist
COPY --from=frontend-lernen /bau/apps/lernen/frontend/dist ./apps/lernen/frontend/dist
COPY --from=frontend-schreiben /bau/apps/schreiben/frontend/dist ./apps/schreiben/frontend/dist

# Wann dieses Abbild entstanden ist.
#
# Hier unten und nicht nur im Bündel (`packages/ui/bau.ts`): Bei einer reinen
# Backend-Änderung kämen die Frontend-Stufen samt altem Datum aus dem
# Zwischenspeicher. Unter allen `COPY` entsteht die Zeile neu, sobald sich am
# ausgelieferten Stand irgendetwas ändert.
RUN date -u +%Y-%m-%dT%H:%M:%SZ > /srv/wortlaut/STAND

# Die Grundmodelle landen in einem eigenen Ablagepfad und nicht im Abbild;
# ohne diesen Pfad lädt sie jeder Neustart des Containers erneut herunter.
# Getrennt vom Datenverzeichnis, weil sie das Gegenteil der Daten sind: von
# Hugging Face jederzeit neu zu holen und mehrere Gigabyte schwer. Wohin auf
# dem Wirt, entscheidet die compose.yaml.
ENV HF_HOME=/srv/wortlaut/modellcache

EXPOSE 8000
CMD ["uvicorn", "apps.gesamt:app", "--host", "0.0.0.0", "--port", "8000"]
