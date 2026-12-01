# Analyse du feedback — modèle v1

Prédictions : 600 · retours étiquetés : 600

| Métrique | En ligne | Référence (test figé) |
|---|---|---|
| Rappel | 0.771 | 0.771 |
| FPR | 1.000 | 0.040 |
| Précision | 0.360 | 0.936 |
| F1 | 0.491 | 0.845 |

Matrice : TP=195 FP=347 FN=58 TN=0

Dérive : PSI des scores **1.902** (significant), 19 caractéristiques significatives, clés en dérive : path_len, n_slashes, n_special, url_len

## Décision de réentraînement : **OUI**
- feature_drift : 56% des caractéristiques en dérive significative
- feature_drift : caractéristiques clés en dérive (path_len, n_slashes, n_special, url_len)
- prediction_drift : PSI des scores = 1.902
- performance : FPR 1.000 (réf. 0.040)

## Actions
- FPR en ligne >= 2x la référence : relever le seuil OU rollback si une nouvelle version vient d'être déployée
- réentraîner (challenger) avec les URL relues, puis Quality Gate + champion/challenger
