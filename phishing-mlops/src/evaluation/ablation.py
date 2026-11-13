"""Ablation des artefacts de collecte (hors pipeline DVC : `make ablation`).

Quantifie l'effet de trois choix de caractéristiques avec le même Random Forest :
  A. URL complète + indicateurs https / www   (FUITE : reproduit les scores « trop beaux » de la littérature)
  B. URL complète normalisée (sans schéma ni www) — choix retenu dans le pipeline
  C. Hôte seul (aucune information de chemin)      — robuste à l'artefact « page d'accueil »
"""
from __future__ import annotations

import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from src.common import PROCESSED_DIR, REPORTS_DIR, TARGET, load_params, write_json
from src.evaluation.metrics import compute_metrics
from src.features.url_features import extract_features_df
from src.features.url_parsing import parse_url


def _leaky(d: pd.DataFrame) -> pd.DataFrame:
    X = extract_features_df(d["URL"])
    X["is_https"] = d["URL"].str.startswith("https://").astype(float).values
    X["has_www"] = d["URL"].str.contains(r"^https?://www\.", regex=True).astype(float).values
    return X


SCENARIOS = {
    "A_full_url_with_https_www": _leaky,
    "B_full_url_normalized": lambda d: extract_features_df(d["URL"]),
    "C_host_only": lambda d: extract_features_df([parse_url(u).host for u in d["URL"]]),
}


def main() -> None:
    p = load_params()["train"]
    sp = {n: pd.read_csv(PROCESSED_DIR / f"{n}.csv") for n in ("train", "val", "test")}
    out = {}
    for tag, fn in SCENARIOS.items():
        X = {n: fn(d) for n, d in sp.items()}
        rf = RandomForestClassifier(n_estimators=100, max_depth=24, min_samples_leaf=3, n_jobs=-1,
                                    class_weight="balanced_subsample", random_state=p["seed"])
        rf.fit(X["train"], sp["train"][TARGET])
        out[tag] = {s: compute_metrics(sp[s][TARGET], rf.predict_proba(X[s])[:, 1], p["decision_threshold"]) for s in ("val", "test")}
        print(tag, round(out[tag]["test"]["f1"], 4))
    write_json(out, REPORTS_DIR / "model_evaluation" / "ablation_shortcuts.json")
    keys = ["f1", "recall", "precision", "fpr", "roc_auc"]
    lines = ["# Ablation des artefacts de collecte (Random Forest 100 arbres, jeu de test)", "",
             "| Scénario | " + " | ".join(keys) + " |", "|---|" + "---|" * len(keys)]
    for tag, r in out.items():
        lines.append(f"| {tag} | " + " | ".join(f"{r['test'][k]:.4f}" for k in keys) + " |")
    lines += ["", "A atteint ~99,7 % de F1 grâce à `is_https` / `has_www` (100 % des URL légitimes les possèdent) : ce score ne reflète pas",
              "une capacité de détection transférable. B et C mesurent ce que les URL seules permettent réellement."]
    (REPORTS_DIR / "model_evaluation" / "ablation_shortcuts.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
