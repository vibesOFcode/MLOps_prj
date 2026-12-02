"""Enregistre le modèle candidat dans le MLflow Model Registry (uniquement si Quality Gate = PASS).

Contrat pour le serving (API) — tags posés sur la version enregistrée :
  quality_gate, gate_warnings, data_sha256, feature_version, git_commit, candidate_type, source_run_id
"""
from __future__ import annotations

from mlflow import MlflowClient

from mlops.lifecycle.decision_log import log_decision
from src.common import (
    MODELS_DIR,
    REPORTS_DIR,
    configure_mlflow,
    load_params,
    read_json,
    write_json,
)

OUT = REPORTS_DIR / "quality_gate" / "registration.json"


def main() -> None:
    params = load_params()
    name = params["mlflow"]["model_name"]
    gate = read_json(REPORTS_DIR / "quality_gate" / "quality_gate.json")
    summary = read_json(MODELS_DIR / "train_summary.json")

    if gate["status"] != "PASS":
        write_json({"registered": False, "reason": f"Quality Gate = {gate['status']}",
                    "blocking_failed": [c["id"] for c in gate["checks"] if c["severity"] == "blocking" and not c["passed"]]}, OUT)
        log_decision("registration", "REFUSED", [f"Quality Gate = {gate['status']}"], source="make register")
        print("Quality Gate FAIL : modèle non enregistré.")
        return

    mlflow = configure_mlflow()
    client = MlflowClient()
    run_id = summary["candidate_run_id"]
    mv = mlflow.register_model(f"runs:/{run_id}/model", name)

    warnings = [c["id"] for c in gate["checks"] if c["severity"] == "warning" and not c["passed"]]
    t = gate["test_metrics"]
    client.update_model_version(
        name, mv.version,
        description=(f"{summary['candidate']} · test F1={t['f1']:.3f} recall={t['recall']:.3f} "
                     f"precision={t['precision']:.3f} FPR={t['fpr']:.3f} · gate={gate['status']}"),
    )
    tags = {
        "quality_gate": gate["status"],
        "gate_warnings": ",".join(warnings) or "none",
        "data_sha256": summary["data_sha256"],
        "feature_version": summary["feature_version"],
        "git_commit": gate.get("git_commit") or "unknown",
        "candidate_type": summary["candidate"],
        "source_run_id": run_id,
        "thresholds_version": str(gate["thresholds_version"]),
    }
    for k, v in tags.items():
        client.set_model_version_tag(name, mv.version, k, v)
    client.set_registered_model_alias(name, "candidate", mv.version)

    write_json({"registered": True, "model_name": name, "version": int(mv.version), "alias": "candidate",
                "run_id": run_id, "tags": tags}, OUT)
    log_decision("registration", "REGISTERED", ["Quality Gate PASS"], version=int(mv.version), run_id=run_id, source="make register")
    print(f"Enregistré : {name} v{mv.version} (alias candidate)")


if __name__ == "__main__":
    main()
