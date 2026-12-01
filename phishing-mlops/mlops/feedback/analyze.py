"""Exploite le feedback de production : performance réelle, dérive, décision de réentraînement, file de revue.

    python -m mlops.feedback.analyze                          # runtime/feedback.db, modèle du bundle courant
    python -m mlops.feedback.analyze --db runtime/feedback.db --since 2026-11-29T20:00:00

Sorties :
    reports/lifecycle/feedback_report.{json,md}   métriques en ligne vs référence, dérive, décision (policy retraining_policy.yaml)
    runtime/review_queue.csv                      erreurs du modèle (FP / FN) à faire relire puis à verser au prochain jeu d'entraînement
Chaque exécution ajoute une ligne au journal de décisions (kind = retraining).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from mlops.drift.drift import POLICY, compute_drift, evaluate_retraining
from mlops.lifecycle.decision_log import log_decision
from serving.bundle import DEFAULT_DIR
from src.common import REPORTS_DIR, ROOT, read_json, write_json
from src.evaluation.metrics import compute_metrics
from src.features.url_features import FEATURE_NAMES

OUT = REPORTS_DIR / "lifecycle"


def load_feedback(db: Path, version: int | None, since: str | None) -> pd.DataFrame:
    q = ("SELECT p.prediction_id, p.ts, p.url, p.score, p.is_phishing AS pred, p.model_version, p.features, "
         "f.true_label FROM predictions p LEFT JOIN feedback f USING(prediction_id) WHERE 1=1")
    args: list = []
    if version is not None:
        q += " AND p.model_version = ?"
        args.append(version)
    if since:
        q += " AND p.ts >= ?"
        args.append(since)
    with sqlite3.connect(db) as c:
        return pd.read_sql_query(q, c, params=args)


def analyze(df: pd.DataFrame, info: dict, profile: dict, policy: dict) -> dict:
    lab = df.dropna(subset=["true_label"])
    ref = info["reference_metrics"]
    perf = None
    if len(lab):
        m = compute_metrics(lab["true_label"].astype(int), lab["score"], info["decision_threshold"])
        perf = {"n_labeled": int(len(lab)), "recall": m["recall"], "fpr": m["fpr"], "precision": m["precision"], "f1": m["f1"],
                "ref_recall": ref["recall"], "ref_fpr": ref["fpr"], "tp": m["tp"], "fp": m["fp"], "fn": m["fn"], "tn": m["tn"]}
    X = pd.DataFrame([json.loads(s) for s in df["features"]], columns=FEATURE_NAMES)
    drift = compute_drift(profile, X, df["score"].to_numpy(), policy) if len(df) else None
    decision = evaluate_retraining(drift, policy, perf=perf, n_new_labeled=int(len(lab))) if drift else \
        {"retrain": False, "triggers": [], "blocked_by": ["aucune prédiction"]}
    return {"n_predictions": int(len(df)), "n_labeled": int(len(lab)), "online_performance": perf,
            "drift_summary": drift and {"score": drift["score"], **drift["summary"]}, "retraining_decision": decision}


def actions(res: dict) -> list[str]:
    """Traduit les signaux en actions opérationnelles (voir docs/OBSERVABILITY.md)."""
    acts, p, d = [], res["online_performance"], res["retraining_decision"]
    if p and p["ref_fpr"] and p["fpr"] / p["ref_fpr"] >= 2:
        acts.append("FPR en ligne >= 2x la référence : relever le seuil OU rollback si une nouvelle version vient d'être déployée")
    if p and p["ref_recall"] - p["recall"] >= 0.03:
        acts.append("rappel en ligne dégradé : prioriser l'étiquetage des faux négatifs (file de revue)")
    if d["retrain"]:
        acts.append("réentraîner (challenger) avec les URL relues, puis Quality Gate + champion/challenger")
    elif d["triggers"]:
        acts.append("déclencheurs présents mais réentraînement bloqué par les garde-fous : continuer la collecte d'étiquettes")
    return acts or ["aucune action : système nominal"]


def to_markdown(res: dict, info: dict) -> str:
    p, d, s = res["online_performance"], res["retraining_decision"], res["drift_summary"]
    lines = [f"# Analyse du feedback — modèle v{info['version']}", "",
             f"Prédictions : {res['n_predictions']} · retours étiquetés : {res['n_labeled']}", ""]
    if p:
        lines += ["| Métrique | En ligne | Référence (test figé) |", "|---|---|---|",
                  f"| Rappel | {p['recall']:.3f} | {p['ref_recall']:.3f} |", f"| FPR | {p['fpr']:.3f} | {p['ref_fpr']:.3f} |",
                  f"| Précision | {p['precision']:.3f} | {info['reference_metrics']['precision']:.3f} |",
                  f"| F1 | {p['f1']:.3f} | {info['reference_metrics']['f1']:.3f} |", "",
                  f"Matrice : TP={p['tp']} FP={p['fp']} FN={p['fn']} TN={p['tn']}", ""]
    if s:
        cles = ", ".join(s["top_features_significant"]) or "aucune"
        lines += [f"Dérive : PSI des scores **{s['score']['psi']:.3f}** ({s['score']['status']}), "
                  f"{s['n_significant']} caractéristiques significatives, clés en dérive : {cles}", ""]
    lines += [f"## Décision de réentraînement : **{'OUI' if d['retrain'] else 'NON'}**"]
    lines += [f"- {t}" for t in d["triggers"]] or ["- aucun déclencheur"]
    lines += [f"- ⛔ {b}" for b in d["blocked_by"]]
    lines += ["", "## Actions", *[f"- {a}" for a in res["actions"]]]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", type=Path, default=ROOT / "runtime" / "feedback.db")
    ap.add_argument("--bundle", type=Path, default=DEFAULT_DIR)
    ap.add_argument("--since", default=None)
    ap.add_argument("--tag", default=None, help="suffixe du rapport (ex. stable, degraded)")
    a = ap.parse_args()

    info = read_json(a.bundle / "model_info.json")
    profile = read_json(a.bundle / "reference_profile.json")
    policy = yaml.safe_load(Path(POLICY).read_text(encoding="utf-8"))
    df = load_feedback(a.db, info["version"], a.since)
    res = analyze(df, info, profile, policy)
    res["actions"] = actions(res)
    res.update({"model_version": info["version"], "since": a.since, "db": str(a.db)})

    errs = df.dropna(subset=["true_label"])
    errs = errs[errs["pred"] != errs["true_label"].astype(int)]
    queue = ROOT / "runtime" / "review_queue.csv"
    queue.parent.mkdir(parents=True, exist_ok=True)
    errs.assign(error=np.where(errs["pred"] == 1, "false_positive", "false_negative"))[
        ["prediction_id", "ts", "url", "score", "pred", "true_label", "error"]].to_csv(queue, index=False)
    res["review_queue"] = {"path": str(queue.relative_to(ROOT)), "n": int(len(errs))}

    suffix = f"_{a.tag}" if a.tag else ""
    write_json(res, OUT / f"feedback_report{suffix}.json")
    (OUT / f"feedback_report{suffix}.md").write_text(to_markdown(res, info), encoding="utf-8")
    d = res["retraining_decision"]
    log_decision("retraining", "RETRAIN" if d["retrain"] else "NO_RETRAIN", d["triggers"] + d["blocked_by"] or ["aucun déclencheur"],
                 model_version=info["version"], n_labeled=res["n_labeled"], actions=res["actions"], tag=a.tag)
    print(f"retours étiquetés={res['n_labeled']} · réentraînement={d['retrain']} · actions={res['actions']}")


if __name__ == "__main__":
    main()
