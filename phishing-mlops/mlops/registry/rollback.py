"""Retour arrière du champion dans le MLflow Model Registry.

    python -m mlops.registry.rollback --reason "FPR en ligne x3 après déploiement v2"          # champion <- @previous
    python -m mlops.registry.rollback --to-version 1 --reason "..."                           # version explicite
    python -m mlops.registry.rollback --dry-run --reason "..."

Effets : alias `champion` -> version cible ; l'ancien champion reçoit l'alias `rolled_back` et le tag
`rolled_back=<raison>` ; l'alias `previous` est retiré (on ne doit pas pouvoir « re-rollbacker » vers la version fautive).
Puis : `make export-model` et `POST /admin/reload` (ou `make rollback`, qui enchaîne les trois).
La version cible doit porter le tag quality_gate=PASS.
"""
from __future__ import annotations

import argparse

from mlops.lifecycle.decision_log import log_decision
from src.common import REPORTS_DIR, configure_mlflow, load_params, write_json

OUT = REPORTS_DIR / "lifecycle"


def plan_rollback(champion: str | None, previous: str | None, to_version: str | None, target_gate: str | None) -> dict:
    """Logique pure (testée) : renvoie la décision sans toucher au registre."""
    target = to_version or previous
    if champion is None:
        return {"decision": "REFUSED", "reasons": ["aucun champion en place"]}
    if target is None:
        return {"decision": "REFUSED", "reasons": ["aucune version cible : pas d'alias previous et --to-version absent"]}
    if str(target) == str(champion):
        return {"decision": "REFUSED", "reasons": [f"la version cible v{target} est déjà le champion"]}
    if target_gate != "PASS":
        return {"decision": "REFUSED", "reasons": [f"la version cible v{target} n'a pas de Quality Gate PASS ({target_gate})"]}
    return {"decision": "ROLLBACK", "reasons": [f"champion v{champion} -> v{target}"], "from_version": int(champion),
            "to_version": int(target)}


def _alias(client, name: str, alias: str) -> str | None:
    try:
        return client.get_model_version_by_alias(name, alias).version
    except Exception:
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reason", required=True, help="justification (journalisée)")
    ap.add_argument("--to-version", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    from mlflow import MlflowClient

    configure_mlflow()
    client, name = MlflowClient(), load_params()["mlflow"]["model_name"]
    champ, prev = _alias(client, name, "champion"), _alias(client, name, "previous")
    target = a.to_version or prev
    gate = client.get_model_version(name, target).tags.get("quality_gate") if target else None
    res = plan_rollback(champ, prev, a.to_version, gate)
    res.update({"model_name": name, "operator_reason": a.reason, "applied": False})

    if res["decision"] == "ROLLBACK" and not a.dry_run:
        client.set_registered_model_alias(name, "champion", str(res["to_version"]))
        client.set_registered_model_alias(name, "rolled_back", str(res["from_version"]))
        client.set_model_version_tag(name, str(res["from_version"]), "rolled_back", a.reason)
        if prev is not None:
            client.delete_registered_model_alias(name, "previous")
        res["applied"] = True

    write_json(res, OUT / "rollback_decision.json")
    (OUT / "rollback_decision.md").write_text(
        f"# Rollback : **{res['decision']}** (appliqué : {res['applied']})\n\n"
        f"Modèle `{name}` · raison opérateur : {a.reason}\n\n" + "\n".join(f"- {r}" for r in res["reasons"]) + "\n",
        encoding="utf-8")
    log_decision("rollback", res["decision"], res["reasons"] + [a.reason], applied=res["applied"],
                 from_version=res.get("from_version"), to_version=res.get("to_version"))
    print(res["decision"], "—", "; ".join(res["reasons"]), "· appliqué :", res["applied"])
    return 0 if res["decision"] == "ROLLBACK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
