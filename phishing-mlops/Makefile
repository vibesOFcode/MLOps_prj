# Usage : make help
# Commande unique (de zéro à l'API servie + monitoring) :   make install && make pipeline && make up
PY ?= .venv/bin/python
DVC ?= .venv/bin/dvc
API ?= http://localhost:8000
STAGES = ingest clean split features train evaluate validate quality_gate drift_reference drift_check
export MLFLOW_DISABLE_AGENT_HINT=1

.PHONY: help install test lint repro gate gate-strict register promote promote-dry drift ablation mlflow-ui all \
        pipeline registry-status test-api export-model serve up down logs reload challenger-fail challenger-reject manual-promote rollback \
        scenario-stable scenario-degraded scenario-invalid feedback-report demo evidence

help:
	@echo "--- Données, modèle, gate, registre ---"
	@echo "install            crée .venv (Python 3.12) et installe les dépendances"
	@echo "test               lance pytest (unitaires + contrat d'API)"
	@echo "lint               vérifie le style du code avec ruff (pip install ruff)"
	@echo "repro              pipeline DVC : données -> features -> entraînement -> validation -> gate -> dérive"
	@echo "gate-strict        rejoue le Quality Gate, code retour 1 si FAIL (CI)"
	@echo "register           enregistre le candidat dans MLflow (si gate = PASS), alias 'candidate'"
	@echo "promote-dry        décision champion/challenger sans rien modifier"
	@echo "promote            applique la promotion (alias 'champion', ancien -> 'previous')"
	@echo "drift              contrôle de dérive hors-ligne sur CURRENT=data/features/test.csv"
	@echo "mlflow-ui          interface MLflow sur http://127.0.0.1:5000"
	@echo "--- Serving, CI, monitoring, cycle de vie ---"
	@echo "pipeline           repro + register + promote + export-model (commande unique, idempotente)"
	@echo "registry-status    versions, alias et gate du registre MLflow"
	@echo "export-model       exporte models:/phishing-url-detector@champion -> serving_model/"
	@echo "serve              API locale sans Docker (uvicorn, port 8000)"
	@echo "up / down / logs   docker compose : API :8000, Prometheus :9090, Grafana :3000"
	@echo "test-api           teste les 25 cas de toutes les routes de l'API en marche"
	@echo "reload             POST /admin/reload (recharge le bundle sans redémarrer)"
	@echo "scenario-stable    trafic nominal + feedback       | scenario-degraded : trafic dérivé + feedback"
	@echo "scenario-invalid   rafale d'entrées invalides (422)| feedback-report   : analyse du feedback -> décision"
	@echo "challenger-fail    challenger LR -> Quality Gate FAIL (non enregistré)"
	@echo "challenger-reject  challenger RF léger -> gate PASS mais promotion REJECT"
	@echo "manual-promote     dérogation : promeut VERSION=<n> (tracée) -> prépare le rollback"
	@echo "rollback           champion <- previous, export du bundle, rechargement de l'API"
	@echo "demo               démonstration complète (scripts/demo.sh)"

install:
	uv venv --python 3.12 .venv || python3.12 -m venv .venv
	uv pip install --python $(PY) -r requirements.txt -r requirements-serving.txt httpx || $(PY) -m pip install -r requirements.txt -r requirements-serving.txt httpx

test:
	$(PY) -m pytest -q

lint:
	$(PY) -m ruff check .

# Étapes lancées une par une : contourne un faux « output is busy » du verrou DVC 3.67 lors d'un `dvc repro` global.
repro:
	@for s in $(STAGES); do $(DVC) repro --single-item $$s || exit 1; done

gate-strict:
	$(PY) -m mlops.quality_gate.gate --strict

register:
	$(PY) -m mlops.registry.register

promote-dry:
	$(PY) -m mlops.registry.promote

promote:
	$(PY) -m mlops.registry.promote --apply

CURRENT ?= data/features/test.csv
drift:
	$(PY) -m mlops.drift.drift check --current $(CURRENT)

ablation:
	$(PY) -m src.evaluation.ablation

mlflow-ui:
	.venv/bin/mlflow ui --backend-store-uri sqlite:///mlflow.db

all: test repro register promote

# ------------------------------------------- Serving, monitoring, cycle de vie --
pipeline: repro
	$(PY) -m mlops.quality_gate.gate --strict
	@if $(PY) -m mlops.registry.status --has-champion; then \
	  echo "champion déjà en place : pas de nouvel enregistrement (make register / promote pour le faire explicitement)"; \
	else $(MAKE) register promote; fi
	$(MAKE) export-model

registry-status:
	$(PY) -m mlops.registry.status

export-model:
	$(PY) -m serving.bundle export

serve:
	$(PY) -m uvicorn serving.app:app --host 0.0.0.0 --port 8000

up:
	mkdir -p runtime
	HOST_UID=$$(id -u) HOST_GID=$$(id -g) docker compose up -d --build
	@echo "API $(API)/docs · Prometheus http://localhost:9090/alerts · Grafana http://localhost:3000"

down:
	docker compose down

logs:
	docker compose logs -f api

test-api:
	API=$(API) bash scripts/test_api_live.sh

reload:
	curl -s -X POST -H "X-Admin-Token: $${ADMIN_TOKEN:-}" $(API)/admin/reload; echo

scenario-stable:
	$(PY) scripts/simulate_traffic.py --api $(API) --scenario stable --n 600

scenario-degraded:
	$(PY) scripts/simulate_traffic.py --api $(API) --scenario degraded --n 600

scenario-invalid:
	$(PY) scripts/simulate_traffic.py --api $(API) --scenario invalid --n 70

TAG ?=
feedback-report:
	$(PY) -m mlops.feedback.analyze $(if $(TAG),--tag $(TAG)) $(if $(SINCE),--since $(SINCE))

challenger-fail:
	-$(PY) -m mlops.lifecycle.challenger --name lr_baseline --model-type logistic_regression

challenger-reject:
	$(PY) -m mlops.lifecycle.challenger --name rf_light --set n_estimators=60 --set max_depth=16 --apply

VERSION ?=
REASON ?= dérogation : FPR plus faible demandé par le métier (exercice de réversibilité)
manual-promote:
	$(PY) -m mlops.registry.manual_promote --version $(VERSION) --reason "$(REASON)"
	$(MAKE) export-model reload

ROLLBACK_REASON ?= incident : dégradation constatée après promotion
rollback:
	$(PY) -m mlops.registry.rollback --reason "$(ROLLBACK_REASON)"
	$(MAKE) export-model reload

demo:
	bash scripts/demo.sh

evidence:
	$(PY) scripts/check_evidence.py
