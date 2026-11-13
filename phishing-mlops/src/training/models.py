"""Définition des modèles comparés."""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler


def build_logistic_regression(cfg: dict, seed: int) -> Pipeline:
    # Tous les descripteurs sont >= 0 et à longue traîne : log1p puis standardisation.
    return Pipeline(
        [
            ("log1p", FunctionTransformer(np.log1p, feature_names_out="one-to-one")),
            ("scale", StandardScaler()),
            ("clf", LogisticRegression(random_state=seed, **cfg)),
        ]
    )


def build_random_forest(cfg: dict, seed: int) -> Pipeline:
    return Pipeline([("clf", RandomForestClassifier(random_state=seed, **cfg))])


BUILDERS = {
    "logistic_regression": build_logistic_regression,
    "random_forest": build_random_forest,
}
