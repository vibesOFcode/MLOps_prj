# Détection d'URL de phishing : chaîne MLOps traçable

**Décision prédictive** : pour chaque URL vue par la passerelle web ou la messagerie, faut-il l'**alerter ou la bloquer comme phishing** ?
**Bénéficiaire** : l'équipe SOC, qui reçoit une alerte priorisée par la probabilité, et le filtrage web. Les analystes renvoient la vraie étiquette (`/feedback`).
**Modèle** : un Random Forest sur 34 caractéristiques lexicales de l'URL (aucun téléchargement de page), choisi contre une régression logistique.

Pipeline : données UCI (DVC) → nettoyage → split sans fuite → caractéristiques → entraînement (MLflow) → validation → **Quality Gate** →
**registre** → champion/challenger → **bundle de serving** → **API FastAPI (Docker)** → **Prometheus / Grafana** → **feedback** → décision de réentraînement / **rollback**.

Rapport final : [`docs/RAPPORT_FINAL.md`](docs/RAPPORT_FINAL.md) · Dossier de preuves : [`docs/EVIDENCE.md`](docs/EVIDENCE.md) · Soutenance : [`docs/SOUTENANCE.md`](docs/SOUTENANCE.md)

## Démarrage

Prérequis : Python 3.12 (ou `uv`), Docker et Docker Compose, `make`. Environ 1 Go de disque, 5 à 10 minutes en tout.

```bash
cd phishing-mlops
make install     # .venv Python 3.12 + dépendances
make pipeline    # COMMANDE UNIQUE : DVC (téléchargement UCI -> ... -> gate --strict) + registre + promotion + export du bundle
make up          # API :8000 (/docs) · Prometheus :9090 (/alerts) · Grafana :3000
make demo        # démonstration complète : nominal, entrée invalide, stable, dégradé, gate FAIL, non-promotion, rollback
make test        # 88 tests pytest
```
Hors ligne : `PHISHING_LOCAL_CSV=/chemin/PhiUSIIL_Phishing_URL_Dataset.csv make pipeline`. Sans Docker : `make serve`.

## Résultats (jeu de test figé, classe positive = phishing, seuil 0,5)
| Modèle | F1 | Rappel | Précision | FPR | ROC-AUC | PR-AUC | Décision |
|---|---|---|---|---|---|---|---|
| Logistic Regression | 0,825 | 0,747 | 0,921 | 0,048 | 0,903 | 0,916 | gate **FAIL** (rappel < 0,75) |
| **Random Forest v1 (champion)** | **0,845** | **0,771** | **0,936** | **0,040** | **0,908** | **0,922** | gate **PASS**, promu |
| Random Forest léger v2 (challenger) | 0,846 | 0,768 | 0,941 | 0,036 | 0,911 | 0,924 | gate PASS, **REJECT** (ΔF1 +0,0006 < +0,005) |

Le candidat est choisi sur la validation ; le test sert une seule fois par décision. Une ré-exécution complète (`make pipeline`) redonne exactement les mêmes métriques
(même SHA-256 des données, graine 42) : voir [`docs/EVIDENCE.md`](docs/EVIDENCE.md) §2.

> ⚠️ **Limite principale** : dans PhiUSIIL, 100 % des URL légitimes sont des pages d'accueil en `https://www.`. Le modèle a appris « chemin ⇒ phishing »
> (94 % des URL légitimes basculent en phishing si on leur ajoute `/index.html`). Le scénario de monitoring **dégradé** reproduit ce risque en production :
> la dérive est détectée et le FPR en ligne atteint 1,0. Voir [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

## Arborescence
```
phishing-mlops/
├── params.yaml  dvc.yaml  dvc.lock      paramètres et pipeline DVC (empreintes de chaque étape)
├── src/                                  [A] code ML : data/ features/ training/ evaluation/ validation/
├── mlops/
│   ├── quality_gate/                     [A] seuils (thresholds.yaml) + gate.py (PASS/FAIL)
│   ├── registry/                         [A] register.py, promote.py (champion/challenger) · [B] rollback.py, manual_promote.py
│   ├── drift/                            [A] PSI/KS + retraining_policy.yaml
│   ├── lifecycle/                        [B] challenger.py (nouveau modèle -> gate -> registre -> décision), decision_log.py
│   └── feedback/                         [B] analyze.py : feedback -> performance réelle -> décision + file de revue
├── serving/                              [B] app.py (FastAPI), bundle.py (export du registre), monitoring.py (Prometheus), store.py (SQLite)
├── monitoring/                           [B] prometheus.yml, alert_rules.yml, dashboard Grafana provisionné
├── scripts/                              [B] simulate_traffic.py (scénarios), demo.sh (soutenance), check_evidence.py
├── tests/                                [A] 65 tests ML/gate/promotion/dérive · [B] 23 tests API/rollback/feedback
├── reports/                              preuves versionnées : data_quality/ model_evaluation/ quality_gate/ drift/ lifecycle/ monitoring/
├── docs/                                 DATA_CARD, LIMITATIONS, PROMOTION_POLICY, API_CONTRACT, OBSERVABILITY, RAPPORT_FINAL, EVIDENCE, SOUTENANCE
├── Dockerfile  docker-compose.yml  requirements-serving.txt   packaging (versions figées)
└── ../.github/workflows/ci.yml           CI : tests, gate --strict, build Docker + smoke test, pipeline complet (hebdomadaire / manuel)
```
Non versionnés (`.gitignore`) : `data/` (suivi par DVC), `models/`, `mlflow.db`, `mlartifacts/`, `serving_model/` (bundle exporté), `runtime/` (journal SQLite).

## Commandes utiles (`make help`)
| Étape | Commande |
|---|---|
| Rejouer le gate (CI) | `make gate-strict` |
| Challenger refusé par le gate | `make challenger-fail` |
| Challenger non promu | `make challenger-reject` |
| Analyse du feedback | `make feedback-report` |
| Dérogation puis rollback | `make manual-promote VERSION=2` puis `make rollback` |
| Interface MLflow | `make mlflow-ui` |

## Répartition (groupe de 2)
| Membre | Périmètre |
|---|---|
| **A** | cadrage des données, pipeline DVC, caractéristiques, entraînement et comparaison, Quality Gate, registre, champion/challenger, dérive hors ligne, limites |
| **B** | API et contrat, bundle et packaging Docker, CI, observabilité (Prometheus/Grafana, alertes), feedback, challenger, rollback, démonstration, rapport final et dossier de preuves |
