# Dossier de preuves : exigence → fichier, commande, résultat

Tous les chemins sont relatifs à `phishing-mlops/`. `make evidence` vérifie que chaque fichier cité ci-dessous existe.
Exécution de référence : le 29/11/2026, sur Kali Linux (8 cœurs), avec Python 3.12.14, DVC 3.67.1, MLflow 3.18.0, scikit-learn 1.9.1 et Docker 28.5.

## 1. Besoin métier → objectif ML
| Exigence | Preuve |
|---|---|
| Décision prédictive, bénéficiaire, critères de succès, contraintes, risques | `docs/RAPPORT_FINAL.md` §1 et §2 |
| Données publiques, licence, dictionnaire | `docs/DATA_CARD.md`, `reports/data_quality/provenance.json` (CC BY 4.0, SHA-256) |
| Protocole d'évaluation fixé avant l'entraînement, sans fuite | `params.yaml` (split 70/15/15, graine 42, sélection sur la validation), `reports/data_quality/split_manifest.json`, contrôles `data.no_group_leak` et `data.no_url_leak` dans `reports/quality_gate/validation_report.md` |

## 2. Chaîne reproductible
| Exigence | Commande | Résultat / fichier |
|---|---|---|
| Données → code → paramètres → artefacts reliés | `make repro` | `dvc.yaml`, `dvc.lock` (md5 de chaque dépendance et sortie) |
| Empreinte des données | `make repro` (étape ingest) | `reports/data_quality/provenance.json` : SHA-256 `a236549c…d1c6`, identique à la référence de `params.yaml` |
| Suivi des expériences | `make mlflow-ui` | runs `logistic_regression`, `random_forest` et `challenger-*` avec paramètres, métriques et tags (`data_sha256`, `git_commit`, `feature_version`) |
| Reproductibilité vérifiée | ré-exécution complète du pipeline sur une seconde machine | Random Forest : métriques **identiques au bit près** ; LR : écart max 4,8e-7, matrices de confusion identiques (`reports/model_evaluation/evaluation.json`, diff Git) |

## 3. Qualité des données et du modèle, Quality Gate
| Exigence | Commande | Résultat / fichier |
|---|---|---|
| Contrôles automatisés (29 : données, features, performance, surapprentissage, robustesse) | `make repro` | `mlops/quality_gate/thresholds.yaml`, `reports/quality_gate/validation_measurements.json` |
| **Cas nominal : PASS** | `make gate-strict` | `reports/quality_gate/validation_report.md` : PASS, 0 bloquant, 1 avertissement (`model.legit_path_flip`) |
| **Cas d'échec réel : FAIL de latence** | 1re ré-exécution du pipeline sur une seconde machine | `reports/lifecycle/gate_fail_latency/validation_report.md` : `model.latency` p95 = 102 ms > 100 ms (RF avec `n_jobs=-1`). Correctif `configure_for_serving` (`src/training/models.py`) : p95 = 24 ms → PASS |
| **Cas d'échec : FAIL de performance** | `make challenger-fail` | `reports/lifecycle/challengers/lr_baseline/validation_report.md` : `perf.recall` 0,747 < 0,75 → **non enregistré** (`promotion_decision.md`) |
| Décision explicable | – | chaque contrôle donne sa mesure, sa règle et sa gravité ; les décisions sont journalisées dans `reports/lifecycle/decision_log.jsonl` |
| Tests et style | `make test`, `make lint` | 88 tests passent, ruff sans remarque (65 tests ML, gate, promotion, dérive + 23 tests API, rollback, feedback) ; en CI, rapport JUnit `pytest-report.xml` |

## 4. Service de prédiction, versionnement, packaging, CI
| Exigence | Commande | Résultat / fichier |
|---|---|---|
| Contrat d'API | `make up`, puis http://localhost:8000/docs | `docs/API_CONTRACT.md`, `serving/app.py` |
| Tests du contrat (validation, 422, 404, 409, 503, invariance de schéma, batch, reload, bundle corrompu) | `make test` | `tests/test_api.py` (18 tests) |
| Test de toutes les routes sur l'API réelle (Docker) | `make test-api` | `reports/monitoring/test_api_live.txt` : 25/25 conformes |
| Registre et versionnement | `make register` / `make promote` | MLflow Model Registry `phishing-url-detector` : v1 champion, v2 challenger rejeté, puis dérogation et rollback ; alias `champion` / `previous` / `rolled_back` ; `reports/quality_gate/registration.json` |
| Traçabilité registre → API | `curl localhost:8000/model-info` | version, `run_id`, `data_sha256`, gate, SHA-256 du modèle (`reports/demo_run.log`, étape 1) |
| Packaging reproductible | `make up` | `Dockerfile` (python:3.12-slim, non-root, healthcheck), `requirements-serving.txt` (versions figées), `docker-compose.yml` (Prometheus v3.5.0, Grafana 12.1.0) |
| CI | chaque push (toutes les branches) et pull request | `../.github/workflows/ci.yml` : tests, gate `--strict`, build Docker + smoke test, pipeline complet hebdomadaire |
| Stratégie de mise en production | – | `docs/RAPPORT_FINAL.md` §5 (bundle immuable, rechargement à chaud, promotion par alias) |

