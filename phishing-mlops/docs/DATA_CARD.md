# Fiche du dataset — PhiUSIIL Phishing URL

## Provenance
| | |
|---|---|
| Nom | PhiUSIIL Phishing URL (Website) |
| Source | UCI Machine Learning Repository, id 967 — https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset |
| Auteurs | Arvind Prasad, Shalini Chandra (Babasaheb Bhimrao Ambedkar University) |
| Publication associée | *Computers & Security*, 2024 — DOI 10.1016/j.cose.2023.103545 |
| Don à l'UCI | 3 mars 2024 |
| Contenu annoncé | 235 795 instances : 134 850 URL légitimes, 100 945 URL de phishing |
| Fichier | `PhiUSIIL_Phishing_URL_Dataset.csv` (≈ 54 Mo) |
| SHA-256 du fichier utilisé | `a236549cd369cd80bd478ff8e1779cbf44c58d5c3f79f7a51a1adbed7d06d1c6` |

Téléchargement automatisé : `python -m src.data.download` (étape DVC `ingest`). La somme SHA-256 et la provenance sont écrites dans
`reports/data_quality/provenance.json`.

## Licence
**Creative Commons Attribution 4.0 International (CC BY 4.0)** (indiquée sur la page UCI du dataset) : partage et adaptation autorisés
pour tout usage, **sous réserve d'attribution**. Citation à reproduire dans tout rapport / mémoire / publication :

> Prasad, A. & Chandra, S. (2024). PhiUSIIL Phishing URL (Website) [Dataset]. UCI Machine Learning Repository. https://doi.org/10.1016/j.cose.2023.103545

Le fichier brut n'est pas versionné dans Git : il est suivi par DVC (`dvc.lock`).

## Sémantique des colonnes utiles
- `URL` : URL complète (schéma inclus). `label` : **1 = légitime, 0 = phishing** (indiqué par l'UCI).
- Le pipeline recode la cible en `is_phishing = 1 - label` : la classe positive est le phishing, ce qui donne des
  précision / rappel directement lisibles côté sécurité.
- `FILENAME` est à ignorer (indication UCI). `Domain`, `TLD`, `Title` et les ~45 colonnes HTML / pré-calculées ne sont pas utilisées
  (voir `docs/LIMITATIONS.md`).

## Nettoyage appliqué (`src/data/clean.py`)
| Règle | Lignes touchées |
|---|---|
| URL vide / sans schéma http(s) | 0 |
| Label hors {0,1} | 0 |
| URL avec labels contradictoires | 0 |
| URL dupliquée (on garde la 1re) | 425 |
| **Lignes restantes** | **235 370** (100 520 phishing = 42,7 %) |

## Split (`src/data/split.py`)
70 / 15 / 15 % (train 164 641 · val 35 311 · test 35 418), `GroupShuffleSplit` par hôte (sans `www.`), graine 42.
Aucun hôte ni aucune URL partagé entre sous-ensembles (vérifié par le Quality Gate).

## Dictionnaire de données

### Colonnes du fichier source utilisées
| Colonne | Type | Description |
|---|---|---|
| `URL` | texte | URL complète (schéma inclus), seule entrée du modèle |
| `label` | entier {0, 1} | 1 = légitime, 0 = phishing (convention UCI) |
| `is_phishing` | entier {0, 1} | **cible** créée par le pipeline : `1 - label` (1 = phishing, classe positive) |

### Caractéristiques calculées (`src/features/url_features.py`, version 1.0.0)
Elles sont calculées sur l'URL **sans schéma ni `www.`** (`normalize_url`). L'« hôte » est le nom de domaine, sans port ni identifiants. Toutes les valeurs sont ≥ 0.

| # | Caractéristique | Type | Description |
|---|---|---|---|
| 1 | `url_len` | entier | longueur de l'URL normalisée |
| 2 | `host_len` | entier | longueur de l'hôte |
| 3 | `path_len` | entier | longueur du chemin (`/a/b.html`) |
| 4 | `query_len` | entier | longueur des paramètres (après `?`) |
| 5 | `n_dots_host` | entier | nombre de points dans l'hôte |
| 6 | `n_subdomains` | entier | nombre de sous-domaines (`co.uk`, `com.au`… comptés comme suffixe) |
| 7 | `tld_len` | entier | longueur de l'extension (`com` = 3) |
| 8 | `tld_is_common` | 0/1 | extension courante (com, org, net, edu, gov, io, co, info, uk, de, fr) |
| 9 | `is_ip` | 0/1 | l'hôte est une adresse IP |
| 10 | `has_port` | 0/1 | un port explicite est présent (`:8080`) |
| 11 | `has_userinfo_at` | 0/1 | présence de `@` avant l'hôte (technique de masquage) |
| 12 | `has_punycode` | 0/1 | hôte en punycode (`xn--`, caractères internationaux / homographes) |
| 13 | `n_hyphens_host` | entier | tirets dans l'hôte |
| 14 | `n_hyphens_url` | entier | tirets dans toute l'URL |
| 15 | `n_underscores` | entier | caractères `_` |
| 16 | `n_slashes` | entier | caractères `/` |
| 17 | `n_digits` | entier | nombre de chiffres |
| 18 | `digit_ratio` | réel [0, 1] | part de chiffres |
| 19 | `n_letters` | entier | nombre de lettres |
| 20 | `letter_ratio` | réel [0, 1] | part de lettres |
| 21 | `uppercase_ratio` | réel [0, 1] | part de majuscules |
| 22 | `n_special` | entier | caractères non alphanumériques |
| 23 | `special_ratio` | réel [0, 1] | part de caractères non alphanumériques |
| 24 | `n_equals` | entier | caractères `=` (paramètres) |
| 25 | `n_ampersands` | entier | caractères `&` (paramètres) |
| 26 | `n_percent` | entier | caractères `%` (encodage) |
| 27 | `host_digit_ratio` | réel [0, 1] | part de chiffres dans l'hôte |
| 28 | `longest_digit_run` | entier | plus longue suite de chiffres consécutifs |
| 29 | `longest_token_len` | entier | plus long « mot » alphanumérique |
| 30 | `n_tokens` | entier | nombre de « mots » alphanumériques |
| 31 | `path_depth` | entier | nombre de niveaux du chemin (`/a/b/c` = 3) |
| 32 | `entropy_url` | réel ≥ 0 | entropie de Shannon de l'URL (caractère aléatoire) |
| 33 | `entropy_host` | réel ≥ 0 | entropie de Shannon de l'hôte |
| 34 | `n_suspicious_keywords` | entier | occurrences de mots suspects (login, signin, secure, account, verify, update, bank, pay, confirm, password, wallet, webscr, support, free, bonus) |

Les 5 caractéristiques les plus importantes pour le Random Forest (et donc surveillées en priorité par la dérive) sont
`path_len`, `n_slashes`, `n_special`, `n_subdomains` et `url_len` (`reports/model_evaluation/feature_importance_random_forest.csv`).
