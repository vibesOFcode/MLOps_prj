# Plan de soutenance (15 min de présentation et démo, puis 10 min de questions), groupe de 2

À préparer avant la séance : `make pipeline && make up` déjà lancés ; onglets ouverts sur Grafana (:3000), Prometheus `/alerts` (:9090), Swagger `/docs` (:8000)
et MLflow (`make mlflow-ui`, :5000) ; un terminal dans `phishing-mlops/`. La démo se lance avec `PAUSE=1 bash scripts/demo.sh` (Entrée entre les étapes).
Plan B si le réseau ou Docker tombe : `make serve` (API locale) et la trace complète `reports/demo_run.log`.

| Temps | Qui | Contenu | Support |
|---|---|---|---|
| 0:00–2:00 | **A** | Besoin métier : SOC, décision « alerter ou bloquer », bénéficiaires, critères de succès, **compromis précision/FPR contre rappel** | `RAPPORT_FINAL.md` §1–2 |
| 2:00–4:30 | **A** | Données et chaîne reproductible : PhiUSIIL, DVC, split par hôte (pas de fuite), **artefact https/www/chemin** et ablation (0,9975 → 0,845) | `dvc.yaml`, `ablation_shortcuts.md` |
| 4:30–6:30 | **A** | Quality Gate (29 contrôles), LR contre RF, registre, politique champion/challenger, dérive hors ligne | `validation_report.md`, `promotion_policy.yaml` |
| 6:30–8:00 | **B** | Mise en production : bundle exporté du registre, API, contrat, Docker, CI. **Échec réel du gate (latence 102 ms)** et correctif | `API_CONTRACT.md`, `gate_fail_latency/` |
| 8:00–12:30 | **B** | **Démo** : étapes 1–3 (traçabilité, prédiction et feedback, **422**), étape 4 (stable), étape 5 (**dégradé** : Grafana et alertes), étapes 6–7 (**gate FAIL LR**, **REJECT v2**), étape 8 (**dérogation puis rollback** sans redémarrage) | `scripts/demo.sh`, Grafana, Prometheus |
| 12:30–14:00 | **B** | Boucle de feedback : rapport, décision OUI, file de revue, journal de décisions | `feedback_report_degraded.md`, `decision_log.jsonl` |
| 14:00–15:00 | **A** | Limites et **éléments simulés** (à dire explicitement), améliorations prioritaires | `RAPPORT_FINAL.md` §8 et §10 |

## Questions probables, et qui répond
| Question | Réponse courte | Qui |
|---|---|---|
| Pourquoi pas le F1 de 0,9975 ? | Il vient d'un artefact : 100 % des légitimes sont en `https://www.`. On le retire ; le gate vérifie l'invariance au schéma | A |
| Comment savez-vous qu'il n'y a pas de fuite ? | Split groupé par hôte, contrôles `no_group_leak` et `no_url_leak` = 0, test lu une seule fois | A |
| Pourquoi ces seuils de gate ? | Coût métier (§2). Plancher « baseline v1 », marges faibles assumées, la LR échoue | A |
| Et si le gate échoue en CI ? | `gate --strict` renvoie le code 1 : le job est rouge et aucun enregistrement n'a lieu | B |
| Comment l'API sait quelle version elle sert ? | Le bundle est exporté de `@champion` ; `/model-info` donne la version, le run, le SHA-256 des données et du modèle | B |
| Pourquoi un bundle plutôt que MLflow dans l'API ? | Image légère, aucune dépendance au serveur de suivi, intégrité vérifiée, rollback = réexport + reload | B |
| Le rollback est-il « réel » ? | Le mécanisme oui (alias du registre, réexport, rechargement à chaud, vérifié par `/model-info`) ; l'incident est simulé | B |
| Que se passe-t-il si le bundle est corrompu ? | SHA-256 vérifié : l'API reste en 503 au démarrage, ou garde l'ancien modèle lors d'un reload (test `test_corrupted_bundle_refused`) | B |
| Pourquoi le feedback contourne les garde-fous ? | Une dégradation mesurée sur des étiquettes réelles est une urgence ; la dérive seule peut être du bruit | A ou B |
| Que feriez-vous en vrai pour le scénario dégradé ? | Court terme : relever le seuil ou ajouter une liste blanche de domaines. Fond : des URL légitimes avec chemins dans les données | A |
