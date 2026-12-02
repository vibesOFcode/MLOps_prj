"""Champion / challenger : compare sur le jeu de test et applique la politique de promotion.

    python -m mlops.registry.promote            # décision + rapport (dry-run)
    python -m mlops.registry.promote --apply    # applique la promotion (alias champion / previous)
"""
from __future__ import annotations

import argparse
import time

import numpy as np
import pandas as pd
import yaml

from mlops.lifecycle.decision_log import log_decision
from src.common import (
    FEATURES_DIR,
    REPORTS_DIR,
    ROOT,
    TARGET,
    configure_mlflow,
    read_json,
    write_json,
)
from src.evaluation.metrics import compute_metrics
from src.features.url_features import FEATURE_NAMES

POLICY = ROOT / "mlops" / "registry" / "promotion_policy.yaml"
OUT = REPORTS_DIR / "quality_gate"


def bootstrap_delta_f1(y, p_new, p_old, thr: float, n: int, seed: int) -> tuple[float, float]:
    """IC95 % (percentiles) de F1(challenger) - F1(champion), rééchantillonnage apparié."""
    rng = np.random.default_rng(seed)
    y, p_new, p_old = map(np.asarray, (y, p_new, p_old))
    deltas = []
    for _ in range(n):
        idx = rng.integers(0, len(y), len(y))
        deltas.append(compute_metrics(y[idx], p_new[idx], thr)["f1"] - compute_metrics(y[idx], p_old[idx], thr)["f1"])
    lo, hi = np.percentile(deltas, [2.5, 97.5])
    return float(lo), float(hi)


def decide(gate_status: str, champ: dict | None, chall: dict, policy: dict,
           champ_latency: float | None = None, chall_latency: float | None = None) -> dict:
    """Logique pure et testable. `champ` / `chall` = dicts de métriques (compute_metrics)."""
    reasons: list[str] = []
    if gate_status != policy["require_gate_status"]:
        return {"decision": "REJECT", "reasons": [f"Quality Gate du challenger = {gate_status}"], "deltas": {}}
    if champ is None:
        ok = policy.get("bootstrap_when_no_champion", True)
        return {"decision": "PROMOTE" if ok else "REJECT",
                "reasons": ["Aucun champion en place : premier déploiement"], "deltas": {}}

    d = {k: chall[k] - champ[k] for k in ("f1", "pr_auc", "recall", "precision", "fpr")}
    g = policy["guardrails"]
    if d["recall"] < -g["max_recall_drop"]:
        reasons.append(f"régression du rappel ({d['recall']:+.4f})")
    if d["fpr"] > g["max_fpr_increase"]:
        reasons.append(f"hausse du taux de faux positifs ({d['fpr']:+.4f})")
    if d["precision"] < -g["max_precision_drop"]:
        reasons.append(f"régression de la précision ({d['precision']:+.4f})")
    if champ_latency and chall_latency and chall_latency / champ_latency > g["max_latency_p95_ratio"]:
        reasons.append(f"latence p95 x{chall_latency / champ_latency:.2f}")
    gain = any(d[k] >= policy["min_gain"][k] for k in policy["min_gain"])
    if not gain:
        reasons.append("gain insuffisant (F1 et PR-AUC sous les minima requis)")

    if reasons:
        return {"decision": "REJECT", "reasons": reasons, "deltas": d}
    return {"decision": "PROMOTE", "reasons": ["gain suffisant et aucune régression au-delà des tolérances"], "deltas": d}


