"""Étape 4 — Extraction des caractéristiques pour chaque split + schéma."""
from __future__ import annotations

import pandas as pd

from src.common import FEATURES_DIR, PROCESSED_DIR, TARGET, write_json
from src.features.url_features import (
    FEATURE_NAMES,
    FEATURE_VERSION,
    extract_features_df,
)


def main() -> None:
    FEATURES_DIR.mkdir(parents=True, exist_ok=True)
    for name in ("train", "val", "test"):
        df = pd.read_csv(PROCESSED_DIR / f"{name}.csv")
        X = extract_features_df(df["URL"])
        X[TARGET] = df[TARGET].values
        X.to_csv(FEATURES_DIR / f"{name}.csv", index=False)
        print(name, X.shape)
    write_json(
        {"feature_version": FEATURE_VERSION, "feature_names": FEATURE_NAMES, "target": TARGET},
        FEATURES_DIR / "schema.json",
    )


if __name__ == "__main__":
    main()
