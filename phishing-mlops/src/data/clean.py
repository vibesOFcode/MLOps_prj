"""Étape 2 — Nettoyage + rapport de qualité des données.

Règles (toutes comptées dans le rapport) :
  1. URL absente / vide / sans schéma http(s)  -> supprimée
  2. URL dupliquée                              -> on garde la 1re occurrence
  3. URL avec labels contradictoires            -> toutes les occurrences supprimées
  4. label hors {0,1}                           -> supprimée
Cible recodée : is_phishing = 1 - label  (la classe positive devient « phishing »).
"""
from __future__ import annotations

import pandas as pd

from src.common import (
    INTERIM_DIR,
    RAW_DIR,
    REPORTS_DIR,
    TARGET,
    load_params,
    write_json,
)
from src.features.url_parsing import group_key

KEEP = ["URL", "label"]


def clean_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    stats: dict = {"n_rows_raw": len(df)}
    df = df[KEEP].copy()
    df["URL"] = df["URL"].astype("string").str.strip()

    bad_url = df["URL"].isna() | ~df["URL"].fillna("").str.match(r"^https?://\S+$")
    stats["removed_invalid_url"] = int(bad_url.sum())
    df = df[~bad_url]

    bad_label = ~df["label"].isin([0, 1])
    stats["removed_invalid_label"] = int(bad_label.sum())
    df = df[~bad_label]

    conflict = df.groupby("URL")["label"].transform("nunique") > 1
    stats["removed_conflicting_labels"] = int(conflict.sum())
    df = df[~conflict]

    dup = df.duplicated("URL", keep="first")
    stats["removed_duplicate_urls"] = int(dup.sum())
    df = df[~dup]

    df[TARGET] = (1 - df["label"]).astype(int)
    df["group"] = df["URL"].map(group_key)
    df = df[["URL", "group", TARGET]].reset_index(drop=True)
    stats["n_rows_clean"] = len(df)
    return df, stats


def quality_report(raw: pd.DataFrame, clean: pd.DataFrame, stats: dict) -> dict:
    https = clean["URL"].str.startswith("https://")
    www = clean["URL"].str.contains(r"^https?://www\.", regex=True)
    by = clean[TARGET]
    g = clean.groupby("group")[TARGET].agg(["size", "nunique"])
    return {
        **stats,
        "null_cells_clean": int(clean.isna().sum().sum()),
        "n_distinct_groups": len(g),
        "max_urls_per_group": int(g["size"].max()),
        "groups_with_both_classes": int((g["nunique"] > 1).sum()),
        "class_balance": {
            "phishing": int((by == 1).sum()),
            "legitimate": int((by == 0).sum()),
            "phishing_rate": float(by.mean()),
        },
        "url_length": {
            "mean_phishing": float(clean.loc[by == 1, "URL"].str.len().mean()),
            "mean_legitimate": float(clean.loc[by == 0, "URL"].str.len().mean()),
        },
        "collection_artifacts": {
            "https_rate_phishing": float(https[by == 1].mean()),
            "https_rate_legitimate": float(https[by == 0].mean()),
            "www_rate_phishing": float(www[by == 1].mean()),
            "www_rate_legitimate": float(www[by == 0].mean()),
            "note": "Schéma et préfixe « www. » séparent presque parfaitement les classes : "
                    "ils sont retirés avant l'extraction des caractéristiques.",
        },
        "raw_columns": list(raw.columns),
    }


def to_markdown(r: dict) -> str:
    c, a = r["class_balance"], r["collection_artifacts"]
    return f"""# Rapport de qualité des données

| Mesure | Valeur |
|---|---|
| Lignes brutes | {r['n_rows_raw']:,} |
| Supprimées : URL invalide | {r['removed_invalid_url']:,} |
| Supprimées : label invalide | {r['removed_invalid_label']:,} |
| Supprimées : labels contradictoires | {r['removed_conflicting_labels']:,} |
| Supprimées : URL dupliquées | {r['removed_duplicate_urls']:,} |
| **Lignes après nettoyage** | **{r['n_rows_clean']:,}** |
| Cellules nulles (après nettoyage) | {r['null_cells_clean']} |
| Domaines distincts | {r['n_distinct_groups']:,} |
| Max d'URL pour un même domaine | {r['max_urls_per_group']:,} |
| Domaines présents dans les deux classes | {r['groups_with_both_classes']} |

## Équilibre des classes (positif = phishing)
- Phishing : {c['phishing']:,} ({c['phishing_rate']:.1%}) — Légitime : {c['legitimate']:,}

## Artefacts de collecte détectés
| | Phishing | Légitime |
|---|---|---|
| URL en https | {a['https_rate_phishing']:.1%} | {a['https_rate_legitimate']:.1%} |
| URL préfixée par www. | {a['www_rate_phishing']:.1%} | {a['www_rate_legitimate']:.1%} |

{a['note']}
"""


def main() -> None:
    p = load_params()
    raw = pd.read_csv(RAW_DIR / p["ingest"]["csv_name"], encoding="utf-8-sig")
    clean, stats = clean_dataframe(raw)
    INTERIM_DIR.mkdir(parents=True, exist_ok=True)
    clean.to_csv(INTERIM_DIR / "clean.csv", index=False)
    rep = quality_report(raw, clean, stats)
    rep["expected_rows"] = p["ingest"]["expected_rows"]
    rep["raw_rows_match_expected"] = int(stats["n_rows_raw"] == p["ingest"]["expected_rows"])
    out = REPORTS_DIR / "data_quality"
    write_json(rep, out / "data_quality.json")
    (out / "data_quality.md").write_text(to_markdown(rep), encoding="utf-8")
    print(f"{stats['n_rows_raw']} -> {stats['n_rows_clean']} lignes")


if __name__ == "__main__":
    main()
