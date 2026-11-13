"""Métriques de classification. Classe positive = phishing (is_phishing = 1)."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score


def compute_metrics(y_true, y_proba, threshold: float = 0.5) -> dict[str, float]:
    y_true = np.asarray(y_true).astype(int)
    y_proba = np.asarray(y_proba, dtype=float)
    y_pred = (y_proba >= threshold).astype(int)

    tp = int(((y_pred == 1) & (y_true == 1)).sum())
    tn = int(((y_pred == 0) & (y_true == 0)).sum())
    fp = int(((y_pred == 1) & (y_true == 0)).sum())
    fn = int(((y_pred == 0) & (y_true == 1)).sum())

    def div(a: float, b: float) -> float:
        return a / b if b else 0.0

    precision = div(tp, tp + fp)
    recall = div(tp, tp + fn)
    both_classes = len(np.unique(y_true)) == 2
    return {
        "n": int(len(y_true)),
        "accuracy": div(tp + tn, len(y_true)),
        "precision": precision,
        "recall": recall,
        "f1": div(2 * precision * recall, precision + recall),
        "fpr": div(fp, fp + tn),
        "fnr": div(fn, fn + tp),
        "roc_auc": float(roc_auc_score(y_true, y_proba)) if both_classes else float("nan"),
        "pr_auc": float(average_precision_score(y_true, y_proba)) if both_classes else float("nan"),
        "brier": float(brier_score_loss(y_true, y_proba)),
        "tp": tp, "tn": tn, "fp": fp, "fn": fn,
    }
