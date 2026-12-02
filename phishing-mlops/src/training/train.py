"""Étape 5 — Entraîne Logistic Regression et Random Forest, trace tout dans MLflow.

Le modèle candidat est choisi sur la VALIDATION (params.train.selection_metric).
Le jeu de test n'est pas lu ici : il est utilisé une seule fois, à l'étape evaluate.
"""
from __future__ import annotations

import time

import joblib
import pandas as pd

from src.common import (
    FEATURES_DIR,
    MODELS_DIR,
    RAW_DIR,
    TARGET,
    configure_mlflow,
    ensure_experiment,
    git_commit,
    load_params,
    read_json,
    sha256_file,
    write_json,
)
from src.evaluation.metrics import compute_metrics
from src.features.url_features import FEATURE_NAMES, FEATURE_VERSION
from src.training.models import BUILDERS


def load_xy(name: str) -> tuple[pd.DataFrame, pd.Series]:
    df = pd.read_csv(FEATURES_DIR / f"{name}.csv")
    return df[FEATURE_NAMES], df[TARGET]


def main() -> None:
    from mlflow.models import infer_signature

    params = load_params()
    tp = params["train"]
    assert read_json(FEATURES_DIR / "schema.json")["feature_names"] == FEATURE_NAMES, "schéma de features désynchronisé"

    mlflow = configure_mlflow()
    exp_id = ensure_experiment(mlflow, params["mlflow"]["experiment"])
    X_tr, y_tr = load_xy("train")
    X_va, y_va = load_xy("val")
    data_sha = sha256_file(RAW_DIR / params["ingest"]["csv_name"])

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    summary: dict = {"models": {}, "selection_metric": tp["selection_metric"]}

    for name, builder in BUILDERS.items():
        cfg = tp[name]
        model = builder(cfg, tp["seed"])
        with mlflow.start_run(experiment_id=exp_id, run_name=name) as run:
            mlflow.set_tags({
                "stage": "training", "model_type": name, "feature_version": FEATURE_VERSION,
                "data_sha256": data_sha, "git_commit": git_commit() or "unknown",
            })
            mlflow.log_params({f"{name}.{k}": v for k, v in cfg.items()})
            mlflow.log_params({"seed": tp["seed"], "decision_threshold": tp["decision_threshold"],
                               "n_features": len(FEATURE_NAMES), "n_train": len(X_tr)})

            t0 = time.perf_counter()
            model.fit(X_tr, y_tr)
            fit_s = time.perf_counter() - t0

            m_train = compute_metrics(y_tr, model.predict_proba(X_tr)[:, 1], tp["decision_threshold"])
            m_val = compute_metrics(y_va, model.predict_proba(X_va)[:, 1], tp["decision_threshold"])
            for prefix, m in (("train", m_train), ("val", m_val)):
                mlflow.log_metrics({f"{prefix}_{k}": v for k, v in m.items() if isinstance(v, float) or k in ("n",)})
            mlflow.log_metric("fit_seconds", fit_s)

            sig = infer_signature(X_tr.head(100), model.predict_proba(X_tr.head(100))[:, 1])
            # Type Tree autorisé explicitement : modèle produit par ce pipeline (source de confiance).
            mlflow.sklearn.log_model(
                model, name="model", signature=sig, input_example=X_tr.head(3),
                skops_trusted_types=["sklearn.tree._tree.Tree"],
            )

            joblib.dump(model, MODELS_DIR / f"{name}.joblib")
            summary["models"][name] = {
                "run_id": run.info.run_id, "fit_seconds": fit_s,
                "train": m_train, "val": m_val,
            }
            print(f"{name}: val f1={m_val['f1']:.4f} pr_auc={m_val['pr_auc']:.4f} ({fit_s:.1f}s)")

    metric = tp["selection_metric"]
    best = max(summary["models"], key=lambda n: summary["models"][n]["val"][metric])
    summary["candidate"] = best
    summary["candidate_run_id"] = summary["models"][best]["run_id"]
    summary["feature_version"] = FEATURE_VERSION
    summary["data_sha256"] = data_sha
    summary["mlflow_experiment_id"] = exp_id
    joblib.dump(joblib.load(MODELS_DIR / f"{best}.joblib"), MODELS_DIR / "candidate.joblib")
    write_json(summary, MODELS_DIR / "train_summary.json")
    print(f"Candidat : {best}")


if __name__ == "__main__":
    main()
