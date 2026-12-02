"""Détection de dérive des données (PSI + KS) et critères de réentraînement.

    python -m mlops.drift.drift build-reference   # profil de référence (validation) -> mlops/drift/reference_profile.json
    python -m mlops.drift.drift check [--current data/features/test.csv]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import yaml
from scipy.stats import ks_2samp

from src.common import (
    FEATURES_DIR,
    MODELS_DIR,
    REPORTS_DIR,
    ROOT,
    load_params,
    read_json,
    write_json,
)
from src.features.url_features import FEATURE_NAMES

PROFILE = ROOT / "mlops" / "drift" / "reference_profile.json"
POLICY = ROOT / "mlops" / "drift" / "retraining_policy.yaml"
OUT = REPORTS_DIR / "drift"
EPS = 1e-4


# ---------------------------------------------------------------- PSI --------
def make_edges(x: np.ndarray, n_bins: int) -> np.ndarray:
    return np.unique(np.quantile(x, np.linspace(0, 1, n_bins + 1)[1:-1]))


def bin_props(x: np.ndarray, edges: np.ndarray) -> np.ndarray:
    idx = np.searchsorted(edges, x, side="left")  # bin i = ]edges[i-1], edges[i]]
    return np.bincount(idx, minlength=len(edges) + 1) / max(len(x), 1)


def psi(ref: np.ndarray, cur: np.ndarray) -> float:
    r, c = np.clip(ref, EPS, None), np.clip(cur, EPS, None)
    return float(np.sum((c - r) * np.log(c / r)))


def psi_status(value: float, policy: dict) -> str:
    if value >= policy["psi"]["significant"]:
        return "significant"
    return "moderate" if value >= policy["psi"]["moderate"] else "stable"


# ------------------------------------------------------- profil de référence --
def build_profile(X_ref: pd.DataFrame, scores_ref: np.ndarray, n_bins: int, top_features: list[str]) -> dict:
    feats = {}
    for f in FEATURE_NAMES:
        e = make_edges(X_ref[f].to_numpy(), n_bins)
        feats[f] = {"edges": e.tolist(), "props": bin_props(X_ref[f].to_numpy(), e).tolist()}
    se = make_edges(scores_ref, n_bins)
    return {"n_rows": len(X_ref), "n_bins": n_bins, "features": feats, "top_features": top_features,
            "score": {"edges": se.tolist(), "props": bin_props(scores_ref, se).tolist()}}


# ---------------------------------------------------------------- contrôle ---
def compute_drift(profile: dict, X_cur: pd.DataFrame, scores_cur: np.ndarray, policy: dict,
                  X_ref_sample: pd.DataFrame | None = None) -> dict:
    rows = {}
    for f in FEATURE_NAMES:
        ref = profile["features"][f]
        v = psi(np.array(ref["props"]), bin_props(X_cur[f].to_numpy(), np.array(ref["edges"])))
        row = {"psi": v, "status": psi_status(v, policy)}
        if X_ref_sample is not None:
            ks = ks_2samp(X_ref_sample[f].to_numpy(), X_cur[f].to_numpy())
            row.update(ks_stat=float(ks.statistic), ks_pvalue=float(ks.pvalue))
        rows[f] = row
    s = profile["score"]
    sv = psi(np.array(s["props"]), bin_props(scores_cur, np.array(s["edges"])))
    n_sig = sum(r["status"] == "significant" for r in rows.values())
    return {
        "n_current_rows": len(X_cur),
        "features": rows,
        "score": {"psi": sv, "status": psi_status(sv, policy)},
        "summary": {
            "n_significant": n_sig,
            "n_moderate": sum(r["status"] == "moderate" for r in rows.values()),
            "share_significant": n_sig / len(rows),
            "top_features_significant": [f for f in profile["top_features"] if rows[f]["status"] == "significant"],
        },
    }


# ------------------------------------------------- critères de réentraînement --
def evaluate_retraining(drift: dict, policy: dict, *, model_age_days: float | None = None,
                        n_new_labeled: int = 0, perf: dict | None = None,
                        days_since_last_retrain: float | None = None) -> dict:
    """Décide s'il faut réentraîner. `perf` = {"n_labeled", "recall", "fpr", "ref_recall", "ref_fpr"} (optionnel)."""
    t, g = policy["triggers"], policy["guards"]
    triggers: list[str] = []

    s = drift["summary"]
    if s["share_significant"] >= t["feature_drift"]["share_significant_features"]:
        triggers.append(f"feature_drift : {s['share_significant']:.0%} des caractéristiques en dérive significative")
    if s["top_features_significant"]:
        triggers.append(f"feature_drift : caractéristiques clés en dérive ({', '.join(s['top_features_significant'])})")
    if drift["score"]["psi"] >= t["prediction_drift"]["psi_significant"]:
        triggers.append(f"prediction_drift : PSI des scores = {drift['score']['psi']:.3f}")

    perf_trigger = False
    if perf and perf["n_labeled"] >= t["performance_degradation"]["min_labeled_samples"]:
        if perf["ref_recall"] - perf["recall"] >= t["performance_degradation"]["max_recall_drop"]:
            triggers.append(f"performance : rappel {perf['recall']:.3f} (réf. {perf['ref_recall']:.3f})")
            perf_trigger = True
        if perf["ref_fpr"] > 0 and perf["fpr"] / perf["ref_fpr"] >= t["performance_degradation"]["max_fpr_ratio"]:
            triggers.append(f"performance : FPR {perf['fpr']:.3f} (réf. {perf['ref_fpr']:.3f})")
            perf_trigger = True

    if model_age_days is not None and model_age_days >= t["scheduled"]["max_model_age_days"]:
        triggers.append(f"scheduled : modèle âgé de {model_age_days:.0f} jours")

    blocked: list[str] = []
    if triggers:
        bypass = perf_trigger and g["performance_bypasses_min_samples"]
        if not bypass and n_new_labeled < g["min_new_labeled_samples"]:
            blocked.append(f"seulement {n_new_labeled} nouvelles données étiquetées (< {g['min_new_labeled_samples']})")
        if days_since_last_retrain is not None and days_since_last_retrain < g["cooldown_days"] and not perf_trigger:
            blocked.append(f"dernier réentraînement il y a {days_since_last_retrain:.0f} j (< {g['cooldown_days']} j)")

    return {"retrain": bool(triggers) and not blocked, "triggers": triggers, "blocked_by": blocked}


