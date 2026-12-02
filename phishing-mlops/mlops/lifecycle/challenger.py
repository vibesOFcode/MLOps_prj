"""Entraîne un challenger et le fait passer par la MÊME chaîne que le candidat : Quality Gate -> registre -> champion/challenger.

    python -m mlops.lifecycle.challenger --name lr_baseline --model-type logistic_regression
    python -m mlops.lifecycle.challenger --name rf_shallow --set max_depth=12 --set n_estimators=60
    python -m mlops.lifecycle.challenger --name rf_shallow ... --apply                     # promeut si la politique dit PROMOTE
    python -m mlops.lifecycle.challenger --name rf_shallow ... --force-reason "exercice"   # promotion manuelle hors politique (tracée)

Rapports : reports/lifecycle/challengers/<name>/{quality_gate.json, validation_report.md, promotion_decision.{json,md}}
Le gate du pipeline DVC (reports/quality_gate/) n'est pas modifié. Un gate FAIL ne peut jamais être forcé.
Les sections data/features des mesures sont reprises du pipeline (mêmes données, mêmes caractéristiques).
"""
from __future__ import annotations

import argparse
import copy
import tempfile
from pathlib import Path

import joblib
import pandas as pd
import yaml

from mlops.lifecycle.decision_log import log_decision
from mlops.quality_gate.gate import THRESHOLDS, build_report, to_markdown
from mlops.registry.promote import POLICY, _latency, bootstrap_delta_f1, decide
from src.common import (
    FEATURES_DIR,
    RAW_DIR,
    REPORTS_DIR,
    TARGET,
    configure_mlflow,
    ensure_experiment,
    git_commit,
    load_params,
    read_json,
    sha256_file,
    write_json,
)
from src.evaluation.metrics import compute_metrics
from src.features.url_features import FEATURE_NAMES, FEATURE_VERSION
from src.training.models import BUILDERS, configure_for_serving

OUT = REPORTS_DIR / "lifecycle" / "challengers"


def _cast(v: str):
    for t in (int, float):
        try:
            return t(v)
        except ValueError:
            pass
    return {"none": None, "true": True, "false": False}.get(v.lower(), v)