def _latency(model, X: pd.DataFrame, n: int = 100) -> float:
    ts = []
    for i in range(n):
        t0 = time.perf_counter()
        model.predict_proba(X.iloc[[i]])
        ts.append((time.perf_counter() - t0) * 1000)
    return float(np.percentile(ts, 95))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    gate = read_json(OUT / "quality_gate.json")
    reg = read_json(OUT / "registration.json")
    thr = read_json(REPORTS_DIR / "model_evaluation" / "evaluation.json")["decision_threshold"]

    if not reg.get("registered"):
        write_json({"decision": "REJECT", "reasons": [reg.get("reason", "non enregistré")]}, OUT / "promotion_decision.json")
        print("REJECT : candidat non enregistré.")
        return

    import mlflow
    from mlflow import MlflowClient

    configure_mlflow()
    client = MlflowClient()
    name, chall_v = policy["model_name"], str(reg["version"])
    test = pd.read_csv(FEATURES_DIR / "test.csv")
    X, y = test[FEATURE_NAMES], test[TARGET]

    try:
        champ_v = client.get_model_version_by_alias(name, "champion").version
    except Exception:
        champ_v = None

    chall_model = mlflow.sklearn.load_model(f"models:/{name}/{chall_v}")
    chall_p = chall_model.predict_proba(X)[:, 1]
    chall_m = compute_metrics(y, chall_p, thr)
    champ_m = champ_p = champ_lat = None
    if champ_v is not None and str(champ_v) != chall_v:
        champ_model = mlflow.sklearn.load_model(f"models:/{name}/{champ_v}")
        champ_p = champ_model.predict_proba(X)[:, 1]
        champ_m = compute_metrics(y, champ_p, thr)
        champ_lat = _latency(champ_model, X)
    elif champ_v is not None:
        champ_m, champ_p = chall_m, chall_p  # le challenger EST déjà le champion
    chall_lat = _latency(chall_model, X)

    res = decide(gate["status"], champ_m, chall_m, policy, champ_lat, chall_lat)
    if champ_p is not None and champ_m is not chall_m:
        lo, hi = bootstrap_delta_f1(y, chall_p, champ_p, thr, policy["bootstrap"]["n_resamples"], policy["bootstrap"]["seed"])
        res["delta_f1_ci95"] = [lo, hi]
    if champ_v is not None and str(champ_v) == chall_v:
        res = {"decision": "NOOP", "reasons": ["le challenger est déjà le champion"], "deltas": {}}

    res.update({"model_name": name, "challenger_version": int(chall_v),
                "champion_version": int(champ_v) if champ_v else None,
                "challenger_metrics": chall_m, "champion_metrics": champ_m if champ_m is not chall_m else None,
                "applied": False, "policy_version": policy["version"]})

    if args.apply and res["decision"] == "PROMOTE":
        if champ_v is not None:
            client.set_registered_model_alias(name, policy["keep_previous_alias"], str(champ_v))
        client.set_registered_model_alias(name, "champion", chall_v)
        client.set_model_version_tag(name, chall_v, "promoted", "true")
        res["applied"] = True

    write_json(res, OUT / "promotion_decision.json")
    lines = [f"# Décision de promotion : **{res['decision']}**", "",
             f"Modèle `{name}` — challenger v{chall_v} vs champion {('v' + str(champ_v)) if champ_v else '(aucun)'} · appliquée : {res['applied']}", "",
             "Raisons : " + " ; ".join(res["reasons"]), ""]
    if res.get("deltas"):
        lines += ["| Métrique | Champion | Challenger | Δ |", "|---|---|---|---|"]
        for k, dv in res["deltas"].items():
            lines.append(f"| {k} | {champ_m[k]:.4f} | {chall_m[k]:.4f} | {dv:+.4f} |")
    if "delta_f1_ci95" in res:
        lines.append(f"\nIC95 % bootstrap de ΔF1 : [{res['delta_f1_ci95'][0]:+.4f}, {res['delta_f1_ci95'][1]:+.4f}]")
    (OUT / "promotion_decision.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log_decision("promotion", res["decision"], res["reasons"], challenger_version=int(chall_v),
                 champion_version=res["champion_version"], applied=res["applied"], source="make promote")
    print(res["decision"], "—", "; ".join(res["reasons"]))


if __name__ == "__main__":
    main()
