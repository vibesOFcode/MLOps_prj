import numpy as np
import pandas as pd
import yaml

from mlops.drift.drift import (
    POLICY,
    bin_props,
    build_profile,
    compute_drift,
    evaluate_retraining,
    psi,
)
from src.features.url_features import FEATURE_NAMES

POL = yaml.safe_load(POLICY.read_text(encoding="utf-8"))


def _frame(rng, n=5000, shift=0.0):
    return pd.DataFrame({f: rng.gamma(2.0, 2.0, n) + shift for f in FEATURE_NAMES})


def test_psi_identical_is_zero_and_shift_is_large():
    rng = np.random.default_rng(0)
    a, b = rng.normal(0, 1, 20000), rng.normal(1.5, 1, 20000)
    edges = np.unique(np.quantile(a, np.linspace(0, 1, 11)[1:-1]))
    assert psi(bin_props(a, edges), bin_props(a, edges)) == 0
    assert psi(bin_props(a, edges), bin_props(b, edges)) > 0.25


def test_discrete_binary_feature_binning():
    x = np.array([0] * 90 + [1] * 10, dtype=float)
    edges = np.unique(np.quantile(x, np.linspace(0, 1, 11)[1:-1]))
    props = bin_props(x, edges)
    assert abs(props.sum() - 1) < 1e-12 and len(props) == len(edges) + 1


def test_no_drift_on_same_distribution_and_no_retrain():
    rng = np.random.default_rng(1)
    ref, cur = _frame(rng), _frame(rng)
    prof = build_profile(ref, rng.beta(2, 5, 5000), 10, FEATURE_NAMES[:5])
    d = compute_drift(prof, cur, rng.beta(2, 5, 5000), POL)
    assert d["summary"]["n_significant"] == 0
    assert evaluate_retraining(d, POL, n_new_labeled=50000)["retrain"] is False


def test_strong_shift_detected_and_triggers_retraining():
    rng = np.random.default_rng(2)
    ref = _frame(rng)
    prof = build_profile(ref, rng.beta(2, 5, 5000), 10, FEATURE_NAMES[:5])
    cur = _frame(rng, shift=6.0)
    d = compute_drift(prof, cur, rng.beta(5, 2, 5000), POL, X_ref_sample=ref)
    assert d["summary"]["share_significant"] > 0.9 and d["score"]["status"] == "significant"
    assert all(r["ks_pvalue"] < 0.01 for r in d["features"].values())
    r = evaluate_retraining(d, POL, n_new_labeled=30000)
    assert r["retrain"] and any("feature_drift" in t for t in r["triggers"]) and any("prediction_drift" in t for t in r["triggers"])


def _drifted():
    return {"summary": {"share_significant": 0.5, "top_features_significant": ["path_len"]}, "score": {"psi": 0.4}}


def test_guard_blocks_retraining_without_enough_labeled_data():
    r = evaluate_retraining(_drifted(), POL, n_new_labeled=100)
    assert not r["retrain"] and r["triggers"] and r["blocked_by"]


def test_performance_degradation_bypasses_sample_guard():
    quiet = {"summary": {"share_significant": 0.0, "top_features_significant": []}, "score": {"psi": 0.0}}
    perf = {"n_labeled": 800, "recall": 0.70, "fpr": 0.04, "ref_recall": 0.77, "ref_fpr": 0.04}
    r = evaluate_retraining(quiet, POL, n_new_labeled=0, perf=perf, days_since_last_retrain=1)
    assert r["retrain"] and "performance" in r["triggers"][0]


def test_performance_signal_ignored_below_min_labeled():
    quiet = {"summary": {"share_significant": 0.0, "top_features_significant": []}, "score": {"psi": 0.0}}
    perf = {"n_labeled": 50, "recall": 0.1, "fpr": 0.5, "ref_recall": 0.77, "ref_fpr": 0.04}
    assert evaluate_retraining(quiet, POL, perf=perf)["triggers"] == []


def test_scheduled_trigger_and_cooldown():
    quiet = {"summary": {"share_significant": 0.0, "top_features_significant": []}, "score": {"psi": 0.0}}
    assert evaluate_retraining(quiet, POL, model_age_days=120, n_new_labeled=25000)["retrain"]
    r = evaluate_retraining(quiet, POL, model_age_days=120, n_new_labeled=25000, days_since_last_retrain=2)
    assert not r["retrain"] and any("dernier réentraînement" in b for b in r["blocked_by"])
