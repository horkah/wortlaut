# Alles, was man im Alltag braucht - mehr nicht.
#
#   make test                    Testlauf (Bibliothek und Apps)
#   make migrate                 Datenbanken anlegen bzw. fortschreiben
#                                (im Container: python scripts/migrate.py -
#                                 dort gibt es weder make noch uv)
#   make dev APP=hoeren          Backend und Vite parallel starten
#   make dev APP=schreiben       dasselbe für „schreiben" (Backend :8001, Vite :5174)
#   make dev APP=lernen          dasselbe für „lernen" (Backend :8002, Vite :5175)
#   make trainer                 den Läufer auf dieser Maschine starten
#                                (im Betrieb ein eigener Container, siehe
#                                 apps/lernen/training/)
#   make train SPEAKER=spr_… RECIPE=whisper_lora [MODELL=large-v3]
#                                einen Lauf beauftragen und ihm zusehen;
#                                gerechnet wird im Läufer
#   make release JOB=job_…       seinen Stand für „schreiben" freigeben
#   make rerun JOB=job_…         einen Lauf ohne Läufer hier rechnen
#   make backend APP=hoeren      nur das Backend
#   make frontend APP=hoeren     nur Vite
#   make install APP=hoeren      Frontend-Abhängigkeiten installieren

APP ?= hoeren
# Worauf `make train` trainiert - das größte Modell, das mit LoRA auf die
# 11-GB-Karte passt. Welche Methode geht, prüft der Auftrag an der Karte.
MODELL ?= large-v3

# Je App ein eigener Port, damit beide gleichzeitig laufen können; die
# Vite-Konfiguration von „schreiben" leitet /api genau dorthin.
PORT ?= $(if $(filter schreiben,$(APP)),8001,$(if $(filter lernen,$(APP)),8002,8000))

FRONTEND     = apps/$(APP)/frontend
NODE_MODULES = $(FRONTEND)/node_modules

.PHONY: test dev backend frontend install migrate trainer train batch rerun release

test:
	uv run pytest

dev:
	@$(MAKE) -j2 backend frontend APP=$(APP) PORT=$(PORT)

backend:
	uv run uvicorn apps.$(APP).backend.main:app --reload --port $(PORT)

frontend: $(NODE_MODULES)
	cd $(FRONTEND) && npm run dev

install: $(NODE_MODULES)

# Ohne node_modules sucht „npm run dev" das Kommando vite über $$PATH und
# findet auf Debian/Ubuntu womöglich den gleichnamigen Trace-Viewer statt
# des Dev-Servers (siehe docs/betrieb.md). Darum hier erzwungen - „npm ci"
# statt „npm install", weil package-lock.json bewusst im Git liegt.
$(NODE_MODULES): $(FRONTEND)/package-lock.json
	cd $(FRONTEND) && npm ci
	@touch $@

migrate:
	uv run python scripts/migrate.py

# Der Läufer ohne Container - für die Entwicklung auf einer Maschine mit
# Karte. Er braucht torch, transformers und peft; die stecken nicht in den
# Abhängigkeiten dieses Projekts, sondern im Abbild unter
# apps/lernen/training/. Wer hier trainieren will, installiert sie einmal von
# Hand (siehe docs/betrieb.md).
trainer:
	uv run python -m apps.lernen.training.laeufer

# Einen Lauf beauftragen - dieselbe Prüfung wie in der Oberfläche - und
# Zustand und Protokoll mitlesen, bis er endet. Gerechnet wird im Läufer
# (Trainings-Container oder `make trainer`), nicht hier. Im Betrieb:
#   docker compose exec wortlaut python scripts/trainieren.py <sprecher> <rezept> …
# ACHSEN ändert Vorgaben des Auftrags, etwa ACHSEN="dauer=geduldig auswahl=kern".
train:
	@test -n "$(SPEAKER)" -a -n "$(RECIPE)" || (echo "Aufruf: make train SPEAKER=spr_… RECIPE=whisper_lora [MODELL=large-v3]" && exit 1)
	uv run python scripts/trainieren.py $(SPEAKER) $(RECIPE) --grundmodell $(MODELL) $(ACHSEN)

# Die beste Strategie und die nächstbesten nacheinander beauftragen, nach der
# Trainingsgeschichte dieses Sprechers, mit GESAMT=1 nach der aller. GRUNDMODELLE="medium large-v3"
# lässt die übrigen aus, GLEICH_OFT=1 verteilt die Folge gleichmäßig auf sie. ZEIGEN=1 beauftragt nichts.
batch:
	@test -n "$(SPEAKER)" || (echo "Aufruf: make batch SPEAKER=spr_… [FOLGE=5] [BESTE_MAL=2] [FOLGE_MAL=1] [GESAMT=1] [GRUNDMODELLE=\"medium large-v3\"] [GLEICH_OFT=1] [ZEIGEN=1]" && exit 1)
	uv run python scripts/batch.py $(SPEAKER) $(if $(FOLGE),--folge $(FOLGE)) $(if $(BESTE_MAL),--beste-mal $(BESTE_MAL)) $(if $(FOLGE_MAL),--folge-mal $(FOLGE_MAL)) $(if $(GESAMT),--gesamtwissen) $(if $(GRUNDMODELLE),--grundmodelle $(GRUNDMODELLE)) $(if $(GLEICH_OFT),--gleich-oft) $(if $(ZEIGEN),--zeigen)

# Den Stand eines fertigen Laufs freigeben - wie der Knopf unter „Modelle".
release:
	@test -n "$(JOB)" || (echo "Aufruf: make release JOB=job_01J8…" && exit 1)
	uv run python scripts/freigeben.py $(JOB)

# Ein Lauf ohne Läufer, hier und sofort - zum Nachsehen, woran ein
# gescheiterter Auftrag gescheitert ist.
rerun:
	@test -n "$(JOB)" || (echo "Aufruf: make rerun JOB=job_01J8…" && exit 1)
	uv run python -m apps.lernen.training.finetune data/snapshots/$(JOB)