## 5. Observabilité
| Exigence | Commande | Résultat / fichier |
|---|---|---|
| Métriques de service et de modèle | `curl localhost:8000/metrics` | `serving/monitoring.py`, `reports/monitoring/metrics_snapshot_after_demo.txt` |
| Dashboard | http://localhost:3000 | `monitoring/grafana/dashboards/phishing.json` (14 panneaux) |
| Seuils d'alerte et décisions associées | http://localhost:9090/alerts | `monitoring/prometheus/alert_rules.yml` (10 règles, chacune avec son annotation `action`), `docs/OBSERVABILITY.md` |
| **Scénario stable** | `make scenario-stable` | `reports/monitoring/scenario_stable.json` : PSI des scores 0,018, 0 feature en dérive, FPR en ligne 0,048 ; `reports/monitoring/prometheus_alerts_stable.json` : **aucune alerte** |
| **Scénario dégradé** | `make scenario-degraded` | `reports/monitoring/scenario_degraded.json` : PSI 1,856, 18/34 features en dérive, FPR en ligne 1,0 ; `reports/monitoring/prometheus_alerts_degraded.json` : **PredictionDrift, FeatureDrift, PhishingRateAnomaly et OnlineFprSpike en `firing`** |
| Entrées invalides | `make scenario-invalid` | 422 et `phishing_api_invalid_input_total` (`reports/demo_run.log`, étape 3) |

## 6. Cycle de vie : feedback, promotion, réversibilité
| Exigence | Commande | Résultat / fichier |
|---|---|---|
| Feedback exploitable | `POST /feedback` | `serving/store.py` (SQLite `runtime/feedback.db`) ; métriques en ligne `phishing_online_*` |
| Action de suivi | `make feedback-report` | `reports/lifecycle/feedback_report_stable.md` : NON, aucune action ; `reports/lifecycle/feedback_report_degraded.md` : **OUI**, 4 déclencheurs, actions « rollback ou seuil » et « réentraîner avec les URL relues » ; file de revue `runtime/review_queue.csv` (405 erreurs : 347 faux positifs et 58 faux négatifs) |
| Stratégie de promotion | – | `mlops/registry/promotion_policy.yaml`, `docs/PROMOTION_POLICY.md` |
| **Preuve de non-promotion** | `make challenger-reject` | `reports/lifecycle/challengers/rf_light/promotion_decision.md` : gate PASS mais **REJECT** (ΔF1 +0,0006, IC95 % [-0,0007 ; +0,0021]) |
| **Preuve de rollback** | `make manual-promote VERSION=2`, puis `make rollback` | `reports/lifecycle/manual_promotion.json`, `reports/lifecycle/rollback_decision.md` (v2 → v1 appliqué) ; l'API passe de la version 2 à la version 1 sans redémarrer (`reports/demo_run.log`, étape 8) |
| Journal de décisions | – | `reports/lifecycle/decision_log.jsonl` (gate, enregistrement, promotion, rejet, dérogation, rollback, réentraînement) |

## 7. Communication
| Exigence | Preuve |
|---|---|
| Rapport final | `docs/RAPPORT_FINAL.md` |
| Démonstration nominale et échecs contrôlés | `scripts/demo.sh`, trace complète dans `reports/demo_run.log` |
| Plan de soutenance | `docs/SOUTENANCE.md` |
| Fonctionnalités simulées ou limitées, signalées explicitement | `docs/RAPPORT_FINAL.md` §8, `docs/LIMITATIONS.md` §6 |

## Captures d'écran (`docs/captures/`)
| Capture | Ce qu'elle prouve |
|---|---|
| `docs/captures/01_grafana_degrade.png` | scénario dégradé : PSI des scores ≈ 1,85, 53 % des caractéristiques en dérive (au-dessus des seuils) |
| `docs/captures/02_prometheus_alertes.png` | 4 alertes de modèle en **FIRING** (PredictionDrift, FeatureDrift, PhishingRateAnomaly, OnlineFprSpike) |
| `docs/captures/03_grafana_stable.png` | retour au scénario stable : PSI et part de phishing (90 % → 35 %) redescendent |
| `docs/captures/04_prometheus_ok.png` | toutes les alertes revenues à **INACTIVE** |
| `docs/captures/05_mlflow_registre.png` | registre MLflow : v1 = `@champion` ; v2 = `@candidate` + `@rolled_back`, avec les tags `forced_promotion` et `rolled_back` (preuve du rollback) |
| `docs/captures/06_mlflow_runs.png` | runs MLflow : entraînements LR/RF et challengers, avec durée et modèle produit |
| `docs/captures/07_swagger_422.png` | contrat d'API : une entrée invalide est refusée (422) avec un message explicite |
| `docs/captures/08_swagger_predict.png` | prédiction nominale (200) : probabilité, décision, version du modèle |
| `docs/captures/09a_ci_liste.png`, `docs/captures/09b_ci_jobs.png` | CI GitHub Actions verte : tests → docker, quality-gate, sans avertissement, rapport pytest en artefact |
| `docs/captures/10_test_api.png` | `make test-api` : 25 cas sur toutes les routes de l'API réelle, 25 conformes |
