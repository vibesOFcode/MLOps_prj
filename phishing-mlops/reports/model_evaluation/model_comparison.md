# Évaluation et comparaison des modèles

Classe positive = **phishing**. Seuil de décision = 0.5. Candidat (★) choisi sur la **validation** (pr_auc) ;
le test n'a servi qu'à cette évaluation finale.

| Modèle | Jeu | accuracy | precision | recall | f1 | fpr | roc_auc | pr_auc | brier |
|---|---|---|---|---|---|---|---|---|---|
| logistic_regression | train | 0.8612 | 0.9134 | 0.7456 | 0.8210 | 0.0527 | 0.8996 | 0.9131 | 0.1048 |
| logistic_regression | val | 0.8621 | 0.9126 | 0.7485 | 0.8224 | 0.0533 | 0.8999 | 0.9134 | 0.1045 |
| logistic_regression | test | 0.8642 | 0.9207 | 0.7471 | 0.8249 | 0.0482 | 0.9027 | 0.9160 | 0.1031 |
| random_forest | train | 0.8876 | 0.9486 | 0.7789 | 0.8554 | 0.0315 | 0.9241 | 0.9328 | 0.0883 |
| random_forest | val | 0.8792 | 0.9346 | 0.7708 | 0.8448 | 0.0401 | 0.9048 | 0.9201 | 0.0962 |
| random_forest ★ | test | 0.8791 | 0.9355 | 0.7706 | 0.8451 | 0.0397 | 0.9076 | 0.9222 | 0.0954 |

![ROC / PR](roc_pr_curves.png)
![Matrices de confusion](confusion_matrices.png)

## Variables les plus importantes (Random Forest)
- `path_len` : 0.167
- `n_slashes` : 0.139
- `n_special` : 0.106
- `n_subdomains` : 0.079
- `url_len` : 0.066
- `entropy_url` : 0.052
- `letter_ratio` : 0.038
- `n_tokens` : 0.036
- `n_digits` : 0.035
- `digit_ratio` : 0.034
