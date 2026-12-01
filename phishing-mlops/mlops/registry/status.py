"""État du MLflow Model Registry : versions, alias, gate, tags de cycle de vie.

    python -m mlops.registry.status                   # tableau lisible
    python -m mlops.registry.status --has-champion    # code retour 0 si un champion existe, 1 sinon (utilisé par make pipeline)
"""
from __future__ import annotations

import argparse
import sys

from src.common import configure_mlflow, load_params


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--has-champion", action="store_true")
    a = ap.parse_args()

    from mlflow import MlflowClient

    configure_mlflow()
    client, name = MlflowClient(), load_params()["mlflow"]["model_name"]
    if a.has_champion:
        try:
            client.get_model_version_by_alias(name, "champion")
            return 0
        except Exception:
            return 1

    # search_model_versions ne renvoie pas les alias (MLflow 3.x) : on relit chaque version.
    try:
        versions = [client.get_model_version(name, v.version) for v in client.search_model_versions(f"name='{name}'")]
    except Exception:
        versions = []

    if not versions:
        print(f"Aucune version enregistrée pour {name}.")
        return 0
    print(f"{'version':>7}  {'alias':<22} {'gate':<5} {'type':<20} remarques")
    for v in sorted(versions, key=lambda v: int(v.version)):
        notes = [k for k in ("promoted", "forced_promotion", "rolled_back") if k in v.tags]
        print(f"{v.version:>7}  {','.join(v.aliases) or '-':<22} {v.tags.get('quality_gate', '?'):<5} "
              f"{v.tags.get('candidate_type', '?'):<20} {', '.join(notes) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
