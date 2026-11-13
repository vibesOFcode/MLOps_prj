# Usage : make help
PY ?= python
.PHONY: help install test repro gate gate-strict register promote promote-dry drift ablation mlflow-ui all

help:
	@echo "install       installe les dépendances (uv ou pip)"
	@echo "test          lance pytest"
	@echo "repro         pipeline DVC : données -> features -> entraînement -> validation -> gate -> dérive"
	@echo "gate-strict   rejoue le Quality Gate, code retour 1 si FAIL (CI)"
	@echo "register      enregistre le candidat dans MLflow (si gate = PASS), alias 'candidate'"
	@echo "promote-dry   décision champion/challenger sans rien modifier"
	@echo "promote       applique la promotion (alias 'champion', ancien -> 'previous')"
	@echo "drift         contrôle de dérive sur CURRENT=data/features/test.csv"
	@echo "ablation      ablation des artefacts https/www/chemin (hors DVC)"
	@echo "mlflow-ui     interface MLflow sur http://127.0.0.1:5000"

install:
	pip install -r requirements.txt

test:
	$(PY) -m pytest -q

repro:
	dvc repro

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
	mlflow ui --backend-store-uri sqlite:///mlflow.db

all: test repro register promote
