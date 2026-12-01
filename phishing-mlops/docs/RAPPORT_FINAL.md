# Rapport final : mettre en production un détecteur d'URL de phishing traçable

Groupe de **2 membres**, alors que la consigne en prévoit 3 : le périmètre complet a été réparti entre les membres A et B (voir §9).
Chaque affirmation renvoie à une preuve, et la correspondance complète se trouve dans [`EVIDENCE.md`](EVIDENCE.md).

## 1. Besoin métier et décision prédictive
- **Contexte** : le phishing reste le premier vecteur d'intrusion. Une équipe SOC reçoit en continu des URL issues des e-mails signalés et des journaux du proxy web.
- **Décision** : pour chaque URL, **alerter ou bloquer** (phishing) ou **laisser passer** (légitime). Le score sert aussi à prioriser la file des analystes.
- **Bénéficiaires** : les analystes SOC, qui reçoivent moins d'URL à examiner à la main, et le filtrage web, qui bloque automatiquement.
  Les analystes ferment la boucle en renvoyant la vraie étiquette (`POST /feedback`).
- **Cible** : `is_phishing = 1 − label` (PhiUSIIL, UCI 967, CC BY 4.0, 235 795 URL). La classe positive est le phishing.

## 2. Critères de succès, contraintes, risques
| Critère | Seuil (`mlops/quality_gate/thresholds.yaml`) | Justification métier |
|---|---|---|
| Rappel phishing | ≥ 0,75 | une URL de phishing manquée = un risque de compromission |
| Précision | ≥ 0,90 | chaque fausse alerte coûte du temps d'analyste |
| FPR | ≤ 0,05 | bloquer un site légitime nuit aux utilisateurs |
| PR-AUC, ROC-AUC | ≥ 0,90 | qualité du classement, utile pour la priorisation |
| Brier | ≤ 0,12 | le score affiché doit pouvoir se lire comme une probabilité |
| Latence p95 unitaire | ≤ 100 ms | appel en ligne depuis le proxy ou la messagerie |

