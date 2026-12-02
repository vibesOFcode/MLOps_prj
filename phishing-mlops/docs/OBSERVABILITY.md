# Observabilité : métriques, seuils, décisions

Pile : l'API expose `/metrics`, Prometheus la scrape toutes les 5 s et évalue les règles `monitoring/prometheus/alert_rules.yml`,
et Grafana affiche le dashboard provisionné « Phishing URL detector — service & modèle ».
Lancement : `make up`. Grafana : http://localhost:3000. Alertes Prometheus : http://localhost:9090/alerts.

## Métriques exposées (`serving/monitoring.py`)

| Famille | Métrique | Signification |
|---|---|---|
| Service | `phishing_api_requests_total{endpoint,status}` | débit et erreurs |
| Service | `phishing_api_request_latency_seconds{endpoint}` | histogramme de latence (p50 / p95) |
| Service | `phishing_api_invalid_input_total` | entrées refusées par le contrat (422) |
| Modèle | `phishing_model_info{version,run_id,feature_version}` | version servie |
| Modèle | `phishing_model_loaded`, `phishing_model_reloads_total{result}` | disponibilité du modèle, rechargements |
| Modèle | `phishing_model_predictions_total{label,model_version}` | part de prédictions phishing |
| Modèle | `phishing_model_score` | distribution des probabilités |
| Dérive | `phishing_drift_score_psi` | PSI des scores (fenêtre de 500 requêtes vs validation) |
| Dérive | `phishing_drift_share_significant_features`, `phishing_drift_top_features_significant`, `phishing_drift_feature_psi{feature}` | dérive des entrées |
| Performance | `phishing_online_{recall,fpr,precision,f1}`, `phishing_online_labeled_samples` | sur les 500 derniers retours `/feedback` |
| Référence | `phishing_reference_{recall,fpr,precision,f1}` | métriques du modèle servi sur le test figé |

La dérive en ligne réutilise **le même code** que la dérive hors ligne (`mlops/drift/drift.py`, PSI sur 10 quantiles).
Le profil de référence est recalculé à l'export pour la version servie (`serving_model/reference_profile.json`).

## Seuils d'alerte et décisions associées

| Alerte | Condition | Sévérité | Décision / action |
|---|---|---|---|
| `ApiDown` | cible Prometheus injoignable pendant 30 s | critique | redémarrer ; rollback si le bundle est en cause |
| `ModelNotLoaded` | `phishing_model_loaded == 0` | critique | `make export-model` puis `/admin/reload` |
| `HighErrorRate` | plus de 1 % de réponses 5xx sur 1 min | critique | journaux ; rollback si l'erreur suit un déploiement |
| `HighLatencyP95` | p95 de `/predict` > 100 ms (seuil du gate) | warning | vérifier la charge et `n_jobs` ; le garde-fou de latence (×1,5) bloque un challenger plus lent |
| `InvalidInputSpike` | plus de 20 % d'entrées refusées | warning | client mal intégré ou attaque : contacter l'appelant |
| `PredictionDrift` | PSI des scores ≥ 0,25 (fenêtre d'au moins 200 requêtes) | warning | `make feedback-report` |
| `FeatureDrift` | ≥ 20 % des features en PSI ≥ 0,25, ou une des 5 features clés | warning | identifier la population nouvelle, l'étiqueter, préparer un challenger |
| `PhishingRateAnomaly` | plus de 70 % de prédictions phishing (référence ~43 %) | warning | suspicion de faux positifs massifs |
| `OnlineRecallDrop` | ≥ 500 retours et rappel en ligne ≤ référence − 3 pts | critique | réentraînement prioritaire (contourne les garde-fous) |
| `OnlineFprSpike` | ≥ 500 retours et FPR en ligne ≥ 2 × référence | critique | rollback si une version vient d'être promue ; sinon réentraînement avec les faux positifs relus |

Les seuils de dérive et de performance sont ceux de `mlops/drift/retraining_policy.yaml`, définis dans la politique de réentraînement. Les durées `for` sont
volontairement courtes pour la démonstration (de 10 à 30 min en production). **Alertmanager (envoi de notifications) n'est pas déployé** : les alertes
sont visibles dans Prometheus et Grafana.

## Scénarios (preuves dans `reports/monitoring/` et `reports/lifecycle/`)

| Scénario | Commande | Ce qui est injecté | Attendu |
|---|---|---|---|
| Stable | `make scenario-stable` | 600 URL du jeu de test, 100 % de feedback | PSI < 0,10, aucune alerte, décision NON |
| Dégradé | `make scenario-degraded` | mêmes URL, mais les légitimes deviennent des **pages profondes** (`/docs/…`, `?id=…`) | dérive de `path_len` et `n_slashes`, PSI des scores ≫ 0,25, FPR en ligne ≈ 1, alertes `FeatureDrift`, `PredictionDrift`, `PhishingRateAnomaly` et `OnlineFprSpike`, décision OUI |
| Invalide | `make scenario-invalid` | rafale d'entrées hors contrat | 422, alerte `InvalidInputSpike` |

Le scénario dégradé n'est pas arbitraire : il reproduit la **limite principale mesurée** lors de la validation (94 % des URL légitimes basculent en
phishing si on leur ajoute un chemin). Le monitoring détecte donc en production un risque identifié dès la validation.

## Du signal à la décision : la boucle de feedback
1. `/feedback` enregistre la vraie étiquette dans `runtime/feedback.db` (SQLite) et met à jour les métriques en ligne.
2. `make feedback-report` (`mlops/feedback/analyze.py`) recalcule la performance réelle et la dérive sur la période, applique
   `evaluate_retraining` (politique de réentraînement), produit `reports/lifecycle/feedback_report*.md` et la file de revue
   `runtime/review_queue.csv` (faux positifs et faux négatifs à relire), puis journalise la décision dans `reports/lifecycle/decision_log.jsonl`.
3. Les URL relues alimentent un **challenger** (`mlops/lifecycle/challenger.py`), qui repasse par le Quality Gate puis par la comparaison champion/challenger.
4. Si la dégradation suit une promotion, l'action est le **rollback** (`make rollback`), sans reconstruire l'image.
