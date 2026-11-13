import numpy as np

from src.evaluation.metrics import compute_metrics


def test_perfect_and_worst():
    y = np.array([0, 0, 1, 1])
    m = compute_metrics(y, np.array([0.1, 0.2, 0.8, 0.9]))
    assert m["f1"] == 1 and m["roc_auc"] == 1 and m["fpr"] == 0
    w = compute_metrics(y, np.array([0.9, 0.8, 0.2, 0.1]))
    assert w["recall"] == 0 and w["fpr"] == 1


def test_confusion_counts_and_threshold():
    y = np.array([1, 1, 1, 0, 0, 0])
    p = np.array([0.9, 0.6, 0.4, 0.55, 0.2, 0.1])
    m = compute_metrics(y, p, 0.5)
    assert (m["tp"], m["fn"], m["fp"], m["tn"]) == (2, 1, 1, 2)
    assert abs(m["precision"] - 2 / 3) < 1e-12 and abs(m["recall"] - 2 / 3) < 1e-12
    assert compute_metrics(y, p, 0.8)["tp"] == 1


def test_single_class_does_not_crash():
    m = compute_metrics(np.zeros(5), np.linspace(0, 1, 5))
    assert np.isnan(m["roc_auc"]) and m["recall"] == 0
