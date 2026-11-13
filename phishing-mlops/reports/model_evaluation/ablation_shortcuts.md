# Ablation des artefacts de collecte (Random Forest 100 arbres, jeu de test)

| Scénario | f1 | recall | precision | fpr | roc_auc |
|---|---|---|---|---|---|
| A_full_url_with_https_www | 0.9975 | 0.9952 | 0.9997 | 0.0002 | 0.9987 |
| B_full_url_normalized | 0.8451 | 0.7703 | 0.9360 | 0.0394 | 0.9078 |
| C_host_only | 0.7801 | 0.6995 | 0.8818 | 0.0701 | 0.8623 |

A atteint ~99,7 % de F1 grâce à `is_https` / `has_www` (100 % des URL légitimes les possèdent) : ce score ne reflète pas
une capacité de détection transférable. B et C mesurent ce que les URL seules permettent réellement.
