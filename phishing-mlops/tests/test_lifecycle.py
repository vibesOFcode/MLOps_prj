"""Tests de la logique de rollback, du journal de décisions et de l'analyse du feedback (sans MLflow)."""
from __future__ import annotations

import json

import pandas as pd
import yaml

import mlops.lifecycle.decision_log as dl
from mlops.drift.drift import POLICY, build_profile
from mlops.feedback.analyze import actions, analyze
from mlops.registry.rollback import plan_rollback
from src.features.url_features import FEATURE_NAMES, extract_features_df


def test_rollback_to_previous():
    r = plan_rollback("2", "1", None, "PASS")
    assert r["decision"] == "ROLLBACK" and r["from_version"] == 2 and r["to_version"] == 1


def test_rollback_refusals():
    assert plan_rollback(None, "1", None, "PASS")["decision"] == "REFUSED"          # pas de champion
    assert plan_rollback("2", None, None, None)["decision"] == "REFUSED"            # pas de cible
    assert plan_rollback("2", "1", "2", "PASS")["decision"] == "REFUSED"            # cible = champion
    r = plan_rollback("2", "1", None, "FAIL")                                       # cible sans gate PASS
    assert r["decision"] == "REFUSED" and "Quality Gate" in r["reasons"][0]


def test_decision_log_append_only(tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "LOG", tmp_path / "log.jsonl")
    dl.log_decision("promotion", "REJECT", ["gain insuffisant"], version=2)
    dl.log_decision("rollback", "ROLLBACK", ["incident"], to_version=1)
    rows = dl.read_log()
    assert [r["decision"] for r in rows] == ["REJECT", "ROLLBACK"] and rows[0]["version"] == 2


def _frame(urls, labels, scores, preds):
    X = extract_features_df(urls)
    return pd.DataFrame({"score": scores, "pred": preds, "true_label": labels,
                         "features": [json.dumps(r) for r in X.to_dict("records")]})


def _setup():
    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    base = [f"https://www.site{i}.com" for i in range(300)] + [f"http://login{i}.verify.xyz/a?b={i}" for i in range(300)]
    X = extract_features_df(base)
    profile = build_profile(X, [0.1] * 300 + [0.9] * 300, 10, FEATURE_NAMES[:5])
    info = {"version": 1, "decision_threshold": 0.5,
            "reference_metrics": {"recall": 0.77, "fpr": 0.04, "precision": 0.93, "f1": 0.85}}
    return policy, base, profile, info


def test_feedback_stable_no_action():
    policy, base, profile, info = _setup()
    df = _frame(base, [0] * 300 + [1] * 300, [0.1] * 300 + [0.9] * 300, [0] * 300 + [1] * 300)
    res = analyze(df, info, profile, policy)
    assert res["online_performance"]["fpr"] == 0 and not res["retraining_decision"]["retrain"]
    res["actions"] = actions(res)
    assert res["actions"] == ["aucune action : système nominal"]


def test_feedback_degraded_triggers_retraining():
    policy, base, profile, info = _setup()
    deep = [f"https://www.site{i}.com/docs/guide/page-{i}.html?lang=fr" for i in range(300)]
    urls = deep + base[300:]
    df = _frame(urls, [0] * 300 + [1] * 300, [0.8] * 300 + [0.9] * 300, [1] * 300 + [1] * 300)  # légitimes profonds -> FP
    res = analyze(df, info, profile, policy)
    assert res["online_performance"]["fpr"] == 1.0
    d = res["retraining_decision"]
    assert d["retrain"] and any("performance" in t for t in d["triggers"])  # la dégradation contourne le garde-fou de volume
    assert any("FPR" in a for a in actions({**res}))
