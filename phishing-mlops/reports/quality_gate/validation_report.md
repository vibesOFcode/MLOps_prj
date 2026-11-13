# Rapport de validation — Quality Gate : **PASS**

Candidat : `random_forest` (run MLflow `73a8f91115814782841596e2d8476f05`) · features v1.0.0 · seuils v1 · 2026-11-13T21:24:12+00:00

**29 contrôles** — 0 bloquant(s) en échec, 1 avertissement(s).

## Règles de décision
- **PASS** : tous les contrôles `blocking` sont satisfaits.
- **FAIL** : au moins un contrôle `blocking` échoue ou une mesure est absente → le modèle n'est pas enregistré.
- Un contrôle `warning` en échec n'empêche pas le PASS : il est reporté dans le registre (tag `gate_warnings`) et doit être traité dans `docs/LIMITATIONS.md`.

## Détail des contrôles
| | Contrôle | Gravité | Mesure | Règle | Description |
|---|---|---|---|---|---|
| ✅ | `data.min_rows` | blocking | 235370 | >= 200000 | Volume minimal après nettoyage |
| ✅ | `data.rows_match_expected` | blocking | 1 | == 1 | Nombre de lignes brutes conforme à la source (235 795) |
| ✅ | `data.no_nulls` | blocking | 0 | == 0 | Aucune valeur manquante après nettoyage |
| ✅ | `data.minority_rate` | blocking | 0.4271 | >= 0.3 | Classe minoritaire >= 30 % |
| ✅ | `data.no_group_leak` | blocking | 0 | == 0 | Aucun domaine partagé entre train/val/test |
| ✅ | `data.no_url_leak` | blocking | 0 | == 0 | Aucune URL partagée entre train/val/test |
| ✅ | `data.split_stratified` | blocking | 0.0009022 | <= 0.02 | Taux de phishing de chaque split à +/- 2 pts du global |
| ✅ | `data.license_documented` | blocking | 1 | == 1 | Licence et citation documentées |
| ✅ | `features.schema` | blocking | 1 | == 1 | Schéma (noms, ordre, version) identique partout |
| ✅ | `features.no_nan` | blocking | 0 | == 0 | Aucun NaN |
| ✅ | `features.no_inf` | blocking | 0 | == 0 | Aucune valeur infinie |
| ✅ | `features.non_negative` | blocking | 0 | == 0 | Valeurs >= 0 (hypothèse du log1p) |
| ✅ | `features.no_constant` | warning | 0 | == 0 | Aucune caractéristique constante |
| ✅ | `features.train_serve` | blocking | 8.882e-16 | <= 1e-09 | Ré-extraction depuis l'URL == matrice stockée (cohérence serving) |
| ✅ | `perf.roc_auc` | blocking | 0.9076 | >= 0.9 | ROC-AUC |
| ✅ | `perf.pr_auc` | blocking | 0.9222 | >= 0.9 | PR-AUC (phishing) |
| ✅ | `perf.recall` | blocking | 0.7706 | >= 0.75 | Rappel phishing : part des phishings détectés |
| ✅ | `perf.precision` | blocking | 0.9355 | >= 0.9 | Précision phishing |
| ✅ | `perf.f1` | blocking | 0.8451 | >= 0.8 | F1 phishing |
| ✅ | `perf.fpr` | blocking | 0.03973 | <= 0.05 | Taux de faux positifs (sites légitimes bloqués) |
| ✅ | `perf.brier` | blocking | 0.09541 | <= 0.12 | Score de Brier (calibration) |
| ✅ | `overfit.train_val` | blocking | 0.01059 | <= 0.03 | Écart F1 train - val |
| ✅ | `overfit.val_test` | blocking | 0.0002276 | <= 0.02 | Écart F1 val-test (valeur absolue) |
| ✅ | `model.proba_range` | blocking | 1 | == 1 | Probabilités dans [0, 1] |
| ✅ | `model.deterministic` | blocking | 1 | == 1 | Prédictions déterministes |
| ✅ | `model.scheme_invariance` | blocking | 1 | >= 0.99 | Prédiction invariante au schéma http/https et à www. |
| ✅ | `model.latency` | blocking | 11.1 | <= 100 | Latence p95 unitaire (extraction + prédiction), ms |
| ✅ | `model.size` | blocking | 78.02 | <= 200 | Taille du modèle sérialisé, Mo |
| ⚠️ | `model.legit_path_flip` | warning | 0.9448 | <= 0.2 | Part d'URL légitimes basculant en phishing quand on ajoute /index.html (artefact du dataset : voir docs/LIMITATIONS.md) |
