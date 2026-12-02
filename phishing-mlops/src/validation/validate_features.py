"""Mesures de validation sur la matrice de caractéristiques."""
from __future__ import annotations

import numpy as np
import pandas as pd

from src.common import FEATURES_DIR, PROCESSED_DIR, TARGET, read_json
from src.features.url_features import (
    FEATURE_NAMES,
    FEATURE_VERSION,
    extract_features_df,
)


def feature_measurements(n_recompute: int = 300, seed: int = 0) -> dict:
    schema = read_json(FEATURES_DIR / "schema.json")
    frames = {n: pd.read_csv(FEATURES_DIR / f"{n}.csv") for n in ("train", "val", "test")}
    X_all = pd.concat([f[FEATURE_NAMES] for f in frames.values()])

    same_cols = all(list(f.columns) == FEATURE_NAMES + [TARGET] for f in frames.values())
    schema_ok = same_cols and schema["feature_names"] == FEATURE_NAMES and schema["feature_version"] == FEATURE_VERSION

    # Cohérence entraînement / serving : on ré-extrait depuis l'URL brute et on compare.
    urls = pd.read_csv(PROCESSED_DIR / "test.csv")
    sample = urls.sample(min(n_recompute, len(urls)), random_state=seed)
    fresh = extract_features_df(sample["URL"]).to_numpy()
    stored = frames["test"].loc[sample.index, FEATURE_NAMES].to_numpy()

    train = frames["train"][FEATURE_NAMES]
    return {
        "n_features": len(FEATURE_NAMES),
        "feature_version": FEATURE_VERSION,
        "schema_matches": int(schema_ok),
        "nan_count": int(X_all.isna().sum().sum()),
        "inf_count": int(np.isinf(X_all.to_numpy()).sum()),
        "negative_count": int((X_all.to_numpy() < 0).sum()),
        "constant_features": int((train.nunique() <= 1).sum()),
        "recompute_max_abs_diff": float(np.abs(fresh - stored).max()),
    }
