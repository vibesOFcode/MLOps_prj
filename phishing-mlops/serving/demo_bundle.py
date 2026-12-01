"""Bundle miniature entraîné sur des URL synthétiques : tests et smoke test Docker en CI (sans le vrai dataset).

    python -m serving.demo_bundle /tmp/bundle
NE PAS SERVIR EN PRODUCTION : modèle jouet, métriques de référence fictives.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

import joblib
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline

from mlops.drift.drift import build_profile
from src.common import sha256_file, write_json
from src.features.url_features import (
    FEATURE_NAMES,
    FEATURE_VERSION,
    extract_features_df,
)

LEGIT = ["https://www.example{}.com", "https://www.site{}.org", "https://www.news{}.net"]
PHISH = ["http://secure-login{}.verify-account.xyz/signin?id={}", "http://192.168.0.{}/paypal/update.php?u={}",
         "http://bank{}-confirm.top/wallet/login.html?x={}"]


def synthetic_urls(n: int, seed: int) -> tuple[list[str], list[int]]:
    rnd = random.Random(seed)
    urls, y = [], []
    for i in range(n):
        if i % 2:
            urls.append(rnd.choice(PHISH).format(rnd.randint(1, 250), rnd.randint(1, 99999)))
            y.append(1)
        else:
            urls.append(rnd.choice(LEGIT).format(rnd.randint(1, 9999)))
            y.append(0)
    return urls, y


def make_demo_bundle(d: Path, version: int = 7) -> Path:
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    urls, y = synthetic_urls(400, 0)
    X = extract_features_df(urls)
    model = Pipeline([("clf", RandomForestClassifier(n_estimators=20, random_state=0))]).fit(X, y)
    joblib.dump(model, d / "model.joblib")
    write_json(build_profile(X, model.predict_proba(X)[:, 1], 10, FEATURE_NAMES[:5]), d / "reference_profile.json")
    write_json({
        "model_name": "phishing-url-detector", "version": version, "alias": "champion", "aliases": ["champion"],
        "run_id": "testrun", "tags": {"quality_gate": "PASS", "candidate_type": "random_forest"},
        "feature_version": FEATURE_VERSION, "feature_names": FEATURE_NAMES, "decision_threshold": 0.5,
        "reference_metrics": {"f1": 0.9, "recall": 0.9, "precision": 0.9, "fpr": 0.05, "roc_auc": 0.95, "pr_auc": 0.95},
        "model_sha256": sha256_file(d / "model.joblib"), "exported_at": "2026-01-01T00:00:00+00:00",
    }, d / "model_info.json")
    return d


if __name__ == "__main__":
    print(make_demo_bundle(Path(sys.argv[1] if len(sys.argv) > 1 else "serving_model_demo")))