def to_markdown(d: dict, decision: dict) -> str:
    rows = sorted(d["features"].items(), key=lambda kv: -kv[1]["psi"])
    lines = ["# Rapport de dérive (référence : jeu de validation)", "",
             f"Lignes courantes : {d['n_current_rows']:,} · PSI des scores : **{d['score']['psi']:.4f}** ({d['score']['status']})", "",
             f"Caractéristiques : {d['summary']['n_significant']} significatives, {d['summary']['n_moderate']} modérées sur {len(rows)}.", "",
             f"## Décision de réentraînement : **{'OUI' if decision['retrain'] else 'NON'}**"]
    lines += [f"- {t}" for t in decision["triggers"]] or ["- aucun déclencheur"]
    lines += [f"- ⛔ {b}" for b in decision["blocked_by"]]
    lines += ["", "## Top 10 des PSI", "| Caractéristique | PSI | KS | Statut |", "|---|---|---|---|"]
    for f, r in rows[:10]:
        lines.append(f"| `{f}` | {r['psi']:.4f} | {r.get('ks_stat', float('nan')):.4f} | {r['status']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["build-reference", "check"])
    ap.add_argument("--current", type=Path, default=FEATURES_DIR / "test.csv")
    ap.add_argument("--model-age-days", type=float, default=None)
    ap.add_argument("--new-labeled", type=int, default=0)
    args = ap.parse_args()

    params, model = load_params(), joblib.load(MODELS_DIR / "candidate.joblib")
    val = pd.read_csv(FEATURES_DIR / "val.csv")

    if args.command == "build-reference":
        imp = pd.read_csv(REPORTS_DIR / "model_evaluation" / "feature_importance_random_forest.csv", index_col=0).iloc[:, 0]
        policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
        top = imp.sort_values(ascending=False).head(policy["triggers"]["feature_drift"]["top_k_important"]).index.tolist()
        prof = build_profile(val[FEATURE_NAMES], model.predict_proba(val[FEATURE_NAMES])[:, 1], params["drift"]["n_bins"], top)
        write_json(prof, PROFILE)
        print("profil de référence écrit, top features :", top)
        return

    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    cur = pd.read_csv(args.current)
    drift = compute_drift(read_json(PROFILE), cur[FEATURE_NAMES], model.predict_proba(cur[FEATURE_NAMES])[:, 1], policy,
                          X_ref_sample=val[FEATURE_NAMES])
    decision = evaluate_retraining(drift, policy, model_age_days=args.model_age_days, n_new_labeled=args.new_labeled)
    write_json({"drift": drift, "retraining_decision": decision, "policy_version": policy["version"],
                "current_data": str(args.current)}, OUT / "drift_report.json")
    (OUT / "drift_report.md").write_text(to_markdown(drift, decision), encoding="utf-8")
    print("réentraînement :", decision)


if __name__ == "__main__":
    main()
