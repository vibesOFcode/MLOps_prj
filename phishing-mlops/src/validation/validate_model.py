"""Contrôles de robustesse et de performance d'inférence du modèle candidat."""
from __future__ import annotations

import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from src.common import MODELS_DIR, PROCESSED_DIR
from src.features.url_features import extract_features_df
from src.features.url_parsing import normalize_url
from src.training.models import configure_for_serving


def _predict(model, urls) -> np.ndarray:
    return model.predict_proba(extract_features_df(list(urls)))[:, 1]


def model_measurements(seed: int = 0, threshold: float = 0.5, path: Path | None = None) -> dict:
    """Mesures de robustesse du modèle `path` (défaut : models/candidate.joblib, celui du pipeline DVC)."""
    path = path or MODELS_DIR / "candidate.joblib"
    model = configure_for_serving(joblib.load(path))  # même configuration que l'API (serving/bundle.py)
    test = pd.read_csv(PROCESSED_DIR / "test.csv").sample(500, random_state=seed)
    urls = test["URL"].tolist()

    p1, p2 = _predict(model, urls), _predict(model, urls)
    base = (p1 >= threshold)

    # Invariance au schéma et à « www. » (artefacts de collecte à ne pas apprendre)
    variants = {
        "http": [("http://" + normalize_url(u)) for u in urls],
        "https_www": [("https://www." + normalize_url(u)) for u in urls],
        "https_bare": [("https://" + normalize_url(u)) for u in urls],
    }
    invariance = min(float(((_predict(model, v) >= threshold) == base).mean()) for v in variants.values())

    # Sensibilité au chemin : les URL légitimes du jeu sont toutes des pages d'accueil (artefact).
    legit = [u for u, y in zip(urls, test["is_phishing"]) if y == 0]
    with_path = [u.rstrip("/") + "/index.html" for u in legit]
    path_flip = float(((_predict(model, with_path) >= threshold) & ~(_predict(model, legit) >= threshold)).mean())

    # Latence d'une requête unitaire (extraction + prédiction), comme dans /predict.
    lat = []
    for u in urls[:150]:
        t0 = time.perf_counter()
        model.predict_proba(extract_features_df([u]))
        lat.append((time.perf_counter() - t0) * 1000)

    return {
        "proba_in_range": int(bool(((p1 >= 0) & (p1 <= 1)).all())),
        "deterministic": int(bool(np.allclose(p1, p2))),
        "scheme_www_invariance": invariance,
        "legit_path_flip_rate": path_flip,
        "latency_p50_ms": float(np.percentile(lat, 50)),
        "latency_p95_ms": float(np.percentile(lat, 95)),
        "size_mb": path.stat().st_size / 1e6,
        "n_legit_probed": len(legit),
    }
