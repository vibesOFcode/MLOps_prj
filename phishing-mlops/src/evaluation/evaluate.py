"""Étape 6 — Évaluation finale sur le TEST + comparaison LR vs RF (rapports + MLflow)."""
from __future__ import annotations

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.metrics import ConfusionMatrixDisplay, PrecisionRecallDisplay, RocCurveDisplay  # noqa: E402

from src.common import (  # noqa: E402
    FEATURES_DIR, MODELS_DIR, REPORTS_DIR, TARGET, configure_mlflow, load_params, read_json, write_json,
)
from src.evaluation.metrics import compute_metrics  # noqa: E402
from src.features.url_features import FEATURE_NAMES  # noqa: E402

OUT = REPORTS_DIR / "model_evaluation"
KEYS = ["accuracy", "precision", "recall", "f1", "fpr", "roc_auc", "pr_auc", "brier"]


def main() -> None:
    params = load_params()
    thr = params["train"]["decision_threshold"]
    summary = read_json(MODELS_DIR / "train_summary.json")
    test = pd.read_csv(FEATURES_DIR / "test.csv")
    X, y = test[FEATURE_NAMES], test[TARGET]
    OUT.mkdir(parents=True, exist_ok=True)

    mlflow = configure_mlflow()
    results, probas = {}, {}
    for name, info in summary["models"].items():
        model = joblib.load(MODELS_DIR / f"{name}.joblib")
        p = model.predict_proba(X)[:, 1]
        probas[name] = p
        m = compute_metrics(y, p, thr)
        results[name] = {"train": info["train"], "val": info["val"], "test": m, "run_id": info["run_id"]}
        with mlflow.start_run(run_id=info["run_id"]):
            mlflow.log_metrics({f"test_{k}": v for k, v in m.items() if isinstance(v, float)})

    cand = summary["candidate"]
    # --- figures -------------------------------------------------------------
    fig, ax = plt.subplots(1, 2, figsize=(11, 4.5))
    for name, p in probas.items():
        RocCurveDisplay.from_predictions(y, p, name=name, ax=ax[0])
        PrecisionRecallDisplay.from_predictions(y, p, name=name, ax=ax[1])
    ax[0].set_title("ROC (test)"); ax[1].set_title("Précision–rappel (test, classe phishing)")
    fig.tight_layout(); fig.savefig(OUT / "roc_pr_curves.png", dpi=130); plt.close(fig)

    fig, ax = plt.subplots(1, len(probas), figsize=(5 * len(probas), 4.2))
    for a, (name, p) in zip(ax, probas.items()):
        ConfusionMatrixDisplay.from_predictions(
            y, (p >= thr).astype(int), display_labels=["légitime", "phishing"], ax=a, colorbar=False)
        a.set_title(name)
    fig.tight_layout(); fig.savefig(OUT / "confusion_matrices.png", dpi=130); plt.close(fig)

    rf = joblib.load(MODELS_DIR / "random_forest.joblib")
    imp = pd.Series(rf.named_steps["clf"].feature_importances_, index=FEATURE_NAMES).sort_values(ascending=False)
    imp.rename("importance").to_csv(OUT / "feature_importance_random_forest.csv")

    # --- exports -------------------------------------------------------------
    write_json(
        {"candidate": cand, "candidate_run_id": summary["candidate_run_id"], "selection_metric": summary["selection_metric"],
         "decision_threshold": thr, **results},
        OUT / "evaluation.json",
    )
    write_json({"candidate": cand, **{f"test_{k}": results[cand]["test"][k] for k in KEYS}}, OUT / "metrics.json")

    rows = ["| Modèle | Jeu | " + " | ".join(KEYS) + " |", "|---|---|" + "---|" * len(KEYS)]
    for name, r in results.items():
        for split in ("train", "val", "test"):
            star = " ★" if name == cand and split == "test" else ""
            rows.append(f"| {name}{star} | {split} | " + " | ".join(f"{r[split][k]:.4f}" for k in KEYS) + " |")
    top = "\n".join(f"- `{k}` : {v:.3f}" for k, v in imp.head(10).items())
    md = f"""# Évaluation et comparaison des modèles

Classe positive = **phishing**. Seuil de décision = {thr}. Candidat (★) choisi sur la **validation** ({summary['selection_metric']}) ;
le test n'a servi qu'à cette évaluation finale.

{chr(10).join(rows)}

![ROC / PR](roc_pr_curves.png)
![Matrices de confusion](confusion_matrices.png)

## Variables les plus importantes (Random Forest)
{top}
"""
    (OUT / "model_comparison.md").write_text(md, encoding="utf-8")
    print({n: round(r["test"]["f1"], 4) for n, r in results.items()}, "candidat:", cand)


if __name__ == "__main__":
    main()
