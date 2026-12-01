# Contrat d'API : `phishing-url-api` v1.0.0

Service : `serving/app.py` (FastAPI). Documentation interactive OpenAPI : `http://localhost:8000/docs`.
Classe positive = **phishing**. Le modèle servi est le bundle exporté de `models:/phishing-url-detector@champion`.

## Endpoints

| Méthode | Route | Rôle | Codes |
|---|---|---|---|
| POST | `/predict` | une URL : probabilité de phishing et décision | 200, 422 (entrée invalide), 503 (aucun modèle) |
| POST | `/predict/batch` | de 1 à 100 URL | 200, 422, 503 |
| POST | `/feedback` | vraie étiquette d'une prédiction passée | 200, 404 (id inconnu), 409 (déjà étiquetée), 422 |
| GET | `/health` | liveness et readiness (modèle chargé ?) | 200, 503 |
| GET | `/model-info` | traçabilité : version, run MLflow, SHA-256 des données, gate, métriques de référence | 200, 503 |
| GET | `/monitoring/drift` | dérive sur la fenêtre glissante, performance en ligne, décision de réentraînement | 200 |
| GET | `/monitoring/performance` | métriques en ligne vs référence, volumes | 200 |
| GET | `/metrics` | exposition Prometheus | 200 |
| POST | `/admin/reload` | recharge le bundle (après promotion ou rollback) sans redémarrer | 200, 401, 500 (ancien modèle conservé) |
| POST | `/admin/reset-monitoring` | vide la fenêtre de dérive (début d'un scénario) | 200, 401 |

Les routes `/admin/*` exigent l'en-tête `X-Admin-Token` dès que la variable `ADMIN_TOKEN` est définie.

## `POST /predict`

Requête :
```json
{"url": "http://secure-login.paypa1-account.com/verify/signin.php?id=88231"}
```
Réponse 200 :
```json
{
  "prediction_id": "3f2c…",            // à renvoyer dans /feedback
  "url": "http://secure-login.paypa1-account.com/verify/signin.php?id=88231",
  "is_phishing": true,                 // phishing_probability >= decision_threshold
  "phishing_probability": 0.93,
  "decision_threshold": 0.5,
  "model_version": 1,                  // version du MLflow Model Registry
  "feature_version": "1.0.0"
}
```

### Règles de validation (sinon 422, compteur `phishing_api_invalid_input_total`)
| Règle | Exemple refusé |
|---|---|
| champ `url` présent, de type chaîne | `{}`, `{"url": 123}` |
| non vide, au plus 2 048 caractères | `""`, `"x"*3000` |
| aucun espace ni caractère de contrôle | `"http://exa mple.com"` |
| schéma absent, `http` ou `https` | `"ftp://…"`, `"javascript://…"` |
| hôte = nom de domaine avec TLD, IPv4 ou IPv6 entre crochets | `"http://"`, `"not a url"`, `"http://localhost/x"` |

Le schéma et le préfixe `www.` sont **ignorés** par le modèle (artefacts de collecte, voir `docs/LIMITATIONS.md`) :
`example.com` et `https://www.example.com` obtiennent le même score (test `test_scheme_invariance_in_api`).
Couverture mesurée sur le jeu de test : 35 416 URL sur 35 418 sont acceptées. Les 2 refusées dépassent 2 048 caractères (des phishings).

Réponse 422 :
```json
{"detail": [{"loc": ["body", "url"], "msg": "Value error, schéma non supporté (seuls http et https sont acceptés)"}]}
```

## `POST /feedback`
```json
{"prediction_id": "3f2c…", "true_label": "phishing", "source": "soc-analyst"}
```
`true_label` vaut `phishing` ou `legitimate`. Un seul retour est accepté par prédiction (409 ensuite : pas d'écrasement silencieux).
Réponse : `{"accepted": true, "correct": true, "online": {"n_labeled": …, "recall": …, "fpr": …, …}}`.

## Versionnement et compatibilité
- `api_version` (SemVer) est renvoyé par `/health` et `/model-info`. Un changement de schéma de réponse incrémente la version majeure.
- `feature_version` : le bundle est **refusé au chargement** si sa version diffère de celle du code (`serving/bundle.py`).
- Intégrité : le SHA-256 de `model.joblib` est vérifié au chargement. Un bundle corrompu laisse l'API en `503`, ou bien conserve l'ancien modèle lors d'un `/admin/reload`.
- Tests du contrat : `tests/test_api.py` (18 tests).
