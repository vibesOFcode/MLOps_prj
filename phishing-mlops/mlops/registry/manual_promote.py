"""Promotion manuelle d'une version déjà enregistrée, HORS politique champion/challenger (dérogation tracée).

    python -m mlops.registry.manual_promote --version 2 --reason "dérogation métier : FPR plus faible demandé"

Garde-fou non contournable : la version doit porter quality_gate=PASS. L'ancien champion passe en `previous`
(cible du rollback). La dérogation est journalisée (tag forced_promotion + decision_log.jsonl).
"""
from __future__ import annotations

import argparse

from mlops.lifecycle.decision_log import log_decision
from src.common import REPORTS_DIR, configure_mlflow, load_params, write_json


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True)
    ap.add_argument("--reason", required=True)
    a = ap.parse_args()

    from mlflow import MlflowClient

    configure_mlflow()
    client, name = MlflowClient(), load_params()["mlflow"]["model_name"]
    mv = client.get_model_version(name, a.version)
    try:
        champ = client.get_model_version_by_alias(name, "champion").version
    except Exception:
        champ = None
    if mv.tags.get("quality_gate") != "PASS":
        reasons = [f"v{a.version} n'a pas de Quality Gate PASS : dérogation impossible"]
        log_decision("promotion", "REFUSED", reasons, version=int(a.version), manual=True)
        print("REFUSED —", reasons[0])
        return 1
    if str(champ) == str(a.version):
        print(f"NOOP — v{a.version} est déjà le champion")
        return 0
    if champ is not None:
        client.set_registered_model_alias(name, "previous", str(champ))
    client.set_registered_model_alias(name, "champion", str(a.version))
    client.set_model_version_tag(name, a.version, "forced_promotion", a.reason)
    res = {"decision": "FORCED_PROMOTE", "model_name": name, "version": int(a.version),
           "previous_champion": int(champ) if champ else None, "reason": a.reason}
    write_json(res, REPORTS_DIR / "lifecycle" / "manual_promotion.json")
    log_decision("promotion", "FORCED_PROMOTE", [a.reason], challenger_version=int(a.version),
                 champion_version=res["previous_champion"], applied=True, manual=True)
    print(f"FORCED_PROMOTE — champion v{a.version} (previous = v{champ})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
