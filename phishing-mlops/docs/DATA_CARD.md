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
