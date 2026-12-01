"""Vérifie que chaque fichier cité dans docs/EVIDENCE.md existe (preuves non orphelines).

    python scripts/check_evidence.py      # code retour 1 si un fichier manque
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_PREFIX = ("runtime/", "docs/captures/", "pytest-report")  # produits à l'exécution, non versionnés


def main() -> int:
    text = (ROOT / "docs" / "EVIDENCE.md").read_text(encoding="utf-8")
    paths = sorted({p for p in re.findall(r"`([^`\s]+\.(?:md|json|jsonl|yaml|yml|py|txt|log|csv|png))`", text)
                    if "/" in p or p.endswith((".yaml", ".lock"))})
    paths += ["Dockerfile", "docker-compose.yml", "dvc.yaml", "dvc.lock"]
    missing = [p for p in paths if not p.startswith(SKIP_PREFIX) and not (ROOT / p).exists()]
    for p in paths:
        print(("  ok  " if p not in missing else "MANQUE"), p)
    print(f"\n{len(paths) - len(missing)}/{len(paths)} preuves présentes")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
