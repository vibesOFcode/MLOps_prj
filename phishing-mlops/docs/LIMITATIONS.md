# Limites du modèle et des données

Ce document accompagne le Quality Gate. Chaque limite est mesurée quand c'est possible.

## 1. Artefacts de collecte du dataset (limite majeure)
Mesures sur les données nettoyées (`reports/data_quality/data_quality.md`) :

| Propriété | Phishing | Légitime |
|---|---|---|
| URL en `https://` | 48,6 % | **100 %** |
| URL commençant par `www.` | 41,5 % | **100 %** |
| URL avec chemin (`/…`) | 59,6 % (train) | **0 %** (train) |

Toutes les URL légitimes sont donc des **pages d'accueil en `https://www.…`**. Conséquences :

- **Schéma et `www.`** : si on les laisse visibles, un Random Forest atteint **F1 = 0,9975** sur le test (scénario A de
  `reports/model_evaluation/ablation_shortcuts.md`) : c'est un artefact, pas de la détection. Ils sont **retirés** avant l'extraction
  (`src/features/url_parsing.py`) ; le Quality Gate vérifie l'invariance (`model.scheme_invariance`).
- **Présence d'un chemin** : une fois ces deux artefacts retirés, le F1 tombe à **0,845** (scénario B, modèle retenu) ; le modèle utilise
  encore « a un chemin ⇒ phishing » (`path_len` et `n_slashes` sont les deux variables les plus importantes). Mesure : en ajoutant
  `/index.html` à des URL légitimes du test, **94 % basculent en « phishing »** (`model.legit_path_flip_rate`, **avertissement non bloquant**).
  Avec uniquement l'hôte (scénario C) : F1 0,780, rappel 0,70, FPR 0,07 — robuste à cet artefact mais en dessous des seuils.
- **Ne pas déployer tel quel sur du trafic réel** : une page légitime profonde (ex. `https://site.org/docs/page`) serait très probablement classée phishing.
  Pistes : ajouter des URL légitimes avec chemins (autre source de données), ou restreindre le scope à l'hôte, ou ajouter des caractéristiques de
  contenu / réputation d'hôte.

## 2. Périmètre des caractéristiques
- Caractéristiques **lexicales** uniquement (34, v1.0.0). Pas de contenu HTML, de WHOIS, de réputation ni de certificat. Les ~45 colonnes HTML /
  pré-calculées du dataset sont écartées car elles demandent de télécharger la page ou des listes de référence : inutilisables dans un
  `/predict` qui reçoit une URL. Plusieurs (`URLSimilarityIndex`, `TLDLegitimateProb`, `URLCharProb`, `CharContinuationRate`) sont, selon l'UCI,
  *dérivées* d'autres colonnes.
- Heuristiques simples : nombre de sous-domaines sans Public Suffix List (suffixes `co.uk`, `com.au`… traités par une petite liste), mots-clés
  suspects en anglais, pas d'identité de TLD (seulement longueur et « TLD courant »).

## 3. Évaluation
- **Prévalence** : 42,7 % de phishing dans le dataset ; en production elle est bien plus faible. Exemple à 1 % de prévalence, avec rappel 0,771 et FPR
  0,0397 : précision ≈ **16 %** (une alerte sur six seulement est un vrai phishing). Les précisions du rapport ne se transposent pas telles quelles.
- **Pas de dimension temporelle** : snapshot statique, split aléatoire par hôte et non chronologique ; les URL de phishing vivent peu de temps, la
  dégradation en production est attendue (d'où `mlops/drift/`).
- **Fuite résiduelle possible** : regroupement par hôte complet (sans Public Suffix List) : deux sous-domaines d'un même hébergeur ou des variantes
  de « typosquatting » peuvent être répartis sur plusieurs sous-ensembles. Déduplication limitée aux URL strictement identiques.
- **Jeu de test réutilisé** pour chaque comparaison champion/challenger : le biais de sélection augmente avec le nombre de comparaisons ; renouveler
  le jeu de test (nouvelles URL étiquetées) périodiquement.
- Seuil de décision fixé à 0,5, non optimisé ; robustesse adverse non évaluée (un attaquant peut ajuster longueur / mots-clés).
- Fiabilité des étiquettes non auditée : à vérifier dans l'article source.

## 4. Seuils du Quality Gate
Les seuils de `mlops/quality_gate/thresholds.yaml` sont un **plancher « baseline v1 » proposé par le membre A après avoir vu les résultats du
baseline** ; marges faibles sur le rappel (0,771 pour 0,75) et la ROC-AUC (0,908 pour 0,90). À valider avec l'équipe et l'encadrant, puis à relever
dès que le modèle s'améliore. Logistic Regression (rappel test 0,747) **ne passerait pas** le gate.

## 5. Sécurité
- Les modèles sont des fichiers sérialisés (joblib / MLflow-skops) : ne charger que des artefacts issus de ce pipeline. Le type
  `sklearn.tree._tree.Tree` est explicitement autorisé à la journalisation MLflow (`skops_trusted_types`).

## 6. Serving et exploitation (membre B)
- **Trafic, feedback et incident de rollback simulés** : `scripts/simulate_traffic.py` rejoue le jeu de test, avec un retour sur 100 % des prédictions.
  En production, le feedback est partiel, retardé et biaisé, car les analystes ne relisent que les URL alertées : le rappel en ligne serait alors surestimé.
- **Fenêtre de dérive en mémoire** (500 requêtes) : elle est perdue au redémarrage et vidée à chaque `/admin/reload`. Une seule instance d'API est prévue (SQLite, pas de réplication).
- **URL de plus de 2 048 caractères refusées** (422) : 2 URL du test sur 35 418, toutes deux des phishings. Un attaquant pourrait viser ce cas : le client doit traiter un 422 comme une URL suspecte.
- **Pas d'Alertmanager** (notifications) ; jeton d'administration optionnel et partagé ; pas de TLS (à placer derrière un reverse proxy).
- **Latence** : le seuil du gate (100 ms) est mesuré en `n_jobs=1` (configuration de l'API). Avec `n_jobs=-1`, le p95 atteignait 102 à 113 ms sur 8 cœurs
  (`reports/lifecycle/gate_fail_latency/`).
