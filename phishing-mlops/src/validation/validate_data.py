"""Mesures de validation sur les données et le split (consommées par le Quality Gate)."""
from __future__ import annotations

from src.common import REPORTS_DIR, read_json


def data_measurements() -> dict:
    dq = read_json(REPORTS_DIR / "data_quality" / "data_quality.json")
    sm = read_json(REPORTS_DIR / "data_quality" / "split_manifest.json")
    prov = read_json(REPORTS_DIR / "data_quality" / "provenance.json")
    rate = dq["class_balance"]["phishing_rate"]
    return {
        "n_rows_clean": dq["n_rows_clean"],
        "raw_rows_match_expected": dq["raw_rows_match_expected"],
        "null_cells": dq["null_cells_clean"],
        "minority_class_rate": min(rate, 1 - rate),
        "group_overlap_total": sum(sm["group_overlap"].values()),
        "url_overlap_total": sum(sm["url_overlap"].values()),
        "max_phishing_rate_deviation": sm["max_phishing_rate_deviation"],
        "license_documented": int(bool(prov.get("license")) and bool(prov.get("citation"))),
        "provenance_sha256_recorded": int(len(prov.get("sha256", "")) == 64),
    }
