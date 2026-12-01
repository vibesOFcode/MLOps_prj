"""Bundle de serving : modèle + métadonnées + profil de dérive, figés pour une version du registre.

Le registre MLflow reste la source de vérité (alias `champion`). L'API ne dépend pas de MLflow :
elle charge un dossier exporté depuis le registre, ce qui rend l'image Docker légère et reproductible.

    python -m serving.bundle export                 # exporte models:/phishing-url-detector@champion -> serving_model/
    python -m serving.bundle export --alias previous
    python -m serving.bundle show                   # affiche serving_model/model_info.json

Contenu de serving_model/ :
    model.joblib            pipeline sklearn (predict_proba[:, 1] = probabilité de phishing)
    model_info.json         version, run_id, tags du registre, métriques de référence (test), empreintes
    reference_profile.json  profil PSI (jeu de validation) calculé AVEC ce modèle (scores comparables)
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import joblib

from src.common import FEATURES_DIR, ROOT, TARGET, load_params, sha256_file, write_json
from src.features.url_features import FEATURE_NAMES, FEATURE_VERSION
from src.training.models import configure_for_serving

DEFAULT_DIR = Path(os.environ.get("MODEL_DIR", ROOT / "serving_model"))


def load_bundle(path: Path | str = DEFAULT_DIR) -> tuple[object, dict, dict]:
    """Charge (modèle, model_info, reference_profile). Lève FileNotFoundError si le bundle est absent."""
    path = Path(path)
    info = json.loads((path / "model_info.json").read_text(encoding="utf-8"))
    model_file = path / "model.joblib"
    digest = sha256_file(model_file)
    if info.get("model_sha256") and info["model_sha256"] != digest:
        raise ValueError(f"empreinte du modèle invalide ({digest[:12]} != {info['model_sha256'][:12]})")
    if info.get("feature_version") != FEATURE_VERSION:
        raise ValueError(f"feature_version du bundle {info.get('feature_version')} != code {FEATURE_VERSION}")
    profile = json.loads((path / "reference_profile.json").read_text(encoding="utf-8"))
    return configure_for_serving(joblib.load(model_file)), info, profile


def export(alias: str = "champion", out: Path = DEFAULT_DIR) -> dict:
    import pandas as pd
    import yaml
    from mlflow import MlflowClient

    from mlops.drift.drift import POLICY, build_profile
    from src.common import configure_mlflow
    from src.evaluation.metrics import compute_metrics

    params = load_params()
    name, thr = params["mlflow"]["model_name"], params["train"]["decision_threshold"]
    mlflow = configure_mlflow()
    client = MlflowClient()
    mv = client.get_model_version_by_alias(name, alias)
    model = configure_for_serving(mlflow.sklearn.load_model(f"models:/{name}/{mv.version}"))

    # Métriques de référence du modèle servi, recalculées sur le test figé (mêmes chiffres que le gate).
    test = pd.read_csv(FEATURES_DIR / "test.csv")
    ref = compute_metrics(test[TARGET], model.predict_proba(test[FEATURE_NAMES])[:, 1], thr)

    val = pd.read_csv(FEATURES_DIR / "val.csv")
    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    imp = getattr(model[-1], "feature_importances_", None)
    if imp is None:  # régression logistique : |coefficients|
        imp = abs(model[-1].coef_[0])
    k = policy["triggers"]["feature_drift"]["top_k_important"]
    top = [f for _, f in sorted(zip(imp, FEATURE_NAMES, strict=True), reverse=True)][:k]
    profile = build_profile(val[FEATURE_NAMES], model.predict_proba(val[FEATURE_NAMES])[:, 1], params["drift"]["n_bins"], top)

    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "model.joblib.tmp"
    joblib.dump(model, tmp)
    tmp.replace(out / "model.joblib")
    write_json(profile, out / "reference_profile.json")
    info = {
        "model_name": name,
        "version": int(mv.version),
        "alias": alias,
        "aliases": list(mv.aliases),
        "run_id": mv.run_id,
        "tags": dict(mv.tags),
        "feature_version": FEATURE_VERSION,
        "feature_names": FEATURE_NAMES,
        "decision_threshold": thr,
        "reference_metrics": {k: ref[k] for k in ("f1", "recall", "precision", "fpr", "roc_auc", "pr_auc")},
        "model_sha256": sha256_file(out / "model.joblib"),
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    write_json(info, out / "model_info.json")
    return info


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["export", "show"])
    ap.add_argument("--alias", default="champion")
    ap.add_argument("--out", type=Path, default=DEFAULT_DIR)
    a = ap.parse_args()
    if a.command == "export":
        info = export(a.alias, a.out)
        print(f"Bundle exporté : {info['model_name']} v{info['version']} (@{a.alias}) -> {a.out}")
    else:
        print((a.out / "model_info.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
