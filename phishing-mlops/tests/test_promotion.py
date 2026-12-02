import numpy as np
import yaml

from mlops.registry.promote import POLICY, bootstrap_delta_f1, decide

POLICY_CFG = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
BASE = {"f1": 0.84, "pr_auc": 0.92, "recall": 0.77, "precision": 0.93, "fpr": 0.04}


def _chall(**kw):
    return {**BASE, **kw}


def test_reject_if_gate_failed():
    assert decide("FAIL", BASE, _chall(f1=0.95), POLICY_CFG)["decision"] == "REJECT"


def test_first_deployment_promotes_when_gate_passes():
    r = decide("PASS", None, BASE, POLICY_CFG)
    assert r["decision"] == "PROMOTE" and "premier déploiement" in r["reasons"][0]


def test_promote_on_clear_gain():
    assert decide("PASS", BASE, _chall(f1=0.86, pr_auc=0.93), POLICY_CFG)["decision"] == "PROMOTE"


def test_reject_insufficient_gain():
    r = decide("PASS", BASE, _chall(f1=0.842, pr_auc=0.921), POLICY_CFG)
    assert r["decision"] == "REJECT" and any("gain insuffisant" in x for x in r["reasons"])


def test_reject_recall_regression_even_with_f1_gain():
    r = decide("PASS", BASE, _chall(f1=0.86, recall=0.74), POLICY_CFG)
    assert r["decision"] == "REJECT" and any("rappel" in x for x in r["reasons"])


def test_reject_fpr_increase_and_latency():
    assert decide("PASS", BASE, _chall(f1=0.9, fpr=0.06), POLICY_CFG)["decision"] == "REJECT"
    r = decide("PASS", BASE, _chall(f1=0.9), POLICY_CFG, champ_latency=10, chall_latency=20)
    assert r["decision"] == "REJECT" and any("latence" in x for x in r["reasons"])


def test_bootstrap_ci_orders_better_model_above_zero():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 4000)
    good = np.clip(y * 0.7 + rng.normal(0.15, 0.15, 4000), 0, 1)
    bad = np.clip(y * 0.3 + rng.normal(0.35, 0.25, 4000), 0, 1)
    lo, hi = bootstrap_delta_f1(y, good, bad, 0.5, 100, 1)
    assert lo > 0 and hi >= lo
