# Der Trainings-Container: das, was auf der Karte läuft.
#
# Ein eigenes Abbild und nicht das der Apps, aus einem einzigen Grund: torch
# mit CUDA wiegt mehrere Gigabyte. Der Webdienst braucht davon nichts und soll
# in Sekunden neu starten; dieses Abbild wird einmal gebaut und läuft dann
# monatelang. Verbunden sind beide nur über das Datenverzeichnis - der Läufer
# holt sich Aufträge aus `data/snapshots/` (siehe `wortlaut/laeufe.py`).
#
# Bauen und starten über die compose.yaml des Projekts:
#
#     docker compose --profile training up -d training
#
# Das Profil ist Absicht: Wer keine Karte hat, soll `docker compose up` nicht
# an einem Dienst scheitern sehen, den er nie benutzt.

# Dieselbe Grundlage wie das Abbild der Apps und nicht das naheliegende
# `pytorch/pytorch`: So läuft die geteilte Bibliothek `wortlaut` überall auf
# derselben Fassung von Python.
#
# CUDA kommt mit torch als Python-Rad, auf dem Wirt genügt der Treiber - ab 525,
# denn torch rechnet mit CUDA 12.
FROM python:3.12-slim

# ffmpeg braucht faster-whisper zum Einlesen der Testaufnahmen.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv/wortlaut

# Nur die Gruppe `training` aus pyproject.toml, in den Fassungen aus uv.lock. Die
# Gründe für Ober- und Untergrenzen stehen dort. `--only-group` lässt die
# Abhängigkeiten der Web-Apps weg (fastapi, uvicorn, anthropic), die hier nichts
# zu suchen haben.
#
# Die Mounts wie beim Abbild der Apps, mit demselben Radspeicher: Ändert sich eine
# Fassung, kommt das Übrige - samt den Gigabyte von torch - von der Platte und
# nicht aus dem Netz.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH
COPY pyproject.toml uv.lock ./
RUN --mount=from=astral/uv:0.11,source=/uv,target=/usr/local/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --only-group training

# CTranslate2 wandelt um und misst in diesem Abbild, oft in einem Prozess ohne
# torch - dann lädt ihm niemand cuBLAS vor. Die Räder liegen nicht dort, wo der
# Lader sucht.
ENV LD_LIBRARY_PATH=/opt/venv/lib/python3.12/site-packages/nvidia/cublas/lib

# Nur, was der Trainer wirklich braucht. Die Apps „hören" und „schreiben"
# liegen nicht in diesem Abbild - es gibt keinen Weg, auf dem dieser Container
# eine ihrer Anfragen beantwortete.
COPY packages/wortlaut ./packages/wortlaut
COPY apps/lernen ./apps/lernen

# Die geteilte Bibliothek und die App über den Suchpfad und nicht über eine
# Installation: Die zöge die Abhängigkeiten der Web-Apps mit herein.
ENV PYTHONPATH=/srv/wortlaut:/srv/wortlaut/packages/wortlaut/src

# Die Modelldateien landen in einem eigenen Ablagepfad und nicht im Abbild;
# ohne diesen Pfad lädt sie jeder Neustart des Containers erneut herunter -
# bei whisper-small knapp ein Gigabyte. Derselbe Pfad wie bei „hören", damit
# beide dieselbe Kopie benutzen und nicht jeder seine eigene lädt.
ENV HF_HOME=/srv/wortlaut/modellcache

CMD ["python", "-u", "-m", "apps.lernen.training.laeufer"]
