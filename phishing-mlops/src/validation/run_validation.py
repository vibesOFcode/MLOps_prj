"""Étape 7 — Rassemble toutes les mesures de validation dans un seul JSON."""
from __future__ import annotations

from src.common import MODELS_DIR, REPORTS_DIR, read_json, write_json
from src.validation.validate_data import data_measurements
from src.validation.validate_features import feature_measurements
from src.validation.validate_model import model_measurements


def main() -> None:
    ev = read_json(REPORTS_DIR / "model_evaluation" / "evaluation.json")
    cand = ev["candidate"]
    m = ev[cand]
    gaps = {
        "train_val_f1": m["train"]["f1"] - m["val"]["f1"],
        "val_test_f1_abs": abs(m["val"]["f1"] - m["test"]["f1"]),
    }
    out = {
        "candidate": cand,
        "candidate_run_id": ev["candidate_run_id"],
        "data": data_measurements(),
        "features": feature_measurements(),
        "metrics": {"train": m["train"], "val": m["val"], "test": m["test"], "gaps": gaps},
        "model": model_measurements(),
        "train_summary": read_json(MODELS_DIR / "train_summary.json")["data_sha256"],
    }
    write_json(out, REPORTS_DIR / "quality_gate" / "validation_measurements.json")
    print("mesures écrites")


if __name__ == "__main__":
    main()
