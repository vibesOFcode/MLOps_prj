# Rapport de qualité des données

| Mesure | Valeur |
|---|---|
| Lignes brutes | 235,795 |
| Supprimées : URL invalide | 0 |
| Supprimées : label invalide | 0 |
| Supprimées : labels contradictoires | 0 |
| Supprimées : URL dupliquées | 425 |
| **Lignes après nettoyage** | **235,370** |
| Cellules nulles (après nettoyage) | 0 |
| Domaines distincts | 219,094 |
| Max d'URL pour un même domaine | 1,192 |
| Domaines présents dans les deux classes | 58 |

## Équilibre des classes (positif = phishing)
- Phishing : 100,520 (42.7%) — Légitime : 134,850

## Artefacts de collecte détectés
| | Phishing | Légitime |
|---|---|---|
| URL en https | 48.6% | 100.0% |
| URL préfixée par www. | 41.5% | 100.0% |

Schéma et préfixe « www. » séparent presque parfaitement les classes : ils sont retirés avant l'extraction des caractéristiques.
