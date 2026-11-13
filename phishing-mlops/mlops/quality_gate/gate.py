"""Quality Gate : applique thresholds.yaml aux mesures et décide PASS / FAIL.

Règle : FAIL si au moins un contrôle `blocking` échoue (ou si une mesure est absente).
Les contrôles `warning` n'affectent pas le statut mais sont listés dans le rapport.

    python -m mlops.quality_gate.gate            # écrit les rapports, code retour 0
    python -m mlops.quality_gate.gate --strict   # code retour 1 si FAIL (pour la CI)
"""
from __future__ import annotations

import argparse
import math
import operator
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from src.common import REPORTS_DIR, ROOT, dotted_get, git_commit, read_json, write_json

OPS = {">=": operator.ge, "<=": operator.le, "==": operator.eq, ">": operator.gt, "<": operator.lt}
THRESHOLDS = ROOT / "mlops" / "quality_gate" / "thresholds.yaml"
OUT = REPORTS_DIR / "quality_gate"


def evaluate_checks(measurements: dict, spec: dict) -> list[dict]:
    results = []
    for c in spec["checks"]:
        try:
            value = dotted_get(measurements, c["source"])
            ok = (not (isinstance(value, float) and math.isnan(value))) and OPS[c["op"]](value, c["threshold"])
            note = None
        except (KeyError, TypeError):
            value, ok, note = None, False, "mesure absente"
        results.append({**c, "value": value, "passed": bool(ok), "note": note})
    return results


def decide(results: list[dict]) -> str:
    return "FAIL" if any(r["severity"] == "blocking" and not r["passed"] for r in results) else "PASS"


def build_report(measurements: dict, spec: dict) -> dict:
    results = evaluate_checks(measurements, spec)
    return {
        "status": decide(results),
        "thresholds_version": spec["version"],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "candidate": measurements.get("candidate"),
        "candidate_run_id": measurements.get("candidate_run_id"),
        "data_sha256": measurements.get("train_summary"),
        "feature_version": measurements.get("features", {}).get("feature_version"),
        "n_checks": len(results),
        "n_blocking_failed": sum(r["severity"] == "blocking" and not r["passed"] for r in results),
        "n_warnings": sum(r["severity"] == "warning" and not r["passed"] for r in results),
        "checks": results,
        "test_metrics": measurements.get("metrics", {}).get("test"),
    }


def _fmt(v) -> str:
    if v is None:
        return "—"
    return f"{v:.4g}" if isinstance(v, float) else str(v)


def to_markdown(rep: dict) -> str:
    icon = {True: "✅", False: "❌"}
    lines = [
        f"# Rapport de validation — Quality Gate : **{rep['status']}**",
        "",
        f"Candidat : `{rep['candidate']}` (run MLflow `{rep['candidate_run_id']}`) · features v{rep['feature_version']} · "
        f"seuils v{rep['thresholds_version']} · {rep['generated_at']}",
        "",
        f"**{rep['n_checks']} contrôles** — {rep['n_blocking_failed']} bloquant(s) en échec, {rep['n_warnings']} avertissement(s).",
        "",
        "## Règles de décision",
        "- **PASS** : tous les contrôles `blocking` sont satisfaits.",
        "- **FAIL** : au moins un contrôle `blocking` échoue ou une mesure est absente → le modèle n'est pas enregistré.",
        "- Un contrôle `warning` en échec n'empêche pas le PASS : il est reporté dans le registre (tag `gate_warnings`) et doit être traité dans `docs/LIMITATIONS.md`.",
        "",
        "## Détail des contrôles",
        "| | Contrôle | Gravité | Mesure | Règle | Description |",
        "|---|---|---|---|---|---|",
    ]
    for r in rep["checks"]:
        flag = icon[r["passed"]] if r["passed"] or r["severity"] == "blocking" else "⚠️"
        lines.append(f"| {flag} | `{r['id']}` | {r['severity']} | {_fmt(r['value'])} | {r['op']} {_fmt(r['threshold'])} | {r['description']} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--strict", action="store_true", help="code retour 1 si FAIL")
    ap.add_argument("--measurements", type=Path, default=OUT / "validation_measurements.json")
    ap.add_argument("--thresholds", type=Path, default=THRESHOLDS)
    args = ap.parse_args()

    spec = yaml.safe_load(args.thresholds.read_text(encoding="utf-8"))
    rep = build_report(read_json(args.measurements), spec)
    write_json(rep, OUT / "quality_gate.json")
    (OUT / "validation_report.md").write_text(to_markdown(rep), encoding="utf-8")
    print(f"Quality Gate : {rep['status']} ({rep['n_blocking_failed']} bloquant(s), {rep['n_warnings']} avertissement(s))")
    return 1 if (args.strict and rep["status"] == "FAIL") else 0


if __name__ == "__main__":
    sys.exit(main())
