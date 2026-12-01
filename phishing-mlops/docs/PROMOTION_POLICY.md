# Cycle de vie du modèle : promotion, dérive, réentraînement

## Alias du registre MLflow (`phishing-url-detector`)
| Alias | Sens | Qui le pose |
|---|---|---|
| `candidate` | dernier modèle ayant passé le Quality Gate (en attente de décision) | `make register` |
| `champion` | modèle servi par l'API (`models:/phishing-url-detector@champion`) | `make promote` |
| `previous` | ancien champion, pour le retour arrière | `make promote` |

Tags posés sur chaque version : `quality_gate`, `gate_warnings`, `data_sha256`, `feature_version`, `git_commit`, `candidate_type`, `source_run_id`, `thresholds_version`.

## Chaîne de décision
1. **Quality Gate** (`mlops/quality_gate/`) : 29 contrôles (27 bloquants, 2 avertissements). Un seul bloquant en échec ⇒ **FAIL** ⇒ pas d'enregistrement.
2. **Enregistrement** : version créée, alias `candidate`.
3. **Comparaison champion / challenger** sur le **même jeu de test** et le même seuil (`mlops/registry/promote.py`, règles dans `promotion_policy.yaml`) :
   - le challenger doit avoir un gate **PASS** ;
   - gain minimal : **ΔF1 ≥ +0,005 ou ΔPR-AUC ≥ +0,005** ;
   - garde-fous : rappel ≥ −0,01, FPR ≤ +0,005, précision ≥ −0,02, latence p95 ≤ ×1,5 ;
   - IC95 % bootstrap de ΔF1 rapporté (information, non bloquant) ;
   - sans champion : promotion du premier candidat PASS.
4. **Promotion** (`make promote`) : `champion` ← challenger, `previous` ← ancien champion. Décision archivée dans
   `reports/quality_gate/promotion_decision.{json,md}`.

**Retour arrière** (membre B, implémenté) : `make rollback` (`mlops/registry/rollback.py`) remet `champion` sur la version `previous` (qui doit avoir un gate PASS),
pose l'alias `rolled_back` et le tag `rolled_back=<raison>` sur la version retirée, supprime `previous`, réexporte le bundle et recharge l'API à chaud.
Dérogation tracée : `make manual-promote VERSION=n` (gate PASS obligatoire, tag `forced_promotion`). Challenger complet : `mlops/lifecycle/challenger.py`.
Toutes les décisions sont journalisées dans `reports/lifecycle/decision_log.jsonl`.

## Dérive des données (`mlops/drift/`)
Référence : jeu de validation (profil `reference_profile.json`). Comparaison avec des données courantes par **PSI** (10 quantiles) et test **KS**
sur chaque caractéristique, et PSI sur la distribution des scores. PSI < 0,10 stable · 0,10–0,25 modérée · ≥ 0,25 significative.

## Critères de réentraînement (`retraining_policy.yaml`)
| Déclencheur | Condition |
|---|---|
| Dérive des entrées | ≥ 20 % des caractéristiques en PSI ≥ 0,25, ou une des 5 plus importantes |
| Dérive des prédictions | PSI des scores ≥ 0,25 |
| Dégradation | ≥ 500 étiquettes récentes et (rappel −0,03 vs référence, ou FPR ×2) |
| Calendrier | modèle âgé de ≥ 90 jours |

Garde-fous : un déclencheur « données » ou « calendrier » n'autorise le réentraînement qu'avec ≥ 20 000 nouvelles données étiquetées et ≥ 7 jours depuis
le dernier ; la dégradation avérée de performance contourne ces garde-fous. Un modèle réentraîné repasse par le Quality Gate puis la comparaison champion/challenger.

## Artefacts de validation produits
`reports/data_quality/` (qualité, split, provenance) · `reports/model_evaluation/` (comparaison, courbes, importances, ablation) ·
`reports/quality_gate/` (`validation_measurements.json`, `quality_gate.json`, `validation_report.md`, `registration.json`, `promotion_decision.*`) ·
`reports/drift/` (`drift_report.*`).
