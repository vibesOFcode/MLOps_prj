# Détection d'URL de phishing — Membre A : ML & Model Lifecycle

Pipeline reproductible (DVC + MLflow) : dataset PhiUSIIL → nettoyage → split sans fuite → caractéristiques → Logistic Regression vs Random Forest →
validation → **Quality Gate** → registre → champion/challenger → dérive et réentraînement.

## Démarrage
```bash
make install
PHISHING_LOCAL_CSV=/chemin/PhiUSIIL_Phishing_URL_Dataset.csv dvc repro   # ou sans variable : téléchargement depuis l'UCI
make test            # 65 tests pytest
make register        # enregistre le candidat si le gate = PASS (alias candidate)
make promote         # champion/challenger puis alias champion
make mlflow-ui
```
Reproduction hors-ligne : seul le fichier CSV est nécessaire. Sans `git init` préalable, le tag `git_commit` vaut `unknown`.

## Résultats (jeu de test, classe positive = phishing, seuil 0,5)
| Modèle | F1 | Rappel | Précision | FPR | ROC-AUC | PR-AUC |
|---|---|---|---|---|---|---|
| Logistic Regression | 0,825 | 0,747 | 0,921 | 0,048 | 0,903 | 0,916 |
| **Random Forest (candidat)** | **0,845** | **0,771** | **0,936** | **0,040** | **0,908** | **0,922** |

Candidat choisi sur la **validation** (PR-AUC), test utilisé une seule fois. **Quality Gate : PASS** (27 contrôles bloquants OK, **1 avertissement** : sensibilité au chemin des URL, voir ci-dessous). Détail : `reports/quality_gate/validation_report.md`.

> ⚠️ **À lire avant d'utiliser ces chiffres** : dans PhiUSIIL, 100 % des URL légitimes sont en `https://www.` et sont des pages d'accueil (aucun chemin).
> Avec ces indices, le F1 monte à 0,9975 (faux espoir). Ils sont retirés ici, d'où 0,845 ; mais le modèle exploite encore « chemin ⇒ phishing »
> (94 % des URL légitimes basculent en phishing si on ajoute `/index.html`). Voir `docs/LIMITATIONS.md` et `reports/model_evaluation/ablation_shortcuts.md`.

## Arborescence (livrables)
```
src/{data,features,training,evaluation,validation}/   mlops/{quality_gate,registry,drift}/
dvc.yaml  dvc.lock  params.yaml                       reports/{data_quality,model_evaluation,quality_gate,drift}/
tests/ (65 tests)  docs/ (DATA_CARD, LIMITATIONS, PROMOTION_POLICY)  Makefile
```

## Correspondance avec la répartition des tâches
| Tâche | Où |
|---|---|
| Télécharger / provenance / licence | `src/data/download.py`, `docs/DATA_CARD.md`, `reports/data_quality/provenance.json` |
| Pipeline DVC | `dvc.yaml`, `dvc.lock`, `params.yaml` |
| Nettoyage, split | `src/data/clean.py`, `src/data/split.py` |
| Caractéristiques | `src/features/` |
| LR, RF, comparaison, MLflow | `src/training/`, `src/evaluation/`, `reports/model_evaluation/` |
| Tests pytest (features, données, gate, promotion, dérive) | `tests/` |
| Seuils, règles PASS/FAIL, rapport | `mlops/quality_gate/` (`thresholds.yaml`, `gate.py`), `reports/quality_gate/validation_report.md` |
| Enregistrer le candidat | `mlops/registry/register.py` |
| Champion/challenger, politique de promotion | `mlops/registry/promote.py`, `promotion_policy.yaml`, `docs/PROMOTION_POLICY.md` |
| Dérive, critères de réentraînement | `mlops/drift/` (`drift.py`, `retraining_policy.yaml`) |
| Limites | `docs/LIMITATIONS.md` |

## Contrat d'interface avec le membre B (serving / CI / monitoring)
- **Modèle** : `models:/phishing-url-detector@champion` (MLflow Registry, backend SQLite `mlflow.db`, ou `MLFLOW_TRACKING_URI`). Pipeline sklearn ;
  `predict_proba(X)[:, 1]` = **probabilité de phishing** ; seuil de décision 0,5.
- **Entrée** : `from src.features.url_features import extract_features_df` ; `X = extract_features_df([url])` (34 colonnes dans l'ordre de `FEATURE_NAMES`, version `FEATURE_VERSION`).
  Ne pas réimplémenter l'extraction côté API. Schéma ou version modifiés ⇒ le gate échoue.
- **`/model-info`** : `version` = version du registre ; `run_id` = tag `source_run_id` ; hash des données = tag `data_sha256` ;
  quality gate = tag `quality_gate` (+ `gate_warnings`) ou `reports/quality_gate/quality_gate.json`.
- **CI** : `python -m mlops.quality_gate.gate --strict` (code retour 1 si FAIL) ; `pytest` ; `dvc repro`.
- **Monitoring** : profil de référence `mlops/drift/reference_profile.json` ; fonctions `compute_drift` et `evaluate_retraining` dans `mlops/drift/drift.py`.
- **Retour arrière** : alias `previous` (voir `docs/PROMOTION_POLICY.md`).