def model_measurements_for(model) -> dict:
    """Réutilise les mesures de robustesse du pipeline de validation (latence, invariance, sensibilité au chemin) sur ce modèle."""
    from src.validation.validate_model import model_measurements

    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "candidate.joblib"
        joblib.dump(model, path)
        return model_measurements(path=path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--model-type", default="random_forest", choices=list(BUILDERS))
    ap.add_argument("--set", action="append", default=[], help="hyperparamètre key=value (sur params.yaml)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force-reason", default=None)
    a = ap.parse_args()

    params = load_params()
    tp, thr = params["train"], params["train"]["decision_threshold"]
    cfg = copy.deepcopy(tp[a.model_type])
    cfg.update({k: _cast(v) for k, v in (s.split("=", 1) for s in a.set)})
    out = OUT / a.name
    out.mkdir(parents=True, exist_ok=True)

    mlflow = configure_mlflow()
    from mlflow import MlflowClient
    client, name = MlflowClient(), params["mlflow"]["model_name"]
    exp_id = ensure_experiment(mlflow, params["mlflow"]["experiment"])
    data = {s: pd.read_csv(FEATURES_DIR / f"{s}.csv") for s in ("train", "val", "test")}
    data_sha = sha256_file(RAW_DIR / params["ingest"]["csv_name"])

    model = BUILDERS[a.model_type](cfg, tp["seed"])
    with mlflow.start_run(experiment_id=exp_id, run_name=f"challenger-{a.name}") as run:
        mlflow.set_tags({"stage": "challenger", "model_type": a.model_type, "feature_version": FEATURE_VERSION,
                         "data_sha256": data_sha, "git_commit": git_commit() or "unknown", "challenger_name": a.name})
        mlflow.log_params({f"{a.model_type}.{k}": v for k, v in cfg.items()})
        model.fit(data["train"][FEATURE_NAMES], data["train"][TARGET])
        configure_for_serving(model)
        m = {s: compute_metrics(df[TARGET], model.predict_proba(df[FEATURE_NAMES])[:, 1], thr) for s, df in data.items()}
        for s, mm in m.items():
            mlflow.log_metrics({f"{s}_{k}": v for k, v in mm.items() if isinstance(v, float)})
        mlflow.sklearn.log_model(model, name="model", skops_trusted_types=["sklearn.tree._tree.Tree"])
        run_id = run.info.run_id

    base = read_json(REPORTS_DIR / "quality_gate" / "validation_measurements.json")
    meas = {"candidate": f"{a.model_type}:{a.name}", "candidate_run_id": run_id, "data": base["data"], "features": base["features"],
            "metrics": {**m, "gaps": {"train_val_f1": m["train"]["f1"] - m["val"]["f1"],
                                      "val_test_f1_abs": abs(m["val"]["f1"] - m["test"]["f1"])}},
            "model": model_measurements_for(model), "train_summary": data_sha}
    spec = yaml.safe_load(THRESHOLDS.read_text(encoding="utf-8"))
    gate = build_report(meas, spec)
    write_json(meas, out / "validation_measurements.json")
    write_json(gate, out / "quality_gate.json")
    (out / "validation_report.md").write_text(to_markdown(gate), encoding="utf-8")
    failed = [c["id"] for c in gate["checks"] if c["severity"] == "blocking" and not c["passed"]]
    print(f"Quality Gate {a.name} : {gate['status']}" + (f" — bloquants en échec : {', '.join(failed)}" if failed else ""))
    log_decision("quality_gate", gate["status"], [f"échec {f}" for f in failed] or ["tous les contrôles bloquants OK"],
                 challenger=a.name, run_id=run_id, hyperparams=cfg)

    if gate["status"] != "PASS":
        res = {"decision": "REJECT", "reasons": [f"Quality Gate FAIL ({', '.join(failed)}) : non enregistré"],
               "registered": False, "challenger": a.name, "run_id": run_id, "test_metrics": m["test"]}
        write_json(res, out / "promotion_decision.json")
        (out / "promotion_decision.md").write_text(f"# {a.name} : **REJECT** (non enregistré)\n\n- {res['reasons'][0]}\n", encoding="utf-8")
        log_decision("registration", "REFUSED", res["reasons"], challenger=a.name, run_id=run_id)
        return 1

    mv = mlflow.register_model(f"runs:/{run_id}/model", name)
    warns = [c["id"] for c in gate["checks"] if c["severity"] == "warning" and not c["passed"]]
    for k, v in {"quality_gate": "PASS", "gate_warnings": ",".join(warns) or "none", "data_sha256": data_sha,
                 "feature_version": FEATURE_VERSION, "git_commit": git_commit() or "unknown",
                 "candidate_type": a.model_type, "source_run_id": run_id, "thresholds_version": str(spec["version"]),
                 "challenger_name": a.name}.items():
        client.set_model_version_tag(name, mv.version, k, v)
    client.set_registered_model_alias(name, "candidate", mv.version)
    log_decision("registration", "REGISTERED", ["Quality Gate PASS"], challenger=a.name, version=int(mv.version))

    policy = yaml.safe_load(POLICY.read_text(encoding="utf-8"))
    test = data["test"]
    try:
        champ_v = client.get_model_version_by_alias(name, "champion").version
    except Exception:
        champ_v = None
    champ_m = champ_p = champ_lat = None
    if champ_v is not None:
        champ = configure_for_serving(mlflow.sklearn.load_model(f"models:/{name}/{champ_v}"))
        champ_p = champ.predict_proba(test[FEATURE_NAMES])[:, 1]
        champ_m = compute_metrics(test[TARGET], champ_p, thr)
        champ_lat = _latency(champ, test[FEATURE_NAMES])
    chall_p = model.predict_proba(test[FEATURE_NAMES])[:, 1]
    res = decide(gate["status"], champ_m, m["test"], policy, champ_lat, _latency(model, test[FEATURE_NAMES]))
    if champ_p is not None:
        res["delta_f1_ci95"] = list(bootstrap_delta_f1(test[TARGET], chall_p, champ_p, thr,
                                                       policy["bootstrap"]["n_resamples"], policy["bootstrap"]["seed"]))
    res.update({"challenger": a.name, "challenger_version": int(mv.version), "champion_version": int(champ_v) if champ_v else None,
                "challenger_metrics": m["test"], "champion_metrics": champ_m, "applied": False, "forced": False,
                "policy_version": policy["version"], "hyperparams": cfg})

    promote = (a.apply and res["decision"] == "PROMOTE") or a.force_reason
    if promote:
        if champ_v is not None:
            client.set_registered_model_alias(name, policy["keep_previous_alias"], str(champ_v))
        client.set_registered_model_alias(name, "champion", str(mv.version))
        client.set_model_version_tag(name, mv.version, "promoted", "true")
        res["applied"] = True
        if a.force_reason and res["decision"] != "PROMOTE":
            res["forced"] = True
            client.set_model_version_tag(name, mv.version, "forced_promotion", a.force_reason)

    write_json(res, out / "promotion_decision.json")
    lines = [f"# {a.name} (v{mv.version}) vs champion v{champ_v} : **{res['decision']}**",
             f"\nAppliquée : {res['applied']} · forcée : {res['forced']}" + (f" ({a.force_reason})" if res["forced"] else ""),
             "\nRaisons : " + " ; ".join(res["reasons"]), ""]
    if res.get("deltas"):
        lines += ["| Métrique | Champion | Challenger | Δ |", "|---|---|---|---|"]
        lines += [f"| {k} | {champ_m[k]:.4f} | {m['test'][k]:.4f} | {dv:+.4f} |" for k, dv in res["deltas"].items()]
    if "delta_f1_ci95" in res:
        lines.append(f"\nIC95 % bootstrap de ΔF1 : [{res['delta_f1_ci95'][0]:+.4f}, {res['delta_f1_ci95'][1]:+.4f}]")
    (out / "promotion_decision.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log_decision("promotion", ("FORCED_PROMOTE" if res["forced"] else res["decision"]),
                 res["reasons"] + ([f"forcée : {a.force_reason}"] if res["forced"] else []),
                 challenger=a.name, challenger_version=int(mv.version), champion_version=res["champion_version"],
                 applied=res["applied"])
    print(res["decision"], "—", "; ".join(res["reasons"]), "· appliquée :", res["applied"], "· forcée :", res["forced"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