**Contraintes** : le modèle ne voit que l'URL (aucun téléchargement de page : latence, sécurité). Il doit être entraînable en quelques minutes en local, sans cloud ni Kubernetes.
**Compromis retenu** : on privilégie la **précision et le FPR** (≥ 0,90 et ≤ 0,05) au rappel (≥ 0,75), car un blocage à tort est très visible et fait perdre la confiance des utilisateurs.
Les URL non bloquées restent couvertes par d'autres défenses (antivirus, sensibilisation).
**Risques** : les artefacts de collecte du dataset (§8), une prévalence réelle bien plus faible (précision attendue d'environ 16 % à 1 % de prévalence, `LIMITATIONS.md` §3),
des attaquants qui s'adaptent, et une dérive rapide (les URL de phishing ont une durée de vie courte).

## 3. Chaîne de données et d'expérimentation (membre A)
- **DVC** (`dvc.yaml`, `dvc.lock`) : 10 étapes, de `ingest` à `drift_check`. Chaque dépendance et chaque sortie est hachée. La provenance (SHA-256 du CSV, licence, citation) est dans `reports/data_quality/provenance.json`.
- **Nettoyage** : 425 doublons retirés, aucun label contradictoire. **Split** : `GroupShuffleSplit` par hôte (70/15/15), donc aucun hôte ni aucune URL n'est partagé entre sous-ensembles.
- **Caractéristiques** : 34 caractéristiques lexicales (v1.0.0), extraites après suppression du schéma et du préfixe `www.` (artefacts du dataset). L'API utilise le **même code** d'extraction, ce que vérifie le contrôle `features.train_serve`.
- **MLflow** : paramètres, métriques train/val/test et tags (`data_sha256`, `git_commit`, `feature_version`). Le candidat est choisi sur la **validation** (PR-AUC), et le test ne sert qu'une fois par décision.
- **Reproductibilité vérifiée** : le membre B a ré-exécuté tout le pipeline sur une autre machine. Le Random Forest est identique au bit près, et la régression logistique diffère au plus de 4,8e-7 (matrices de confusion identiques).

## 4. Qualité, Quality Gate et décisions d'acceptation
Le gate compte 29 contrôles (27 bloquants, 2 avertissements) : données, caractéristiques, performance, surapprentissage, robustesse et exploitation.
Un seul contrôle bloquant en échec donne **FAIL**, et le modèle n'est alors pas enregistré.

| Cas | Résultat | Preuve |
|---|---|---|
| **Nominal** : RF v1 | PASS (1 avertissement : sensibilité au chemin) | `reports/quality_gate/validation_report.md` |
| **Échec réel** : RF v1 lors de la 1re ré-exécution | **FAIL `model.latency`** (p95 102 ms) | `reports/lifecycle/gate_fail_latency/` |
| **Échec de performance** : challenger LR | **FAIL `perf.recall`** (0,747) → non enregistré | `reports/lifecycle/challengers/lr_baseline/` |

L'échec de latence n'a pas été mis en scène : sur la machine du membre B (8 cœurs), `n_jobs=-1` lançait un pool de threads **à chaque prédiction unitaire**.
Le gate a bloqué ce problème, qui n'apparaissait pas sur la machine du membre A. Le correctif (`configure_for_serving` : `n_jobs=1` en inférence) est
appliqué **à la fois** dans le gate et dans l'API, pour que le gate mesure exactement ce qui est servi. Le p95 est passé à 24 ms.

## 5. Service, registre, packaging, CI, mise en production (membre B)
- **Registre MLflow** `phishing-url-detector` avec les alias `candidate`, `champion`, `previous` et `rolled_back`. Chaque version porte des tags (`quality_gate`, `gate_warnings`, `data_sha256`, `source_run_id`…).
- **Bundle de serving** (`serving/bundle.py`) : l'export de `@champion` produit `model.joblib`, `model_info.json` (version, run, tags, métriques de référence recalculées, SHA-256)
  et `reference_profile.json` (profil de dérive **recalculé pour la version servie**). L'API n'a pas besoin de MLflow : l'image est plus légère et ne dépend pas du serveur de suivi.
- **API FastAPI** (`serving/app.py`, contrat dans `docs/API_CONTRACT.md`) : `/predict`, `/predict/batch`, `/feedback`, `/health`, `/model-info`, `/monitoring/*`, `/metrics` et `/admin/reload`.
  Elle valide strictement les entrées (422), vérifie l'intégrité et la version des features au chargement, et conserve l'ancien modèle si un rechargement échoue.
- **Packaging** : `Dockerfile` (python:3.12-slim, utilisateur non-root, healthcheck, versions figées identiques à l'entraînement) et `docker-compose.yml` (API, Prometheus, Grafana).
- **CI** (`.github/workflows/ci.yml`) : tests, gate `--strict` sur les mesures versionnées, build Docker avec smoke test (`/health`, `/predict`, 422, `/metrics`, utilisateur non-root),
  et pipeline complet hebdomadaire (détecte un changement de la source UCI).
- **Stratégie de mise en production** : l'image ne contient que du code. Le modèle est un **bundle immuable** monté en lecture seule. Une promotion se fait ainsi :
  gate PASS, puis politique champion/challenger, puis déplacement de l'alias `champion`, `make export-model` et `POST /admin/reload` (sans rebuild ni redémarrage).
  On revient en arrière par la même voie, en sens inverse (§7).

## 6. Observabilité (membre B)
Les métriques de service (débit, erreurs, latence, entrées invalides) et de modèle (version, distribution des scores, part de phishing) sont complétées par la
**dérive en ligne**. Elle utilise le PSI sur une fenêtre de 500 requêtes, calculé avec le même code que la dérive hors ligne du membre A, et la **performance en ligne** issue du feedback.
Dix règles d'alerte sont définies, chacune associée à une décision (`docs/OBSERVABILITY.md`).

| Scénario | PSI des scores | Features en dérive | Prédictions phishing | FPR en ligne | Alertes | Décision |
|---|---|---|---|---|---|---|
| Stable (600 URL du test) | 0,018 | 0/34 | 35 % | 0,048 | aucune | NON |
| Dégradé (légitimes en pages profondes) | **1,856** | **18/34** (dont `path_len`, `n_slashes`) | **90 %** | **1,000** | PredictionDrift, FeatureDrift, PhishingRateAnomaly, OnlineFprSpike | **OUI** + rollback/seuil |

Le scénario dégradé reproduit la limite connue (§8) : le monitoring détecte en production le risque identifié dès la validation (avertissement `model.legit_path_flip`).

## 7. Cycle de vie : feedback, promotion, réversibilité
- **Feedback** : `/feedback` enregistre la vraie étiquette dans `runtime/feedback.db`. `make feedback-report` calcule la performance réelle, applique
  `evaluate_retraining` (politique du membre A), produit la **file de revue** des faux positifs et faux négatifs, et journalise la décision.
- **Action de suivi** : sur le scénario dégradé, le rapport conclut OUI (le déclencheur de performance contourne le garde-fou de volume). Les actions sont :
  rollback ou relèvement du seuil à court terme, puis un challenger entraîné avec les URL relues (des pages légitimes profondes).
- **Non-promotion** : le challenger RF léger (v2) passe le gate, mais le gain est insuffisant (ΔF1 +0,0006 < +0,005 ; l'IC95 % [-0,0007 ; +0,0021] contient 0), donc il est **REJECT**.
- **Rollback** : la v2 a été promue par une **dérogation tracée** (`manual_promote` : gate PASS obligatoire, tag `forced_promotion`), puis
  `make rollback` a ramené `champion` à v1. La v2 reçoit le tag `rolled_back` et l'alias `previous` est retiré, pour qu'on ne puisse pas revenir par erreur à la version fautive.
  L'API est passée de la version 2 à la version 1 **sans redémarrage** (`reports/demo_run.log`, étape 8).
- **Journal** : chaque décision (gate, enregistrement, promotion, rejet, dérogation, rollback, réentraînement) est ajoutée à `reports/lifecycle/decision_log.jsonl`.

## 8. Limites et éléments simulés (déclaration explicite)
| Élément | Statut |
|---|---|
| Trafic de production | **simulé** (`scripts/simulate_traffic.py`) à partir du jeu de test, aucun trafic réel |
| Feedback des analystes | **simulé** : étiquette vraie du dataset, retour sur 100 % des prédictions (en réalité partiel et retardé) |
| Scénario dégradé | **construit** : ajout de chemins réalistes aux URL légitimes, ce qui reproduit une limite mesurée du dataset |
| Incident ayant motivé le rollback | **simulé** : la v2 a été promue par dérogation pour l'exercice, et non à cause d'une vraie régression |
| Notifications d'alerte (Alertmanager, e-mail, Slack) | **non réalisé** : alertes visibles dans Prometheus et Grafana uniquement |
| Réentraînement automatique déclenché par l'alerte | **non réalisé** : la décision est automatique, mais le lancement du challenger reste manuel (validation humaine voulue) |
| Authentification des routes `/admin` | limitée à un jeton partagé optionnel (`ADMIN_TOKEN`) |
| Durées `for` des alertes | raccourcies pour la démonstration |
| Modèle | hérite des artefacts du dataset (pages d'accueil légitimes uniquement) : **à ne pas déployer tel quel sur du trafic réel** (`LIMITATIONS.md`) |

## 9. Répartition et contributions
| Membre | Contribution |
|---|---|
| A | données, DVC, caractéristiques, entraînement LR/RF, évaluation, ablation, Quality Gate, registre, champion/challenger, dérive hors ligne, `DATA_CARD`, `LIMITATIONS`, `PROMOTION_POLICY` |
| B | ré-exécution et vérification de la reproductibilité, correctif de latence, API et contrat, bundle, Docker, CI, Prometheus, alertes, Grafana, feedback, challengers, rollback, journal de décisions, démonstration, rapport final et dossier de preuves |

## 10. Améliorations prioritaires
1. **Données** : ajouter des URL légitimes avec chemins (par exemple issues d'un crawl de sites populaires), c'est la seule correction de fond de la limite principale.
2. **Seuil** : l'optimiser selon le coût métier (FP contre FN) et la prévalence réelle, au lieu de 0,5.
3. **Notifications** : Alertmanager, et réentraînement planifié dès que le volume d'étiquettes relues atteint le garde-fou (20 000).
4. **Déploiement progressif** : mode shadow ou canary du challenger avant de basculer l'alias.
