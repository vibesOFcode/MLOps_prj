"""Étape 1 — Ingestion : télécharge PhiUSIIL depuis l'UCI (ou copie un fichier local).

Usage local sans réseau :  PHISHING_LOCAL_CSV=/chemin/vers/PhiUSIIL_Phishing_URL_Dataset.csv python -m src.data.download
"""
from __future__ import annotations

import io
import os
import shutil
import urllib.request
import zipfile

from src.common import RAW_DIR, REPORTS_DIR, load_params, sha256_file, write_json

CITATION = (
    "Prasad, A. & Chandra, S. (2024). PhiUSIIL Phishing URL (Website) [Dataset]. "
    "UCI Machine Learning Repository. https://doi.org/10.1016/j.cose.2023.103545"
)


def main() -> None:
    p = load_params()["ingest"]
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    dest = RAW_DIR / p["csv_name"]

    local = os.environ.get("PHISHING_LOCAL_CSV")
    if local:
        shutil.copyfile(local, dest)
        origin = "local_copy"
    else:
        print(f"Téléchargement : {p['url']}")
        with urllib.request.urlopen(p["url"], timeout=120) as r:  # noqa: S310 (URL fixe, depuis params.yaml)
            payload = r.read()
        with zipfile.ZipFile(io.BytesIO(payload)) as z:
            member = next(n for n in z.namelist() if n.endswith(p["csv_name"]))
            dest.write_bytes(z.read(member))
        origin = "uci_download"

    digest = sha256_file(dest)
    expected = p.get("expected_sha256")
    if expected and expected != digest:
        print(f"[ATTENTION] SHA-256 différent de la référence ({digest} != {expected}) : "
              "source modifiée ou version différente (ex. Kaggle). Vérifiez docs/DATA_CARD.md.")

    write_json(
        {
            "dataset": "PhiUSIIL Phishing URL (Website)",
            "uci_id": 967,
            "source_url": "https://archive.ics.uci.edu/dataset/967/phiusiil+phishing+url+dataset",
            "download_url": p["url"],
            "doi": "10.1016/j.cose.2023.103545",
            "license": "CC BY 4.0",
            "citation": CITATION,
            "label_semantics": {"1": "legitimate", "0": "phishing"},
            "file": p["csv_name"],
            "origin": origin,
            "size_bytes": dest.stat().st_size,
            "sha256": digest,
        },
        REPORTS_DIR / "data_quality" / "provenance.json",
    )
    print(f"OK {dest} sha256={digest[:16]}…")


if __name__ == "__main__":
    main()
